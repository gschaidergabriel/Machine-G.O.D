"""Tests for mgd_grf_valence.py - properties of the math, snapshot round-trip, determinism."""
import math
import sqlite3
import tempfile

import pytest

from mgd_grf_valence import Valence


def test_valence_init():
    v = Valence(k=4)
    assert v.k == 4
    assert v.feat_dim == 3 * 4 + 4  # 16
    assert len(v.weights) == 16
    assert v.tonic == 0.5
    assert v.r_avg == 0.0


def test_valence_step_first_call():
    v = Valence(k=4)
    z_self = [0.1, -0.2, 0.3, -0.4]
    z_world4 = [0.5, -0.5, 0.1, -0.1]
    z_goal = [0.2, -0.1, 0.4, -0.3]

    out = v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # First step: r=0, delta=0, V is initial value, tonic_da starts at 0.5
    assert out["r"] == 0.0
    assert out["delta"] == 0.0
    assert isinstance(out["V"], float)
    assert out["tonic_da"] == 0.5
    assert out["r_pred_prev"] == 0.0


def test_valence_step_reward_sign():
    """Free-energy decrease (F down) -> positive r; increase -> negative r."""
    v = Valence(k=4)
    z_self = [0.0] * 4
    z_world4 = [0.0] * 4
    z_goal = [0.0] * 4

    # First step establishes prev_F
    v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # F decreases -> r positive
    out = v.step(F=0.5, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out["r"] > 0

    # F increases -> r negative
    out = v.step(F=2.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out["r"] < 0


def test_valence_reward_clipping():
    """r clipped to [-1, 1]."""
    v = Valence(k=4)
    z_self = [0.0] * 4
    z_world4 = [0.0] * 4
    z_goal = [0.0] * 4

    v.step(F=0.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # Large F decrease -> r clipped at 1.0
    out = v.step(F=-10.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out["r"] == 1.0

    v.step(F=0.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # Large F increase -> r clipped at -1.0
    out = v.step(F=10.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out["r"] == -1.0


def test_valence_td_error():
    """TD error delta = r + gamma*V(t) - V(t-1)."""
    v = Valence(k=4, seed=123)
    z_self = [0.1, 0.2, 0.3, 0.4]
    z_world4 = [0.1, 0.2, 0.3, 0.4]
    z_goal = [0.5, 0.6, 0.7, 0.8]

    # First step
    out1 = v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    V_prev = out1["V"]

    # Second step with known r
    out2 = v.step(F=0.5, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    V_curr = out2["V"]
    r = out2["r"]

    expected_delta = r + 0.9 * V_curr - V_prev
    assert abs(out2["delta"] - expected_delta) < 1e-6


def test_valence_weights_update():
    """Weights change after TD update (not on first step)."""
    v = Valence(k=4, seed=42)
    z_self = [0.1, 0.2, 0.3, 0.4]
    z_world4 = [0.1, 0.2, 0.3, 0.4]
    z_goal = [0.5, 0.6, 0.7, 0.8]

    weights_before = list(v.weights)
    v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    weights_after_first = list(v.weights)

    # First step: no update (no prev_features)
    assert weights_before == weights_after_first

    # Second step: weights should update
    v.step(F=0.5, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    weights_after_second = list(v.weights)
    assert weights_after_second != weights_after_first


def test_valence_tonic_da_bounds():
    """tonic_da always in [0, 1]."""
    v = Valence(k=4)
    z_self = [0.0] * 4
    z_world4 = [0.0] * 4
    z_goal = [0.0] * 4

    for _ in range(100):
        v.step(F=v.rng.uniform(-10, 10), z_self=z_self, z_world4=z_world4, z_goal=z_goal)
        assert 0.0 <= v.tonic <= 1.0


def test_valence_tonic_da_responds_to_rewards():
    """Sustained positive r -> tonic_da increases; sustained negative r -> decreases."""
    v = Valence(k=4, seed=1)
    z_self = [0.0] * 4
    z_world4 = [0.0] * 4
    z_goal = [0.0] * 4

    v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # Sustained positive rewards (F decreasing)
    for _ in range(50):
        v.step(F=1.0 - 0.01 * _, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    tonic_high = v.tonic

    v2 = Valence(k=4, seed=1)
    v2.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # Sustained negative rewards (F increasing)
    for _ in range(50):
        v2.step(F=1.0 + 0.01 * _, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    tonic_low = v2.tonic

    assert tonic_high > tonic_low


def test_valence_snapshot_restore():
    """Snapshot round-trip equality."""
    v1 = Valence(k=4, seed=99)
    z_self = [0.1, -0.2, 0.3, -0.4]
    z_world4 = [0.5, -0.5, 0.1, -0.1]
    z_goal = [0.2, -0.1, 0.4, -0.3]

    # Run a few steps
    for F in [1.0, 0.8, 0.6, 0.7, 0.5]:
        v1.step(F=F, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    snap = v1.snapshot()

    v2 = Valence(k=4, seed=99)
    v2.restore(snap)

    # All internal state should match
    assert v2.k == v1.k
    assert v2.weights == v1.weights
    assert v2.bias == v1.bias
    assert v2.prev_F == v1.prev_F
    assert v2.prev_features == v1.prev_features
    assert v2.prev_V == v1.prev_V
    assert v2.r_avg == v1.r_avg
    assert v2.tonic_da == v1.tonic_da
    assert v2.r_pred_prev == v1.r_pred_prev

    # Next step should produce identical output
    out1 = v1.step(F=0.4, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    out2 = v2.step(F=0.4, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out1 == out2


def test_valence_determinism_same_seed():
    """Same seed -> identical sequence."""
    z_self = [0.1, -0.2, 0.3, -0.4]
    z_world4 = [0.5, -0.5, 0.1, -0.1]
    z_goal = [0.2, -0.1, 0.4, -0.3]

    v1 = Valence(k=4, seed=42)
    v2 = Valence(k=4, seed=42)

    for F in [1.0, 0.8, 0.6, 0.7, 0.5]:
        o1 = v1.step(F=F, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
        o2 = v2.step(F=F, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
        assert o1 == o2


def test_valence_determinism_different_seed():
    """Different seed -> different weights -> different outputs."""
    z_self = [0.1, -0.2, 0.3, -0.4]
    z_world4 = [0.5, -0.5, 0.1, -0.1]
    z_goal = [0.2, -0.1, 0.4, -0.3]

    v1 = Valence(k=4, seed=42)
    v2 = Valence(k=4, seed=43)

    o1 = v1.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    o2 = v2.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)

    # First step V depends on initial weights
    assert o1["V"] != o2["V"]


def test_valence_write_tonic_creates_row():
    """write_tonic inserts row when table exists and empty."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE dopamine_state (id INTEGER PRIMARY KEY, tonic_da REAL, updated REAL)")
    conn.commit()

    v = Valence(k=4)
    v.tonic_da = 0.75
    now = 1234567890.0

    result = v.write_tonic(conn, v.tonic_da, now)
    assert result is True

    row = conn.execute("SELECT tonic_da, updated FROM dopamine_state WHERE id=1").fetchone()
    assert row is not None
    assert abs(row[0] - 0.75) < 1e-6
    assert abs(row[1] - now) < 1e-6

    conn.close()


def test_valence_write_tonic_updates_row():
    """write_tonic updates existing row."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE dopamine_state (id INTEGER PRIMARY KEY, tonic_da REAL, updated REAL)")
    conn.execute("INSERT INTO dopamine_state (id, tonic_da, updated) VALUES (1, 0.5, 1000.0)")
    conn.commit()

    v = Valence(k=4)
    v.tonic_da = 0.8
    now = 2000000000.0

    result = v.write_tonic(conn, v.tonic_da, now)
    assert result is True

    row = conn.execute("SELECT tonic_da, updated FROM dopamine_state WHERE id=1").fetchone()
    assert abs(row[0] - 0.8) < 1e-6
    assert abs(row[1] - now) < 1e-6

    conn.close()


def test_valence_write_tonic_false_when_table_missing():
    """write_tonic returns False when dopamine_state table doesn't exist."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    conn = sqlite3.connect(db_path)
    # No dopamine_state table created

    v = Valence(k=4)
    result = v.write_tonic(conn, 0.5, 1234567890.0)
    assert result is False

    conn.close()


def test_valence_r_pred_prev():
    """r_pred_prev is V(t-1) after first step."""
    v = Valence(k=4)
    z_self = [0.0] * 4
    z_world4 = [0.0] * 4
    z_goal = [0.0] * 4

    out1 = v.step(F=1.0, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out1["r_pred_prev"] == 0.0  # no previous V yet

    out2 = v.step(F=0.5, z_self=z_self, z_world4=z_world4, z_goal=z_goal)
    assert out2["r_pred_prev"] == out1["V"]  # now it's the previous V


def test_valence_k_dimension():
    """Different k changes feature dimension."""
    v4 = Valence(k=4)
    assert v4.feat_dim == 16

    v2 = Valence(k=2)
    assert v2.feat_dim == 3 * 2 + 4  # 10

    v8 = Valence(k=8)
    assert v8.feat_dim == 3 * 8 + 4  # 28


def test_valence_feature_concatenation():
    """Features are [z_self, z_world4, z_goal, |z_self - z_goal|]."""
    v = Valence(k=3)
    z_self = [1.0, 2.0, 3.0]
    z_world4 = [0.1, 0.2, 0.3, 0.4]
    z_goal = [4.0, 5.0, 6.0]

    features = v._features(z_self, z_world4, z_goal)
    expected = [1.0, 2.0, 3.0, 0.1, 0.2, 0.3, 0.4, 4.0, 5.0, 6.0, 3.0, 3.0, 3.0]
    assert features == expected


def test_valence_gamma_lr_constants():
    """Gamma and LR are fixed per spec."""
    v = Valence(k=4)
    assert v.gamma == 0.9
    assert v.lr == 0.05


def test_valence_snapshot_json_serialisable():
    """Snapshot contains only JSON-serialisable types."""
    v = Valence(k=4)
    v.step(F=1.0, z_self=[0.0]*4, z_world4=[0.0]*4, z_goal=[0.0]*4)
    snap = v.snapshot()

    import json
    json.dumps(snap)  # Should not raise


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_valence_stays_bounded_with_real_feature_scale():
    """2026-12-15 laptop: z_self ~2.5 made lr*||x||^2 > 2, linear TD diverged to V=-2e9. |r|<=1, gamma=0.9 -> |V| <= 10."""
    import random as _r
    rng = _r.Random(7)
    v = Valence(k=4)
    for i in range(2000):
        z = [1.3 + rng.uniform(-.3, .3), -0.24, 1.2 + rng.uniform(-.3, .3), 2.5 + rng.uniform(-.3, .3)]
        w = [rng.uniform(-1.2, 1.2) for _ in range(4)]
        out = v.step(F=0.3 + rng.uniform(-.5, .5), z_self=z, z_world4=w, z_goal=[2.5, 2.5, 2.5, 2.5])
        assert math.isfinite(out["V"]) and abs(out["V"]) <= 10.0, (i, out["V"])
        assert abs(out["delta"]) <= 12.0, (i, out["delta"])


def test_valence_restore_heals_a_diverged_snapshot():
    v = Valence(k=4)
    snap = v.snapshot()
    snap.update({"weights": [1e8] * 16, "bias": -3e9, "prev_V": -2001752548.05, "r_pred_prev": -3e9})
    v2 = Valence(k=4)
    v2.restore(snap)
    out = v2.step(F=0.3, z_self=[1.3, -0.2, 1.2, 2.5], z_world4=[0.1, 0.2, 0.3, 0.4], z_goal=[2.5] * 4)
    assert abs(out["V"]) <= 10.0 and abs(out["r_pred_prev"]) <= 10.0
