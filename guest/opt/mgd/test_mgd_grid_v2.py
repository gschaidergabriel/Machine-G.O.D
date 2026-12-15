#!/usr/bin/env python3
"""Acceptance checks for mgd_grid_v2.py (GRIDv2x draft, Paket B). Golden vectors come from gridv2/engines.py (bench reference). pytest or standalone
(prints {check: [PASS|FAIL, detail]} JSON). No model, no network, no subprocess. Rust parity runs only if libgridv2rs.so is found (else PASS with detail 'skipped')."""
import json, os, random, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_grid_v2 as G

CELLS = G.CELLS


def golden():
    return json.load(open(os.path.join(HERE, "mgd_grid_v2_golden.json")))


def noise_stream(seed, n, sig=0.02):
    rng = random.Random(seed)
    lvl = [rng.uniform(0.15, 0.7) for _ in range(10)]
    return [{CELLS[i]: min(1.0, max(0.0, lvl[i] + rng.gauss(0, sig))) for i in range(10)} for _ in range(n)], lvl


def test_golden_vectors_python():
    g = golden()
    e = G.GridV2X(backend="python")
    for t, x in enumerate(g["xs"]):
        o = e.step(None if x is None else {CELLS[i]: x[i] for i in range(10)})
        w = CELLS.index(o["winner"]) if o["winner"] else -1
        assert w == g["w"][t], (t, w, g["w"][t])
        if x is not None and e.s["init"] and t > 1:
            assert o["max_score"] == g["max"][t], (t, o["max_score"], g["max"][t])
    assert e.thresh == g["th"]


def test_rust_matches_python_bit_exact():
    if G.rust_lib() is None:
        return "skipped: libgridv2rs.so not found"
    g = golden()
    p, r = G.GridV2X(backend="python"), G.GridV2X(backend="rust")
    assert r.backend == "rust"
    rng = random.Random(7)
    for t in range(3000):
        if t < len(g["xs"]):
            x = g["xs"][t]
        else:
            x = None if rng.random() < 0.02 else [min(1.0, max(0.0, 0.3 + rng.gauss(0, 0.03) + (0.4 if rng.random() < 0.02 else 0))) for _ in range(10)]
        sig = None if x is None else {CELLS[i]: x[i] for i in range(10)}
        a, b = p.step(sig), r.step(sig)
        assert a["winner"] == b["winner"] and a["max_score"] == b["max_score"] and a["thresh"] == b["thresh"], (t, a["winner"], b["winner"])
    ja, jb = p.to_json(), r.to_json()
    assert ja == jb, "state differs"


def test_state_roundtrip_continues_identically():
    xs, _ = noise_stream(3, 300)
    a = G.GridV2X(backend="python")
    b = G.GridV2X(backend="python")
    for x in xs[:150]:
        a.step(x); b.step(x)
    b = G.GridV2X.from_json(json.loads(json.dumps(b.to_json())))
    for x in xs[150:]:
        oa, ob = a.step(x), b.step(x)
        assert oa["winner"] == ob["winner"] and oa["max_score"] == ob["max_score"]
    assert a.to_json()["cells"] == b.to_json()["cells"]


def test_rust_state_roundtrip():
    if G.rust_lib() is None:
        return "skipped: libgridv2rs.so not found"
    xs, _ = noise_stream(5, 200)
    r = G.GridV2X(backend="rust")
    for x in xs[:100]:
        r.step(x)
    st = r.to_json()
    p = G.GridV2X.from_json(st, backend="python")
    q = G.GridV2X.from_json(st, backend="rust")
    for x in xs[100:]:
        a, b = p.step(x), q.step(x)
        assert a["winner"] == b["winner"] and a["max_score"] == b["max_score"]


def test_old_v2_state_is_accepted():
    old = {"init": True, "base": {c: 0.1 for c in CELLS}, "sigma": {c: 0.01 for c in CELLS}, "cells": {c: 0.0 for c in CELLS},
           "recency": {c: 0.0 for c in CELLS}, "steps": 500}
    e = G.GridV2X.from_json(old)
    o = e.step({"G6": 1.0, "G10": 0.01})
    assert o["observed"] and o["winner"] == "G6", o["winner"]


def test_cold_start_first_step_abstains_and_nil_tick_abstains():
    e = G.GridV2X()
    assert e.step({"G6": 1.0})["abstain"] is True
    o = e.step(None)
    assert o["abstain"] and not o["observed"] and o["winner"] == ""


def test_pure_noise_is_quiet():
    xs, _ = noise_stream(11, 3000, 0.03)
    e = G.GridV2X()
    n = sum(1 for x in xs if e.step(x)["winner"])
    assert n <= 3, n


def test_detects_up_and_down_changes_on_the_right_cell():
    for cell, delta in (("G2", 0.35), ("G9", -0.35), ("G6", 1.0)):
        xs, lvl = noise_stream(21, 200, 0.01)
        if cell == "G9":
            lvl[8] = max(lvl[8], 0.5)
        e = G.GridV2X()
        for x in xs[:120]:
            e.step(x)
        hit = ""
        for k in range(3):
            x = dict(xs[120 + k]); i = CELLS.index(cell)
            x[cell] = min(1.0, max(0.0, xs[120 + k][cell] + delta))
            w = e.step(x)["winner"]
            hit = hit or w
        assert hit == cell, (cell, hit)


