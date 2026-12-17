#!/usr/bin/env python3
"""Typed event scheduler, ignition gate and stability watchdog of the FRANKENSTEIN EEA v1.0 spec (8.3, 11.6, 11.9). Stdlib only.
Gates are independent and all failing reasons are reported; watchdog events never produce cognitive proposals; abstention is a valid outcome.
Functional design only. Tests: test_mgd_eea_gate.py."""
import time
from mgd_cdaemon import cvar
from mgd_eea_math import vdot_ok

EVENT_TYPES = ("AFFECT_CHANGED", "MEMORY_ACTIVATED", "MODEL_CONFLICT", "PREDICTION_ERROR", "HOMEOSTATIC_DEVIATION", "LEARNING_OPPORTUNITY", "WORKSPACE_REENTRY", "RESOURCE_CHANGED")


class Scheduler:
    """bounded queue with coalescing (same type, other key) and duplicate suppression (same type and key) inside coalesce_s"""

    def __init__(self, clock=time.time, max_queue=32, coalesce_s=5.0):
        self.clock, self.max_queue, self.coalesce_s, self.q = clock, max_queue, coalesce_s, []

    def __len__(self):
        return len(self.q)

    def push(self, type_, payload=None, src="internal"):
        if type_ not in EVENT_TYPES:
            raise ValueError("unknown event type " + str(type_))
        now, key = self.clock(), (payload or {}).get("key")
        for e in self.q:
            if e["type"] == type_ and now - e["ts"] <= self.coalesce_s:
                if e["key"] == key:
                    return "duplicate"
                e["count"] += 1
                return "coalesced"
        if len(self.q) >= self.max_queue:
            return "dropped_full"
        self.q.append({"type": type_, "key": key, "count": 1, "src": src, "ts": now, "payload": payload or {}})
        return "queued"

    def pop_all(self):
        out, self.q = self.q, []
        return out


class IgnitionGate:
    """q >= theta_on, hysteresis (theta_off < theta_on), refractory period, positive expected progress, and independent risk / resource / depth /
    concurrency / budget / stability gates. Affect changes priorities elsewhere, never these gates."""

    def __init__(self, clock=time.time, theta_on=1.0, theta_off=0.6, refractory_s=30.0, max_depth=2, max_concurrent=1, budget_tokens=60000, tau=1.0, alpha=0.95):
        self.clock, self.theta_on, self.theta_off, self.refractory_s = clock, theta_on, theta_off, refractory_s
        self.max_depth, self.max_concurrent, self.budget_tokens, self.tau, self.alpha = max_depth, max_concurrent, budget_tokens, tau, alpha
        self.active, self.last = False, None

    def decide(self, q, events, expected_progress, risk_losses, resources_ok=True, depth=0, concurrent=0, tokens_used=0, stable=True):
        now, r = self.clock(), []
        if not events:
            r.append("no_event")
        elif all(e.get("src") == "watchdog" for e in events):
            r.append("watchdog_only")
        if q < self.theta_off:
            self.active = False
        if q < self.theta_on:
            r.append("below_threshold")
        elif self.active:
            r.append("hysteresis_active")
        if self.last is not None and now - self.last < self.refractory_s:
            r.append("refractory")
        if expected_progress <= 0:
            r.append("no_progress")
        if cvar(risk_losses, self.alpha) > self.tau:
            r.append("risk")
        if not resources_ok:
            r.append("resource")
        if depth >= self.max_depth:
            r.append("depth")
        if concurrent >= self.max_concurrent:
            r.append("concurrency")
        if tokens_used >= self.budget_tokens:
            r.append("budget")
        if not stable:
            r.append("unstable")
        if not r:
            self.active, self.last = True, now
        return {"ignite": not r, "reasons": r, "q": q, "ts": now}


class Stability:
    """Lyapunov watchdog: a violation of V' <= -eps V + k|e|^2 held for hold_s seconds -> 'recovery'; leaving it needs clean samples for hold_s seconds"""

    def __init__(self, eps=0.1, k=0.0, hold_s=10.0, clock=time.time):
        self.eps, self.k, self.hold_s, self.clock = eps, k, hold_s, clock
        self.bad_since = self.clean_since = None
        self.state = "stable"

    def observe(self, v, vdot, e2=0.0):
        now = self.clock()
        if vdot_ok(v, vdot, self.eps, self.k, e2):
            self.bad_since = None
            if self.clean_since is None:
                self.clean_since = now
            if self.state == "recovery" and now - self.clean_since >= self.hold_s:
                self.state = "stable"
        else:
            self.clean_since = None
            if self.bad_since is None:
                self.bad_since = now
            if now - self.bad_since >= self.hold_s:
                self.state = "recovery"
        return self.state
