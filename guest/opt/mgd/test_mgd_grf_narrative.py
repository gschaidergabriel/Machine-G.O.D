import json
import random

import mgd_grf_narrative as N


def test_linear_drift_is_predicted_without_misses():
    n = N.Narrative(k=2)
    outs = [n.step([0.1 * t, -0.1 * t]) for t in range(30)]
    assert all(not o["miss"] for o in outs)
    assert outs[-1]["consistency_loss"] < 1e-9
    assert outs[-1]["S"]["trend"] == [1, -1] and outs[-1]["regime"] == "drifting"


def test_prediction_is_committed_before_seeing_next():
    n = N.Narrative(k=1)
    for t in range(5):
        n.step([0.2 * t])
    z_hat = n.step([1.0])["z_hat_next"]
    loss = n.step([42.0])["consistency_loss"]
    assert abs(loss - (42.0 - z_hat[0]) ** 2) < 1e-6


def test_break_in_story_is_a_miss_and_updates_narrative():
    r = random.Random(3)
    n = N.Narrative(k=2)
    for _ in range(40):
        n.step([r.gauss(0, 0.01), r.gauss(0, 0.01)])
    before = n.updates
    o = n.step([5.0, -5.0])
    assert o["miss"] is True and o["updates"] == before + 1 and isinstance(o["text"], str) and o["text"]


def test_story_is_held_between_misses():
    n = N.Narrative(k=1)
    for _ in range(N.WINDOW):
        first = n.step([0.0])["S"]
    for v in (0.01, 0.02, 0.015):
        assert n.step([v])["S"] == first


def test_snapshot_roundtrip():
    n = N.Narrative(k=2)
    for t in range(10):
        n.step([t * 0.1, 0.0])
    m = N.Narrative(k=2)
    m.restore(json.loads(json.dumps(n.snapshot())))
    assert m.step([1.1, 0.0]) == n.step([1.1, 0.0])
