const $ = id => document.getElementById(id);
let selected = null, revision = null, busy = false;
let submission = {key:crypto.randomUUID(),payload:null};
function notice(message, tone='info') { $('notice').textContent = message; $('notice').dataset.tone=tone; }
async function api(path, method='GET', body=null, review=false, extra={}) {
  const token = review ? $('reviewer').value : ($('operator').value || $('reviewer').value);
  const response = await fetch('/api'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json',...extra},body:body?JSON.stringify(body):null});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
  return data;
}
async function act(fn) {
  if (busy) return;
  busy=true; document.querySelectorAll('button').forEach(b=>b.disabled=true);
  try { await fn(); } catch(e) { notice(e.message, 'error'); }
  finally { busy=false; document.querySelectorAll('button').forEach(b=>b.disabled=false); }
}
async function refresh() {
  const tickets = await api('/tickets'); $('count').textContent=tickets.length;
  $('tickets').replaceChildren();
  if (!tickets.length) { const empty=document.createElement('p'); empty.className='muted'; empty.textContent='No cases yet. Create a request to get started.'; $('tickets').append(empty); }
  for (const t of tickets) {
    const b=document.createElement('button');b.className='ticket'+(t.id===selected?' selected':'');
    b.textContent=t.payload.message.slice(0,62);
    const s=document.createElement('small');s.textContent=t.state+' · '+t.payload.mode;b.append(s);
    b.onclick=()=>act(()=>load(t.id));$('tickets').append(b);
  }
  $('metrics').textContent=JSON.stringify(await api('/metrics'),null,2);
}
async function load(id) {
  const t=await api('/tickets/'+id);
  if(selected!==id){$('note').value='';$('correction').value='';}
  selected=id;revision=t.revision;
  $('empty').hidden=true;$('case').hidden=false;$('case-title').textContent='Case '+id.slice(0,8);
  $('state').textContent=t.state.replaceAll('_',' ');$('case-message').textContent=t.payload.message;
  $('result').hidden=!t.result;$('route').textContent=t.result?.draft.route||'';
  $('run').hidden=['pending_review','approved','rejected'].includes(t.state);
  if(t.result) {
    const r=t.result;$('draft').textContent=t.decision?.corrected_reply||r.draft.reply;
    const blocked=r.violations.map(v=>'Blocked: '+v), advisory=(r.warnings||[]).map(w=>'Check: '+w);
    $('warnings').textContent=[...blocked,...advisory].join(' · ');$('citations').replaceChildren();
    for(const c of r.draft.citations){const el=document.createElement('div');el.className='citation';const title=document.createElement('strong');title.textContent=c.source;el.append(title,document.createTextNode(c.quote));$('citations').append(el);}
    $('evidence').textContent=JSON.stringify({evidence:r.evidence,crew:r.crew},null,2);
    $('proposal').textContent=r.draft.action==='refund'?'Approval records a simulated refund for this duplicate charge.':'Approval accepts this draft. No customer message is sent.';
    $('approve').hidden=$('reject').hidden=t.state!=='pending_review';
    $('decision').textContent=t.decision?`${t.decision.decision}: ${t.decision.note}`:'';
  }
  $('audit').textContent=t.events.map(e=>new Date(e.created*1000).toLocaleTimeString()+' · '+e.kind+' '+JSON.stringify(e.details)).join('\n');
  if(t.error) notice(t.error, 'error');
  await refresh();
}
$('refresh').onclick=()=>act(async()=>{await refresh();if(selected)await load(selected);notice('Connected. Select a case or create a request.');});
$('new-ticket').onsubmit=e=>{e.preventDefault();act(async()=>{
  const body={customer_id:$('customer').value,order_id:$('order').value||null,message:$('message').value,mode:$('mode').value};
  const serialized=JSON.stringify(body);if(submission.payload!==serialized)submission={key:crypto.randomUUID(),payload:serialized};
  const t=await api('/tickets','POST',body,false,{'Idempotency-Key':submission.key});await load(t.id);notice('Ticket saved. Run the workflow to retrieve evidence and prepare a draft.');
});};
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
$('run').onclick=()=>act(async()=>{
  notice('Retrieving evidence and preparing draft. Temporary Gemini errors are retried automatically…');
  const id=selected;let t=await api('/tickets/'+id+'/run?wait=false','POST');
  // The server works in the background; poll instead of holding one long request open.
  for(let i=0;i<120&&['new','running'].includes(t.state);i++){await sleep(i<5?500:2000);t=await api('/tickets/'+id);}
  if(selected===id)await load(id);
  if(['new','running'].includes(t.state))notice('Still running. Use Connect / refresh to check again.');
  else notice(t.error||'Workflow finished. Review the case state and audit trail.',t.error?'error':'info');
});
for(const choice of ['approve','reject'])$(choice).onclick=()=>act(async()=>{
  await api('/tickets/'+selected+'/review','POST',{revision,decision:choice,note:$('note').value,corrected_reply:$('correction').value||null},true);
  $('note').value='';$('correction').value='';await load(selected);notice('Decision recorded with an audit event.');
});
