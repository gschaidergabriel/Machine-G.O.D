"""Contract tests for mgd_bio_spontaneous (B12): spontaneous default-mode-like surfacing (Raichle 2001 PMID 11209064).
Engineering reading only. Stdlib only, deterministic under seed."""
import mgd_bio_spontaneous as S


def test_no_emission_when_load_above_busy():
    """Emits nothing when load >= busy threshold."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=0.5, seed=0)
    memory = {"a": 1.0, "b": 1.0}
    for _ in range(100):
        assert sp.step(memory, 0.9) is None  # load >= busy


def test_no_emission_when_load_equals_busy():
    """Emits nothing when load == busy (load >= busy)."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=0.5, seed=0)
    memory = {"a": 1.0}
    assert sp.step(memory, 0.5) is None  # load == busy


def test_no_emission_within_refractory():
    """Emits nothing within refractory steps of last emission."""
    # busy=1.0 so load=0.0 < busy, rate=1.0 so p_emit=1.0
    sp = S.Spontaneous(rate=1.0, refractory=5, busy=1.0, seed=0)
    memory = {"a": 1.0}
    # First emission should happen
    first = sp.step(memory, 0.0)
    assert first == "a"
    # Next 4 steps should be None (refractory=5 means 5 steps gap after emission)
    for _ in range(4):
        assert sp.step(memory, 0.0) is None
    # Step 5 after emission should allow emission again
    second = sp.step(memory, 0.0)
    assert second == "a"


def test_emission_probability_scales_with_load():
    """Emission probability is rate * (1 - load)^2."""
    # With rate=1.0, load=0.0 -> p=1.0 (always emit)
    sp1 = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=0)
    memory = {"a": 1.0}
    count1 = sum(1 for _ in range(100) if sp1.step(memory, 0.0) is not None)
    assert count1 == 100

    # With rate=1.0, load=0.5 -> p=0.25
    sp2 = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=1)
    count2 = sum(1 for _ in range(1000) if sp2.step(memory, 0.5) is not None)
    # Expect ~250, allow some variance
    assert 200 < count2 < 300

    # With rate=1.0, load=0.9 -> p=0.01
    sp3 = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=2)
    count3 = sum(1 for _ in range(10000) if sp3.step(memory, 0.9) is not None)
    # Expect ~100, allow variance
    assert 50 < count3 < 150


def test_emission_possible_when_load_below_busy():
    """Emission is possible (not suppressed) when load < busy."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=0.5, seed=0)
    memory = {"a": 1.0}
    # load just below busy, p_emit = 1.0 * (1-0.499)^2 ≈ 0.25
    # Run multiple times - should emit at least once
    emitted = any(sp.step(memory, 0.499) == "a" for _ in range(50))
    assert emitted


def test_id_selection_weighted_by_score_and_novelty():
    """ID drawn with weight (score + 0.05) / (1 + n_recent[id])."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=42)
    # "useful" has score 0.30, "junk" has score 0.10
    memory = {"useful": 0.30, "junk": 0.10}
    counts = {"useful": 0, "junk": 0}
    for _ in range(2000):
        cid = sp.step(memory, 0.0)
        if cid:
            counts[cid] += 1
    # useful weight = (0.30+0.05)/(1+0) = 0.35
    # junk weight = (0.10+0.05)/(1+0) = 0.15
    # useful should be chosen ~70% of the time
    total = counts["useful"] + counts["junk"]
    assert total > 0
    useful_share = counts["useful"] / total
    assert 0.60 < useful_share < 0.80


def test_novelty_decay_reduces_repeated_emission():
    """n_recent decays by 0.9 per step, reducing repeated emission probability."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=123)
    memory = {"a": 0.30, "b": 0.30}
    # Emit many times, "a" and "b" start equal
    # After many emissions, both have high n_recent, but they should alternate somewhat due to decay
    counts = {"a": 0, "b": 0}
    for _ in range(500):
        cid = sp.step(memory, 0.0)
        if cid:
            counts[cid] += 1
    # Both should be emitted (not stuck on one)
    assert counts["a"] > 50 and counts["b"] > 50


def test_snapshot_restore_roundtrip():
    """snapshot() and restore() round-trip preserves state and future emissions."""
    sp1 = S.Spontaneous(rate=0.5, refractory=3, busy=0.7, seed=999)
    memory = {"x": 0.5, "y": 0.2, "z": 0.1}
    # Advance some steps
    emissions1 = []
    for _ in range(20):
        emissions1.append(sp1.step(memory, 0.1))

    snap = sp1.snapshot()
    sp2 = S.Spontaneous(rate=0.5, refractory=3, busy=0.7, seed=999)
    sp2.restore(snap)

    # Future emissions from sp2 should match future emissions from sp1
    emissions2 = []
    emissions1_future = []
    for _ in range(20):
        emissions2.append(sp2.step(memory, 0.1))
        emissions1_future.append(sp1.step(memory, 0.1))

    assert emissions1_future == emissions2


def test_determinism_same_seed_same_sequence():
    """Two instances with same seed produce identical emission sequences."""
    memory = {"a": 0.3, "b": 0.2, "c": 0.1}
    sp1 = S.Spontaneous(rate=0.3, refractory=2, busy=0.6, seed=777)
    sp2 = S.Spontaneous(rate=0.3, refractory=2, busy=0.6, seed=777)

    seq1 = [sp1.step(memory, 0.2) for _ in range(100)]
    seq2 = [sp2.step(memory, 0.2) for _ in range(100)]

    assert seq1 == seq2


def test_different_seeds_different_sequences():
    """Different seeds produce different sequences (with high probability)."""
    memory = {"a": 0.3, "b": 0.2}
    sp1 = S.Spontaneous(rate=0.5, refractory=1, busy=0.5, seed=111)
    sp2 = S.Spontaneous(rate=0.5, refractory=1, busy=0.5, seed=222)

    seq1 = [sp1.step(memory, 0.1) for _ in range(50)]
    seq2 = [sp2.step(memory, 0.1) for _ in range(50)]

    # Very unlikely to be identical with different seeds
    assert seq1 != seq2


def test_reset_clears_state():
    """reset() clears last emission step, step counter, and n_recent."""
    sp = S.Spontaneous(rate=1.0, refractory=5, busy=1.0, seed=0)
    memory = {"a": 1.0}
    # Emit once
    assert sp.step(memory, 0.0) == "a"
    # Step a few times (still in refractory)
    for _ in range(3):
        assert sp.step(memory, 0.0) is None
    # Reset
    sp.reset()
    # Should be able to emit immediately again
    assert sp.step(memory, 0.0) == "a"


def test_empty_memory_returns_none():
    """step() with empty memory returns None."""
    sp = S.Spontaneous(rate=1.0, refractory=0, busy=1.0, seed=0)
    assert sp.step({}, 0.0) is None