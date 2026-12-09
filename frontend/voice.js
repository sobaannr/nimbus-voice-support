import { Room, RoomEvent, Track, ConnectionState } from 'livekit-client';

const $ = id => document.getElementById(id);
let room = null, current = null, saved = null, humanMode = false, busy = false;
let audioContext, meterFrame, microphoneAnalyser, remoteAnalysers = [], polling;
let speaking = false, lastLoud = 0, speechEnd = null, responded = false;
let requestKey = crypto.randomUUID(), requestPayload = '';
try { saved = JSON.parse(sessionStorage.getItem('nimbus-call') || 'null'); } catch { /* invalid saved state */ }
const notice = (text, tone='info') => { $('notice').textContent = text; $('notice').dataset.tone=tone; };

async function api(path, method='GET', body, token=saved?.token) {
  const controller = new AbortController();
  const timeout = setTimeout(()=>controller.abort(),15000);
  try {
    const response = await fetch('/api/voice'+path,{method,signal:controller.signal,
      headers:{'Content-Type':'application/json',Authorization:'Bearer '+(token||''),'Idempotency-Key':requestKey},
      body:body===undefined?undefined:JSON.stringify(body)});
    const result = await response.json();
    if(!response.ok) throw new Error(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail));
    return result;
  } finally { clearTimeout(timeout); }
}

async function action(fn) {
  if(busy)return;
  busy=true;updateControls();
  try { await fn(); } catch(error){notice(error.name==='AbortError'?'Service timed out. Your saved session can be retried.':error.message, 'error');}
  finally{busy=false;updateControls();}
}

function updateControls() {
  const connected=room?.state===ConnectionState.Connected;
  $('start').disabled=busy||connected;
  $('reconnect').disabled=busy||!saved||humanMode;
  for(const id of ['mute','interrupt'])$(id).disabled=busy||!connected||(humanMode&&id==='interrupt');
  $('end').disabled=busy||!saved&&!connected;
  $('request-human').disabled=busy||!saved||humanMode||!!current?.ticket_id;
  $('confirm').disabled=$('decline').disabled=busy;
  $('queue-refresh').disabled=busy;
  $('human-join').disabled=busy||!$('queue').value;
}

function setState(state) {
  $('state').textContent=state.toUpperCase().replaceAll('_',' ');
  $('orb').className='orb '+state;
}

function showTranscript(turns) {
  const area=$('transcript');
  if(!turns.length)return;
  const nearBottom=area.scrollHeight-area.scrollTop-area.clientHeight<80;
  area.replaceChildren();
  for(const turn of turns){
    const el=document.createElement('div');el.className='turn '+turn.role;
    const title=document.createElement('strong');title.textContent=turn.role==='user'?'CALLER':'NIMBUS AI';
    el.append(title,document.createTextNode(turn.text+(turn.interrupted?' [interrupted]':'')));area.append(el);
  }
  if(nearBottom)area.scrollTop=area.scrollHeight;
}

async function refresh() {
  if(!saved)return;
  current=await api('/sessions/'+saved.id);
  $('session-title').textContent='Call '+saved.id.slice(0,8);
  showTranscript(current.turns);
  const offer=current.offer&&current.offer.expires*1000>Date.now()?current.offer:null;
  $('offer').hidden=!offer||humanMode;
  $('offer-question').textContent=offer?.question||'';
  $('ticket-link').textContent=current.ticket_id?`Case ${current.ticket_id.slice(0,8)} saved for human review. State: ${current.state}. Open the case workspace to review it.`:'';
  if(['human','awaiting_human','degraded','closed'].includes(current.state))setState(current.state);
  if(current.state==='closed'&&room)await disconnect();
  const seen=new Set();$('evidence').replaceChildren();
  for(const e of [...current.events].reverse())if(e.kind==='policy_evidence'){
    for(const doc of e.details.documents){
      if(seen.has(doc.source))continue;seen.add(doc.source);
      const el=document.createElement('div');el.className='evidence-item';
      const name=document.createElement('strong');name.textContent=doc.title+' · '+doc.source;
      const body=document.createElement('p');body.textContent=doc.text;el.append(name,body);$('evidence').append(el);
    }
  }
  if(!seen.size)$('evidence').textContent='Waiting for a policy retrieval tool call.';
  const p95=current.metrics.latencies_ms.client_silence_to_audio_ms?.p95;
  $('latency').textContent=p95===undefined?'—':Math.round(p95);
  $('metrics').textContent=JSON.stringify(current.metrics,null,2);
  updateControls();
}

function metric(name,value){if(saved&&!humanMode)api('/sessions/'+saved.id+'/metrics','POST',{name,value}).catch(()=>{});}

