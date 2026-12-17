"""Contract tests for mgd_bio_homeo (Turrigiano 1998/2008; Tononi & Cirelli 2014; Borbely 1982; McClelland 1995)."""
import random
import mgd_bio_homeo as H


def test_synaptic_scale_preserves_ratios_and_order_and_moves_mean():
    b = {"a": 0.9, "b": 0.6, "c": 0.3}
    out = H.synaptic_scale(b, target_mean=0.3, rate=1.0)
    assert abs(out["a"] / out["b"] - 1.5) < 1e-9 and list(sorted(out, key=out.get)) == ["c", "b", "a"]
    m0, m1 = sum(b.values()) / 3, sum(out.values()) / 3
    assert abs(m1 - 0.3) < abs(m0 - 0.3)
    half = H.synaptic_scale(b, target_mean=0.3, rate=0.5)
    assert out["a"] < half["a"] < b["a"]
    assert all(0.0 <= v <= 1.0 for v in H.synaptic_scale({"a": 0.2}, target_mean=5.0, rate=1.0, cap=1.0).values())
    assert H.synaptic_scale({}, 0.3) == {}


def test_shy_downscale_shrinks_prunes_keeps_rank():
    b = {"a": 0.9, "b": 0.5, "c": 0.02}
    out = H.shy_downscale(b, factor=0.8, prune_below=0.02)
    assert "c" not in out and abs(out["a"] - 0.72) < 1e-9
    assert out["a"] > out["b"]
    assert sum(out.values()) < sum(b.values())


def test_sleep_pressure_two_process():
    sp = H.SleepPressure()
    v0 = sp.value
    for _ in range(100): sp.add_activity(1)
    assert sp.value > v0 and sp.value <= sp.s_max + 1e-9 and sp.due()
    for _ in range(100): sp.sleep_step()
    assert sp.value < 0.3 * sp.s_max and not sp.due()
    s = sp.snapshot(); sp2 = H.SleepPressure(); sp2.restore(s); assert sp2.value == sp.value


def test_replay_prioritises_surprise_and_interleaves_old():
    eps = [{"id": i, "rpe": 0.9 if i >= 15 else 0.05} for i in range(20)]  # last 5 are new+surprising
    rng = random.Random(0); hits_new = 0; hits_old = 0
    for _ in range(200):
        pick = H.replay_schedule(eps, 4, rng)
        assert len(pick) == 4 and len({e["id"] for e in pick}) == 4
        hits_new += sum(e["id"] >= 15 for e in pick); hits_old += sum(e["id"] < 10 for e in pick)
    assert hits_new / 200 > 4 * 5 / 20 * 1.5   # more than 1.5x the uniform expectation
    assert hits_old / 200 >= 0.8                 # but old episodes stay interleaved (interference control)
    assert H.replay_schedule([], 3, rng) == []


def test_dream_gate_keep_compress_forget():
    import mgd_bio_homeo as HO
    e = {"a": {"boost": 0.8, "n": 10, "rewarded": 1}, "b": {"boost": 0.8, "n": 10, "rewarded": 4}, "c": {"boost": 0.8, "n": 10, "rewarded": 9}, "d": {"boost": 0.8, "n": 2, "rewarded": 0}}
    out, c = HO.dream_gate(e)
    assert "a" not in out and abs(out["b"]["boost"] - 0.4) < 1e-9 and out["c"]["boost"] == 0.8 and "d" in out
    assert c == {"keep": 2, "compress": 1, "forget": 1} and e["b"]["boost"] == 0.8
