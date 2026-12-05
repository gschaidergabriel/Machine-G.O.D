import mgd_bio_stdp as S


def test_credit_causal_only_and_normalised():
    t = S.Trace(tau=3.0, horizon=8)
    t.present("a", 1); t.present("b", 3); t.present("c", 5)
    w = t.credit(5)                      # c is at t_fb (not before), a and b are
    assert set(w) == {"a", "b"} and abs(sum(w.values()) - 1.0) < 1e-9 and w["b"] > w["a"]


def test_horizon_and_empty():
    t = S.Trace(tau=3.0, horizon=4)
    t.present("a", 0)
    assert t.credit(10) == {} and t.credit(0) == {}


def test_snapshot_roundtrip():
    t = S.Trace(); t.present("a", 1); u = S.Trace(); u.restore(t.snapshot())
    assert u.credit(3) == t.credit(3)


def test_horizon_boundary_inclusive_and_pruned_after():
    t = S.Trace(tau=3.0, horizon=4)
    t.present("a", 0)
    assert set(t.credit(4)) == {"a"}      # dt == horizon is credited
    assert t.credit(5) == {}              # dt > horizon is not
    t.present("b", 10)
    assert all(10 - a <= 4 for a, _ in t.pres)  # old presentation pruned at the horizon
