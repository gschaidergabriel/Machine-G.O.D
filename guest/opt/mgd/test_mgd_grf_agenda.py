"""Tests for mgd_grf_agenda.Agenda (stdlib + pytest only)."""
import os
import json
import time
from pathlib import Path

import pytest

from mgd_grf_agenda import Agenda, ACTIONS


class TestAgenda:
    """Test suite for Agenda active inference agenda."""

    def test_argmin_efe_choice(self, tmp_path):
        """Test that step chooses action with minimum EFE."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda = Agenda(k=2, wall_budget_s=10.0)

        # Set up deterministic effects so we know the EFE ordering
        # probe_grid_freshness should have lowest EFE (risk=0, low ambiguity)
        agenda._effect_mean["probe_grid_freshness"] = [0.0, 0.0]
        agenda._effect_var["probe_grid_freshness"] = [0.1, 0.1]
        agenda._effect_count["probe_grid_freshness"] = 10

        # Other actions have higher variance -> higher ambiguity -> higher EFE
        for a in ACTIONS:
            if a != "probe_grid_freshness" and a != "noop":
                agenda._effect_var[a] = [5.0, 5.0]

        z_self = [0.0, 0.0]
        z_goal = [0.0, 0.0]  # goal matches probe_grid_freshness prediction
        confidence = 0.9
        explore = 0.1

        probe_called = {}

        def make_probe(name):
            def probe():
                probe_called[name] = True
                return 1.0
            return probe

        probes = {a: make_probe(a) for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        post_goal_calls = []
        def post_goal(d):
            post_goal_calls.append(d)
            return True

        result = agenda.step(
            z_self=z_self,
            z_goal=z_goal,
            confidence=confidence,
            explore=explore,
            probes=probes,
            post_goal=post_goal,
            state_dir=str(state_dir),
            now=time.time(),
        )

        # Should pick probe_grid_freshness (lowest EFE)
        assert result["action"] == "probe_grid_freshness"
        assert probe_called.get("probe_grid_freshness") is True
        # Other probes should not be called
        for a in ACTIONS:
            if a != "probe_grid_freshness":
                assert probe_called.get(a) is not True

    def test_kill_file_agenda_kill(self, tmp_path):
        """Test AGENDA_KILL file causes killed=True, result=None, no probe called."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        (state_dir / "AGENDA_KILL").write_text("kill")

        agenda = Agenda(k=2, wall_budget_s=10.0)

        probe_called = {"called": False}
        def probe():
            probe_called["called"] = True
            return 1.0

        probes = {a: probe for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        post_goal_calls = []
        def post_goal(d):
            post_goal_calls.append(d)
            return True

        result = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 0.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=post_goal,
            state_dir=str(state_dir),
            now=time.time(),
        )

        assert result["killed"] is True
        assert result["result"] is None  # probe not called
        assert probe_called["called"] is False
        assert result["action"] == "noop"
        assert len(post_goal_calls) == 0  # post_goal not called when killed

    def test_kill_file_global_kill(self, tmp_path):
        """Test global KILL file causes killed=True."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        (state_dir / "KILL").write_text("global kill")

        agenda = Agenda(k=2, wall_budget_s=10.0)

        probe_called = {"called": False}
        def probe():
            probe_called["called"] = True
            return 1.0

        probes = {a: probe for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        result = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 0.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=lambda d: True,
            state_dir=str(state_dir),
            now=time.time(),
        )

        assert result["killed"] is True
        assert probe_called["called"] is False

    def test_budget_cap_env(self, tmp_path, monkeypatch):
        """Test budget cap via MGD_GRF_AGENDA_MAX_PER_H=1 allows only one step."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        monkeypatch.setenv("MGD_GRF_AGENDA_MAX_PER_H", "1")
        agenda = Agenda(k=2, wall_budget_s=10.0)

        call_count = {"n": 0}
        def probe():
            call_count["n"] += 1
            return 1.0

        probes = {a: probe for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        post_goal_calls = []
        def post_goal(d):
            post_goal_calls.append(d)
            return True

        now = time.time()

        # First step should succeed
        result1 = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[1.0, 1.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=post_goal,
            state_dir=str(state_dir),
            now=now,
        )
        assert result1["action"] != "noop"
        assert result1["budget_left"] == 0
        assert call_count["n"] == 1

        # Second step should be budget-exhausted -> action noop, result 0.0, no probe called
        result2 = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[1.0, 1.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=post_goal,
            state_dir=str(state_dir),
            now=now + 1,
        )
        assert result2["action"] == "noop"
        assert result2["result"] is None  # budget exhausted: no probe ran
        assert call_count["n"] == 1  # probe not called again

    def test_audit_jsonl_appended_each_step(self, tmp_path):
        """Test audit JSONL is appended with keys ts/action for each step."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda = Agenda(k=2, wall_budget_s=10.0)

        probes = {a: (lambda: 1.0) for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        now = time.time()

        # Step 1
        agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[1.0, 0.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=lambda d: True,
            state_dir=str(state_dir),
            now=now,
        )

        # Step 2
        agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 1.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=lambda d: True,
            state_dir=str(state_dir),
            now=now + 1,
        )

        audit_path = state_dir / "agenda_audit.jsonl"
        assert audit_path.exists()

        lines = audit_path.read_text().strip().split("\n")
        assert len(lines) == 2

        for line in lines:
            entry = json.loads(line)
            assert "ts" in entry
            assert "action" in entry
            assert "efe" in entry
            assert "budget_left" in entry
            assert "result" in entry
            assert "killed" in entry
            assert "refused" in entry

    def test_post_goal_called_and_posted_reflects_return(self, tmp_path):
        """Test post_goal callable is called and posted reflects its return."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda = Agenda(k=2, wall_budget_s=10.0)

        probes = {a: (lambda: 1.0) for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        # Test post_goal returns True
        post_goal_results = []
        def post_goal_true(d):
            post_goal_results.append(("true", d))
            return True

        result_true = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[1.0, 0.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=post_goal_true,
            state_dir=str(state_dir),
            now=time.time(),
        )
        assert result_true["posted"] is True
        assert len(post_goal_results) == 1

        # Test post_goal returns False
        post_goal_results.clear()
        def post_goal_false(d):
            post_goal_results.append(("false", d))
            return False

        result_false = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 1.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=post_goal_false,
            state_dir=str(state_dir),
            now=time.time() + 10,
        )
        assert result_false["posted"] is False
        assert len(post_goal_results) == 1

    def test_invalid_action_refused_never_executed(self, tmp_path):
        """Test action not in ACTIONS is refused and never executed."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda = Agenda(k=2, wall_budget_s=10.0)

        probe_called = {"valid": 0, "invalid": 0}

        def valid_probe():
            probe_called["valid"] += 1
            return 1.0

        def invalid_probe():
            probe_called["invalid"] += 1
            return 999.0

        probes = {
            "probe_grid_freshness": valid_probe,
            "invalid_action": invalid_probe,  # not in ACTIONS
            "noop": lambda: 0.0,
        }

        # Make invalid action have artificially low EFE by not providing valid probes for others
        # But since it's not in ACTIONS, it should be refused
        result = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 0.0],
            confidence=0.5,
            explore=0.5,
            probes=probes,
            post_goal=lambda d: True,
            state_dir=str(state_dir),
            now=time.time(),
        )

        assert "invalid_action" in result["refused"]
        assert probe_called["invalid"] == 0  # never executed
        assert probe_called["valid"] >= 0  # some valid action may have run
        assert result["action"] != "invalid_action"

    def test_snapshot_restore_round_trip(self, tmp_path):
        """Test snapshot/restore round trip preserves all state."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda1 = Agenda(k=3, max_per_hour=5, wall_budget_s=1.5)

        # Run a few steps to build up state
        probes = {a: (lambda: 1.0) for a in ACTIONS}
        probes["noop"] = lambda: 0.0

        for i in range(3):
            agenda1.step(
                z_self=[float(i), 0.0, 0.0],
                z_goal=[1.0, 1.0, 1.0],
                confidence=0.5,
                explore=0.5,
                probes=probes,
                post_goal=lambda d: True,
                state_dir=str(state_dir),
                now=time.time() + i * 10,
            )

        snap = agenda1.snapshot()

        # Create new agenda and restore
        agenda2 = Agenda(k=2)  # different initial params
        agenda2.restore(snap)

        # All fields should match
        assert agenda2.k == agenda1.k
        assert agenda2.max_per_hour == agenda1.max_per_hour
        assert agenda2.wall_budget_s == agenda1.wall_budget_s
        assert agenda2._effect_mean == agenda1._effect_mean
        assert agenda2._effect_var == agenda1._effect_var
        assert agenda2._effect_count == agenda1._effect_count
        assert agenda2._executed_ts == agenda1._executed_ts

        # RNG state should match - next random() should be identical
        assert agenda2._rng.getstate() == agenda1._rng.getstate()
        assert agenda2._rng.random() == agenda1._rng.random()

    def test_probe_slower_than_wall_budget_does_not_count(self, tmp_path):
        """Test probe exceeding wall_budget_s returns 0.0 and doesn't update effects."""
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        agenda = Agenda(k=2, wall_budget_s=0.01)  # 10ms budget

        def slow_probe():
            time.sleep(0.05)  # 50ms > 10ms budget
            return 42.0

        def fast_probe():
            return 1.0

        # Make slow_probe the only valid action with low EFE
        probes = {
            "probe_grid_freshness": slow_probe,
            "noop": lambda: 0.0,
        }
        # Other actions not provided -> skipped

        # Set up effects so probe_grid_freshness is chosen
        agenda._effect_mean["probe_grid_freshness"] = [0.0, 0.0]
        agenda._effect_var["probe_grid_freshness"] = [0.1, 0.1]
        agenda._effect_count["probe_grid_freshness"] = 1

        # Other actions have high variance
        for a in ACTIONS:
            if a != "probe_grid_freshness" and a != "noop":
                agenda._effect_var[a] = [10.0, 10.0]

        before_mean = list(agenda._effect_mean["probe_grid_freshness"])
        before_count = agenda._effect_count["probe_grid_freshness"]

        result = agenda.step(
            z_self=[0.0, 0.0],
            z_goal=[0.0, 0.0],
            confidence=0.9,
            explore=0.1,
            probes=probes,
            post_goal=lambda d: True,
            state_dir=str(state_dir),
            now=time.time(),
        )

        # Probe exceeded wall budget -> result should be 0.0
        assert result["result"] == 0.0
        assert result["action"] == "probe_grid_freshness"

        # Effects should NOT be updated (probe treated as failed)
        assert agenda._effect_mean["probe_grid_freshness"] == before_mean
        assert agenda._effect_count["probe_grid_freshness"] == before_count


if __name__ == "__main__":
    pytest.main([__file__, "-v"])