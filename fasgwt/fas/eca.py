"""Endogenous Cognitive Activation (ECA): SHADOW layer over the unchanged FAS interpreter.

The interpreter (runtime.py) is only called, never modified, so ENGINE_HASH and receipts stay valid.
A recurrent field over the 27 concept axes feeds a 7-dim state vector x=(H,C,N,R,P,M,E); a coupled
activation A(x) with hysteresis, refractory phase and fatigue decides when a candidate program runs.
Every evaluation yields a hash-chained receipt. Impulses grant no capability: `allow` is fixed at
construction. Pure and deterministic; no I/O. Parameters are an UNTUNED architecture proposal.
"""
from __future__ import annotations

from copy import deepcopy

from .context import activation
from .language import CONCEPTS, FASError, digest, packet
from .runtime import run, validate_state

AXES = ("H", "C", "N", "R", "P", "M", "E")
VARIANTS = {  # name: (periodic, quad, field_coupling, reentry)
    "A": (True, False, False, False), "B": (False, False, False, False),
    "C": (False, True, True, False), "D": (False, True, True, True),
    "R": (False, True, True, True)}  # R = D + incident backoff (an ABSTAIN opens a retry schedule; see SPEC_ECA.md)
W_LIN = {"H": .1, "C": .5, "N": .2, "R": .5, "P": .3, "M": .1, "E": 0.}
W_QUAD = {("C", "R"): .6, ("N", "M"): .3, ("C", "P"): .3, ("H", "C"): .2}
W_FIELD = {("memory", "conflict"): .1, ("conflict", "memory"): .1, ("conflict", "hypothesis"): .1,
           ("hypothesis", "conflict"): .1, ("hypothesis", "memory"): .1, ("memory", "hypothesis"): .1,
           ("stable", "conflict"): -.08, ("success", "failure"): -.08}
TARGETS = {"C": (0., .15), "R": (0., .15), "N": (0., .15), "P": (0., .3)}
CI = {c: i for i, c in enumerate(CONCEPTS)}


def unresolved(s):
    """Open repair tasks for a failed test: restore, record the failure, remember it."""
    t = s["test"]
    if t["status"] != "fail":
        return 0
    ev = {"id": t["id"], "revision": t["revision"]}
    return ((not s["verified"] or s["revision"] != s["verified"][-1]) + (ev not in s["failures"])
            + ("failure" not in s["memory"]))


def _clip(v):
    return 0. if v < 0 else 1. if v > 1 else v


