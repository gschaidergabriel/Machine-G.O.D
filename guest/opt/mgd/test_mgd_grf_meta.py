"""Tests for mgd_grf_meta.MetaGrid (Part 5 meta-grid)."""

import json
import pytest
from mgd_grf_meta import MetaGrid, ORGANS


def test_meta_grid_initial_confidence():
    mg = MetaGrid()
    # Initial state: Beta(1,1) for all -> mean = 0.5 each -> confidence_self = 0.5
    out = mg.step("steady", {o: None for o in ORGANS})
    assert out["confidence_self"] == 0.5
    assert out["explore"] is False  # 0.5 >= 0.4
    assert out["cells_n"] == 4
    for organ in ORGANS:
        assert out["cells"][organ]["a"] == 1.0
        assert out["cells"][organ]["b"] == 1.0
        assert out["cells"][organ]["mean"] == 0.5


def test_meta_grid_success_updates():
    mg = MetaGrid()
    # All successes -> a increases, mean -> 1.0
    for _ in range(10):
        out = mg.step("steady", {o: True for o in ORGANS})
    assert out["confidence_self"] > 0.9
    assert out["explore"] is False
    for organ in ORGANS:
        assert out["cells"][organ]["a"] == 11.0  # 1 + 10
        assert out["cells"][organ]["b"] == 1.0
        assert out["cells"][organ]["mean"] > 0.9


def test_meta_grid_failure_updates():
    mg = MetaGrid()
    # All failures -> b increases, mean -> 0.0
    for _ in range(10):
        out = mg.step("drifting", {o: False for o in ORGANS})
    assert out["confidence_self"] < 0.1
    assert out["explore"] is True  # confidence < 0.4
    for organ in ORGANS:
        assert out["cells"][organ]["a"] == 1.0
        assert out["cells"][organ]["b"] == 11.0
        assert out["cells"][organ]["mean"] < 0.1


def test_meta_grid_mixed_outcomes():
    mg = MetaGrid()
    # Mix of True/False/None
    out = mg.step("turbulent", {"router": True, "valence": False, "narrative": None, "self_model": True})
    assert out["cells"]["router"]["a"] == 2.0
    assert out["cells"]["router"]["b"] == 1.0
    assert out["cells"]["valence"]["a"] == 1.0
    assert out["cells"]["valence"]["b"] == 2.0
    assert out["cells"]["narrative"]["a"] == 1.0
    assert out["cells"]["narrative"]["b"] == 1.0
    assert out["cells"]["self_model"]["a"] == 2.0
    assert out["cells"]["self_model"]["b"] == 1.0


def test_meta_grid_separate_bins():
    mg = MetaGrid()
    # Train steady bin with successes
    for _ in range(5):
        mg.step("steady", {o: True for o in ORGANS})
    # Train drifting bin with failures
    for _ in range(5):
        mg.step("drifting", {o: False for o in ORGANS})
    # Check steady bin still high
    out_steady = mg.step("steady", {o: None for o in ORGANS})
    assert out_steady["confidence_self"] > 0.8
    # Check drifting bin low
    out_drifting = mg.step("drifting", {o: None for o in ORGANS})
    assert out_drifting["confidence_self"] < 0.2


def test_meta_grid_unknown_organ_ignored():
    mg = MetaGrid()
    out = mg.step("steady", {"router": True, "unknown_organ": True})
    # unknown_organ should be ignored, not crash
    assert out["cells_n"] == 4
    assert "unknown_organ" not in out["cells"]


def test_meta_grid_explore_threshold():
    mg = MetaGrid()
    # Push confidence just below 0.4
    # Beta(1,1) = 0.5, need mean of 4 cells < 0.4
    # Each cell mean = a/(a+b). Start with failures.
    for _ in range(3):
        mg.step("test", {o: False for o in ORGANS})
    out = mg.step("test", {o: None for o in ORGANS})
    # After 3 failures: a=1, b=4 -> mean = 0.2 each -> confidence = 0.2
    assert out["confidence_self"] < 0.4
    assert out["explore"] is True

    # Push back above 0.4 with successes
    for _ in range(6):
        mg.step("test", {o: True for o in ORGANS})
    out = mg.step("test", {o: None for o in ORGANS})
    assert out["confidence_self"] > 0.4
    assert out["explore"] is False


def test_meta_grid_snapshot_restore():
    mg = MetaGrid()
    for _ in range(3):
        mg.step("steady", {"router": True, "valence": False, "narrative": True, "self_model": False})
    snap = mg.snapshot()
    assert "cells" in snap
    assert "current_bin" in snap
    assert snap["current_bin"] == "steady"

    mg2 = MetaGrid()
    mg2.restore(snap)
    # Verify restored state matches
    out = mg2.step("steady", {o: None for o in ORGANS})
    # router: a=4, b=1 -> mean=0.8
    # valence: a=1, b=4 -> mean=0.2
    # narrative: a=4, b=1 -> mean=0.8
    # self_model: a=1, b=4 -> mean=0.2
    # confidence = (0.8 + 0.2 + 0.8 + 0.2) / 4 = 0.5
    assert abs(out["confidence_self"] - 0.5) < 1e-9
    assert out["cells"]["router"]["a"] == 4.0
    assert out["cells"]["valence"]["b"] == 4.0


def test_meta_grid_snapshot_json_serializable():
    mg = MetaGrid()
    mg.step("steady", {o: True for o in ORGANS})
    snap = mg.snapshot()
    # Should not raise
    json.dumps(snap)


def test_meta_grid_restore_empty():
    mg = MetaGrid()
    mg.restore({})  # Should not crash
    out = mg.step("steady", {o: None for o in ORGANS})
    assert out["confidence_self"] == 0.5


def test_meta_grid_restore_malformed_keys():
    mg = MetaGrid()
    # Keys without | should be ignored
    mg.restore({"cells": {"badkey": {"a": 5.0, "b": 5.0}}, "current_bin": "steady"})
    out = mg.step("steady", {o: None for o in ORGANS})
    assert out["confidence_self"] == 0.5  # No cells restored


def test_meta_grid_determinism():
    # Same sequence -> same results
    mg1 = MetaGrid()
    mg2 = MetaGrid()
    sequence = [
        ("steady", {"router": True, "valence": False, "narrative": None, "self_model": True}),
        ("steady", {"router": False, "valence": True, "narrative": True, "self_model": False}),
        ("drifting", {"router": True, "valence": True, "narrative": False, "self_model": True}),
    ]
    for bin_label, outcomes in sequence:
        out1 = mg1.step(bin_label, outcomes)
        out2 = mg2.step(bin_label, outcomes)
        assert out1["confidence_self"] == out2["confidence_self"]
        assert out1["explore"] == out2["explore"]
        for organ in ORGANS:
            assert out1["cells"][organ]["a"] == out2["cells"][organ]["a"]
            assert out1["cells"][organ]["b"] == out2["cells"][organ]["b"]


def test_meta_grid_confidence_range():
    mg = MetaGrid()
    # confidence_self must always be in [0, 1]
    for _ in range(100):
        outcomes = {o: (i % 2 == 0) for i, o in enumerate(ORGANS)}
        out = mg.step("test", outcomes)
        assert 0.0 <= out["confidence_self"] <= 1.0
        assert isinstance(out["explore"], bool) and out["explore_boost"] in (1.0, 2.0)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])