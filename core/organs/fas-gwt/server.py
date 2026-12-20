"""Machine God organ mg-fasgwt: the second GWT (FAS x EEA reference Workspace) behind a loopback HTTP seam.
Single thread, stdlib only, 127.0.0.1 only. SHADOW: authority 'none', no host actions, no network, no LLM. The host (grid/fasgwt.js) pulls /pending and ACKs.
With MG_FASGWT_WORLD=1 the state is the measured world (health checks + f3_grid_v2_log frames), otherwise demo_state()."""
import json, math, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fas import assemble, demo_state
from fas import world as W
from fas.language import CONCEPTS, ALL_CAPS
from fas.workspace import Workspace
from fas.host_port import HostPort
from fas.eca import ECA
from fas.eca_store import ECAStore
from fas.selfmodel import PROBES, verify
from fas.moments import capture, MomentStore

WORLD_EVERY_S = 30
FRAMES_EVERY_S = 5
WORLD_BASE = {
    "revision": "w-ok",
    "verified": ["w-ok"],
    "test": {"id": "world-health", "revision": "w-ok", "status": "unknown"},
    "heard": None,
    "memory": {},
    "failures": [],
    "outbox": []
}

HOST, PORT = "127.0.0.1", int(os.environ.get("MG_FASGWT_PORT", "8482"))
DB = os.environ.get("MG_FASGWT_DB", os.path.expanduser("~/.local/share/machine-god/fas-gwt.sqlite"))
ECA_DB = os.environ.get("MG_FASGWT_ECA_DB", os.path.expanduser("~/.local/share/machine-god/fas-eca.sqlite"))
MOMENTS_DB = os.environ.get("MG_FASGWT_MOMENTS_DB", ECA_DB)
ECA_R_DB = os.environ.get("MG_FASGWT_ECA_R_DB", ECA_DB[:-7] + "-r.sqlite" if ECA_DB.endswith(".sqlite") else ECA_DB + "-r")  # shadow twin, variant R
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
        self.ws = Workspace(DB, allow=ALL_CAPS, max_depth=2, max_events=int(os.environ.get('MG_FASGWT_MAX_EVENTS', '1000')))  # persisted cfg must match; the 1000 cap filled in ~1.5 days, so ECA no longer depends on it (observe)
        self.port = HostPort(self.ws)
        self.last_t = self.ws._get()["t"]
        self.eca_off = os.environ.get("MG_FASGWT_ECA_OFF", "0") == "1"
        # Read WORLD at construction time (tests set env before import)
        self.world = os.environ.get("MG_FASGWT_WORLD", "0") == "1" and not self.eca_off
        # Build ECA pool from distinct concepts in CELL_CONCEPT + EXTRA + "quiet"
        concepts = set(CELL_CONCEPT.values()) | set(EXTRA) | {"quiet"}
        pool = [{"wire": assemble("REMEMBER @" + c), "concept": c} for c in concepts if c in CONCEPTS]
        # When self.world, extend the ECA pool with two more candidates
        if self.world:
            pool.append({"concept": "failure", "wire": assemble("IF FAILED RECORD_FAILURE ELSE SKIP END")})
            pool.append({"concept": "recall", "wire": assemble("IF FAILED REMEMBER @failure ELSE SKIP END")})
        # Try to restore ECA from store, otherwise create new
        store = ECAStore(ECA_DB) if not self.eca_off else None
        if store:
            self.eca = store.load(pool, allow=("memory.write",))
            if self.eca is not None and self.world and self.eca.state["test"]["id"] != "world-health":
                self.eca = None  # a stored demo snapshot never leaks its synthetic memory into the measured world
            if self.eca is None:
                initial_state = W.world_state([], WORLD_BASE) if self.world else demo_state()
                self.eca = ECA(initial_state, pool, allow=("memory.write",), variant="D")
        else:
            initial_state = W.world_state([], WORLD_BASE) if self.world else demo_state()
            self.eca = ECA(initial_state, pool, allow=("memory.write",), variant="D")
        self.eca_r, self.eca_r_errors = None, 0
        if not self.eca_off and os.environ.get("MG_FASGWT_TWIN_R", "1") == "1":
            self.eca_r = ECAStore(ECA_R_DB).load(pool, allow=("memory.write",))
            if self.eca_r is None or (self.world and self.eca_r.state["test"]["id"] != "world-health"):
                self.eca_r = ECA(W.world_state([], WORLD_BASE) if self.world else demo_state(), pool, allow=("memory.write",), variant="R")
        self._last_eca_eval, self.eca_errors = 0.0, 0
        self.grid_frames_seen = 0
        self.moment_polls = 0  # GET /moments requests served (the organ sees fetches, not what the host does with them)
        self._last_eca_verdict = None
        self.moments_store = MomentStore(MOMENTS_DB) if not self.eca_off else None
        # World-related attributes
        self.grid_db = os.environ.get("MG_FASGWT_GRID_DB", os.path.expanduser("~/.local/share/agentzero/unified.db"))
        self.grid_cursor = W.grid_head(self.grid_db)[0] if self.world else 0
        self.world_checks = []
        self.world_tokens = None
        self.world_status = None
        self._last_world = 0.0
        self._last_frames = 0.0
    def now(self):
        return max(time.time(), self.last_t)
    def observe(self, body):
        key = str(body.get("event_key", ""))[:128]
        if not key:
            raise ValueError("event_key")
        o = frame_to_observe(body.get("frame") or {}, self.now(), self.last_t)
        try:
            parent = self.ws.observe(event_key=key, **o)
        except RuntimeError as e:  # a full workspace must not starve the ECA: count it and go on (bug 2026-12-05: 600 silent errors)
            if "capacity" not in str(e):
                raise
            self.ws_full, parent = getattr(self, "ws_full", 0) + 1, None
        self.last_t = max(self.last_t, o["t"])
        self.grid_frames_seen += 1
        # ECA integration
        if not self.eca_off:
            evidence = {e["concept"]: clamp(e["weight"] / 1000.0, 0, 1) for e in o.get("evidence", [])}
            def _obs(m):
                m.refill()
                m.observe(evidence)
                m.evaluate()
            self._eca_run(_obs)
        return parent
    def world_tick(self, now=None, checks=None):
        if not self.world:
            return
        now = now or time.time()
        try:
            # frames
            fr, self.grid_cursor = W.read_frames(self.grid_db, self.grid_cursor)
            for f in fr:
                try:
                    self.observe({"event_key": f"f3:{f['step']}", "frame": f})
                except Exception:
                    self.eca_errors += 1
            # health: run if checks passed explicitly or if it's time for a health check
            do_health = checks is not None or (now - self._last_world >= WORLD_EVERY_S)
            if do_health:
                if checks is None:
                    checks = W.checks(grid_db=self.grid_db)
                self.world_checks, self._last_world = checks, now
                tokens = W.failing(checks)
                status = W.world_state(checks, WORLD_BASE)["test"]["status"]
                if (tokens, status) == (self.world_tokens, self.world_status):
                    return
                P = W.surprise(self.world_tokens or [], tokens)
                self.world_tokens, self.world_status = tokens, status
                def _fn(m):
                    m.refill()
                    m.observe(W.evidence(checks), state=W.world_state(checks, m.state), P=P)
                    m.evaluate()
                self._eca_run(_fn)
        except Exception:
            self.eca_errors += 1
    def tick(self):
        """event loop part: wake only at the computed crossing, never a watchdog thought."""
        if self.world and time.time() - self._last_frames >= FRAMES_EVERY_S:
            self._last_frames = time.time()
            self.world_tick()  # frames every FRAMES_EVERY_S; health checks inside only every WORLD_EVERY_S
        self.eca_tick()
        due = self.ws.next_due()
        if due is not None and time.time() >= due:
            self.last_t = max(self.last_t, time.time())
            return self.ws.step(self.last_t)
    def twin_summary(self):
        m = self.eca_r
        if m is None:
            return None
        r = m.receipts[-1] if m.receipts else {}
        return {"variant": m.variant, "n": m.n, "armed": m.armed, "A": r.get("A"), "retry": m.retry, "errors": self.eca_r_errors,
                "fires": sum(1 for x in m.receipts if x.get("fired")), "verdict": r.get("verdict", "RUNNING")}
    def eca_verdict(self):
        return self.eca.receipts[-1]["verdict"] if self.eca.receipts else "RUNNING"
    def eca_tick(self):
        """endogenous part: only while the last verdict is RUNNING, at most once per second; silent once STABLE/STALLED."""
        if self.eca_off or self.eca_verdict() != "RUNNING" or time.time() - self._last_eca_eval < 1.0:
            return
        self._last_eca_eval = time.time()
        self._eca_run(lambda m: m.evaluate())
    def _twin_run(self, fn):
        """Variant R (incident backoff) sees exactly the same inputs as the live D, in its own store; SHADOW, no authority, never affects D."""
        if self.eca_r is None:
            return
        try:
            fn(self.eca_r)
            ECAStore(ECA_R_DB).save(self.eca_r)
        except Exception:
            self.eca_r_errors += 1
    def _eca_run(self, fn):
        self._twin_run(fn)
        try:
            fn(self.eca)
            ECAStore(ECA_DB).save(self.eca)
            # Capture moment on terminal verdict transition
            if not self.eca_off and self.moments_store:
                verdict = self.eca_verdict()
                terminal = verdict in ("STABLE", "STALLED", "BUDGET_EXHAUSTED", "CYCLE")
                if terminal and self._last_eca_verdict != verdict:
                    try:
                        mom = capture(self.eca, self.self_report())
                        self.moments_store.add(mom)
                    except Exception:
                        self.eca_errors += 1
                self._last_eca_verdict = verdict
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
                "verdict": self.eca_verdict(), "twin_r": self.twin_summary(), "errors": self.eca_errors, "ws_full": getattr(self, "ws_full", 0),
                "A": rec.get("A") if rec else None,
                "F": round(self.eca.F, 6),
                "fires": sum(1 for r in self.eca.receipts if r.get("fired")),
                "top_concepts": top_concepts,
                "steps_left": self.eca.steps_left
            }
        result = {"ok": True, "mode": "SHADOW", "authority": "none", "events": kinds, "due": self.ws.next_due(),
                "pending": len(self.port.pending(256)), "halted": bool(self.ws._get()["halted"]),
                "eca": eca_status}
        if self.world:
            result["world"] = {
                "on": self.world,
                "status": self.world_status,
                "failing": self.world_tokens,
                "grid_cursor": self.grid_cursor
            }
        return result

    def self_report(self):
        """Return a list of self-model claims with probes."""
        if self.eca_off or self.eca is None:
            eca_claims = []
        else:
            eca_claims = [
                {"id": "synthetic_state", "text": "ECA state is the synthetic demo_state()", "status": "OBSERVED", "probe": "synthetic_state", "value": PROBES["synthetic_state"](self)},
                {"id": "authority", "text": "ECA authority level", "status": "OBSERVED", "probe": "authority", "value": PROBES["authority"](self)},
                {"id": "allow", "text": "Fixed capability set granted to ECA impulses", "status": "OBSERVED", "probe": "allow", "value": PROBES["allow"](self)},
                {"id": "mode", "text": "ECA operating mode", "status": "OBSERVED", "probe": "mode", "value": PROBES["mode"](self)},
                {"id": "engine_hash", "text": "Interpreter engine hash (fas.runtime.ENGINE_HASH)", "status": "OBSERVED", "probe": "engine_hash", "value": PROBES["engine_hash"](self)},
                {"id": "eca_verdict", "text": "Current ECA homeostatic verdict", "status": "OBSERVED", "probe": "eca_verdict", "value": PROBES["eca_verdict"](self)},
                {"id": "eca_evaluations", "text": "Total ECA evaluations performed", "status": "OBSERVED", "probe": "eca_evaluations", "value": PROBES["eca_evaluations"](self)},
                {"id": "grid_frames_seen", "text": "GRID frames observed via observe() this process", "status": "OBSERVED", "probe": "grid_frames_seen", "value": PROBES["grid_frames_seen"](self)},
                {"id": "host_moment_polls", "text": "GET /moments requests served this process", "status": "OBSERVED", "probe": "host_moment_polls", "value": PROBES["host_moment_polls"](self)},
                {"id": "real_grid_state_mapped", "text": "Organ state is a projection of the real GRID state", "status": "OBSERVED", "probe": "real_grid_state_mapped", "value": PROBES["real_grid_state_mapped"](self)},
            ]
            if self.world:
                eca_claims += [
                    {"id": "world_status", "text": "World health status measured by the organ", "status": "OBSERVED", "probe": "world_status", "value": PROBES["world_status"](self)},
                    {"id": "world_failing", "text": "Failing world checks", "status": "OBSERVED", "probe": "world_failing", "value": PROBES["world_failing"](self)},
                    {"id": "unresolved", "text": "Open repair parts in the mapped state", "status": "OBSERVED", "probe": "unresolved", "value": PROBES["unresolved"](self)},
                    {"id": "unresolved_reason", "text": "Why the open parts stay open", "status": "OBSERVED", "probe": "unresolved_reason", "value": PROBES["unresolved_reason"](self)},
                    {"id": "grid_source", "text": "Where GRID frames come from", "status": "OBSERVED", "probe": "grid_source", "value": PROBES["grid_source"](self)},
                ]

        unknown_claims = [
            {"id": "host_reads_eca", "text": "Host process reads ECA state", "status": "UNKNOWN", "probe": None, "value": None, "why": "the organ cannot see the host"},
        ]

        unmeasurable_claims = [
            {"id": "consciousness", "text": "Organ is conscious", "status": "UNMEASURABLE", "probe": None, "value": None, "why": "no probe decides it; no claim either way"},
        ]

        return eca_claims + unknown_claims + unmeasurable_claims

    def moments_list(self):
        if self.eca_off or not self.moments_store:
            return []
        return self.moments_store.list()

    def moment(self, mid: str):
        if self.eca_off or not self.moments_store:
            return None
        return self.moments_store.get(mid)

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
                if self.path == "/self":
                    return self._send(200, {"ok": True, "claims": organ.self_report()})
                if self.path == "/moments":
                    organ.moment_polls += 1
                    return self._send(200, {"ok": True, "moments": organ.moments_list()})
                if self.path.startswith("/moment?"):
                    mid = self.path.split("?", 1)[1].split("=", 1)[-1]
                    m = organ.moment(mid)
                    return self._send(200, {"ok": True, "moment": m} if m else {"ok": False, "error": "not found"})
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
