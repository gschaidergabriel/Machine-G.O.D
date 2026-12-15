#!/usr/bin/env python3
"""Endogenous, event-driven layer of the FRANKENSTEIN EEA v1.0 spec, running NEXT TO the daemon's periodic ticks (Immortal, 2026-12-01: Machine God keeps its ticks).
Default mode SHADOW: measures, logs, decides what it WOULD ignite, changes nothing. Mode HYBRID: an ignition fires one extra idle reflection on top of the ticks.
Pressure q' = -gamma q + f(P_info, P_affect, P_novel*learnable); events are typed and coalesced; gates are independent; watchdog events never ignite; instability suspends ignition.
All records go to its own append-only db. Functional design only: nothing here claims experience. Tests: test_mgd_eea.py."""
import hashlib, math
import mgd_eea_math as M
try:
    import mgd_overlay_live as _OL          # accepted loop overlays; without overlay every get() returns its default
except ImportError:
    class _OL:
        get = staticmethod(lambda organ, key, default=None, **kw: default)
import mgd_eea_pc as PC
import mgd_eea_info as I
from mgd_eea_grid import Grid
from mgd_eea_hyper import Field
from mgd_cdaemon import BUDGET_TOKENS, cvar
from mgd_eea_gate import IgnitionGate, Scheduler, Stability
from mgd_eea_store import Store, replay_q

GAMMA = 0.1                      # q decays on a ~10 s scale; the ticks keep their own (original) time constants
PARAMS = {"gamma": GAMMA, "q0": 0.0}
MEASURE_EVERY, MIN_SAMPLES, HIST, N_PERM = 20, 30, 400, 100      # information-theoretic diagnostics: every 20 steps, only with >= 30 samples, plug-in estimators with a permutation null


def _bin3(v, lo=-0.2, hi=0.2):
    return 0 if v < lo else (2 if v > hi else 1)


def _vec(text, dim=32):
    v = [0.0] * dim
    for w in text.lower().split():
        v[int(hashlib.sha1(w.encode()).hexdigest(), 16) % dim] += 1.0
    return v


