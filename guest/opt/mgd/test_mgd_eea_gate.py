#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_gate.py: typed event scheduler, ignition gate, stability watchdog (EEA spec 8.3, 11.6, 11.9).
Gates are independent; watchdog events never produce cognitive proposals; abstention is a valid outcome."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_gate as G


class Clock:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): return self.t


def ev(types=("PREDICTION_ERROR",), src="internal"):
    return [{"type": t, "src": src} for t in types]


def gate(**kw):
    c = Clock()
    return G.IgnitionGate(clock=c, **kw), c


def ok(g, **kw):
    a = dict(q=2.0, events=ev(), expected_progress=0.5, risk_losses=[0.1, 0.2], resources_ok=True, depth=0, concurrent=0, tokens_used=0, stable=True)
    a.update(kw)
    return g.decide(**a)


def test_event_types_are_the_eight_from_the_spec():
    assert set(G.EVENT_TYPES) == {"AFFECT_CHANGED", "MEMORY_ACTIVATED", "MODEL_CONFLICT", "PREDICTION_ERROR", "HOMEOSTATIC_DEVIATION", "LEARNING_OPPORTUNITY", "WORKSPACE_REENTRY", "RESOURCE_CHANGED"}


def test_scheduler_queues_coalesces_and_suppresses_duplicates():
    c = Clock(); s = G.Scheduler(clock=c, max_queue=3, coalesce_s=5.0)
    assert s.push("PREDICTION_ERROR", {"key": "a"}) == "queued"
    assert s.push("PREDICTION_ERROR", {"key": "a"}) == "duplicate"
    assert s.push("PREDICTION_ERROR", {"key": "b"}) == "coalesced"
    assert len(s) == 1 and s.pop_all()[0]["count"] == 2
    c.t += 10
    assert s.push("PREDICTION_ERROR", {"key": "a"}) == "queued"           # outside the window it is a new event


def test_scheduler_queue_is_bounded_and_rejects_unknown_types():
    c = Clock(); s = G.Scheduler(clock=c, max_queue=2, coalesce_s=0.0)
    kinds = ["AFFECT_CHANGED", "MODEL_CONFLICT", "RESOURCE_CHANGED"]
    res = [s.push(k, {"key": k}) for k in kinds]
    assert res == ["queued", "queued", "dropped_full"] and len(s) == 2
    try:
        s.push("NOT_A_TYPE", {}); assert False
    except ValueError:
        pass


def test_ignites_when_every_gate_passes():
    g, _ = gate()
    d = ok(g)
    assert d["ignite"] is True and d["reasons"] == []


def test_threshold_and_hysteresis():
    g, c = gate(theta_on=1.0, theta_off=0.6, refractory_s=10)
    assert ok(g, q=0.9)["reasons"] == ["below_threshold"]
    assert ok(g, q=1.2)["ignite"]
    c.t += 20                                                           # refractory over, but q has not dropped below theta_off: still active
    d = ok(g, q=1.2)
    assert not d["ignite"] and "hysteresis_active" in d["reasons"]
    ok(g, q=0.5)                                                        # drops below theta_off: re-arms
    c.t += 1
    assert ok(g, q=1.2)["ignite"]


def test_refractory_period():
    g, c = gate(refractory_s=30)
    assert ok(g)["ignite"]
    ok(g, q=0.1)
    c.t += 5
    assert "refractory" in ok(g)["reasons"]
    c.t += 30
    assert ok(g)["ignite"]


def test_watchdog_events_never_ignite():
    g, _ = gate()
    d = ok(g, events=ev(("RESOURCE_CHANGED",), src="watchdog"))
    assert not d["ignite"] and "watchdog_only" in d["reasons"]
    assert ok(gate()[0], events=ev(("RESOURCE_CHANGED",), src="watchdog") + ev())["ignite"]       # a real internal event next to it is enough
    assert "no_event" in ok(gate()[0], events=[])["reasons"]


def test_independent_gates_each_block_and_all_reasons_are_reported():
    for kw, why in [(dict(expected_progress=0.0), "no_progress"), (dict(risk_losses=[0.0, 5.0]), "risk"), (dict(resources_ok=False), "resource"), (dict(depth=2), "depth"),
                    (dict(concurrent=1), "concurrency"), (dict(tokens_used=60000), "budget"), (dict(stable=False), "unstable")]:
        g, _ = gate(max_depth=2, max_concurrent=1, budget_tokens=60000, tau=1.0)
        d = ok(g, **kw)
        assert not d["ignite"] and why in d["reasons"], (kw, d)
    g, _ = gate()
    d = ok(g, expected_progress=-1.0, resources_ok=False)
    assert {"no_progress", "resource"} <= set(d["reasons"])


def test_stability_watchdog_enters_and_leaves_recovery():
    c = Clock(); s = G.Stability(eps=0.1, k=0.0, hold_s=10.0, clock=c)
    assert s.observe(v=4.0, vdot=-1.0, e2=0.0) == "stable"
    assert s.observe(v=4.0, vdot=1.0, e2=0.0) == "stable"               # violation, but not yet for hold_s
    c.t += 11
    assert s.observe(v=4.0, vdot=1.0, e2=0.0) == "recovery"
    c.t += 1
    assert s.observe(v=4.0, vdot=-1.0, e2=0.0) == "recovery"            # one clean sample is not enough
    c.t += 11
    assert s.observe(v=4.0, vdot=-1.0, e2=0.0) == "stable"


def main():
    import json, traceback
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn(); res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
