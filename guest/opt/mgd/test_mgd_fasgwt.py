#!/usr/bin/env python3
"""Acceptance checks for mgd_fasgwt.py (FAS-GWT as second, shadow-only GWT). pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, same format as the other test_mgd_*.py)."""
import json, os, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_fasgwt as F
import mgd_gwt_router as R


def mk(d, **kw):
    return F.FasGwt(d, clock=lambda: 1000.0, **kw)


def test_every_router_kind_maps_to_a_real_concept():
    for kind in R.KINDS:
        for val, sev in (("rot", 0.9), ("gruen", 0.0), (None, 0.5)):
            c = F.concept_of(kind, val, sev)
            assert c in F.CONCEPTS, (kind, c)
    assert F.concept_of("", None, 0, "sig:acc.conflict:x") == "conflict" and F.concept_of("", None, 0, "rl2:42") == "recall" and F.concept_of("nope.kind") is None


def test_strong_alarm_ignites_a_delayed_broadcast_and_it_names_the_signal():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        r = f.signal("amygdala.alarm", "hit", severity=0.95, value="rot", sig=0.9, t=1000.0)
        assert r["observed"] and r["concept"] == "failure", r
        early = f.cycle(now=1000.5)
        assert early["broadcasts"] == [], "ignition must wait for the integrator (tau 3 s)"
        late = f.cycle(now=1010.0)
        b = late["broadcasts"][0]
        assert b["concept"] == "failure" and "sig:amygdala.alarm:hit" in b["signals"] and 0.5 < b["delay_s"] < 5, b
        assert not late["injected"] and late["line"] == "", "shadow injects nothing"


def test_repeated_quiet_signals_are_habituated():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        t = 1000.0
        for i in range(40):
            f.signal("retina.percept", "same", severity=0.1, value="v", sig=0.3, t=t)
            t += 6
        n = len(f.cycle(now=t)["broadcasts"])
        assert f.counts["broadcast"] <= 2 and f.counts["observed"] >= 39, (f.counts, n)


def test_world_is_real_not_demo_state():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        assert f.status()["world"]["status"] == "unknown" and f.status()["world"]["synthetic"] is False
        f.signal("immune.unit_down", "mgd-gui", severity=0.9, value="rot", sig=0.8, t=1000.0)
        assert f.status()["world"]["status"] == "fail" and f.status()["world"]["failing"] == ["immune.unit_down|mgd-gui"]
        f.signal("immune.unit_down", "mgd-gui", severity=0.0, value="gruen", sig=0.4, t=1050.0)
        assert f.status()["world"]["status"] == "pass"
        st = f.ws._get()["state"]
        assert st["test"]["id"] != "test-17" and st["revision"].startswith("w-") and st["test"]["status"] == "pass", st


def test_failure_wire_needs_a_failing_world_and_recovery_needs_a_new_revision():
    from fas import run, packet
    st = {"revision": "w-1", "verified": ["w-0"], "test": {"id": "t1", "revision": "w-1", "status": "pass"}, "heard": None, "memory": {}, "failures": [], "outbox": []}
    same = run(packet(F.wire_for("failure")), st, allow=F.ALL_CAPS)["state"] == st
    assert same, "RECORD_FAILURE must not change a passing world"
    st2 = dict(st, test=dict(st["test"], status="fail"))
    assert run(packet(F.wire_for("failure")), st2, allow=F.ALL_CAPS)["state"] != st2
    assert run(packet(F.wire_for("recovery")), st, allow=F.ALL_CAPS)["state"]["verified"][-1] == "w-1"
    st3 = dict(st, verified=["w-1"])
    assert run(packet(F.wire_for("recovery")), st3, allow=F.ALL_CAPS)["state"] == st3


def test_deterministic_receipts_for_equal_input():
    seq = [("immune.unit_down", "a", "rot", .9, 1000.0), ("acc.conflict", "c", "x", .6, 1010.0), ("retina.percept", "r", "y", .2, 1020.0), ("amygdala.alarm", "z", "rot", .95, 1040.0)]
    outs = []
    for _ in range(2):
        with tempfile.TemporaryDirectory() as d:
            f = mk(d)
            for k, key, v, s, t in seq:
                f.signal(k, key, severity=s, value=v, sig=s, t=t)
                f.cycle(now=t + 6)
            outs.append([(r["kind"], r["id"]) for r in f.ws.receipts()])
    assert outs[0] == outs[1] and len(outs[0]) > 4