class EEA:
    def __init__(self, daemon, db_path, mode="shadow"):
        self.d, self.mode, self.clock = daemon, mode, daemon.clock
        self.store = Store(db_path, clock=daemon.clock)
        self.sched = Scheduler(clock=daemon.clock)
        self.gate = IgnitionGate(clock=daemon.clock, theta_on=1.0, theta_off=0.5, refractory_s=20.0, budget_tokens=BUDGET_TOKENS)
        self.stab = Stability(eps=0.001, k=1.0, hold_s=30.0, clock=daemon.clock)
        self.q, self.t = 0.0, None
        self.x_last = self.prev_pe = self.prev_mood = self.prev_mem = self.prev_v = self.h_prev = None
        self.hist = {"mood": [], "pe": [], "load": [], "mem": []}          # discretised series for TE / PID / EI (diagnostics only, never a control input)
        self.grid = Grid(self.store, self.sched, {"idle_reflection": self._idle_reflection}, min_priority=0.1, max_reentry=1)
        self.n = {"would_ignite": 0, "extra_reflections": 0, "watchdog_thoughts": 0, "decisions": 0}
        self.m, self.last_grid = {}, None
        self.pc = PC.Residual()

    def step(self):
        d, now = self.d, self.clock()
        dt = 0.0 if self.t is None else max(0.0, min(60.0, now - self.t))
        self.t = now
        stress = max(d.body.get("cpu", 0.0), d.body.get("load", 0.0))
        x = d.vecs[-1] if d.vecs else d.experience_vector()
        self.x_last = x if self.x_last is None else self.x_last
        nov = getattr(d, "last_novelty", 0.0)
        nov = nov * _OL.get("eea", "novel_gain", 1.0)                     # replay-fitted weight (mgd_eea_replay), stored as p_novel -> numeric replay stays exact
        _pr = _OL.get("eea", "pc_rate", 0.0)
        if _pr:                                                          # predictive-coding residual as the novelty weight (mgd_eea_pc)
            nov = self.pc.weight(nov, _pr, _OL.get("eea", "pc_floor", 0.0))
        p_info = min(3.0, d.pred_err * 5.0)
        p_aff = M.p_affect(x, self.x_last) / math.sqrt(len(x))
        pe0 = d.pred_err if self.prev_pe is None else self.prev_pe
        learn = 1.0 if d.pred_err <= pe0 else 0.0
        self.q = M.q_step(self.q, dt, GAMMA, p_info, p_aff, nov, learn)
        if d.pred_err > 0.05:
            self.sched.push("PREDICTION_ERROR", {"key": "pe"})
        if self.prev_mood is not None and abs(d.mood - self.prev_mood) > 0.02:
            self.sched.push("AFFECT_CHANGED", {"key": "mood"})
        if self.prev_mem is not None and len(d.memory) != self.prev_mem:
            self.sched.push("MEMORY_ACTIVATED", {"key": "mem"})
        if stress > 0.9:
            self.sched.push("RESOURCE_CHANGED", {"key": "load"}, src="watchdog")
        events = self.sched.pop_all()
        for e in events:
            self.store.append("internal_events", {"type": e["type"], "src": e["src"], "count": e["count"]})
        v = M.lyapunov([d.mood, d.pred_err], [d.baseline, 0.0], [1.0, 1.0])
        vdot = 0.0 if self.prev_v is None or dt <= 0 else (v - self.prev_v) / dt
        stab = self.stab.observe(v, vdot, d.pred_err ** 2)          # e = the prediction error that drives the state (V' <= -eps V + k|e|^2); eps matches the mood time constant (~120 s per 3 %)
        h = M.entropy_norm(list(d.weights.values()))
        dec = self.gate.decide(self.q, events, p_info + nov * learn, [stress, d.pred_err], resources_ok=stress < 0.9 and d.budget_left > 0, tokens_used=BUDGET_TOKENS - d.budget_left, stable=stab == "stable")
        dec.update(mode=self.mode, would_ignite=dec["ignite"])
        fid = self.store.append("state_frames", {"dt": dt, "p_info": p_info, "p_affect": p_aff, "p_novel": nov, "learn": learn, "q": self.q, "scale": 0.5 if dec["ignite"] else 1.0})
        for k, val in (("mood", _bin3(d.mood)), ("pe", 1 if d.pred_err > 0.05 else 0), ("load", 1 if stress > 0.5 else 0), ("mem", 1 if self.prev_mem is not None and len(d.memory) != self.prev_mem else 0)):
            self.hist[k] = (self.hist[k] + [val])[-HIST:]
        em = {"H": h, "H_rate": M.entropy_rate(self.h_prev if self.h_prev is not None else h, h, dt), "stability": stab}
        if self.n["decisions"] % MEASURE_EVERY == MEASURE_EVERY - 1 and len(self.hist["pe"]) >= MIN_SAMPLES:
            em["info"], em["hyper"] = self.instrument(), self.hyper_view()
        self.store.append("emergence_measurements", em)
        self.store.append("ignition_decisions", dec)
        if dec["ignite"]:
            self.n["would_ignite"] += 1
            self.x_last, self.q = x, self.q * 0.5          # same 0.5 as the logged scale
            if self.mode == "hybrid":
                prop = {"id": "idle-%d" % self.n["decisions"], "salience": max(self.q * 2.0, 1.0), "src": "endogenous", "authorized": True, "expected_value": p_info + nov * learn + 1e-6,
                        "event_refs": ["%s:%d" % ("state_frames", fid)] + [e["type"] for e in events], "affect_gain": 0.5}
                self.last_grid = self.grid.run([], [prop], abs(d.mood), depth=0)
        self.n["decisions"] += 1
        self.prev_pe, self.prev_mood, self.prev_mem, self.prev_v, self.h_prev = d.pred_err, d.mood, len(d.memory), v, h
        self.m = {"q": self.q, "H": h, "H_rate": M.entropy_rate(h, h, dt), "P_info": p_info, "P_affect": p_aff, "risk": cvar([stress, d.pred_err], 0.95), "stability": stab, "queue_len": len(self.sched)}
        return dec

    def _idle_reflection(self, broadcast):
        """the one organ the GRID broadcast reaches in hybrid mode: an extra idle reflection on top of the ticks"""
        ok = "idle" in self.d._run({"idle"})
        self.n["extra_reflections"] += 1 if ok else 0
        return ok

    def instrument(self):
        """diagnostic measurement channels (spec 11.5/11.6): TE mood->prediction-error given load, PID synergy of (mood, load) about the prediction error, EI / causal emergence of the
        state transition matrix. Every figure carries n, estimator and a permutation null; none of them feeds ignition, learning or any control."""
        mo, pe, ld = self.hist["mood"], self.hist["pe"], self.hist["load"]
        n = min(len(mo), len(pe), len(ld))
        mo, pe, ld = mo[-n:], pe[-n:], ld[-n:]
        te = I.with_null(I.transfer_entropy, (mo, pe, ld), n_perm=N_PERM)
        syn = I.with_null(lambda a, b, y: I.pid(a, b, y)["synergy"], (mo, ld, pe), n_perm=N_PERM)
        states = [m * 2 + p for m, p in zip(mo, pe)]                      # 6 micro states = mood bin x error bin
        cnt = [[0.0] * 6 for _ in range(6)]
        for a, b in zip(states, states[1:]):
            cnt[a][b] += 1
        T = [[c / sum(row) for c in row] if sum(row) else [1.0 / 6] * 6 for row in cnt]
        ce = I.causal_emergence(T, [[0, 1], [2, 3], [4, 5]])              # coarse-grain: mood bin only
        ce.update(n=len(states) - 1, estimator="plug-in", macro="mood-bin", empty_rows=sum(1 for row in cnt if not sum(row)))
        return {"te_mood_to_pe_given_load": te, "pid_synergy_mood_load_to_pe": syn, "ei": ce, "diagnostic_only": True}

    def hyper_view(self):
        """hyperposition field over the daemon's recent memories: top items by affect-weighted activation and the strongest pair; items are kept, the superposition never replaces them"""
        mem = self.d.memory[-12:]
        if len(mem) < 2:
            return {"items": len(mem)}
        f = Field()
        for i, m in enumerate(mem):
            f.add("memory:%d" % (len(self.d.memory) - len(mem) + i), _vec(m["text"]), act=float(m.get("act", 1.0)), prov="cdaemon", unc=0.5)
        q, mu, x = [self.q] * len(mem), [[0.0] * 3 for _ in mem], [self.d.mood, self.d.pred_err, 0.0]
        return {"items": len(mem), "top": [{"ref": r["ref"], "w": round(r["w"], 4)} for r in f.top(3, q, mu, x)], "pair": (f.pairs(1, q, mu, x) or [None])[0]}

    def replay_ok(self):
        """exact numeric replay of the stored frames, EPOCH BY EPOCH: every start of the layer begins a new epoch at q0, so the fold restarts there (folding all epochs as one run reported False after the first reboot, measured 2026-12-11)"""
        by_epoch = {}
        for r in self.store.rows("state_frames"):
            by_epoch.setdefault(r["epoch"], []).append(r["body"])
        return all([round(q, 12) for q in replay_q(rows, PARAMS)] == [round(r["q"], 12) for r in rows] for rows in by_epoch.values())

    def metrics(self):
        return dict(self.m, mode=self.mode, replay_ok=self.replay_ok(), **self.n)