class ECA:
    def __init__(self, state, candidates, *, allow=(), variant="D", on=.55, off=.25, lam=.4,
                 decay=.3, fatigue_gain=.8, fatigue_decay=.7, refractory=2, max_chain=8, period=4,
                 total_steps=256, step_budget=64, eps=.005, targets=TARGETS, pressure_rate=.1):
        if variant not in VARIANTS or not 0 <= off < on <= 1 or not 0 < decay < 1:
            raise ValueError("config")
        validate_state(state)
        for c in candidates:
            if type(c) is not dict or set(c) != {"wire", "concept"} or c["concept"] not in CONCEPTS:
                raise ValueError("candidate must be exactly {wire, concept}")
            packet(c["wire"])
        self.variant = variant
        self.periodic, self.quad, coupling, self.reentry = VARIANTS[variant]
        self.wf = [(CI[a], CI[b], w) for (a, b), w in W_FIELD.items()] if coupling else []
        rows = {}
        for _, dst, w in self.wf:
            rows[dst] = rows.get(dst, 0.) + abs(w)
        if max(rows.values(), default=0.) >= decay:  # (1-d)+row sums < 1: field is a contraction
            raise ValueError("coupling too strong: field would not be contractive")
        self.cfg = dict(on=on, off=off, lam=lam, decay=decay, refractory=refractory, max_chain=max_chain,
                        period=period, eps=eps, fatigue_gain=fatigue_gain, fatigue_decay=fatigue_decay,
                        step_budget=step_budget, total_steps=total_steps, pressure_rate=pressure_rate)
        self.targets = {k: list(v) for k, v in targets.items()}
        self.allow = frozenset(allow)  # fixed forever: impulses never widen it
        self.pool = [dict(c) for c in candidates]
        self.state = deepcopy(state)
        self.f = [0.] * len(CONCEPTS)
        self.F, self.refr, self.armed, self.pressure, self.P = 0., 0, True, 0., 0.
        self.retry_on, self.retry = variant == "R", {"n": 0, "due": None}
        self.steps_left, self.n, self.chain, self.used = total_steps, 0, 0, set()
        self._u, self._fb, self._ext = {}, {}, False
        self.hist, self.receipts, self.seen, self._pkey = [], [], set(), None

    # ---- inputs -----------------------------------------------------------------------------
    def observe(self, evidence=None, *, test=None, P=None, state=None):
        """External input: concept->amount, optional new test observation or whole new (measured) state, optional prediction error."""
        for k, v in (evidence or {}).items():
            if k not in CONCEPTS or not 0 <= v <= 1:
                raise ValueError("evidence")
        s = deepcopy(self.state if state is None else state)
        if state is not None:
            validate_state(s)
        if test is not None:
            s["test"] = test
            validate_state(s)
        if P is not None and not 0 <= P <= 1:
            raise ValueError("P")
        for k, v in (evidence or {}).items():
            self._u[k] = min(1., self._u.get(k, 0.) + v)
        self.state = s
        self.P = self.P if P is None else float(P)
        self._ext, self.chain, self.used = True, 0, set()

    # ---- one homeostatic evaluation -----------------------------------------------------------
    def _field_step(self, u):
        old = self.f
        new = [(1 - self.cfg["decay"]) * v for v in old]
        for src, dst, w in self.wf:
            new[dst] += w * old[src]
        for k, v in u.items():
            new[CI[k]] += v
        return [_clip(v) for v in new]

    def _measure(self, prev):
        f, un = self.f, unresolved(self.state)
        rows = [{"concept": CONCEPTS[i], "weight": max(1, round(1000 * v)), "source": "field"}
                for i, v in enumerate(f) if v > .01]
        self.pressure = min(1., self.pressure + self.cfg["pressure_rate"]) if un else self.pressure * .5
        active = [i for i, v in enumerate(f) if v > .1]
        return {"H": activation(rows)["normalized_entropy"],
                "C": 1. if un else f[CI["conflict"]],
                "N": sum(abs(a - b) for a, b in zip(f, prev)) / 2,
                "R": _clip(un / 3 + self.pressure), "P": self.P,
                "M": (sum(CONCEPTS[i] in self.state["memory"] for i in active) / len(active)) if active else 0.,
                "E": self.steps_left / self.cfg["total_steps"]}

    def activation_terms(self, x):
        terms = {"lin:" + a: W_LIN[a] * x[a] for a in AXES}
        if self.quad:
            terms.update({"quad:%s*%s" % p: w * x[p[0]] * x[p[1]] for p, w in W_QUAD.items()})
        terms["fatigue"] = -self.cfg["lam"] * self.F
        return terms

    def evaluate(self):
        c, ext, fb = self.cfg, self._ext, self._fb
        u = dict(self._u)
        for k, v in fb.items():
            u[k] = min(1., u.get(k, 0.) + v)
        self._u, self._fb, self._ext = {}, {}, False
        prev = self.f
        self.f = self._field_step(u)
        x = self._measure(prev)
        self.P *= .5  # a prediction error is an event: its attention fades unless observed again
        terms = self.activation_terms(x)
        A = sum(terms.values())
        cause = "reactive" if ext else "recurrent" if fb else "endogenous"
        if A <= c["off"]:
            self.armed = True
            self.retry = {"n": 0, "due": None}  # the pressure fell on its own: the incident is over
        if self.refr:
            self.refr -= 1
        if self.periodic:
            want = self.n % c["period"] == c["period"] - 1
        else:
            want = self.armed and A >= c["on"] and not self.refr
        if self.retry_on and self.retry["due"] is not None and self.n >= self.retry["due"]:
            want, cause = True, "retry"  # a due retry bypasses activation, latch and refractory; the limits below still apply
        want = want and self.steps_left > 0 and self.chain < c["max_chain"] and bool(self.pool)
        fired, run_sha, winner, phases = False, None, None, ["SENSE", "RESONATE"]
        if want:
            winner, run_sha = self._propose()
            # hysteresis: a productive fire re-arms (verified progress); an abstain stays disarmed until A<=off
            fired, self.armed, self.refr = True, winner is not None, c["refractory"]
            if self.retry_on:
                k = self.retry["n"] if self.retry["due"] is not None else 0
                self.retry = {"n": 0, "due": None} if winner is not None else {"n": k + 1, "due": self.n + min(64, 4 * 2 ** k)}
            phases += ["PROPOSE", "REFLECT", "ABSTAIN" if winner is None else "REENTER" if self.reentry else "UPTAKE"]
        self.F = self.F * c["fatigue_decay"] + (c["fatigue_gain"] if fired else 0.)
        self.n += 1
        rec = {"schema": "fas.eca.receipt/1", "mode": "SHADOW", "authority": "none", "variant": self.variant,
               "n": self.n, "cause": cause, "x": {k: round(v, 6) for k, v in x.items()}, "A": round(A, 6),
               "top_terms": sorted(((k, round(v, 6)) for k, v in terms.items()), key=lambda t: -abs(t[1]))[:3],
               "F": round(self.F, 6), "fired": fired, "winner": winner, "phases": phases,
               "run_receipt_sha256": run_sha, "allow": sorted(self.allow),
               "parent": self.receipts[-1]["receipt_sha256"] if self.receipts else None}
        if self.retry_on:
            rec["retry"] = dict(self.retry)
        rec["receipt_sha256"] = digest(rec)
        self.hist = (self.hist + [[x, fired, A]])[-3:]
        rec["verdict"] = self.verdict()  # derived from history, not part of the hash
        self.receipts.append(rec)
        if len(self.receipts) > 256:
            self.receipts = self.receipts[-256:]
        if len(self.seen) > 4096:
            self.seen = set(list(self.seen)[-4096:])
        return rec

    def _propose(self):
        best, base = None, unresolved(self.state)
        for cand in self.pool:
            if cand["wire"] in self.used:
                continue
            try:
                r = run(packet(cand["wire"]), self.state, allow=self.allow,
                        budget=max(1, min(self.cfg["step_budget"], self.steps_left)))
            except FASError:
                continue  # missing capability or budget: candidate dropped, nothing granted
            if r["state"] == self.state:
                continue
            score = (self.f[CI[cand["concept"]]] + .05) * (1. if unresolved(r["state"]) < base else .25)
            if best is None or score > best[0]:
                best = (score, cand, r)
        self.chain += 1
        if best is None:
            return None, None
        _, cand, r = best
        self.used.add(cand["wire"])
        self.state = r["state"]
        self.steps_left -= r["receipt"]["steps"]
        if self.reentry:
            seen = {e["concept"] for e in r["receipt"]["events"] if "concept" in e} | {cand["concept"]}
            self._fb = {k: .2 for k in seen}
        return cand["concept"], r["receipt"]["receipt_sha256"]

    # ---- homeostasis ----------------------------------------------------------------------------
    def verdict(self):
        if self.steps_left <= 0:
            return "BUDGET_EXHAUSTED"
        if not self.hist:
            return "RUNNING"
        x = self.hist[-1][0]
        key = digest([sorted((k, round(v, 4)) for k, v in x.items()), digest(self.state),
                      self.armed, round(self.F, 3), self.refr, self.chain])
        revisit = key in self.seen and key != self._pkey
        self.seen.add(key)
        self._pkey = key
        if revisit:
            return "CYCLE"
        w = self.hist
        if len(w) < 3 or any(f for _, f, _ in w):
            return "RUNNING"
        steady = all(max(abs(a[0][k] - b[0][k]) for k in AXES) <= self.cfg["eps"] for a, b in zip(w, w[1:]))
        can_fire = self.armed and self.chain < self.cfg["max_chain"] and bool(self.pool)
        if not steady or (can_fire and any(a >= self.cfg["on"] for _, _, a in w)):
            return "RUNNING"
        return "STABLE" if all(lo <= x[k] <= hi for k, (lo, hi) in self.targets.items()) else "STALLED"

    def settle(self, max_evals=64):
        """Evaluate with no new input until a terminal verdict; 'LIMIT' if none within max_evals."""
        for _ in range(max_evals):
            v = self.evaluate()["verdict"]
            if v != "RUNNING":
                return v
        return "LIMIT"

    # ---- permanence -------------------------------------------------------------------------------
    def refill(self):
        self.steps_left = self.cfg["total_steps"]

    def snapshot(self, keep=64):
        """JSON-clean image of the persistent superposition state; restore() continues the hash chain."""
        receipts = self.receipts[-keep:] if keep else self.receipts
        return deepcopy({"variant": self.variant, "cfg": self.cfg, "targets": self.targets, "f": self.f,
                         "F": self.F, "refr": self.refr, "armed": self.armed, "pressure": self.pressure,
                         "P": self.P, "steps_left": self.steps_left, "n": self.n, "chain": self.chain,
                         "used": sorted(self.used), "state": self.state, "hist": self.hist,
                         "seen": sorted(self.seen), "pkey": self._pkey, "receipts": receipts, "retry": self.retry,
                         "allow": sorted(self.allow)})

    @classmethod
    def restore(cls, snap, candidates, *, allow=()):
        if sorted(allow) != snap["allow"]:
            raise ValueError("capability set differs from the snapshot; restore never widens it")
        cfg = dict(snap["cfg"])
        m = cls(snap["state"], candidates, allow=allow, variant=snap["variant"], targets=snap["targets"], **cfg)
        s = deepcopy(snap)
        m.f, m.F, m.refr, m.armed, m.pressure, m.P = s["f"], s["F"], s["refr"], s["armed"], s["pressure"], s["P"]
        m.steps_left, m.n, m.chain, m.used = s["steps_left"], s["n"], s["chain"], set(s["used"])
        m.hist, m.seen, m._pkey, m.receipts = s["hist"], set(s["seen"]), s["pkey"], s["receipts"]
        m.retry = s.get("retry") or {"n": 0, "due": None}
        return m


def verify_chain(receipts):
    """Recompute every receipt hash and parent link."""
    parent = receipts[0]["parent"] if receipts else None
    for r in receipts:
        body = {k: v for k, v in r.items() if k not in ("receipt_sha256", "verdict")}
        if r["parent"] != parent or digest(body) != r["receipt_sha256"]:
            return False
        parent = r["receipt_sha256"]
    return True
