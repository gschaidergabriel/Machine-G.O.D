#!/usr/bin/env python3
"""Endogenous, event-driven layer of the FRANKENSTEIN EEA v1.0 spec, running NEXT TO the daemon's periodic ticks (Immortal, 2026-12-01: Machine God keeps its ticks).
Default mode SHADOW: measures, logs, decides what it WOULD ignite, changes nothing. Mode HYBRID: an ignition fires one extra idle reflection on top of the ticks.
Pressure q' = -gamma q + f(P_info, P_affect, P_novel*learnable); events are typed and coalesced; gates are independent; watchdog events never ignite; instability suspends ignition.
All records go to its own append-only db. Functional design only: nothing here claims experience. Tests: test_mgd_eea.py."""
import math
import mgd_eea_math as M
from mgd_cdaemon import BUDGET_TOKENS, cvar
from mgd_eea_gate import IgnitionGate, Scheduler, Stability
from mgd_eea_store import Store, replay_q

GAMMA = 0.1                      # q decays on a ~10 s scale; the ticks keep their own (original) time constants
PARAMS = {"gamma": GAMMA, "q0": 0.0}


class EEA:
    def __init__(self, daemon, db_path, mode="shadow"):
        self.d, self.mode, self.clock = daemon, mode, daemon.clock
        self.store = Store(db_path, clock=daemon.clock)
        self.sched = Scheduler(clock=daemon.clock)
        self.gate = IgnitionGate(clock=daemon.clock, theta_on=1.0, theta_off=0.5, refractory_s=20.0, budget_tokens=BUDGET_TOKENS)
        self.stab = Stability(eps=0.001, k=1.0, hold_s=30.0, clock=daemon.clock)
        self.q, self.t = 0.0, None
        self.x_last = self.prev_pe = self.prev_mood = self.prev_mem = self.prev_v = self.h_prev = None
        self.n = {"would_ignite": 0, "extra_reflections": 0, "watchdog_thoughts": 0, "decisions": 0}
        self.m = {}

    def step(self):
        d, now = self.d, self.clock()
        dt = 0.0 if self.t is None else max(0.0, min(60.0, now - self.t))
        self.t = now
        stress = max(d.body.get("cpu", 0.0), d.body.get("load", 0.0))
        x = d.vecs[-1] if d.vecs else d.experience_vector()
        self.x_last = x if self.x_last is None else self.x_last
        nov = getattr(d, "last_novelty", 0.0)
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
        self.store.append("state_frames", {"dt": dt, "p_info": p_info, "p_affect": p_aff, "p_novel": nov, "learn": learn, "q": self.q, "scale": 0.5 if dec["ignite"] else 1.0})
        self.store.append("emergence_measurements", {"H": h, "H_rate": M.entropy_rate(self.h_prev if self.h_prev is not None else h, h, dt), "stability": stab})
        self.store.append("ignition_decisions", dec)
        if dec["ignite"]:
            self.n["would_ignite"] += 1
            self.x_last, self.q = x, self.q * 0.5          # same 0.5 as the logged scale
            if self.mode == "hybrid" and "idle" in d._run({"idle"}):
                self.n["extra_reflections"] += 1
        self.n["decisions"] += 1
        self.prev_pe, self.prev_mood, self.prev_mem, self.prev_v, self.h_prev = d.pred_err, d.mood, len(d.memory), v, h
        self.m = {"q": self.q, "H": h, "H_rate": M.entropy_rate(h, h, dt), "P_info": p_info, "P_affect": p_aff, "risk": cvar([stress, d.pred_err], 0.95), "stability": stab, "queue_len": len(self.sched)}
        return dec

    def replay_ok(self):
        rows = [r["body"] for r in self.store.rows("state_frames")]
        return [round(q, 12) for q in replay_q(rows, PARAMS)] == [round(r["q"], 12) for r in rows]

    def metrics(self):
        return dict(self.m, mode=self.mode, replay_ok=self.replay_ok(), **self.n)
