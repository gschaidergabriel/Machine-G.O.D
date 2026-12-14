import json
import math
import random

import mgd_grf_selfmodel as S


def _lowrank(n, d=18, seed=0):
    r = random.Random(seed)
    A = [[r.gauss(0, 1) for _ in range(2)] for _ in range(d)]
    out = []
    for _ in range(n):
        h = [r.gauss(0, 1), r.gauss(0, 1)]
        out.append([sum(a * b for a, b in zip(A[i], h)) + 0.05 * r.gauss(0, 1) for i in range(d)])
    return out


def test_sleep_replay_reduces_held_out_loss():
    m = S.SelfModel(18)
    rep = m.sleep_replay(_lowrank(300), epochs=4, budget_s=60)
    assert rep["loss_after"] < 0.2 * rep["loss_before"]


def test_step_reports_surprise_and_ema_latent():
    m = S.SelfModel(18)
    out = m.step(_lowrank(1)[0])
    assert set(("z_self", "z_mu", "recon_loss", "kl", "F")) <= set(out)
    assert out["recon_loss"] >= 0 and out["kl"] >= 0 and len(out["z_self"]) == 4
    assert all(math.isfinite(v) for v in out["z_self"])
    assert abs(out["F"] - (out["recon_loss"] + m.beta * out["kl"])) < 1e-5


def test_outlier_is_more_surprising_after_learning():
    data = _lowrank(300)
    m = S.SelfModel(18)
    m.sleep_replay(data, epochs=4, budget_s=60)
    normal = m.loss(data[0])[0]
    odd = m.loss([5.0 if i % 2 else -5.0 for i in range(18)])[0]
    assert odd > 10 * normal


def test_snapshot_roundtrip_is_json_and_exact():
    m = S.SelfModel(18)
    for x in _lowrank(20):
        m.step(x)
    snap = json.loads(json.dumps(m.snapshot()))
    m2 = S.SelfModel(18, seed=99)
    m2.restore(snap)
    x = _lowrank(1, seed=5)[0]
    assert m.loss(x) == m2.loss(x) and m2.z_self == m.z_self and m2.n == 20


def test_ring_is_capped():
    m = S.SelfModel(18, ring_cap=10)
    for x in _lowrank(25):
        m.step(x)
    assert len(m.ring) == 10
