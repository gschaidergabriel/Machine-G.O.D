"""Contract tests for mgd_grf_mirror (Friston 2010 free-energy; Bishop 2006 PRML)."""
import json
import math
import random

import mgd_grf_mirror as M


def _rand_vec(dim, rng):
    return [rng.gauss(0, 1) for _ in range(dim)]


def test_kl_nonnegative_and_finite():
    m = M.Mirror(k=4, du=4, seed=1)
    rng = random.Random(42)
    for _ in range(100):
        u = _rand_vec(4, rng)
        z_self = _rand_vec(4, rng)
        z_var = [abs(rng.gauss(0.5, 0.2)) + 0.1 for _ in range(4)]
        out = m.step(u, z_self, z_var)
        assert out["kl"] >= 0.0
        assert math.isfinite(out["kl"])
        assert len(out["z_user"]) == 3
        assert len(out["z_self_given_user"]) == 4
        assert all(math.isfinite(v) for v in out["z_user"])
        assert all(math.isfinite(v) for v in out["z_self_given_user"])


def test_determinism_with_same_seed():
    m1 = M.Mirror(k=4, du=4, seed=7)
    m2 = M.Mirror(k=4, du=4, seed=7)
    rng = random.Random(99)
    for _ in range(20):
        u = _rand_vec(4, rng)
        z_self = _rand_vec(4, rng)
        z_var = [abs(rng.gauss(0.5, 0.2)) + 0.1 for _ in range(4)]
        o1 = m1.step(u, z_self, z_var)
        o2 = m2.step(u, z_self, z_var)
        assert o1 == o2


def test_ridge_regression_reduces_residual_variance():
    m = M.Mirror(k=4, du=4, seed=2)
    rng = random.Random(123)
    z_user_true = [0.5, -0.3, 0.8]
    w_true = [[0.6, -0.4, 0.2] for _ in range(4)]
    for _ in range(500):
        u = _rand_vec(4, rng)
        z_user = m._encode(u)
        z_self = [sum(w_true[i][j] * z_user[j] for j in range(3)) + 0.1 * rng.gauss(0, 1) for i in range(4)]
        z_var = [0.2] * 4
        m.step(u, z_self, z_var)
    for i in range(4):
        assert m._var_resid[i] < 0.15


def test_snapshot_roundtrip_is_json_and_exact():
    m = M.Mirror(k=4, du=4, seed=3)
    rng = random.Random(55)
    for _ in range(30):
        u = _rand_vec(4, rng)
        z_self = _rand_vec(4, rng)
        z_var = [abs(rng.gauss(0.5, 0.2)) + 0.1 for _ in range(4)]
        m.step(u, z_self, z_var)
    snap = json.loads(json.dumps(m.snapshot()))
    m2 = M.Mirror(k=4, du=4, seed=999)
    m2.restore(snap)
    u = _rand_vec(4, random.Random(77))
    z_self = _rand_vec(4, random.Random(77))
    z_var = [0.3] * 4
    o1 = m.step(u, z_self, z_var)
    o2 = m2.step(u, z_self, z_var)
    assert o1 == o2
    assert m._w == m2._w
    assert m._var_resid == m2._var_resid


def test_kl_zero_when_perfect_prediction_and_var_match():
    m = M.Mirror(k=2, du=3, seed=4)
    m._w = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    m._var_resid = [0.5, 0.5]
    m._resid_n = 100
    u = [1.0, 2.0, 3.0]
    z_user = m._encode(u)
    z_self = [z_user[0], z_user[1]]
    z_var = [0.5, 0.5]
    out = m.step(u, z_self, z_var)
    assert out["kl"] < 1e-2  # EMA variance: a perfect step shrinks var_resid 5 %, KL ~1.3e-3


def test_var_resid_floor():
    m = M.Mirror(k=2, du=3, seed=5)
    m._w = [[0.0] * 3 for _ in range(2)]
    m._var_resid = [1e-3, 1e-3]
    m._resid_n = 100
    u = _rand_vec(3, random.Random(1))
    z_self = [0.0, 0.0]
    z_var = [1.0, 1.0]
    out = m.step(u, z_self, z_var)
    assert all(v >= 1e-3 for v in m._var_resid)
    assert out["kl"] >= 0.0


def test_input_validation():
    m = M.Mirror(k=4, du=4, seed=6)
    u = [0.0] * 4
    z_self = [0.0] * 4
    z_var = [1.0] * 4
    m.step(u, z_self, z_var)
    try:
        m.step([0.0] * 3, z_self, z_var)
        assert False, "should raise"
    except ValueError:
        pass
    try:
        m.step(u, [0.0] * 3, z_var)
        assert False, "should raise"
    except ValueError:
        pass
    try:
        m.step(u, z_self, [1.0] * 3)
        assert False, "should raise"
    except ValueError:
        pass
