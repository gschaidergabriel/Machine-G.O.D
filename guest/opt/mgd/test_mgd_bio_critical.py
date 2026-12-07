"""Tests for mgd_bio_critical.py (B10 criticality). Stdlib only, deterministic."""
import pytest
from mgd_bio_critical import Branching, GainControl


def test_branching_sigma_known_sequence():
    """sigma() on a known sequence gives the expected branching ratio."""
    b = Branching(window=200)
    # Sequence: A[t] = [2, 4, 8, 16] -> A[t+1]/A[t] = 2 each step
    # Only transitions where A[t] > 0 count
    for n in [2, 4, 8, 16]:
        b.observe(n)
    # Need 10 informative steps, we have 3 (2, 4, 8) -> None
    assert b.sigma() is None

    # Add more steps to reach 10 informative transitions
    # Continue doubling: 32, 64, 128, 256, 512, 1024, 2048
    for n in [32, 64, 128, 256, 512, 1024, 2048]:
        b.observe(n)
    # Now we have 10 informative steps (2,4,8,16,32,64,128,256,512,1024)
    # Each step doubles, so sigma = 2.0
    sigma = b.sigma()
    assert sigma is not None
    assert abs(sigma - 2.0) < 1e-10


def test_branching_none_before_10_informative():
    """sigma() returns None until at least 10 steps with A[t] > 0."""
    b = Branching(window=200)
    # 10 informative transitions need 11 observations (A[0]..A[10] gives 10 transitions)
    for n in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
        b.observe(n)
    assert b.sigma() is None  # only 9 transitions with A[t] > 0

    # 11th observation gives 10th informative transition
    b.observe(11)
    assert b.sigma() is not None


def test_gain_control_rises_when_sigma_below_target():
    """Gain rises when sigma_hat < target."""
    gc = GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)
    initial_gain = gc._gain
    # sigma_hat = 0.5 < target=1.0 -> gain should increase
    new_gain = gc.update(0.5)
    assert new_gain > initial_gain


def test_gain_control_falls_when_sigma_above_target():
    """Gain falls when sigma_hat > target."""
    gc = GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)
    initial_gain = gc._gain
    # sigma_hat = 1.5 > target=1.0 -> gain should decrease
    new_gain = gc.update(1.5)
    assert new_gain < initial_gain


def test_gain_control_clipping_to_lo_hi():
    """Gain is clipped to [lo, hi]."""
    # Test lower bound
    gc = GainControl(target=1.0, rate=1.0, lo=0.5, hi=2.0)
    gc._gain = 1.0
    # Large negative update -> would go below lo
    gc.update(10.0)  # sigma_hat >> target, gain drops
    assert gc._gain >= 0.5
    # Keep pushing
    for _ in range(10):
        gc.update(10.0)
    assert gc._gain == 0.5  # clipped at lo

    # Test upper bound
    gc2 = GainControl(target=1.0, rate=1.0, lo=0.5, hi=2.0)
    gc2._gain = 1.0
    for _ in range(10):
        gc2.update(-10.0)  # sigma_hat << target, gain rises
    assert gc2._gain == 2.0  # clipped at hi


def test_gain_control_snapshot_restore_roundtrip():
    """snapshot() and restore() round-trip preserves state."""
    gc = GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)
    # Modify state
    gc.update(0.5)
    gc.update(0.8)
    expected_gain = gc._gain

    snap = gc.snapshot()
    gc2 = GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)
    gc2.restore(snap)

    assert gc2._gain == expected_gain


def test_branching_snapshot_restore_roundtrip():
    """Branching snapshot/restore round-trip preserves history and sigma."""
    b = Branching(window=10)
    for n in [1, 2, 3, 0, 4, 5, 6, 7, 8, 9, 10]:
        b.observe(n)

    snap = b.snapshot()
    b2 = Branching(window=10)
    b2.restore(snap)

    assert b2.sigma() == b.sigma()
    assert list(b2._history) == list(b._history)


def test_branching_reset_clears_history():
    """reset() clears the history."""
    b = Branching(window=200)
    for n in [1, 2, 3, 4, 5]:
        b.observe(n)
    b.reset()
    assert b.sigma() is None
    assert len(b._history) == 0


def test_gain_control_reset():
    """reset() returns gain to 1.0."""
    gc = GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)
    gc.update(0.5)  # increases gain
    assert gc._gain != 1.0
    gc.reset()
    assert gc._gain == 1.0


def test_branching_handles_zero_active():
    """Steps with A[t]=0 are not counted as informative."""
    b = Branching(window=200)
    # 10 steps with A[t]=1, but interspersed with zeros
    # Only steps where A[t] > 0 count as informative
    for _ in range(5):
        b.observe(1)
        b.observe(0)
    # 5 informative steps only
    assert b.sigma() is None

    for _ in range(5):
        b.observe(1)
        b.observe(0)
    # Now 10 informative steps
    assert b.sigma() is not None