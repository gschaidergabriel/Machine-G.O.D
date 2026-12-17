"""Contract tests for mgd_bio_ignition (docs/BIO_GWT_SPEC.md). Properties, not tuning."""
import random
import mgd_bio_ignition as I


def run(inputs_seq, seed=0, **kw):
    ig = I.Ignition(seed=seed, **kw)
    out = []
    for inp in inputs_seq:
        out.append(ig.step(inp))
    return ig, out


def peak(seq, cid="a"):
    return max(o["x"].get(cid, 0.0) for o in seq)


def test_all_or_none_bimodal_at_threshold():
    theta = I.Ignition().theta
    def ignite_rate(s, n=200):
        k = 0
        for sd in range(n):
            _, o = run([{"a": s}] * 40, seed=sd, noise=0.05)
            k += peak(o) >= theta
        return k / n
    lo, hi = 0.0, 1.0
    assert ignite_rate(lo) < 0.1 and ignite_rate(hi) > 0.9
    for _ in range(12):  # bisect to rate ~0.5
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ignite_rate(mid, 100) < 0.5 else (lo, mid)
    s_star = (lo + hi) / 2
    peaks = [peak(run([{"a": s_star}] * 40, seed=sd, noise=0.05)[1]) for sd in range(200)]
    mid_band = [p for p in peaks if 0.35 * theta < p < 0.85 * theta]
    assert len(mid_band) / len(peaks) < 0.25, "peaks must be bimodal (all-or-none), got %d/%d in the middle" % (len(mid_band), len(peaks))


def test_winner_take_all_lateral_inhibition():
    ig, o = run([{"a": 0.5, "b": 0.4}] * 60)
    theta = ig.theta
    assert peak(o, "a") >= theta
    assert max(x["x"].get("b", 0.0) for x in o[-30:]) < 0.5 * theta or peak(o, "b") < theta


def test_evidence_integration_beats_last_step_argmax_and_flickers_less():
    rng = random.Random(7)
    acc_i = acc_b = fl_i = fl_b = 0
    n = 300
    for sd in range(n):
        seq = [{"a": max(0.0, 0.35 + rng.gauss(0, 0.25)), "b": max(0.0, 0.20 + rng.gauss(0, 0.25))} for _ in range(30)]
        _, o = run(seq, seed=sd)
        top = [(s["x"].get("a", 0) - s["x"].get("b", 0)) > 0 for s in o]
        base = [x["a"] > x["b"] for x in seq]
        acc_i += top[-1]; acc_b += base[-1]
        fl_i += sum(top[i] != top[i - 1] for i in range(1, 30)); fl_b += sum(base[i] != base[i - 1] for i in range(1, 30))
    assert acc_i / n >= acc_b / n + 0.05, (acc_i / n, acc_b / n)
    assert fl_i <= 0.5 * fl_b, (fl_i / n, fl_b / n)


def test_finite_dwell_no_indefinite_hold():
    ig = I.Ignition()
    o = [ig.step({"a": 0.9}) for _ in range(20)] + [ig.step({}) for _ in range(40)]
    theta = ig.theta
    assert o[19]["x"]["a"] >= theta
    after = [s["x"].get("a", 0.0) for s in o[20:]]
    assert after[1] >= theta * 0.5 or after[0] >= theta, "brief reverberation expected right after offset"
    assert after[15] < theta and after[-1] < 0.2 * theta, "must not hold indefinitely (Cogitate 2025 caveat)"


def test_lockout_after_ignition_like_attentional_blink():
    def second_ignites(gap):
        ig = I.Ignition()
        for _ in range(8): ig.step({"a": 0.9})
        for _ in range(gap): ig.step({})
        res = [ig.step({"b": 0.9})["x"].get("b", 0.0) for _ in range(8)]
        return max(res) >= ig.theta
    assert not second_ignites(1)
    assert second_ignites(40)


def test_determinism_and_snapshot_restore():
    seq = [{"a": 0.4, "b": 0.3}] * 12
    _, o1 = run(seq, seed=3, noise=0.05)
    _, o2 = run(seq, seed=3, noise=0.05)
    assert o1 == o2
    ig = I.Ignition(seed=5, noise=0.05)
    for s in seq[:6]: ig.step(s)
    snap = ig.snapshot()
    tail1 = [ig.step(s) for s in seq[6:]]
    ig2 = I.Ignition(seed=99, noise=0.05); ig2.restore(snap)
    tail2 = [ig2.step(s) for s in seq[6:]]
    assert tail1 == tail2


def test_output_shape_and_bounds():
    ig = I.Ignition()
    r = ig.step({"a": 0.7, "b": 0.1})
    assert set(r) >= {"x", "active", "ignited_now"}
    assert all(0.0 <= v <= 1.5 for v in r["x"].values())
    ig.reset(); assert ig.step({})["active"] == []
