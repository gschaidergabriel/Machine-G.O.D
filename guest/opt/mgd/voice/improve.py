"""Bounded self-improvement of human-likeness parameters (stdlib only)."""
import os
import random
import sqlite3
from typing import Any, Dict, List, Optional, Tuple


PROTECTED_SUBSTRINGS = ("block", "owner", "ceiling", "gate", "consent")


class Improver:
    def __init__(
        self,
        db_path: str,
        bounds: Dict[str, Tuple[float, float, float]],
        clock,
        kill_flag: Optional[str] = None,
        min_ratings: int = 8,
        margin: float = 0.3,
        step_frac: float = 0.1,
    ):
        self.db_path = db_path
        self.bounds = bounds
        self.clock = clock
        self.kill_flag = kill_flag
        self.min_ratings = min_ratings
        self.margin = margin
        self.step_frac = step_frac

        for name in bounds:
            if any(sub in name for sub in PROTECTED_SUBSTRINGS):
                raise ValueError(f"protected name: {name}")

        self._init_db()
        self._load_state()

    def _init_db(self) -> None:
        con = sqlite3.connect(self.db_path)
        con.execute("""
            CREATE TABLE IF NOT EXISTS improve_params (
                param TEXT PRIMARY KEY,
                value REAL NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS improve_ledger (
                ts INTEGER NOT NULL,
                param TEXT NOT NULL,
                old REAL NOT NULL,
                new REAL NOT NULL,
                decision TEXT NOT NULL,
                evidence TEXT NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS improve_ratings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sample_id TEXT NOT NULL,
                param_hash TEXT NOT NULL,
                score INTEGER NOT NULL,
                rater TEXT NOT NULL,
                ts INTEGER NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS improve_proxies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                param_hash TEXT NOT NULL,
                metrics TEXT NOT NULL,
                ts INTEGER NOT NULL
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS improve_generations (
                gen INTEGER PRIMARY KEY,
                params TEXT NOT NULL
            )
        """)
        con.commit()
        con.close()

    def _params_hash(self, params: Dict[str, float]) -> str:
        return "|".join(f"{k}={params[k]}" for k in sorted(params.keys()))

    def _load_state(self) -> None:
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT MAX(gen) FROM improve_generations").fetchone()
        if row and row[0] is not None:
            self.current_gen = row[0]
            params_row = con.execute("SELECT params FROM improve_generations WHERE gen = ?", (self.current_gen,)).fetchone()
            if params_row:
                self.current_params = eval(params_row[0])
            else:
                self.current_params = {k: v[2] for k, v in self.bounds.items()}
                self.current_gen = 0
        else:
            self.current_params = {k: v[2] for k, v in self.bounds.items()}
            self.current_gen = 0
            con.execute("INSERT INTO improve_generations (gen, params) VALUES (0, ?)", (str(self.current_params),))
            con.commit()
        self.previous_params = self.current_params.copy()
        con.close()

    def _save_state(self, gen: int, params: Dict[str, float]) -> None:
        con = sqlite3.connect(self.db_path)
        con.execute("INSERT OR REPLACE INTO improve_generations (gen, params) VALUES (?, ?)", (gen, str(params)))
        con.commit()
        con.close()

    def _log_ledger(self, param: str, old: float, new: float, decision: str, evidence: str) -> None:
        con = sqlite3.connect(self.db_path)
        ts = self.clock()
        con.execute(
            "INSERT INTO improve_ledger (ts, param, old, new, decision, evidence) VALUES (?, ?, ?, ?, ?, ?)",
            (ts, param, old, new, decision, evidence),
        )
        con.commit()
        con.close()

    def current(self) -> Dict[str, float]:
        return self.current_params.copy()

    def record_rating(self, sample_id: str, params: Dict[str, float], score: int, rater: str) -> None:
        if not (1 <= score <= 5):
            raise ValueError("score must be 1..5")
        param_hash = self._params_hash(params)
        con = sqlite3.connect(self.db_path)
        ts = self.clock()
        con.execute(
            "INSERT INTO improve_ratings (sample_id, param_hash, score, rater, ts) VALUES (?, ?, ?, ?, ?)",
            (sample_id, param_hash, score, rater, ts),
        )
        con.commit()
        con.close()

    def record_proxy(self, params: Dict[str, float], metrics: Dict[str, float]) -> None:
        param_hash = self._params_hash(params)
        con = sqlite3.connect(self.db_path)
        ts = self.clock()
        con.execute(
            "INSERT INTO improve_proxies (param_hash, metrics, ts) VALUES (?, ?, ?)",
            (param_hash, str(metrics), ts),
        )
        con.commit()
        con.close()

    def _count_owner_ratings(self, params: Dict[str, float]) -> Tuple[int, List[int]]:
        param_hash = self._params_hash(params)
        con = sqlite3.connect(self.db_path)
        rows = con.execute(
            "SELECT score FROM improve_ratings WHERE param_hash = ? AND rater = 'owner'",
            (param_hash,),
        ).fetchall()
        con.close()
        scores = [r[0] for r in rows]
        return len(scores), scores

    def propose(self, seed: int) -> Optional[Dict[str, Any]]:
        if self.kill_flag and os.path.exists(self.kill_flag):
            return None

        count, owner_scores = self._count_owner_ratings(self.current_params)
        if count < self.min_ratings:
            return None

        param_names = list(self.bounds.keys())
        random.seed(seed)
        param = random.choice(param_names)
        lo, hi, _ = self.bounds[param]
        old = self.current_params[param]
        max_step = self.step_frac * (hi - lo)
        delta = random.uniform(-max_step, max_step)
        new = max(lo, min(hi, old + delta))
        if new == old:
            new = max(lo, min(hi, old + (max_step if random.random() < 0.5 else -max_step)))

        self._log_ledger(param, old, new, "propose", f"seed={seed}")
        return {"param": param, "old": old, "new": new}

    def decide(self, candidate: Dict[str, Any], candidate_scores: List[int]) -> str:
        if len(candidate_scores) < self.min_ratings:
            self._log_ledger(candidate["param"], candidate["old"], candidate["new"], "rolled_back", "too_few_candidate_scores")
            return "rolled_back"

        _, current_scores = self._count_owner_ratings(self.current_params)
        if not current_scores:
            self._log_ledger(candidate["param"], candidate["old"], candidate["new"], "rolled_back", "no_current_scores")
            return "rolled_back"

        mean_current = sum(current_scores) / len(current_scores)
        mean_candidate = sum(candidate_scores) / len(candidate_scores)

        if mean_candidate >= mean_current + self.margin:
            self.previous_params = self.current_params.copy()
            self.current_params = self.current_params.copy()
            self.current_params[candidate["param"]] = candidate["new"]
            self.current_gen += 1
            self._save_state(self.current_gen, self.current_params)
            self._log_ledger(candidate["param"], candidate["old"], candidate["new"], "accepted", f"mean_cand={mean_candidate:.3f} mean_cur={mean_current:.3f}")
            return "accepted"
        else:
            self._log_ledger(candidate["param"], candidate["old"], candidate["new"], "rolled_back", f"mean_cand={mean_candidate:.3f} mean_cur={mean_current:.3f}")
            return "rolled_back"

    def rollback(self) -> None:
        if self.current_gen > 0:
            self.current_gen -= 1
            self.current_params = self.previous_params.copy()
            self._save_state(self.current_gen, self.current_params)
            self._log_ledger("", 0.0, 0.0, "rollback", f"gen={self.current_gen}")

    def set(self, name: str, value: float) -> None:
        if name not in self.bounds:
            raise PermissionError(f"param not in bounds: {name}")
        lo, hi, _ = self.bounds[name]
        if not (lo <= value <= hi):
            raise ValueError(f"value out of bounds: {value} not in [{lo}, {hi}]")
        self.current_params[name] = value
        self.current_gen += 1
        self._save_state(self.current_gen, self.current_params)
        self._log_ledger(name, self.previous_params.get(name, value), value, "set", "manual")
