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
    # the daemon's own cadence decides the next loops (since the stick cdaemon v3 an idle thought is followed by a pause);
    # the EEA must not change it: same loops as an identical run whose EEA saw no prediction error at all
    e2, d2, _, _, clock2 = mk()
    clock2.t += 31
    d2.tick()
    drive(e2, d2, clock2, 10, pe=0.0)
    clock2.t += 31
    assert d.tick() == d2.tick()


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


def test_replay_survives_a_restart_on_the_same_persistent_log():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 20, pe=lambda i: 0.0 if i < 5 else 0.6)        # q climbs above 0
    e2 = E.EEA(d, e.store.c.execute("PRAGMA database_list").fetchone()[2])   # GUI restart: new epoch, q starts at 0 again
    drive(e2, d, clock, 10, pe=0.6)
    assert len({r["epoch"] for r in e2.store.rows("state_frames")}) == 2
    assert e2.replay_ok() is True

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


def _infos(e):
    return [r["body"] for r in e.store.rows("emergence_measurements") if "info" in r["body"]]


def test_instrumentation_reports_te_pid_ei_with_null_models_and_sample_counts_as_diagnostics_only():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 100, pe=lambda i: 0.0 if (i // 7) % 2 == 0 else 0.4)
    ms = _infos(e)
    assert len(ms) >= 3, len(ms)
    i = ms[-1]["info"]
    assert i["diagnostic_only"] is True
    for k in ("te_mood_to_pe_given_load", "pid_synergy_mood_load_to_pe"):
        for f in ("estimate", "null_p95", "p_value", "n", "n_perm", "estimator"):
            assert f in i[k], (k, f)
    assert i["ei"]["n"] >= 29 and "delta_ei" in i["ei"] and i["ei"]["estimator"] == "plug-in"
    assert calls == [] and d.llm_calls == 0                               # measuring never calls a model nor changes the daemon


def test_no_measurement_before_enough_samples():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 19, pe=0.2)
    assert _infos(e) == []


def test_hyperposition_view_keeps_items_and_names_the_top_ones():
    e, d, posts, calls, clock = mk()
    for t in ("disk is nearly full", "disk cleanup done", "mood improved after the cleanup", "network was down"):
        d.memory.append({"text": t, "act": 1.0})
    drive(e, d, clock, 60, pe=lambda i: 0.0 if i < 20 else 0.4)
    h = [r["body"]["hyper"] for r in e.store.rows("emergence_measurements") if "hyper" in r["body"]][-1]
    assert h["items"] == 4 and len(h["top"]) == 3 and h["pair"]["score"] >= 0 and len(h["pair"]["refs"]) == 2


def test_hybrid_ignition_runs_through_the_six_grid_phases_and_logs_them():
    e, d, posts, calls, clock = mk(mode="hybrid")
    dec = drive(e, d, clock, 60, pe=lambda i: 0.0 if i < 20 else 0.8)
    n = sum(1 for x in dec if x["ignite"])
    s = e.store
    assert n >= 1 and len(s.rows("workspace_broadcasts")) == n and len(s.rows("organ_uptake")) == n and len(s.rows("reentry_edges")) == n, n
    assert e.last_grid["phases"] == ["proposal", "competition", "selection", "broadcast", "uptake", "reentry"] and e.last_grid["selected"].startswith("idle-")
    assert all(r["body"]["ok"] for r in s.rows("organ_uptake")) and e.metrics()["extra_reflections"] == n


def test_shadow_mode_broadcasts_nothing():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 60, pe=lambda i: 0.0 if i < 20 else 0.8)
    assert e.store.rows("workspace_broadcasts") == [] and e.store.rows("organ_uptake") == [] and e.store.rows("reentry_edges") == []


def test_replay_stays_exact_across_a_restart_of_the_layer():
    """measured 2026-12-11 in the live VM: replay_ok was False after the first reboot because the numeric replay folded ALL stored frames from q0 as one run, but every start of the layer begins a new epoch at q0"""
    path = os.path.join(tempfile.mkdtemp(), "eea.db")
    d1, p1, c1, clock1 = T.mk()
    e1 = E.EEA(d1, path, mode="shadow")
    drive(e1, d1, clock1, 30, pe=0.2)
    assert e1.replay_ok() is True
    d2, p2, c2, clock2 = T.mk()
    e2 = E.EEA(d2, path, mode="shadow")
    drive(e2, d2, clock2, 30, pe=0.2)
    rows = e2.store.rows("state_frames")
    assert len(rows) == 60 and len({r["epoch"] for r in rows}) == 2, (len(rows), {r["epoch"] for r in rows})
    assert e2.replay_ok() is True, "every epoch replays exactly from its own start"
    assert e2.metrics()["replay_ok"] is True


def test_replay_still_detects_a_frame_that_does_not_follow_from_its_inputs():
    e, d, posts, calls, clock = mk()
    drive(e, d, clock, 20, pe=0.2)
    rows = e.store.rows("state_frames")
    bad = [dict(r["body"]) for r in rows]
    bad[10]["q"] += 0.25
    import mgd_eea_store as S
    assert [round(q, 12) for q in S.replay_q(bad, E.PARAMS)] != [round(r["q"], 12) for r in bad], "the replay compares against the recorded q: a doctored value must not match"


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
