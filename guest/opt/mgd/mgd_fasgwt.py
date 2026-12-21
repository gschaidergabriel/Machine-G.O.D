#!/usr/bin/env python3
"""mgd_fasgwt: FAS-GWT (machine-god-v1/organs/fas-gwt, FAS x EEA Workspace) as the SECOND global workspace of MGD, SHADOW only.
In-process library with the API of mgd_gwt: signal(), cycle(), status(). Stdlib only (the guest has no pip). The FAS package is a byte-identical copy (fasgwt/fas, shipped as
/opt/mgd/fasgwt_lib/fas). Authority is always 'none': nothing here injects text, grants a capability or writes into an existing table.
Input is the REAL world (typed MGD signals: amygdala, EPQ, okulus/retina, kanaele, immune, omnipool, hooks, camera), never demo_state(): the interpreter state is built from the
signals (test status = any veto-lane signal active). Different mechanics than mgd_gwt: mgd_gwt = relevance competition per prompt (stateless per turn, instant), FAS-GWT = leaky
integrator, ignition when the field SHIFTS strongly, candidates scored by field probability x verified state change, broadcast, reentry (delayed ~3 s, silent on repeats).
State: <state_dir>/ws.sqlite (own file; rotated when 90 % of the event cap is used). Spec/evidence: docs/72h/FAS-GWT.md."""
import hashlib, json, math, os, sqlite3, sys, threading, time
from collections import deque


def _load_fas():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("MGD_FAS_LIB", ""), os.path.join(here, "fasgwt_lib"), "/opt/mgd/fasgwt_lib", os.path.join(here, "..", "..", "..", "fasgwt")):
        if p and os.path.isfile(os.path.join(p, "fas", "language.py")):
            if p not in sys.path:
                sys.path.insert(0, p)
            break
    from fas import assemble
    from fas.language import CONCEPTS, ALL_CAPS
    from fas.workspace import Workspace
    return assemble, CONCEPTS, ALL_CAPS, Workspace


assemble, CONCEPTS, ALL_CAPS, Workspace = _load_fas()

STATE_DIR = os.path.expanduser(os.environ.get("MGD_FASGWT_DIR", "~/.local/share/mgd/fasgwt"))
MAX_EVENTS, ROTATE_AT = 20000, 0.9
WINDOW_MAX, WINDOW_TTL, DECAY_S = 200, 300.0, 90.0
VETO_TTL = 900.0
BAD_VALUES = {"rot", "orange", "down", "off_bad", "fail", "failed"}

# kind -> (concept when bad/severe, concept when benign, severity threshold). An untuned DESIGN choice (see docs/72h/FAS-GWT.md, sensitivity measured in fasgwt/vergleich.py).
KIND_CONCEPT = {
    "immune.unit_down": ("failure", "recovery", 0.5),
    "omni.backend": ("failure", "ready", 0.5),
    "connector.changed": ("context", "context", 2.0),
    "epq.mood": ("uncertain", "stable", 0.5),
    "retina.percept": ("observation", "observation", 2.0),
    "vorstufe.package": ("hypothesis", "hypothesis", 2.0),
    "cdaemon.workspace": ("workspace", "workspace", 2.0),
    "cdaemon.reflection": ("memory", "memory", 2.0),
    "okulus.urteil": ("evidence", "evidence", 2.0),
    "okulus.inhalt": ("context", "context", 2.0),
    "kanal.zustand": ("context", "context", 2.0),
    "kanal.ausfall": ("failure", "recovery", 0.5),
    "acc.conflict": ("conflict", "conflict", 2.0),
    "amygdala.alarm": ("failure", "uncertain", 0.8),
    "amygdala.prio": ("uncertain", "uncertain", 2.0),
    "hook.result": ("test", "success", 0.5),         # hooks: a failed tool/hook = test failure, a pass = success (kind not yet in the router: patch proposal)
    "selbst.zustand": ("conflict", "stable", 0.3),   # the self model (mgd_fasgwt_selfmodel): host/guest differences of the ONE entity (kind not yet in the router)
    "kamera.zustand": ("observation", "observation", 2.0),   # camera: numbers/text states only
    "grf.agenda": ("hypothesis", "hypothesis", 2.0),         # GRF agenda organ: its own goal, a proposal not a fact
    "grf.opinion": ("hypothesis", "hypothesis", 2.0),        # GRF opinion organ: a formed or revised position
}
VETO_KINDS = ("immune.unit_down", "omni.backend", "kanal.ausfall", "amygdala.alarm")
THREAT = ("failure", "conflict", "uncertain", "test")
AFFINITY = {c: -1.0 for c in THREAT}          # negative affect (alarm) lifts threat concepts: score += affect * affinity
EVENT_KIND = {"conflict": "MODEL_CONFLICT", "novelty": "PREDICTION_ERROR", "memory": "MEMORY_ACTIVATED"}


