"""Active inference agenda for GRF self-model (Friston 2010; Friston et al. 2015).
Action whitelist: probe_grid_freshness, probe_retina_age, probe_action_errors, replay_small, noop.
EFE(a) = risk + ambiguity - epistemic. Stdlib only."""
import os
import json
import time
import random
from pathlib import Path
from typing import Callable, Dict, List, Tuple, Optional


ACTIONS = (
    "probe_grid_freshness",
    "probe_retina_age",
    "probe_action_errors",
    "replay_small",
    "noop",
)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


class Agenda:
    def __init__(
        self,
        k: int = 4,
        max_per_hour: Optional[int] = None,
        wall_budget_s: float = 2.0,
    ):
        self.k = k
        self.max_per_hour = int(os.environ.get("MGD_GRF_AGENDA_MAX_PER_H", max_per_hour or 12))
        self.wall_budget_s = wall_budget_s

        # Per-action learned mean effect on z (k-dim vector) and running variance
        self._effect_mean: Dict[str, List[float]] = {a: [0.0] * k for a in ACTIONS}
        self._effect_var: Dict[str, List[float]] = {a: [1.0] * k for a in ACTIONS}
        self._effect_count: Dict[str, int] = {a: 0 for a in ACTIONS}

        # Budget tracking: list of timestamps of executed actions
        self._executed_ts: List[float] = []

        # RNG for tie-breaking and exploration noise
        self._rng = random.Random(1337)

    def _budget_left(self, now: float) -> int:
        """Return remaining budget slots in the last hour."""
        cutoff = now - 3600.0
        self._executed_ts = [t for t in self._executed_ts if t > cutoff]
        return max(0, self.max_per_hour - len(self._executed_ts))

    def _check_kill(self, state_dir: str) -> bool:
        """Check if kill file exists (AGENDA_KILL or global KILL)."""
        kill_files = [
            Path(state_dir) / "AGENDA_KILL",
            Path(state_dir) / "KILL",
        ]
        return any(f.exists() for f in kill_files)

    def _audit_log(
        self,
        state_dir: str,
        action: str,
        efe_table: Dict[str, float],
        budget_left: int,
        result: float,
        killed: bool,
        refused: bool,
        now: float,
    ) -> None:
        """Append audit entry to agenda_audit.jsonl."""
        audit_path = Path(state_dir) / "agenda_audit.jsonl"
        entry = {
            "ts": now,
            "action": action,
            "efe": efe_table,
            "budget_left": budget_left,
            "result": result,
            "killed": killed,
            "refused": refused,
        }
        try:
            with audit_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, separators=(",", ":")) + "\n")
        except Exception:
            pass  # audit is best-effort

    def _predict_z(self, action: str, z_self: List[float]) -> List[float]:
        """Predict z after taking action: z_self + learned mean effect."""
        mean = self._effect_mean[action]
        return [z_self[i] + mean[i] for i in range(self.k)]

    def _compute_efe(
        self,
        action: str,
        z_self: List[float],
        z_goal: List[float],
        confidence: float,
        explore: float,
    ) -> Tuple[float, float, float]:
        """Compute EFE components: risk, ambiguity, epistemic. Return (risk, ambiguity, epistemic)."""
        z_pred = self._predict_z(action, z_self)

        # risk = ||z_pred - z_goal||^2
        risk = sum((z_pred[i] - z_goal[i]) ** 2 for i in range(self.k))

        # ambiguity = sum of per-dim variance (uncertainty in effect)
        ambiguity = sum(self._effect_var[action])

        # epistemic = predicted info gain = variance * (1 - confidence) * explore
        epistemic = ambiguity * (1.0 - confidence) * explore

        return risk, ambiguity, epistemic

    def step(
        self,
        z_self: List[float],
        z_goal: List[float],
        confidence: float,
        explore: float,
        probes: Dict[str, Callable[[], float]],
        post_goal: Callable[[Dict], bool],
        state_dir: str,
        now: float,
    ) -> Dict:
        """
        Choose action by argmin EFE, execute probe, update effects, audit.
        Returns dict with keys: action, efe, posted, result, killed, budget_left, refused.
        """
        # Validate action whitelist
        valid_probes = {name: fn for name, fn in probes.items() if name in ACTIONS}
        refused_actions = [name for name in probes if name not in ACTIONS]

        # Initialize result dict
        result = {
            "action": "noop",
            "efe": {},
            "posted": False,
            "result": None,  # None = no probe ran (kill file, budget); a number only after a real probe
            "killed": False,
            "budget_left": self._budget_left(now),
            "refused": refused_actions,
        }

        # Check kill file
        if self._check_kill(state_dir):
            result["killed"] = True
            self._audit_log(state_dir, "none", {}, result["budget_left"], 0.0, True, bool(refused_actions), now)
            return result

        # Check budget
        budget_left = result["budget_left"]
        if budget_left <= 0:
            self._audit_log(state_dir, "none", {}, budget_left, 0.0, False, bool(refused_actions), now)
            return result

        # Compute EFE for each valid action
        efe_table = {}
        best_action = "noop"
        best_efe = float("inf")

        for action in ACTIONS:
            if action not in valid_probes and action != "noop":
                continue
            risk, ambiguity, epistemic = self._compute_efe(action, z_self, z_goal, confidence, explore)
            efe = risk + ambiguity - epistemic
            efe_table[action] = efe
            if efe < best_efe:
                best_efe = efe
                best_action = action

        result["efe"] = efe_table
        result["action"] = best_action

        # Post goal to workspace/DB
        goal_dict = {
            "action": best_action,
            "z_self": z_self,
            "z_goal": z_goal,
            "ts": now,
        }
        posted = post_goal(goal_dict)
        result["posted"] = posted

        # Execute probe (with wall-time budget)
        probe_result = 0.0
        start = time.time()
        try:
            if best_action == "noop":
                probe_result = 0.0
            else:
                probe_fn = valid_probes.get(best_action)
                if probe_fn is not None:
                    probe_result = float(probe_fn())
        except Exception:
            probe_result = 0.0
        elapsed = time.time() - start

        # Wall-time check
        timed_out = elapsed > self.wall_budget_s
        if timed_out:
            probe_result = 0.0  # treat as failed; a timed-out probe teaches nothing

        result["result"] = probe_result

        # Update learned effect: effect = z_next - z_self (approximated by probe_result as scalar signal)
        # We treat probe_result as a scalar reward signal; distribute across dimensions with noise
        if best_action != "noop" and not timed_out:
            count = self._effect_count[best_action]
            for i in range(self.k):
                # Running mean update
                old_mean = self._effect_mean[best_action][i]
                # Use probe_result as a proxy for effect magnitude with dimension-specific noise
                dim_signal = probe_result * (0.5 + 0.5 * self._rng.random())
                new_mean = old_mean + (dim_signal - old_mean) / (count + 1)
                self._effect_mean[best_action][i] = new_mean

                # Running variance update (Welford)
                old_var = self._effect_var[best_action][i]
                new_var = old_var + (dim_signal - old_mean) * (dim_signal - new_mean) / max(1, count)
                self._effect_var[best_action][i] = max(1e-6, new_var)

            self._effect_count[best_action] = count + 1

        # Record execution timestamp
        self._executed_ts.append(now)
        result["budget_left"] = self._budget_left(now)

        # Audit
        self._audit_log(state_dir, best_action, efe_table, self._budget_left(now), probe_result, False, bool(refused_actions), now)

        return result

    def snapshot(self) -> Dict:
        return {
            "k": self.k,
            "max_per_hour": self.max_per_hour,
            "wall_budget_s": self.wall_budget_s,
            "effect_mean": {a: list(v) for a, v in self._effect_mean.items()},
            "effect_var": {a: list(v) for a, v in self._effect_var.items()},
            "effect_count": dict(self._effect_count),
            "executed_ts": list(self._executed_ts),
            "rng_state": self._rng.getstate(),
        }

    def restore(self, d: Dict) -> None:
        self.k = d["k"]
        self.max_per_hour = d["max_per_hour"]
        self.wall_budget_s = d["wall_budget_s"]
        self._effect_mean = {a: list(v) for a, v in d["effect_mean"].items()}
        self._effect_var = {a: list(v) for a, v in d["effect_var"].items()}
        self._effect_count = dict(d["effect_count"])
        self._executed_ts = list(d["executed_ts"])
        rs = d["rng_state"]  # JSON turns the state tuple into lists
        self._rng.setstate((rs[0], tuple(rs[1]), rs[2]))
