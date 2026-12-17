"""Contract tests for mgd_bio_allostat (Sterling 2012; Craig 2002; Seth 2013; Rao & Ballard 1999)."""
import random
import mgd_bio_allostat as A


def test_ramp_alerts_before_reactive_crossing():
    a = A.Allostat(limit=1.0, horizon=8); first_alert = cross = None
    for t in range(120):
        x = 0.2 + 0.02 * t
        r = a.observe(x)
        if r["alert"] and first_alert is None: first_alert = t
        if x >= 1.0 and cross is None: cross = t
    assert first_alert is not None and cross is not None and cross - first_alert >= 3


def test_noise_under_limit_rarely_alerts():
    rng = random.Random(0); a = A.Allostat(limit=1.0); k = 0
    for _ in range(2000):
        k += a.observe(0.5 + rng.gauss(0, 0.05))["alert"]
    assert k / 2000 < 0.02


def test_step_change_gives_large_z_then_adapts():
    a = A.Allostat(limit=5.0); rng = random.Random(1)
    for _ in range(100): a.observe(0.3 + rng.gauss(0, 0.02))
    z_step = a.observe(0.8)["z"]
    zs = [abs(a.observe(0.8 + rng.gauss(0, 0.02))["z"]) for _ in range(30)]
    assert abs(z_step) > 3 and sum(zs[-10:]) / 10 < 2


def test_shape_and_determinism():
    a, b = A.Allostat(), A.Allostat()
    xs = [0.1, 0.2, 0.25, 0.4, 0.5]
    ra = [a.observe(x) for x in xs]; rb = [b.observe(x) for x in xs]
    assert ra == rb and set(ra[0]) >= {"pred", "err", "z", "eta", "alert"}
    assert ra[-1]["eta"] is None or ra[-1]["eta"] >= 0
