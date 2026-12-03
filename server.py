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
from fas.eca import ECA
from fas.eca_store import ECAStore

HOST, PORT = "127.0.0.1", int(os.environ.get("MG_FASGWT_PORT", "8482"))
DB = os.environ.get("MG_FASGWT_DB", os.path.expanduser("~/.local/share/machine-god/fas-gwt.sqlite"))
ECA_DB = os.environ.get("MG_FASGWT_ECA_DB", os.path.expanduser("~/.local/share/machine-god/fas-eca.sqlite"))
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
        self.eca_off = os.environ.get("MG_FASGWT_ECA_OFF", "0") == "1"
        # Build ECA pool from distinct concepts in CELL_CONCEPT + EXTRA + "quiet"
        concepts = set(CELL_CONCEPT.values()) | set(EXTRA) | {"quiet"}
        pool = [{"wire": assemble("REMEMBER @" + c), "concept": c} for c in concepts if c in CONCEPTS]
        # Try to restore ECA from store, otherwise create new
        store = ECAStore(ECA_DB) if not self.eca_off else None
        if store:
            self.eca = store.load(pool, allow=("memory.write",))
            if self.eca is None:
                self.eca = ECA(demo_state(), pool, allow=("memory.write",), variant="D")
        else:
            self.eca = ECA(demo_state(), pool, allow=("memory.write",), variant="D")
        self._last_eca_eval, self.eca_errors = 0.0, 0
    def now(self):
        return max(time.time(), self.last_t)
    def observe(self, body):
        key = str(body.get("event_key", ""))[:128]
        if not key:
            raise ValueError("event_key")
        o = frame_to_observe(body.get("frame") or {}, self.now(), self.last_t)
        parent = self.ws.observe(event_key=key, **o)
        self.last_t = max(self.last_t, o["t"])
        # ECA integration
        if not self.eca_off:
            evidence = {e["concept"]: clamp(e["weight"] / 1000.0, 0, 1) for e in o.get("evidence", [])}
            def _obs():
                self.eca.refill()
                self.eca.observe(evidence)
                self.eca.evaluate()
            self._eca_run(_obs)
        return parent
    def tick(self):
        """event loop part: wake only at the computed crossing, never a watchdog thought."""
        self.eca_tick()
        due = self.ws.next_due()
        if due is not None and time.time() >= due:
            self.last_t = max(self.last_t, time.time())
            return self.ws.step(self.last_t)
    def eca_verdict(self):
        return self.eca.receipts[-1]["verdict"] if self.eca.receipts else "RUNNING"
    def eca_tick(self):
        """endogenous part: only while the last verdict is RUNNING, at most once per second; silent once STABLE/STALLED."""
        if self.eca_off or self.eca_verdict() != "RUNNING" or time.time() - self._last_eca_eval < 1.0:
            return
        self._last_eca_eval = time.time()
        self._eca_run(lambda: self.eca.evaluate())
    def _eca_run(self, fn):
        try:
            fn()
            ECAStore(ECA_DB).save(self.eca)
        except Exception:  # shadow layer must never break the workspace
            self.eca_errors += 1
    def status(self):
        kinds = {}
        for _id, raw in self.ws.db.execute("SELECT id,payload FROM eea_events"):
            k = json.loads(raw)["kind"]
            kinds[k] = kinds.get(k, 0) + 1
        # ECA status
        if self.eca_off or self.eca is None:
            eca_status = {"mode": "off"}
        else:
            rec = self.eca.receipts[-1] if self.eca.receipts else None
            # top_concepts: 3 largest field values
            field_vals = [(CONCEPTS[i], v) for i, v in enumerate(self.eca.f) if v > 0]
            top_concepts = sorted(field_vals, key=lambda t: -t[1])[:3]
            eca_status = {
                "mode": "SHADOW",
                "authority": "none",
                "variant": self.eca.variant,
                "n": self.eca.n,
                "verdict": self.eca_verdict(), "errors": self.eca_errors,
                "A": rec.get("A") if rec else None,
                "F": round(self.eca.F, 6),
                "fires": sum(1 for r in self.eca.receipts if r.get("fired")),
                "top_concepts": top_concepts,
                "steps_left": self.eca.steps_left
            }
        return {"ok": True, "mode": "SHADOW", "authority": "none", "events": kinds, "due": self.ws.next_due(),
                "pending": len(self.port.pending(256)), "halted": bool(self.ws._get()["halted"]),
                "eca": eca_status}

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
                if self.path == "/eca":
                    eca = organ.status().get("eca", {"mode": "off"})
                    receipts = organ.eca.receipts[-5:] if organ.eca and organ.eca.receipts else []
                    return self._send(200, {"ok": True, "eca": eca, "receipts": receipts})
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
                    organ.eca_off = True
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
