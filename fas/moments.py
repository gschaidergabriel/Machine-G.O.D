"""Moment capture, sealing, replay, and storage for ECA."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from copy import deepcopy

from .context import activation
from .eca import ECA, verify_chain
from .language import CONCEPTS, digest


def seal(m: dict) -> dict:
    """Add sha256 = digest of the dict without it."""
    body = {k: v for k, v in m.items() if k != "sha256"}
    m = dict(m)
    m["sha256"] = digest(body)
    return m


def seal_ok(m: dict) -> bool:
    """Verify the seal."""
    if "sha256" not in m:
        return False
    body = {k: v for k, v in m.items() if k != "sha256"}
    return digest(body) == m["sha256"]


def _field_entropy_bits(f) -> float:
    rows = [{"concept": CONCEPTS[i], "weight": max(1, round(1000 * v)), "source": "field"}
            for i, v in enumerate(f) if v > 0.01]
    if not rows:
        return 0.0
    return activation(rows)["entropy_bits"]


def _field_top3(f):
    vals = [(CONCEPTS[i], v) for i, v in enumerate(f) if v > 0]
    return sorted(vals, key=lambda t: -t[1])[:3]


def capture(eca: ECA, report: list) -> dict:
    """Create a sealed moment from ECA state and self-report."""
    snap = eca.snapshot(keep=16)
    receipts_window = eca.receipts[-16:] if eca.receipts else []
    rec = eca.receipts[-1] if eca.receipts else {}
    last_x = rec.get("x", {})
    # cause counts over the window
    cause_counts = {}
    for r in receipts_window:
        cause = r.get("cause", "endogenous")
        cause_counts[cause] = cause_counts.get(cause, 0) + 1
    fires_in_window = sum(1 for r in receipts_window if r.get("fired"))

    observables = {
        "n": eca.n,
        "verdict": rec.get("verdict", "RUNNING"),
        "A": rec.get("A"),
        "x": {k: round(v, 6) for k, v in last_x.items()} if last_x else {},
        "F": round(eca.F, 6),
        "fires_in_window": fires_in_window,
        "cause_counts": cause_counts,
        "field_top3": _field_top3(eca.f),
        "field_entropy_bits": round(_field_entropy_bits(eca.f), 6),
    }

    m = {
        "schema": "fas.moment/1",
        "mode": "SHADOW",
        "authority": "none",
        "wall_time": time.time(),
        "snapshot": snap,
        "receipts_window": receipts_window,
        "report": report,
        "observables": observables,
    }
    return seal(m)


def replay(m: dict, candidates: list, *, allow=()) -> dict:
    """Restore the snapshot and return ONE new evaluate() receipt."""
    if not seal_ok(m):
        raise ValueError("seal_ok failed")
    snap = m["snapshot"]
    # Restore ECA from snapshot
    eca = ECA.restore(snap, candidates, allow=allow)
    # One evaluation with no new input
    rec = eca.evaluate()
    # Verify the parent link continues the chain
    if receipts_window := m.get("receipts_window"):
        if rec.get("parent") != receipts_window[-1]["receipt_sha256"]:
            raise ValueError("replay parent link broken")
    return rec


class MomentStore:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS eca_moments (
                    id TEXT PRIMARY KEY,
                    sha TEXT NOT NULL,
                    payload TEXT NOT NULL
                )
            """)
            db.commit()

    def add(self, m: dict) -> str:
        """Idempotent add; returns id (sha256[:12]). Keeps at most 200 newest rows."""
        if not seal_ok(m):
            raise ValueError("seal_ok failed")
        sha = m["sha256"]
        mid = sha[:12]
        payload = json.dumps(m, separators=(",", ":"), sort_keys=True)
        with sqlite3.connect(self.path) as db:
            # Idempotent insert
            db.execute("INSERT OR IGNORE INTO eca_moments (id, sha, payload) VALUES (?, ?, ?)",
                       (mid, sha, payload))
            # Enforce cap of 200 newest
            db.execute("""
                DELETE FROM eca_moments
                WHERE rowid NOT IN (
                    SELECT rowid FROM eca_moments ORDER BY rowid DESC LIMIT 200
                )
            """)
            db.commit()
        return mid

    def list(self) -> list:
        """Return [{id, n, verdict, A, wall_time}] oldest first."""
        # shortcut: parses every payload (~57 ms at the 200 cap, measured); add summary columns when the cap or polling rate grows
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT id, payload FROM eca_moments ORDER BY rowid ASC").fetchall()
        out = []
        for row in rows:
            try:
                m = json.loads(row["payload"])
                obs = m.get("observables", {})
                out.append({
                    "id": row["id"],
                    "n": obs.get("n"),
                    "verdict": obs.get("verdict"),
                    "A": obs.get("A"),
                    "wall_time": m.get("wall_time"),
                })
            except Exception:
                continue
        return out

    def get(self, mid: str) -> dict | None:
        """Return moment or None (missing, bad JSON, or seal_ok false)."""
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT payload FROM eca_moments WHERE id = ?", (mid,)).fetchone()
        if not row:
            return None
        try:
            m = json.loads(row["payload"])
            if not seal_ok(m):
                return None
            return m
        except Exception:
            return None
