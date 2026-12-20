#!/usr/bin/env python3
"""Tests for mgd_grf_counterfactual (self-simulation on a state copy). Prints {name: [PASS|FAIL, msg]}, exit 1 on any FAIL. Stdlib only."""
import copy, json, os, sqlite3, sys, tempfile, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_grf as GRF  # noqa: E402
import mgd_grf_counterfactual as CF  # noqa: E402
import mgd_grf_broadcast as B  # noqa: E402

T0 = 1797280000.0


def _db(path):
    c = sqlite3.connect(path)
    c.execute("create table f3_grid_v2_log (ts real, legacy_winner text, v2_winner text, abstain integer, max_score real, thresh real)")
    c.execute("create table aktion_log (ts real, ev text, tool text, ok integer, inp text)")
    for i in range(400):   # varied synthetic history over ~33 h
        ts = T0 - 300 * i
        c.execute("insert into f3_grid_v2_log values (?,?,?,?,?,?)", (ts, "ab"[i % 2], "ab"[(i // 3) % 2], i % 5 == 0, 0.5 + (i % 7) / 10, 0.5))
        c.execute("insert into aktion_log values (?,?,?,?,?)", (ts, ["UserPromptSubmit", "PostToolUse"][i % 2], "t%d" % (i % 4), i % 3 != 0, "x" * (10 + i % 40)))
    c.commit()
    return c


def _state(c):
    os.environ["MGD_GRF_OPINION"] = os.environ["MGD_GRF_INTEREST"] = "off"
    g = GRF.GRF()
    for k in range(12):
        g.step(c, t=T0 - 3600 * (12 - k), act=False)
    return copy.deepcopy(g.snapshot())


D = tempfile.mkdtemp()
C = _db(os.path.join(D, "brain.db"))
P = _state(C)


def test_empty_perturbation_changes_nothing():
    r = CF.simulate(P, C, {}, t=T0)
    assert r["changed"] == [], r["changed"]
    assert all(abs(v) < 1e-9 for v in r["delta"]["z_self"]) and abs(r["delta"]["F"]) < 1e-9


def test_regime_change_moves_meta_or_agenda():
    base = CF.simulate(P, C, {}, t=T0)["baseline"]["regime"]
    other = "turbulent" if base != "turbulent" else "steady"
    r = CF.simulate(P, C, {"regime": other}, t=T0)
    assert r["counterfactual"]["regime"] == other
    assert r["changed"], r   # regime at least; meta bins are per regime
    assert any(x.startswith("regime") for x in r["changed"])


def test_feature_shock_moves_the_self_model():
    r = CF.simulate(P, C, {"features": {"act_ok": 0.0, "act_n": 0.0}}, t=T0)
    assert any(abs(v) > 1e-6 for v in r["delta"]["z_self"]), r["delta"]


def test_unknown_feature_is_refused():
    try:
        CF.simulate(P, C, {"features": {"no_such_feature": 1.0}}, t=T0)
    except ValueError:
        return
    raise AssertionError("no ValueError")


def test_real_state_file_is_untouched():
    sd = os.path.join(D, "state")
    os.makedirs(sd)
    GRF.save_state(sd, P)
    f = os.path.join(sd, "grf_state.json")
    before = (open(f, "rb").read(), os.stat(f).st_mtime_ns)
    payload, _ = GRF.load_state(sd)
    CF.simulate(payload, C, {"regime": "turbulent"}, t=T0)
    CF.standard_sweep(payload, C, t=T0)
    assert (open(f, "rb").read(), os.stat(f).st_mtime_ns) == before


def test_payload_is_not_mutated():
    p = copy.deepcopy(P)
    CF.simulate(p, C, {"features": {"act_ok": 0.2}}, t=T0)
    assert json.dumps(p, sort_keys=True) == json.dumps(P, sort_keys=True)


def test_sweep_gives_one_to_six_labelled_lines():
    s = CF.standard_sweep(P, C, t=T0)
    assert 1 <= len(s) <= 6, s
    assert all(x.startswith("if ") and len(x) <= 200 for x in s), s
    assert any("act_ok=0.5" in x for x in s), s


def test_broadcast_shows_the_sweep():
    rec = {"last": {"ts": T0, "parts": {"narrative": {"regime": "steady", "text": "regime steady"},
                                         "counterfactual": {"sweep": ["if regime=turbulent: confidence 0.700->0.500"]}}}}
    line = B.self_line(rec, os.path.join(D, "prev.json"))
    assert "what-if (simulated by my own organ code on a copy): if regime=turbulent" in line, line


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
            rc = 1
    print(json.dumps(res, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
