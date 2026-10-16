import math
import time
from . import store


class TurnClock:
    def __init__(self, sid, clock=time.perf_counter):
        self.sid, self.clock = sid, clock
        self.end = None
        self.speaking = False

    def user_state(self, previous, current):
        if current == "speaking":
            self.end = None
            if self.speaking: store.event(self.sid,"barge_in_detected",{})
        elif previous == "speaking":
            self.end = self.clock()

    def agent_state(self, current):
        self.speaking = current == "speaking"
        if self.speaking and self.end is not None:
            store.event(self.sid,"latency",{"name":"server_turn_to_audio_ms","value":(self.clock()-self.end)*1000})
            self.end = None


def summary(events):
    samples = {}
    for e in events:
        d = e["details"]
        if e["kind"] in ("latency","client_metric"):
            samples.setdefault(d["name"],[]).append(d["value"])
    result = {}
    for name, values in samples.items():
        values.sort()
        result[name] = {"count":len(values),"p50":values[math.ceil(.5*len(values))-1],"p95":values[math.ceil(.95*len(values))-1]}
    return {"latencies_ms":result,"interruptions":sum(e["kind"]=="barge_in_detected" for e in events),
            "tool_failures":sum(e["kind"]=="voice_tool" and not e["details"]["ok"] for e in events),
            "service_failures":sum(e["kind"]=="service_error" for e in events),
            "usage_snapshots":[e["details"] for e in events if e["kind"]=="usage"],
            "notes":"Client timings are microphone-silence to received audio-energy estimates. Server timings omit browser/network playout. Native Gemini does not expose independent STT/LLM/TTS latency for every turn."}