def test_sub_material_blip_in_a_quiet_cell_abstains():
    e = G.GridV2X()
    for _ in range(80):
        e.step({"G10": 0.004, "G6": 0.0})
    o = e.step({"G10": 0.004 + 0.045, "G6": 0.0})
    assert o["winner"] == "", o


def test_rejects_bad_input():
    e = G.GridV2X()
    for bad in ({"G11": 1.0}, [1, 2, 3]):
        try:
            e.step(bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % (bad,))


def test_unknown_config_key_rejected():
    try:
        G.GridV2X(nope=1)
    except ValueError:
        return
    raise AssertionError("accepted unknown key")


def _pulse(var, pattern):
    e = G.GridV2X(backend="python", variant=var)
    for _ in range(60):
        e.step({"G10": 0.004})
    return [e.step({"G6": float(g), "G10": 0.004})["winner"] or "-" for g in pattern]


def test_v2xd_pulse_end_alarms_once():
    """GRIDV2b: Puls (G6 1,1) und Rueckgang (0,0): v2x alarmiert 4x (Doppelalarm am Pulsende), v2xd 3x (Onset, Wiederholung, Rueckgang)."""
    a, b = _pulse("v2x", (1, 1, 0, 0, 0, 0)), _pulse("v2xd", (1, 1, 0, 0, 0, 0))
    assert a == ["G6", "G6", "G6", "G6", "-", "-"], a
    assert b == ["G6", "G6", "G6", "-", "-", "-"], b


def test_v2xd_golden_and_rust_parity():
    g = golden()["v2xd"]
    e = G.GridV2X(backend="python", variant="v2xd")
    xs = golden()["xs"]
    for t, x in enumerate(xs):
        o = e.step(None if x is None else {CELLS[i]: x[i] for i in range(10)})
        assert (CELLS.index(o["winner"]) if o["winner"] else -1) == g["w"][t], t
    lib = G.rust_lib()
    if lib is None or getattr(lib, "_slen", 84) < 104:
        return "rust skipped: library missing or old (state length < 104)"
    p, r = G.GridV2X(backend="python", variant="v2xd"), G.GridV2X(backend="rust", variant="v2xd")
    rng = random.Random(9)
    for t in range(4000):
        x = {c: (1.0 if (c == "G6" and rng.random() < 0.3) else 0.004 + 0.02 * rng.random() * (c == "G10")) for c in ("G6", "G10")}
        a, b = p.step(x), r.step(x)
        assert a["winner"] == b["winner"] and a["max_score"] == b["max_score"], t
    assert p.to_json() == r.to_json()


def test_v2x_state_without_pulse_fields_is_accepted():
    e = G.GridV2X(backend="python")
    for _ in range(50):
        e.step({"G10": 0.004})
    st = e.to_json()
    st.pop("pb"); st.pop("age")
    f = G.GridV2X.from_json(st, variant="v2xd")
    assert f.step({"G6": 1.0, "G10": 0.004})["winner"] == "G6"


def _pulse_stream(seed, n, jit):
    rng = random.Random(seed)
    xs, ts, t = [], [], 0.0
    on = {}
    for k in range(n):
        if k % 40 == 20:
            on = {"G6": rng.randint(2, 8) + k}
        t += 180.0 * (1 + rng.uniform(-jit, jit))
        v = {"G10": 0.004 + rng.gauss(0, 0.001)}
        if on.get("G6", -1) > k:
            v["G6"] = 1.0
        xs.append({c: min(1.0, max(0.0, y)) for c, y in v.items()})
        ts.append(t)
    return xs, ts


def test_ret_time_s_option_python_parity_and_default_untouched():
    """GRIDV2c: zeitbasiertes Rueckkehrfenster. (a) ohne t == v2xd (Schritte), (b) Standard-v2x/v2xd bitgenau unbeeinflusst von t, (c) Python-Modul == gridv2/engines.py v2xd_t."""
    xs, ts = _pulse_stream(5, 600, 0.5)
    a, b = G.GridV2X(variant="v2xd", backend="python"), G.GridV2X(variant="v2xd_t", backend="python")
    c = G.GridV2X(variant="v2xd", backend="python")
    for x, t in zip(xs, ts):
        oa, ob, oc = a.step(x), b.step(x), c.step(x, t)
        assert oa == ob and oa == oc  # b ohne t -> Schrittfenster; c: v2xd ignoriert t
    jb = b.to_json()
    assert "tpb" in jb and "tpb" not in a.to_json()
    jb.pop("tpb")
    assert a.to_json() == jb
    sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "gridv2"))
    try:
        import engines
    except Exception:
        return "engines.py parity skipped"
    for jit in (0.0, 0.5):
        xs, ts = _pulse_stream(9, 800, jit)
        m, e = G.GridV2X(variant="v2xd_t", backend="python"), engines.make("v2xd_t")
        diff = 0
        for x, t in zip(xs, ts):
            o = m.step(x, t)
            w = e.step([x.get(cc, 0.0) for cc in CELLS], t)
            assert (CELLS.index(o["winner"]) if o["winner"] else -1) == w
            diff += w >= 0
        assert diff > 0
    st = m.to_json()
    assert "tpb" in st
    f = G.GridV2X.from_json(json.loads(json.dumps(st)), variant="v2xd_t")
    assert f.s["tpb"] == m.s["tpb"]


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            d = fn()
            res[name[5:]] = ["PASS", d or ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
