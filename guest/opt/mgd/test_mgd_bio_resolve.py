"""Contract tests for mgd_bio_resolve (Medzhitov 2008; Tracey 2002; Rankin 2009; B11 pre-registered spec)."""
import math
import random
import mgd_bio_resolve as R


def test_active_resolution_faster_decay_when_quiet():
    """When s < quiet, decay uses exp(-res/tau_i) which is faster than normal decay."""
    r = R.Resolver(tau_i=5.0, res=3.0, quiet=0.3, k=0.0)
    # Build up I with high input
    for _ in range(20):
        r.step(2.0)
    I_high = r.I
    # Step with quiet input (s < quiet triggers active resolution)
    r.step(0.1)
    I_after_quiet = r.I
    # Compare with normal decay (s >= quiet)
    r2 = R.Resolver(tau_i=5.0, res=3.0, quiet=0.3, k=0.0)
    for _ in range(20):
        r2.step(2.0)
    r2.step(0.5)  # not quiet
    I_after_normal = r2.I
    # Active resolution should decay faster (lower I)
    assert I_after_quiet < I_after_normal, f"quiet decay {I_after_quiet:.4f} not faster than normal {I_after_normal:.4f}"


def test_anti_inflammatory_feedback_reduces_excess():
    """Negative feedback term -k*max(0, I-1) reduces I when I > 1."""
    r = R.Resolver(tau_i=100.0, k=0.5, quiet=0.0)  # slow decay, strong feedback
    # Build I well above 1
    for _ in range(20):
        r.step(2.0)
    I_before = r.I
    assert I_before > 1.0
    # Step with zero input - I should drop due to feedback
    r.step(0.0)
    I_after = r.I
    # Without feedback, I would just decay by exp(-1/tau_i) ~ 0.99
    expected_without_feedback = I_before * math.exp(-1/100.0)
    assert I_after < expected_without_feedback, f"feedback not working: {I_after:.4f} >= {expected_without_feedback:.4f}"


def test_tolerance_trace_integrates_I():
    """T integrates I with time constant tau_t."""
    r = R.Resolver(tau_i=1.0, tau_t=10.0, k=0.0, quiet=0.0, tol=0.0)
    # Step with constant input - I reaches steady state quickly (tau_i=1)
    for _ in range(50):
        r.step(1.0)
    # T should approach I with time constant tau_t
    # After 5*tau_t = 50 steps, T should be close to I
    assert abs(r.T - r.I) < 0.05 * r.I, f"T {r.T:.4f} not close to I {r.I:.4f} after 5*tau_t"


def test_eff_calculation_is_I_minus_tol_T():
    """eff = I - tol*T"""
    r = R.Resolver(tau_i=100.0, tau_t=10.0, tol=0.5, k=0.0, quiet=0.0)
    for _ in range(50):
        r.step(1.0)
    out = r.step(1.0)
    expected_eff = r.I - 0.5 * r.T
    assert abs(out["eff"] - expected_eff) < 1e-10, f"eff {out['eff']} != I - tol*T {expected_eff}"


def test_alert_triggers_when_eff_exceeds_hi():
    """Alert event when not active and eff >= hi."""
    r = R.Resolver(hi=1.0, lo=0.2, tau_i=10.0, k=0.0, tol=0.0, quiet=0.0)
    # Low input - no alert
    for _ in range(5):
        out = r.step(0.1)
        assert out["event"] is None
        assert r.active is False
    # High input - should trigger alert
    alert_triggered = False
    for _ in range(10):
        out = r.step(2.0)
        if out["event"] == "alert":
            alert_triggered = True
            break
    assert alert_triggered, "alert not triggered when eff >= hi"
    assert r.active is True


def test_resolved_triggers_when_eff_drops_below_lo():
    """Resolved event when active and eff <= lo."""
    r = R.Resolver(hi=1.0, lo=0.2, tau_i=5.0, k=0.0, tol=0.0, quiet=0.0)
    # Trigger alert first
    for _ in range(10):
        out = r.step(2.0)
        if out["event"] == "alert":
            break
    assert r.active is True
    # Drop input - should trigger resolved
    resolved_triggered = False
    for _ in range(20):
        out = r.step(0.0)
        if out["event"] == "resolved":
            resolved_triggered = True
            break
    assert resolved_triggered, "resolved not triggered when eff <= lo"
    assert r.active is False


