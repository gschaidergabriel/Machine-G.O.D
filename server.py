"""Machine God organ mg-fasgwt: the second GWT (FAS x EEA reference Workspace) behind a loopback HTTP seam.
Single thread, stdlib only, 127.0.0.1 only. SHADOW: authority 'none', no host actions, no network, no LLM. The host (grid/fasgwt.js) pulls /pending and ACKs.
Synthetic limit (kit v0.3): the FAS interpreter state is demo_state(), not a projection of the real GRID state."""
import json, math, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fas import assemble, demo_state
from fas.language import CONCEPTS, ALL_CAPS
from fas.workspace import Workspace
from fas.host_port import HostPort

HOST, PORT = "127.0.0.1", int(os.environ.get("MG_FASGWT_PORT", "8482"))
DB = os.environ.get("MG_FASGWT_DB", os.path.expanduser("~/.local/share/machine-god/fas-gwt.sqlite"))
CELL_CONCEPT = {"G1": "novelty", "G2": "uncertain", "G3": "context", "G4": "novelty", "G5": "conflict",
                "G6": "test", "G7": "hypothesis", "G8": "memory", "G9": "novelty", "G10": "context"}
EXTRA = ("memory", "context", "observation")  # fixed trusted companions so the competition has more than one candidate
MAX_BODY = 16384

def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x

def frame_to_observe(frame, now, last_t):
    """trusted local candidate factory: GRID frame (numbers) -> typed internal event. Never reads prompt text."""
    win = frame.get("winner")
    score = float(frame.get("max_score") or 0.0)
    thresh = float(frame.get("thresh") or 0.0)
    if not all(math.isfinite(v) for v in (score, thresh)):
        raise ValueError("nonfinite")
    abstain = bool(frame.get("abstain")) or win not in CELL_CONCEPT
    concept = "quiet" if abstain else CELL_CONCEPT[win]
    affect = clamp(math.tanh(score - thresh), -1.0, 1.0)
    concepts = [concept] + [c for c in EXTRA if c != concept]
    cands = [{"concept": c, "wire": assemble("REMEMBER @" + c)} for c in concepts if c in CONCEPTS]
    return dict(kind="MODEL_CONFLICT" if win == "G5" else "AFFECT_CHANGED", t=max(now, last_t),
                evidence=[{"concept": concept, "weight": int(round(clamp(score, 0.01, 1.0) * 1000)), "source": "grid-frame:" + str(frame.get("step", 0))}],
                affect=affect, affinity={}, state=demo_state(), candidates=cands)

class Organ:
    def __init__(self):
        os.makedirs(os.path.dirname(DB), exist_ok=True)
        self.ws = Workspace(DB, allow=ALL_CAPS, max_depth=2)
        self.port = HostPort(self.ws)
        self.last_t = self.ws._get()["t"]
    def now(self):
        return max(time.time(), self.last_t)
    def observe(self, body):
        key = str(body.get("event_key", ""))[:128]
        if not key:
            raise ValueError("event_key")
        o = frame_to_observe(body.get("frame") or {}, self.now(), self.last_t)
        parent = self.ws.observe(event_key=key, **o)
        self.last_t = max(self.last_t, o["t"])
        return parent
    def tick(self):
        """event loop part: wake only at the computed crossing, never a watchdog thought."""
        due = self.ws.next_due()
        if due is not None and time.time() >= due:
            self.last_t = max(self.last_t, time.time())
            return self.ws.step(self.last_t)
    def status(self):
        kinds = {}
        for _id, raw in self.ws.db.execute("SELECT id,payload FROM eea_events"):
            k = json.loads(raw)["kind"]
            kinds[k] = kinds.get(k, 0) + 1
        return {"ok": True, "mode": "SHADOW", "authority": "none", "events": kinds, "due": self.ws.next_due(),
                "pending": len(self.port.pending(256)), "halted": bool(self.ws._get()["halted"])}

def make_handler(organ):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass
        def _send(self, code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def _body(self):
            n = int(self.headers.get("content-length") or 0)
            if n > MAX_BODY:
                raise ValueError("body")
            return json.loads(self.rfile.read(n) or b"{}")
        def do_GET(self):
            try:
                if self.path == "/status":
                    return self._send(200, organ.status())
                if self.path == "/pending":
                    return self._send(200, {"ok": True, "events": organ.port.pending(64)})
                self._send(404, {"ok": False, "error": "route"})
            except Exception as e:
                self._send(500, {"ok": False, "error": type(e).__name__})
        def do_POST(self):
            try:
                b = self._body()
                if self.path == "/observe":
                    parent = organ.observe(b)
                    organ.tick()
                    return self._send(200, {"ok": True, "parent": parent, "due": organ.ws.next_due()})
                if self.path == "/ack":
                    return self._send(200, {"ok": True, "digest": organ.port.ack(str(b.get("event_id", "")), str(b.get("receipt", "")))})
                if self.path == "/halt":
                    organ.ws.halt()
                    return self._send(200, {"ok": True})
                self._send(404, {"ok": False, "error": "route"})
            except ValueError as e:
                self._send(422, {"ok": False, "error": "invalid", "why": str(e)[:60]})
            except Exception as e:
                self._send(500, {"ok": False, "error": type(e).__name__})
    return H

def main():
    organ = Organ()
    srv = HTTPServer((HOST, PORT), make_handler(organ))
    srv.timeout = 0.25
    try:
        while True:
            srv.handle_request()
            organ.tick()
    finally:
        organ.ws.close()

if __name__ == "__main__":
    main()
