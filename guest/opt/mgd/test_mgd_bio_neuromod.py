"""Contract tests for mgd_bio_neuromod (Doya 2002; Schultz 1997; Yu & Dayan 2005; Aston-Jones & Cohen 2005)."""
import random
import mgd_bio_neuromod as N


def drive(nm, p, n, rng, pred_alpha=0.1, pred=0.5):
    out = []
    for _ in range(n):
        y = 1.0 if rng.random() < p else 0.0
        out.append(nm.observe(pred, y))
        pred += pred_alpha * (y - pred)
    return out, pred


def test_rpe_sign_and_da():
    nm = N.Neuromod()
    a = nm.observe(0.2, 1.0); assert a["rpe"] > 0 and a["da_phasic"] > 0
    b = nm.observe(0.8, 0.0); assert b["rpe"] < 0 and b["da_phasic"] < 0
    assert abs(nm.observe(0.5, 0.5)["rpe"]) < 1e-9


def test_stationary_no_harm_and_bounds():
    rng = random.Random(1); nm = N.Neuromod()
    out, _ = drive(nm, 0.7, 300, rng)
    tail = [o["alpha_scale"] for o in out[100:]]
    assert all(0.5 <= o["alpha_scale"] <= 3.0 for o in out)
    assert 0.8 <= sum(tail) / len(tail) <= 1.3
    assert 0.7 <= nm.gain() <= 1.5


def test_unexpected_uncertainty_raises_alpha_then_relaxes():
    rng = random.Random(2); nm = N.Neuromod()
    _, pred = drive(nm, 0.9, 200, rng, pred=0.9)
    out, _ = drive(nm, 0.1, 80, rng, pred=pred)
    assert max(o["alpha_scale"] for o in out[:10]) >= 1.5
    assert sum(o["alpha_scale"] for o in out[-20:]) / 20 < 1.3


def test_expected_vs_unexpected_uncertainty_dissociate():
    rng = random.Random(3)
    a, b = N.Neuromod(), N.Neuromod()
    drive(a, 0.5, 400, rng, pred=0.5); drive(b, 0.95, 400, rng, pred=0.95)
    ra, rb = a.observe(0.5, 1.0), b.observe(0.95, 1.0)
    assert ra["ach"] > rb["ach"]                 # irreducible noise = expected uncertainty
    assert abs(a.alpha_scale() - b.alpha_scale()) < 0.3  # but no learning-rate surge for it


def test_snapshot_restore_and_determinism():
    nm = N.Neuromod(); [nm.observe(0.5, 1.0) for _ in range(20)]
    s = nm.snapshot(); nm2 = N.Neuromod(); nm2.restore(s)
    assert nm.observe(0.4, 0.0) == nm2.observe(0.4, 0.0)
