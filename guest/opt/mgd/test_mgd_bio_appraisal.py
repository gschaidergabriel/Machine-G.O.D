import mgd_bio_appraisal as A


def test_flag_admits_at_once_and_retracts_without_confirmation():
    d = A.DualRoute(window=3)
    r = d.step({"x": True}, [])
    assert r["active"] == ["x"] and r["provisional"] == ["x"]
    for _ in range(3):
        r = d.step({"x": False}, [])
    assert "x" in r["provisional"]
    r = d.step({}, [])
    assert r["active"] == [] and r["retracted"] == ["x"]


def test_confirmation_keeps_and_slow_loss_drops():
    d = A.DualRoute(window=3)
    d.step({"x": True}, [])
    r = d.step({}, ["x"])
    assert r["active"] == ["x"] and r["provisional"] == []
    r = d.step({}, [])
    assert r["active"] == []


def test_no_flag_no_admission_and_snapshot_roundtrip():
    d = A.DualRoute(window=2)
    assert d.step({"y": False}, [])["active"] == []
    d.step({"x": True}, [])
    s = d.snapshot(); e = A.DualRoute(window=2); e.restore(s)
    assert e.step({}, []) == d.step({}, [])


def test_extinction_silences_flag_after_retraction_until_confirmed_or_expiry():
    d = A.DualRoute(window=2, extinction=5)
    d.step({"x": True}, [])
    for _ in range(3):
        r = d.step({"x": True}, [])
    assert r["retracted"] == ["x"] and r["active"] == []
    assert d.step({"x": True}, [])["active"] == []          # silenced
    r = d.step({"x": True}, ["x"])                            # slow route confirms -> silence lifted, kept
    assert r["active"] == ["x"]
    e = A.DualRoute(window=2, extinction=2)
    e.step({"x": True}, [])
    for _ in range(3): e.step({"x": True}, [])
    e.step({}, []); r = e.step({"x": True}, [])               # expiry: re-admitted
    assert r["provisional"] == ["x"]
