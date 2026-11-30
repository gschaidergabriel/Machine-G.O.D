#!/usr/bin/env python3
"""Acceptance tests for mgd_eea.py: the endogenous (event-driven) layer of the FRANKENSTEIN EEA v1.0 next to the daemon's periodic ticks (user order 2026-12-01:
Machine God keeps its ticks IN ADDITION). Default mode is SHADOW: it measures and records what it would ignite, it changes nothing. Mode HYBRID lets an ignition
fire one extra idle reflection on top of the ticks. Functional design only."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea as E
import test_mgd_cdaemon as T


def mk(mode="shadow", **kw):
    d, posts, calls, clock = T.mk(**kw)
    e = E.EEA(d, os.path.join(tempfile.mkdtemp(), "eea.db"), mode=mode)
    return e, d, posts, calls, clock


def drive(e, d, clock, n, pe=0.0, dt=5.0, load=None):
    out = []
    for i in range(n):
        clock.t += dt
        d.pred_err = pe(i) if callable(pe) else pe
        if load is not None:
            d.body = dict(d.body, load=load, cpu=load)
        out.append(e.step())
    return out


def test_shadow_mode_never_acts():
    e, d, posts, calls, clock = mk()
    dec = drive(e, d, clock, 60, pe=lambda i: 0.0 if i < 20 else 0.8)
    assert any(x["ignite"] for x in dec), "a rising prediction error must cross the threshold without any external prompt"
    assert calls == [] and posts == [] and d.llm_calls == 0, (len(calls), len(posts))
    assert e.metrics()["mode"] == "shadow" and e.metrics()["would_ignite"] >= 1 and e.metrics()["extra_reflections"] == 0


def test_ticks_stay_untouched_and_run_alongside():
    e, d, posts, calls, clock = mk()
    clock.t += 31
    fired = d.tick()                                                    # the periodic loops fire exactly as before
    assert "workspace" in fired and "idle" in fired
    drive(e, d, clock, 10, pe=0.5)
    clock.t += 31
    assert "idle" in d.tick()


def test_hybrid_ignition_adds_one_extra_reflection_on_top_of_ticks_and_respects_the_refractory_period():
    e, d, posts, calls, clock = mk(mode="hybrid")
    dec = drive(e, d, clock, 60, pe=lambda i: 0.0 if i < 20 else 0.8)
    n = sum(1 for x in dec if x["ignite"])
    assert n >= 1 and e.metrics()["extra_reflections"] == n
    times = [x["ts"] for x in dec if x["ignite"]]
    assert all(b - a >= e.gate.refractory_s for a, b in zip(times, times[1:]))


def test_watchdog_conditions_never_ignite():
    e, d, posts, calls, clock = mk(mode="hybrid")
    dec = drive(e, d, clock, 40, pe=0.0, load=0.97)                     # only resource pressure (a watchdog event), nothing cognitive
    assert not any(x["ignite"] for x in dec)
    assert e.metrics()["watchdog_thoughts"] == 0 and d.llm_calls == 0


def test_every_decision_event_and_frame_is_logged_append_only_and_replays_deterministically():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 50, pe=lambda i: 0.0 if i < 10 else 0.6)
    s = e.store
    assert len(s.rows("ignition_decisions")) == 50 and len(s.rows("state_frames")) == 50 and len(s.rows("emergence_measurements")) == 50
    assert s.rows("ignition_decisions")[-1]["body"]["mode"] == "shadow"
    assert e.replay_ok() is True


def test_unstable_state_suspends_ignition():
    e, d, posts, calls, clock = mk(mode="hybrid")
    drive(e, d, clock, 5, pe=0.0)
    e.stab.state = "recovery"
    dec = drive(e, d, clock, 5, pe=0.9)                                  # 25 s < hold_s: still in the recovery regime
    assert not any(x["ignite"] for x in dec) and all("unstable" in x["reasons"] for x in dec)


def test_metrics_expose_the_spec_measurements():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 12, pe=0.3)
    m = e.metrics()
    for k in ("q", "H", "H_rate", "P_info", "P_affect", "risk", "stability", "queue_len", "would_ignite", "extra_reflections", "watchdog_thoughts", "mode", "decisions", "replay_ok"):
        assert k in m, k
    assert 0.0 <= m["H"] <= 1.0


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