def test_hysteresis_prevents_chattering():
    """Hysteresis: alert at hi, resolved at lo, no re-alert until resolved."""
    r = R.Resolver(hi=1.0, lo=0.5, tau_i=5.0, k=0.0, tol=0.0, quiet=0.0)
    # Trigger alert
    for _ in range(10):
        out = r.step(2.0)
        if out["event"] == "alert":
            break
    assert r.active is True
    # Input that makes eff oscillate between lo and hi
    alert_count = 0
    for _ in range(20):
        out = r.step(0.7)  # eff should be between lo and hi
        if out["event"] == "alert":
            alert_count += 1
    # Should not re-alert while active
    assert alert_count == 0, f"chattering: {alert_count} extra alerts while active"
    assert r.active is True


def test_snapshot_restore_roundtrip():
    """Snapshot/restore preserves state exactly."""
    r = R.Resolver(tau_i=4.0, tau_t=50.0, tol=0.6, res=2.5, k=0.3, hi=1.2, lo=0.4, quiet=0.25)
    # Drive it through some steps
    for s in [0.1, 0.5, 2.0, 2.0, 0.2, 0.2]:
        r.step(s)
    snap = r.snapshot()
    # Create new instance and restore
    r2 = R.Resolver(tau_i=4.0, tau_t=50.0, tol=0.6, res=2.5, k=0.3, hi=1.2, lo=0.4, quiet=0.25)
    r2.restore(snap)
    # Next step should produce identical output
    out1 = r.step(0.3)
    out2 = r2.step(0.3)
    assert out1 == out2, f"roundtrip mismatch: {out1} != {out2}"
    # And snapshots should match
    assert r.snapshot() == r2.snapshot()


def test_determinism_same_params_same_sequence():
    """Two resolvers with same params produce identical sequences for same inputs."""
    r1 = R.Resolver(tau_i=5.0, tau_t=60.0, tol=0.5, res=3.0, k=0.2, hi=1.5, lo=0.5, quiet=0.3)
    r2 = R.Resolver(tau_i=5.0, tau_t=60.0, tol=0.5, res=3.0, k=0.2, hi=1.5, lo=0.5, quiet=0.3)
    inputs = [0.3 + (i % 7) * 0.2 for i in range(50)]
    out1 = [r1.step(s) for s in inputs]
    out2 = [r2.step(s) for s in inputs]
    assert out1 == out2, "determinism failed"


def test_reset_clears_state():
    """reset() returns I, T, active to initial values."""
    r = R.Resolver()
    for _ in range(10):
        r.step(2.0)
    assert r.I > 0 or r.T > 0 or r.active
    r.reset()
    assert r.I == 0.0
    assert r.T == 0.0
    assert r.active is False


def test_output_shape():
    """step() returns dict with required keys."""
    r = R.Resolver()
    out = r.step(0.5)
    assert set(out.keys()) == {"event", "eff", "I", "T"}
    assert out["event"] in (None, "alert", "resolved")
    assert isinstance(out["eff"], float)
    assert isinstance(out["I"], float)
    assert isinstance(out["T"], float)
    assert out["I"] >= 0.0


def test_I_nonnegative():
    """I is clipped at 0."""
    r = R.Resolver(tau_i=1.0, k=10.0, quiet=0.0)  # strong decay and feedback
    r.step(0.1)
    r.step(0.0)
    assert r.I >= 0.0
    # Even with extreme feedback, I shouldn't go negative
    for _ in range(10):
        r.step(0.0)
    assert r.I >= 0.0


def test_tolerance_modulates_eff():
    """Higher tol reduces eff for same I, T."""
    r1 = R.Resolver(tol=0.0, tau_i=100.0, tau_t=10.0, k=0.0, quiet=0.0)
    r2 = R.Resolver(tol=1.0, tau_i=100.0, tau_t=10.0, k=0.0, quiet=0.0)
    for _ in range(20):
        r1.step(1.0)
        r2.step(1.0)
    out1 = r1.step(1.0)
    out2 = r2.step(1.0)
    # Same I, T but different tol -> different eff
    assert abs(out1["I"] - out2["I"]) < 1e-10
    assert abs(out1["T"] - out2["T"]) < 1e-10
    assert out1["eff"] > out2["eff"], f"tol=0 eff {out1['eff']} not > tol=1 eff {out2['eff']}"