def concept_of(kind, value=None, severity=0.0, id_=""):
    """typed signal -> one of the 27 FAS concepts (None = unmapped). Candidate ids of the old GWT: sig:<kind>:<key> | rl2:* (retrieval = recall) | other ids = context."""
    if kind in KIND_CONCEPT:
        bad, good, thr = KIND_CONCEPT[kind]
        is_bad = (str(value).lower() in BAD_VALUES) or float(severity or 0) >= thr
        return bad if is_bad else good
    if id_.startswith("sig:"):
        parts = id_.split(":", 2)
        return concept_of(parts[1], value, severity) if len(parts) > 2 and parts[1] in KIND_CONCEPT else None
    if id_.startswith("rl2:"):
        return "recall"
    return "context" if id_ else None


def _sid(s):
    s = "".join(ch if ch.isalnum() or ch in "_.:-" else "_" for ch in str(s))
    return s if len(s) <= 90 else s[:80] + "~" + hashlib.sha1(s.encode()).hexdigest()[:8]


def wire_for(concept):
    if concept == "failure":
        return assemble("IF FAILED RECORD_FAILURE ELSE SKIP END")      # state change only if the world really is failing
    if concept == "recovery":
        return assemble("IF PASSED CHECKPOINT ELSE SKIP END")          # only if the world passed AND the revision is not yet verified
    return assemble("REMEMBER @" + concept)