def test_off_mode_and_no_active_mode():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d, mode="off")
        assert f.signal("amygdala.alarm", "x", severity=0.9, value="rot")["reason"] == "off" and f.cycle()["broadcasts"] == []
        os.environ["MGD_FASGWT_MODE"] = "active"
        try:
            assert F.FasGwt(d).mode() == "shadow", "there is no active mode in this module"
        finally:
            del os.environ["MGD_FASGWT_MODE"]


def test_bad_input_never_raises_and_is_counted():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        for args in (("nope.kind", "x"), ("epq.mood", "x", "", float("nan"), "v"), ("retina.percept", "k" * 500, "", 0.5, None), ("acc.conflict", "", "", "abc")):
            f.signal(*args, sig=0.5, t=1000.0)
        assert f.cycle(now=1100.0)["mode"] == "shadow"
        s = f.status()
        assert s["counts"]["signals"] + s["counts"]["errors"] >= 4 and s["authority"] == "none"


def test_restart_keeps_state_and_rotation_works():
    with tempfile.TemporaryDirectory() as d:
        old = F.MAX_EVENTS
        F.MAX_EVENTS = 200
        try:
            f = F.FasGwt(d, clock=lambda: 2000.0)
            t = 2000.0
            for i in range(30):
                f.signal("amygdala.alarm" if i % 2 else "acc.conflict", "k%d" % i, severity=0.9, value="rot" if i % 2 else "x", sig=0.9, t=t)
                f.cycle(now=t + 6)
                t += 8
            assert f.counts["rotations"] >= 1 and f.counts["errors"] == 0, f.counts
            t_before = f.last_t
            f.close()
            g = F.FasGwt(d, clock=lambda: 2000.0)
            assert g.last_t >= t_before - 1e-6 and g.signal("retina.percept", "n", severity=0.5, sig=0.5, t=t + 10)["observed"]
            assert len([x for x in os.listdir(d) if x.startswith("ws-")]) <= 2
        finally:
            F.MAX_EVENTS = old


def test_only_writes_inside_its_state_dir_and_only_stdlib():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other:
        os.chdir(other)
        f = mk(d)
        f.signal("amygdala.alarm", "x", severity=0.9, value="rot", sig=0.9, t=1000.0)
        f.cycle(now=1010.0)
        assert os.listdir(other) == [] and any(x.startswith("ws.sqlite") for x in os.listdir(d))
    import re
    src = open(os.path.join(HERE, "mgd_fasgwt.py")).read()
    mods = set(re.findall(r"^(?:import|from) ([a-z_]+)", src, re.M))
    assert mods <= {"hashlib", "json", "math", "os", "sqlite3", "sys", "threading", "time", "collections", "tempfile", "fas"}, mods


def test_latency_budget():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        us, t = [], 1000.0
        for i in range(300):
            r = f.signal(["retina.percept", "acc.conflict", "epq.mood", "okulus.urteil"][i % 4], "k%d" % (i % 9), severity=(i % 7) / 7, value="v%d" % i, sig=0.5, t=t)
            us.append(r["us"])
            t += 2
            f.cycle(now=t)
        us.sort()
        assert us[int(len(us) * 0.99)] < 50000, us[-5:]


def test_a_batch_is_one_observation_and_names_the_strongest_signal():
    with tempfile.TemporaryDirectory() as d:
        f = mk(d)
        items = [dict(kind="turn.cand", key="a%d" % i, id_="t0:a%d" % i, concept="evidence", sig=0.2 + 0.05 * i) for i in range(10)] + [dict(kind="turn.cand", key="o", id_="t0:o", concept="observation", sig=0.1)]
        r = f.signal_batch(items, t=1000.0)
        assert r["observed"] and f.counts["observed"] == 1 and f.counts["signals"] == 11
        b = f.cycle(now=1010.0)["broadcasts"]
        assert b and b[0]["concept"] == "evidence" and b[0]["signals"][0] == "t0:a9", b


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
