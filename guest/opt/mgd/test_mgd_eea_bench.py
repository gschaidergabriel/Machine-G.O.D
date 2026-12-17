#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_bench.py: synthetic A-G experiment harness of EEA spec 11.11 (periodic / event / event+affect / full / shuffled affect / no reentry / matched random).
It checks the HARNESS (paired, seeded, matched budgets, confidence intervals, null results reported); it is not evidence that the architecture helps."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_bench as B


def test_conditions_and_seeded_determinism():
    assert B.CONDITIONS == ("A", "B", "C", "D", "E", "F", "G")
    r1 = B.run(n_trials=6, seed=7, steps=600); r2 = B.run(n_trials=6, seed=7, steps=600); r3 = B.run(n_trials=6, seed=8, steps=600)
    assert r1 == r2 and r1 != r3
    assert set(r1["scores"]) == set(B.CONDITIONS) and all(len(v) == 6 for v in r1["scores"].values())


def test_inference_budgets_are_matched():
    r = B.run(n_trials=5, seed=3, steps=600)
    n = r["ignitions"]
    for t in range(5):
        counts = {c: n[c][t] for c in B.CONDITIONS}
        assert max(counts.values()) <= r["budget"], counts
    assert all(n["G"][t] == n["D"][t] for t in range(5))                   # matched random ignition fires exactly as often as the full system


def test_compare_reports_ci_effect_size_and_nulls():
    r = B.run(n_trials=12, seed=11, steps=600)
    c = B.compare(r, "D", "A")
    assert set(c) >= {"mean_diff", "ci_low", "ci_high", "cohens_d", "n", "null"} and c["ci_low"] <= c["mean_diff"] <= c["ci_high"] and c["n"] == 12
    z = B.compare({"scores": {"X": [1.0, 2.0, 3.0], "Y": [1.0, 2.0, 3.0]}}, "X", "Y")
    assert z["mean_diff"] == 0.0 and z["null"] is True


def test_affect_intervention_has_a_measurable_effect():
    r = B.run(n_trials=20, seed=5, steps=900)
    assert B.compare(r, "C", "E")["mean_diff"] > 0                         # real affect signal beats the same signal shuffled (by construction of the synthetic world)
    assert all(0.0 <= x <= 1.0 for v in r["scores"].values() for x in v)


def test_report_lists_every_comparison_including_failed_hypotheses():
    r = B.run(n_trials=8, seed=2, steps=600)
    rep = B.report(r)
    for pair in ("B-A", "C-B", "D-C", "C-E", "D-F", "D-G"):
        assert pair in rep["comparisons"], pair
    assert "verdict" in rep["comparisons"]["D-G"] and rep["note"].lower().startswith("synthetic")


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
