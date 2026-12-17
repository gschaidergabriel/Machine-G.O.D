#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_spsa.py: OFFLINE parameter optimisation of EEA spec 11.10 / paper section 9: SPSA with Rademacher perturbation,
trust region + box projection P_safe, objective J = a1 VGP + a2 S_task + a3 dEI - a4 C_compute - a5 R_repeat - a6 R_unstable, stability check, promotion only with a review and a receipt."""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_spsa as S
import mgd_eea_store as ST


def test_objective_is_the_weighted_sum_with_penalties():
    m = {"vgp": 1.0, "s_task": 0.5, "d_ei": 0.2, "compute": 0.3, "repeat": 0.1, "unstable": 0.0}
    a = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
    assert abs(S.objective(m, a) - (1.0 + 0.5 + 0.2 - 0.3 - 0.1 - 0.0)) < 1e-12


def test_rademacher_is_plus_minus_one_and_seeded():
    d = S.rademacher(50, random.Random(1))
    assert set(d) <= {-1.0, 1.0} and d == S.rademacher(50, random.Random(1)) and len(set(d)) == 2


def test_project_clips_to_box_and_trust_region():
    p = S.project([0.0, 0.0], [10.0, 0.0], trust=1.0, lo=[-5, -5], hi=[5, 5])
    assert abs(sum(v * v for v in p) ** 0.5 - 1.0) < 1e-12
    q = S.project([4.9, 0.0], [0.5, 0.0], trust=10.0, lo=[-5, -5], hi=[5, 5])
    assert q[0] == 5.0


def test_spsa_climbs_a_concave_objective_inside_the_trust_region():
    J = lambda th: -((th[0] - 1.0) ** 2 + (th[1] + 0.5) ** 2)
    th, rng, prev = [0.0, 0.0], random.Random(7), None
    for _ in range(400):
        new = S.spsa_step(J, th, delta=0.05, eta=0.2, rng=rng, trust=0.1, lo=[-3, -3], hi=[3, 3])
        assert sum((a - b) ** 2 for a, b in zip(new, th)) ** 0.5 <= 0.1 + 1e-12
        th = new
    assert abs(th[0] - 1.0) < 0.1 and abs(th[1] + 0.5) < 0.1


def test_stability_requires_spectral_radius_below_one():
    assert S.stable([[0.5, 0.1], [0.0, 0.4]]) is True
    assert S.stable([[1.2, 0.0], [0.0, 0.1]]) is False
    assert S.stable([[0.0, 2.0], [0.0, 0.0]]) is True                  # nilpotent: rho = 0 although the inf-norm is 2
    assert S.stable([[0.0, 1.5], [1.5, 0.0]]) is False


def test_promotion_needs_a_review_and_a_stable_jacobian_and_an_improvement():
    kw = dict(theta_before=[0.1], theta_after=[0.2], j_before=0.3, j_after=0.4, jacobian=[[0.5]])
    assert S.promote(**kw)["ok"] is False and S.promote(**kw)["why"] == "no_review"
    r = S.promote(reviewed_by="human", **kw)
    assert r["ok"] and ST.verify_receipt(r["receipt"]) and r["receipt"]["kind"] == "param_promotion"
    assert S.promote(reviewed_by="human", **dict(kw, jacobian=[[1.3]]))["why"] == "unstable"
    assert S.promote(reviewed_by="human", **dict(kw, j_after=0.2))["why"] == "no_improvement"


def test_never_touches_safety_parameters():
    th = {"gamma": 0.1, "theta_on": 1.0, "tau": 1.0, "max_depth": 2}
    assert S.tunable(th) == {"gamma": 0.1, "theta_on": 1.0}            # tau and depth limits are outside the optimizer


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