function rms(analyser){if(!analyser)return 0;const data=new Float32Array(analyser.fftSize);analyser.getFloatTimeDomainData(data);return Math.sqrt(data.reduce((a,b)=>a+b*b,0)/data.length);}
function analyserFor(track){
  audioContext??=new AudioContext();
  const source=audioContext.createMediaStreamSource(new MediaStream([track.mediaStreamTrack]));
  const analyser=audioContext.createAnalyser();analyser.fftSize=512;source.connect(analyser);return analyser;
}
function animate(){
  const canvas=$('wave'),ctx=canvas.getContext('2d'),now=performance.now();
  const level=rms(microphoneAnalyser);
  if(level>.035){speaking=true;lastLoud=now;speechEnd=null;responded=false;}
  else if(speaking&&now-lastLoud>400){speaking=false;speechEnd=lastLoud;}
  if(speechEnd!==null&&!responded&&remoteAnalysers.some(a=>rms(a)>.012)){
    const ms=now-speechEnd;if(ms>0&&ms<30000)metric('client_silence_to_audio_ms',ms);responded=true;
  }
  ctx.clearRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#8170db';
  for(let i=0;i<50;i++){const h=4+Math.min(60,level*550)*(0.35+0.65*Math.abs(Math.sin(i*.5+now/150)));ctx.fillRect(115+i*10,40-h/2,3,h);}
  meterFrame=requestAnimationFrame(animate);
}

async function disconnect(){
  clearInterval(polling);polling=null;
  if(meterFrame)cancelAnimationFrame(meterFrame);
  if(room){const previous=room;room=null;await previous.disconnect();}
  if(audioContext){await audioContext.close();audioContext=null;}
  microphoneAnalyser=null;remoteAnalysers=[];$('remote-audio').replaceChildren();
  speaking=false;speechEnd=null;setState('disconnected');updateControls();
}

async function connect(joinInfo){
  await disconnect();
  const started=performance.now();
  room=new Room({adaptiveStream:true,dynacast:true});
  room.on(RoomEvent.TrackSubscribed,(track)=>{
    if(track.kind!==Track.Kind.Audio)return;
    const audio=track.attach();$('remote-audio').append(audio);
    audio.play().catch(()=>{$('enable-audio').hidden=false;});
    remoteAnalysers.push(analyserFor(track));
  });
  room.on(RoomEvent.TrackUnsubscribed,track=>{track.detach().forEach(el=>el.remove());});
  room.on(RoomEvent.ParticipantAttributesChanged,(_,p)=>{if(p.attributes['lk.agent.state'])setState(p.attributes['lk.agent.state']);});
  room.on(RoomEvent.Reconnecting,()=>{setState('reconnecting');notice('Connection interrupted. LiveKit is reconnecting; the transcript is saved.');});
  room.on(RoomEvent.Reconnected,()=>{setState('listening');notice('Audio connection restored.');});
  room.on(RoomEvent.Disconnected,()=>{setState('disconnected');notice('Call disconnected. Reconnect the saved call or request a human.');updateControls();});
  room.registerTextStreamHandler('lk.transcription',async(reader)=>{
    let caption='';for await(const chunk of reader){caption+=chunk;$('caption').textContent=caption;}
  });
  room.on(RoomEvent.TranscriptionReceived,segments=>{for(const segment of segments)$('caption').textContent=segment.text;});
  room.on(RoomEvent.DataReceived,(bytes,participant,kind,topic)=>{
    if(topic!=='support.voice')return;
    try{const msg=JSON.parse(new TextDecoder().decode(bytes));if(msg.kind==='service_error')notice(msg.message);if(msg.kind==='agent_state')setState(msg.state);}catch{/* ignore malformed telemetry */}
  });
  try{
    await room.connect(joinInfo.url,joinInfo.token);
    await room.startAudio();
    await room.localParticipant.setMicrophoneEnabled(true,{echoCancellation:true,noiseSuppression:true,autoGainControl:true});
    const mic=room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track;
    if(mic)microphoneAnalyser=analyserFor(mic);
    await audioContext?.resume();animate();
    metric('connection_ms',performance.now()-started);
    setState(humanMode?'human':'connecting');notice(humanMode?'Joined as human. The AI will leave the room.':'Microphone connected. The voice agent is joining.');
    if(!humanMode){polling=setInterval(()=>refresh().catch(e=>notice(e.message)),2000);await refresh();}
  }catch(error){await disconnect();throw error;}
}

