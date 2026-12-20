#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_math.py: pure math of the FRANKENSTEIN EEA v1.0 spec (Frankenstein_EEA_Forschungspaper.pdf, sections 7-9, 11).
Stdlib only, no I/O. Functional design only: nothing here claims experience."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_math as M


def test_softmax_sums_to_one_and_is_stable():
    w = M.softmax([1000.0, 1001.0, 999.0])
    assert abs(sum(w) - 1) < 1e-12 and w[1] > w[0] > w[2] and all(0 <= x <= 1 for x in w)
    assert M.softmax([]) == []


def test_affect_weights_follow_w_i_softmax_q_plus_mu_x():
    w = M.affect_weights([0.0, 0.0], [[1.0, 0.0], [0.0, 1.0]], [2.0, 0.0])
    assert abs(sum(w) - 1) < 1e-12 and w[0] > w[1]
    assert abs(w[0] - math.exp(2) / (math.exp(2) + 1)) < 1e-9


def test_ct_decay_preserves_time_constants():
    assert abs(M.ct_decay(1.0, 0.85, 60.0, 60.0) - 0.85) < 1e-12        # one original cycle = the original factor
    assert M.ct_decay(2.0, 0.9, 10.0, 0.0) == 2.0
    a = M.ct_decay(M.ct_decay(1.0, 0.97, 120.0, 30.0), 0.97, 120.0, 90.0)
    assert abs(a - M.ct_decay(1.0, 0.97, 120.0, 120.0)) < 1e-12             # composition: dt1 + dt2


def test_entropy_norm_bounds_and_rate():
    assert abs(M.entropy_norm([0.25] * 4) - 1.0) < 1e-12
    assert M.entropy_norm([1.0, 0.0, 0.0]) == 0.0 and M.entropy_norm([1.0]) == 0.0 and M.entropy_norm([]) == 0.0
    assert 0 < M.entropy_norm([0.7, 0.2, 0.1]) < 1
    assert M.entropy_rate(0.2, 0.5, 10.0) == 0.03 or abs(M.entropy_rate(0.2, 0.5, 10.0) - 0.03) < 1e-12
    assert M.entropy_rate(0.2, 0.5, 0.0) == 0.0


def test_p_affect_is_euclidean_distance_to_last_broadcast():
    assert abs(M.p_affect([3.0, 4.0], [0.0, 0.0]) - 5.0) < 1e-12
    assert M.p_affect([1.0], [1.0]) == 0.0


def test_q_step_is_euler_of_q_dot_and_converges_to_f_over_gamma():
    q = M.q_step(1.0, 0.1, 0.5, 0.0, 0.0, 0.0, 0.0)
    assert abs(q - (1.0 + 0.1 * (-0.5))) < 1e-12
    q = 0.0
    for _ in range(4000):
        q = M.q_step(q, 0.05, 0.5, 1.0, 0.0, 0.0, 0.0)                  # f = 1.0 -> q* = 2.0
    assert abs(q - 2.0) < 1e-3
    assert M.q_step(0.0, 1.0, 5.0, 0.0, 0.0, 0.0, 0.0) == 0.0            # never negative


def test_novelty_only_counts_when_learnable():
    a = M.q_step(0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)                     # novel but not learnable (noise)
    b = M.q_step(0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0)
    assert a == 0.0 and b > 0.0


def test_time_to_cross_is_analytic():
    t = M.time_to_cross(0.0, 1.0, 0.5, 2.0)                             # q(t) = 4 (1 - e^-0.5t) -> 1 at t = -2 ln(0.75)
    assert abs(t - (-2 * math.log(0.75))) < 1e-9
    assert M.time_to_cross(1.5, 1.0, 0.5, 2.0) == 0.0                   # already above
    assert M.time_to_cross(0.0, 1.0, 0.5, 0.2) is None                  # fixed point 0.4 < theta: never crosses


def test_lyapunov_and_dissipation_bound():
    assert abs(M.lyapunov([2.0, 0.0], [0.0, 0.0], [1.0, 1.0]) - 4.0) < 1e-12
    assert M.vdot_ok(4.0, -2.0, 0.1, 0.0, 0.0)                          # -2 <= -0.4
    assert not M.vdot_ok(4.0, 0.5, 0.1, 0.0, 0.0)
    assert M.vdot_ok(4.0, 0.5, 0.1, 1.0, 1.0)                           # error term k|e|^2 may pay for growth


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