class FasGwt:
    def __init__(self, state_dir=None, clock=time.time, mode=None):
        self.dir = os.path.expanduser(state_dir or STATE_DIR)
        self.clock, self._mode = clock, mode
        self._lock = threading.RLock()
        self.win = deque(maxlen=WINDOW_MAX)         # recent typed signals (RAM; the ws file is the durable record)
        self.veto = {}                              # key -> (bad, t) latest veto-lane state
        self.seen_veto, self.revision, self.rev_n = False, "w-0", 0
        self.counts = {"signals": 0, "observed": 0, "broadcast": 0, "abstain": 0, "rotations": 0, "errors": 0, "dup": 0}
        self.last_error, self.last_t, self._seq = "", 0.0, 0
        self.pending = {}                           # parent event id -> (t_obs, snapshot of window ids)
        self._open()

    # ---- storage
    def _open(self):
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "ws.sqlite")
        self.ws = Workspace(self.path, allow=sorted(ALL_CAPS), max_depth=2, max_events=MAX_EVENTS)
        self.last_t = float(self.ws._get()["t"])
        self.recorded = 0

    def _rotate_if_needed(self):
        n = self.ws.db.execute("select count(*) from eea_events").fetchone()[0]
        if n < min(MAX_EVENTS * ROTATE_AT, MAX_EVENTS - 70):   # headroom: one cycle may add 8 x 7 events
            return
        self.ws.close()
        os.replace(self.path, os.path.join(self.dir, "ws-%d.sqlite" % int(self.clock())))
        old = sorted(f for f in os.listdir(self.dir) if f.startswith("ws-") and f.endswith(".sqlite"))
        for f in old[:-2]:                          # keep the two newest archives (own throw-away data)
            os.remove(os.path.join(self.dir, f))
        self._open()
        self.counts["rotations"] += 1

    def mode(self):
        m = (self._mode or os.environ.get("MGD_FASGWT_MODE", "shadow")).strip().lower()
        return m if m in ("off", "shadow") else "shadow"      # there is NO active mode: a decision of the oversight, not of this module

    # ---- world state (real, not demo_state)
    def _world(self, t):
        failing = sorted(k for k, (bad, tt) in self.veto.items() if bad and t - tt <= VETO_TTL)
        status = "unknown" if not self.seen_veto else ("fail" if failing else "pass")
        return status, failing

    def _state(self, t, test_id, carry):
        status, _ = self._world(t)
        st = {"revision": self.revision, "verified": list(carry.get("verified") or ["w-0"])[-8:], "test": {"id": _sid(test_id), "revision": self.revision, "status": status},
              "heard": None, "memory": dict(carry.get("memory") or {}), "failures": list(carry.get("failures") or [])[-16:], "outbox": []}
        if len(st["memory"]) > 20:
            st["memory"] = {}
        return st

    # ---- input
    def signal(self, kind, key, text="", severity=0.0, value=None, sig=None, t=None, id_=None, concept=None):
        """one typed MGD signal (the same arguments mgd_gwt_router.post takes, plus sig = the router's significance 0..1). Returns {observed, concept, ...} and never raises.
        concept= overrides the kind table (used by the replay for GRID cells)."""
        return self.signal_batch([dict(kind=kind, key=key, severity=severity, value=value, sig=sig, id_=id_, concept=concept)], t=t)

    def signal_batch(self, items, t=None):
        """several typed signals that belong to ONE moment (e.g. all candidates of one turn) = ONE workspace observation"""
        t0 = time.perf_counter_ns()
        out = {"observed": False, "concept": None, "reason": "", "us": 0, "id": ""}
        if self.mode() == "off":
            out["reason"] = "off"
            return out
        try:
            with self._lock:
                out.update(self._ingest(items, t))
        except Exception as e:                      # a shadow organ must never break the host
            self.counts["errors"] += 1
            self.last_error = "%s: %s" % (type(e).__name__, str(e)[:120])
            out["reason"] = "error"
        out["us"] = (time.perf_counter_ns() - t0) // 1000
        return out

    def _ingest(self, items, t):
        t = max(float(t if t is not None else self.clock()), self.last_t)
        first, affect, n_new = None, 0.0, 0
        for it in items:
            kind, key, value = it["kind"], it["key"], it.get("value")
            sev = min(1.0, max(0.0, float(it.get("severity") or 0.0)))
            sig = it.get("sig")
            strength = min(1.0, max(0.0, float(sig if sig is not None else (0.4 + 0.6 * sev) * 0.6)))
            concept = it.get("concept") or concept_of(kind, value, sev)
            self.counts["signals"] += 1
            if concept is None or concept not in CONCEPTS:
                continue
            sid = it.get("id_") or "sig:%s:%s" % (kind, key)
            if kind in VETO_KINDS:
                self.seen_veto = True
                bad = (str(value).lower() in BAD_VALUES) or sev >= KIND_CONCEPT[kind][2]
                was = self.veto.get("%s|%s" % (kind, key), (False, 0))[0]
                self.veto["%s|%s" % (kind, key)] = (bad, t)
                if bad != was or not self.rev_n:       # a world transition = a new revision (recovery can then CHECKPOINT it)
                    self.rev_n += 1
                    self.revision = "w-%d" % self.rev_n
            self._seq += 1
            n_new += 1
            self.win.append({"id": sid, "kind": kind, "concept": concept, "strength": strength, "sev": sev, "t": t, "seq": self._seq})
            a = -sev if concept in THREAT else min(0.3, 0.3 * strength)
            affect = a if abs(a) > abs(affect) else affect
            first = first or (sid, concept)
        if not n_new:
            return {"reason": "unmapped"}
        evidence, cands, seen, latest = [], [], set(), {}
        for w in self.win:
            if t - w["t"] <= WINDOW_TTL:
                latest[w["id"]] = w                  # the latest entry per id wins
        for w in latest.values():
            weight = int(round(1 + 999 * w["strength"] * math.exp(-(t - w["t"]) / DECAY_S)))
            evidence.append({"concept": w["concept"], "weight": max(1, min(1000, weight)), "source": _sid(w["id"])})
            if w["concept"] not in seen:
                seen.add(w["concept"])
                cands.append({"concept": w["concept"], "wire": wire_for(w["concept"])})
        carry = {}
        try:
            carry = (self.ws._get().get("state") or {})
        except Exception:
            pass
        state = self._state(t, "%s.%d" % (first[0], self._seq), carry)
        self._rotate_if_needed()
        ek = hashlib.sha1(("%s|%s|%d" % (first[0], t, self._seq)).encode()).hexdigest()[:40]
        parent = self.ws.observe(event_key=ek, t=t, kind=EVENT_KIND.get(first[1], "AFFECT_CHANGED"), evidence=evidence[-256:], affect=affect,
                                 affinity=dict(AFFINITY), state=state, candidates=cands[:64])
        self.last_t = t
        if parent is None:
            self.counts["dup"] += 1
            return {"reason": "dup", "concept": first[1], "id": first[0]}
        self.counts["observed"] += 1
        self.pending[parent] = t
        if len(self.pending) > 200:
            self.pending.pop(next(iter(self.pending)))
        return {"observed": True, "concept": first[1], "reason": "ok", "id": first[0]}

    # ---- competition outcome
    def _winner_signals(self, concept, t):
        rows = [w for w in self.win if w["concept"] == concept and t - w["t"] <= WINDOW_TTL]
        rows.sort(key=lambda w: (-w["strength"], -w["seq"]))
        return [w["id"] for w in rows[:3]]

    def cycle(self, prompt=None, cands=None, budget_tokens=None, now=None):
        """advance logical time to now and return what the workspace decided since the last call. The prompt is never read (FAS-GWT is state driven, not prompt driven);
        cands are accepted for API parity and ignored. Output: {mode, broadcasts:[{concept, signals, score, delay_s, t}], abstain:n, due, us}"""
        t0 = time.perf_counter_ns()
        out = {"mode": self.mode(), "broadcasts": [], "abstain": 0, "due": None, "us": 0, "injected": False, "line": ""}
        if out["mode"] == "off":
            return out
        try:
            with self._lock:
                now = max(float(now if now is not None else self.clock()), self.last_t)
                for _ in range(8):
                    due = self.ws.next_due()
                    if due is None or due > now + 1e-9:
                        break
                    r = self.ws.step(max(due, self.ws._get()["t"]))
                    if r is None:
                        break
                    kind = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (r,)).fetchone()[0])["kind"]
                    if kind == "ABSTAIN":
                        self.counts["abstain"] += 1
                        out["abstain"] += 1
                        continue
                    b = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (r,)).fetchone()[0])
                    sel = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (b["parent"],)).fetchone()[0])
                    ts = self._tfire(r)
                    c = b["candidate"]["concept"]
                    t_obs = self._t_obs(r)
                    out["broadcasts"].append({"event": r, "concept": c, "signals": self._winner_signals(c, ts), "score": round(sel.get("score", 0.0), 6),
                                              "t": ts, "delay_s": round(max(0.0, ts - t_obs), 3) if t_obs is not None else None})
                    self.counts["broadcast"] += 1
                out["due"] = self.ws.next_due()
                self.last_t = max(self.last_t, float(self.ws._get()["t"]))
        except Exception as e:
            self.counts["errors"] += 1
            self.last_error = "%s: %s" % (type(e).__name__, str(e)[:120])
        out["us"] = (time.perf_counter_ns() - t0) // 1000
        return out

    def _tfire(self, broadcast_id):
        row = self.ws.db.execute("select payload from eea_events where id=?", (broadcast_id,)).fetchone()
        b = json.loads(row[0])
        # BROADCAST <- SELECTION <- COMPETITION <- PROPOSAL (t) <- INTERNAL_EVENT
        e = b
        for _ in range(4):
            if e.get("kind") == "PROPOSAL":
                return float(e["t"])
            p = e.get("parent")
            if not p:
                break
            e = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (p,)).fetchone()[0])
        return self.last_t

    def _t_obs(self, broadcast_id):
        e = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (broadcast_id,)).fetchone()[0])
        for _ in range(6):
            if e.get("kind") == "INTERNAL_EVENT":
                return float(e["t"])
            p = e.get("parent")
            if not p:
                return None
            e = json.loads(self.ws.db.execute("select payload from eea_events where id=?", (p,)).fetchone()[0])
        return None

    def status(self):
        with self._lock:
            kinds = {}
            for (k,) in self.ws.db.execute("select json_extract(payload,'$.kind') from eea_events"):
                kinds[k] = kinds.get(k, 0) + 1
            status, failing = self._world(self.last_t or self.clock())
            return {"mode": self.mode(), "authority": "none", "events": kinds, "counts": dict(self.counts), "due": self.ws.next_due(), "halted": bool(self.ws._get()["halted"]),
                    "world": {"status": status, "failing": failing[:8], "revision": self.revision, "synthetic": False}, "window": len(self.win),
                    "last_error": self.last_error, "state_dir": self.dir, "max_events": MAX_EVENTS}

    def close(self):
        with self._lock:
            self.ws.close()


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        f = FasGwt(d, clock=lambda: 1000.0)
        r = f.signal("amygdala.alarm", "x", severity=0.95, value="rot", sig=0.9, t=1000.0)
        c = f.cycle(now=1010.0)
        return {"signal": r["observed"], "broadcast": len(c["broadcasts"])}


if __name__ == "__main__":
    print(json.dumps(self_test()))
