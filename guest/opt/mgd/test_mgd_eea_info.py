#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_info.py: separate measurement channels of the EEA spec 11.5 / paper section 7: transfer entropy, PID synergy (Williams-Beer I_min),
effective information and causal emergence, mixed finite differences, permutation null model. Discrete data, bits, stdlib only. Diagnostics only: high values are never 'verified emergence'."""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_info as I


def bits(n, seed=1):
    r = random.Random(seed)
    return [r.randint(0, 1) for _ in range(n)]


def test_transfer_entropy_detects_direction():
    x = bits(4000)
    y = [0] + x[:-1]                                                    # y_{t+1} = x_t
    assert abs(I.transfer_entropy(x, y) - 1.0) < 0.05
    assert I.transfer_entropy(y, x) < 0.05
    assert I.transfer_entropy(bits(4000, 2), bits(4000, 3)) < 0.05


def test_conditional_transfer_entropy_removes_a_common_driver():
    x = bits(4000)
    y = [0] + x[:-1]
    z = x[:]                                                            # z carries the same information as x
    assert I.transfer_entropy(x, y, z) < 0.05


def test_pid_xor_is_pure_synergy_copy_is_redundancy_unique_is_unique():
    a, b = bits(4000, 4), bits(4000, 5)
    p = I.pid(a, b, [u ^ v for u, v in zip(a, b)])
    assert abs(p["synergy"] - 1.0) < 0.05 and p["redundancy"] < 0.05 and p["unique1"] < 0.05 and p["unique2"] < 0.05
    c = bits(4000, 6)
    q = I.pid(c, c[:], c[:])
    assert abs(q["redundancy"] - 1.0) < 0.05 and q["synergy"] < 0.05
    r = I.pid(a, b, a[:])
    assert abs(r["unique1"] - 1.0) < 0.05 and r["synergy"] < 0.05 and r["redundancy"] < 0.05


def test_pid_parts_sum_to_total_information():
    a, b = bits(3000, 7), bits(3000, 8)
    y = [(u & v) for u, v in zip(a, b)]
    p = I.pid(a, b, y)
    assert abs(p["redundancy"] + p["unique1"] + p["unique2"] + p["synergy"] - I.mutual_info(list(zip(a, b)), y)) < 1e-9


def test_effective_information_and_causal_emergence_hoel_example():
    T = [[1 / 3, 1 / 3, 1 / 3, 0], [1 / 3, 1 / 3, 1 / 3, 0], [1 / 3, 1 / 3, 1 / 3, 0], [0, 0, 0, 1]]
    assert abs(I.effective_information(T) - 0.8112781244591328) < 1e-9
    assert abs(I.effective_information([[1, 0], [0, 1]]) - 1.0) < 1e-12
    ce = I.causal_emergence(T, [[0, 1, 2], [3]])
    assert abs(ce["ei_macro"] - 1.0) < 1e-9 and abs(ce["delta_ei"] - 0.1887218755408672) < 1e-9


def test_mixed_difference_zero_for_separable_and_second_derivative_for_product():
    assert abs(I.mixed_difference(lambda v: v[0] ** 2 + 3 * v[1], [0.5, 0.5], 0, 1, 0.01)) < 1e-9
    assert abs(I.mixed_difference(lambda v: v[0] * v[1], [0.5, 0.5], 0, 1, 0.01) - 1.0) < 1e-6


def test_permutation_null_model_reports_estimate_ci_and_p_value():
    x = bits(1500)
    y = [0] + x[:-1]
    r = I.with_null(lambda a, b: I.transfer_entropy(a, b), (x, y), n_perm=60, seed=3)
    assert set(r) >= {"estimate", "null_mean", "null_p95", "p_value", "n", "n_perm", "estimator"} and r["estimate"] > 0.9 and r["p_value"] < 0.05 and r["null_p95"] < 0.2 and r["n"] == 1500
    r2 = I.with_null(lambda a, b: I.transfer_entropy(a, b), (bits(1500, 9), bits(1500, 10)), n_perm=60, seed=3)
    assert r2["p_value"] > 0.05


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