$('start').onclick=()=>action(async()=>{
  if(!$('consent').checked)throw new Error('Please confirm audio processing and transcript storage before connecting.');
  if(!window.isSecureContext||!navigator.mediaDevices)throw new Error('Microphone access requires localhost or HTTPS.');
  humanMode=false;
  const body={customer_id:$('customer').value,order_id:$('order').value||null,consent:true};
  const payload=JSON.stringify(body);if(payload!==requestPayload){requestKey=crypto.randomUUID();requestPayload=payload;}
  const created=await api('/sessions','POST',body,$('operator-token').value);
  saved={id:created.session.id,token:created.session_token};sessionStorage.setItem('nimbus-call',JSON.stringify(saved));
  await connect(await api('/sessions/'+saved.id+'/join','POST'));
});
$('reconnect').onclick=()=>action(async()=>{
  humanMode=false;
  current=await api('/sessions/'+saved.id);
  const endpoint=current.state==='human'?'/join':'/resume';
  let info;
  try{info=await api('/sessions/'+saved.id+endpoint,'POST');}
  catch(e){if(endpoint!=='/resume')throw e;info=await api('/sessions/'+saved.id+'/join','POST');}
  await connect(info);
});
$('mute').onclick=()=>action(async()=>{const enabled=room.localParticipant.isMicrophoneEnabled;await room.localParticipant.setMicrophoneEnabled(!enabled);$('mute').textContent=enabled?'Unmute microphone':'Mute microphone';});
$('interrupt').onclick=()=>action(async()=>{
  const agent=[...room.remoteParticipants.values()].find(p=>p.attributes['lk.agent.state']);
  if(!agent)throw new Error('Agent is not connected.');
  const audio=[...$('remote-audio').querySelectorAll('audio')];audio.forEach(el=>el.muted=true);
  const start=performance.now();
  try{await room.localParticipant.performRpc({destinationIdentity:agent.identity,method:'support.interrupt',payload:'',responseTimeout:5});metric('manual_interrupt_ms',performance.now()-start);}
  finally{audio.forEach(el=>el.muted=false);}
});
$('enable-audio').onclick=()=>action(async()=>{await room.startAudio();await audioContext?.resume();$('enable-audio').hidden=true;});
$('end').onclick=()=>action(async()=>{try{if(saved&&!humanMode)await api('/sessions/'+saved.id+'/end','POST');}finally{await disconnect();if(!humanMode){saved=null;current=null;sessionStorage.removeItem('nimbus-call');requestKey=crypto.randomUUID();}notice('Call ended. Saved transcripts and review cases remain available.');}});
$('request-human').onclick=()=>action(async()=>{await api('/sessions/'+saved.id+'/offer','POST',{reason:'Caller requested a human using browser controls'});await refresh();});
$('confirm').onclick=()=>action(async()=>{await api('/sessions/'+saved.id+'/confirm','POST',{offer_id:current.offer.id,confirmed:true});await refresh();notice('Support case created. Waiting for an authorized human; no refund has been issued.');});
$('decline').onclick=()=>action(async()=>{await api('/sessions/'+saved.id+'/decline','POST');await refresh();});
$('queue-refresh').onclick=()=>action(async()=>{
  const calls=await api('/sessions','GET',undefined,$('reviewer-token').value);$('queue').replaceChildren();
  for(const call of calls){const option=document.createElement('option');option.value=call.id;option.textContent=call.id.slice(0,8)+' · '+call.state+' · '+call.channel;$('queue').append(option);}
  if(!calls.length){const option=document.createElement('option');option.value='';option.textContent='No confirmed escalations';$('queue').append(option);notice('No confirmed escalations yet. Ask for human support in a call and confirm the request.');}
  else notice(`${calls.length} queued conversation${calls.length===1?'':'s'} available. Select a call to join.`);
});
$('queue').onchange=updateControls;
$('human-join').onclick=()=>action(async()=>{const id=$('queue').value;if(!id)throw new Error('Choose a queued call first.');const info=await api('/sessions/'+id+'/human-join','POST',undefined,$('reviewer-token').value);humanMode=true;await connect(info);});
window.addEventListener('pagehide',()=>{room?.disconnect();audioContext?.close();});
api('/config').then(config=>{
  $('configuration').textContent=config.configured?'Provider credentials configured. Start the LiveKit worker before calling.':(config.missing?'Required server settings: '+config.missing.join(', '):'Voice is not configured on this server. See VOICE.md.');
  notice(config.configured?'Ready. Confirm consent and start your call.':'Voice setup needed. See VOICE.md for LiveKit and Gemini credentials; the existing ticket workspace still works.');
}).catch(e=>notice(e.message));
if(saved)refresh().catch(e=>notice(e.message));updateControls();
