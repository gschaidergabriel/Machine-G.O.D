"""World health checks and GRID frame reader for FAS."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request
from copy import deepcopy
from typing import Callable

from .language import CONCEPTS

GRID_DB = os.environ.get("MG_FASGWT_GRID_DB", os.path.expanduser("~/.local/share/agentzero/unified.db"))


def _ro(path: str) -> sqlite3.Connection:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)


def grid_head(path: str) -> tuple[int, float | None]:
    try:
        con = _ro(path)
        cur = con.cursor()
        cur.execute("SELECT id, ts FROM f3_grid_v2_log ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        con.close()
        if row:
            return (row[0], row[1])
        return (0, None)
    except Exception:
        return (0, None)


def read_frames(path: str, after_id: int, limit: int = 64) -> tuple[list[dict], int]:
    if not os.path.exists(path):
        return ([], after_id)
    frames = []
    try:
        con = _ro(path)
        cur = con.cursor()
        cur.execute("SELECT id, legacy_winner, abstain, max_score, thresh FROM f3_grid_v2_log WHERE id > ? ORDER BY id LIMIT ?", (after_id, int(limit)))
        rows = cur.fetchall()
        con.close()
        for row in rows:
            wid = row[1]
            thresh = row[4]
            if thresh and thresh > 0:
                max_score = round(min(1.0, 0.5 * row[3] / thresh), 6)
            else:
                max_score = 0.0
            frames.append({
                "winner": wid if wid else None,
                "abstain": bool(row[2]),
                "max_score": max_score,
                "thresh": 0.5,
                "step": row[0]
            })
        cursor = rows[-1][0] if rows else after_id
        return (frames, cursor)
    except Exception:
        return ([], after_id)


def checks(*, grid_db: str = GRID_DB, pool_url: str = "http://127.0.0.1:8799/health", now: float | None = None, run: Callable = subprocess.run) -> list[dict]:
    now = now or time.time()
    results = []

    # units_failed check
    try:
        cp = run(["systemctl", "--user", "--failed", "--plain", "--no-legend"], capture_output=True, text=True, timeout=3)
        if cp.returncode != 0:
            results.append({"id": "units_failed", "ok": None, "value": None, "units": []})
        else:
            names = []
            for line in cp.stdout.strip().split("\n"):
                if line:
                    name = line.split()[0]
                    if re.fullmatch(r"[A-Za-z0-9_.@-]{1,80}", name):
                        names.append(name)
            count = len(names)
            results.append({"id": "units_failed", "ok": count == 0, "value": count, "units": sorted(names)})
    except Exception:
        results.append({"id": "units_failed", "ok": None, "value": None, "units": []})

    # disk check
    try:
        usage = shutil.disk_usage("/")
        value = round(100 * usage.used / usage.total, 1)
        results.append({"id": "disk", "ok": value < 90, "value": value})
    except Exception:
        results.append({"id": "disk", "ok": None, "value": None})

    # mem check
    try:
        meminfo = {}
        with open("/proc/meminfo") as f:
            for line in f:
                if ":" in line:
                    k, v = line.split(":", 1)
                    parts = v.strip().split()
                    if parts:
                        meminfo[k] = int(parts[0])
        if "MemAvailable" in meminfo and "MemTotal" in meminfo:
            value = round(meminfo["MemAvailable"] / meminfo["MemTotal"], 3)
            results.append({"id": "mem", "ok": value > 0.10, "value": value})
        else:
            results.append({"id": "mem", "ok": None, "value": None})
    except Exception:
        results.append({"id": "mem", "ok": None, "value": None})

    # load check
    try:
        load = round(os.getloadavg()[0], 2)
        ok = load < 2 * os.cpu_count()
        results.append({"id": "load", "ok": ok, "value": load})
    except Exception:
        results.append({"id": "load", "ok": None, "value": None})

    # pool check
    if pool_url:
        try:
            resp = urllib.request.urlopen(pool_url, timeout=1)
            status = resp.status
            results.append({"id": "pool", "ok": status == 200, "value": status})
        except Exception:
            results.append({"id": "pool", "ok": False, "value": None})

    # grid_live check
    max_id, last_ts = grid_head(grid_db)
    if last_ts is None:
        results.append({"id": "grid_live", "ok": None, "value": None})
    else:
        age = round(now - last_ts)
        ok = None if age > 3600 else True
        results.append({"id": "grid_live", "ok": ok, "value": age})

    return results


def failing(checks: list[dict]) -> list[str]:
    tokens = []
    for c in checks:
        if c["ok"] is False:
            units = c.get("units", [])
            if units:
                for u in units:
                    tokens.append(f"units_failed:{u}")
            else:
                tokens.append(c["id"])
    return sorted(tokens)


def world_state(checks: list[dict], base: dict) -> dict:
    state = deepcopy(base)
    tokens = failing(checks)
    if not tokens:
        if any(c["ok"] is True for c in checks):
            rev = "w-ok"
            status = "pass"
        else:
            rev = "w-ok"
            status = "unknown"
    else:
        h = hashlib.sha256("|".join(tokens).encode()).hexdigest()[:12]
        rev = "w-" + h
        status = "fail"
    state["revision"] = rev
    state["verified"] = ["w-ok"]
    state["test"] = {"id": "world-health", "revision": rev, "status": status}
    state["heard"] = None
    return state


def evidence(checks: list[dict]) -> dict[str, float]:
    n_fail = sum(1 for c in checks if c["ok"] is False)
    n_unk = sum(1 for c in checks if c["ok"] is None)
    n = len(checks) or 1
    if n_fail:
        ev = {"failure": min(1.0, .4 + .2 * n_fail), "test": .4, "recall": .3}
    else:
        ev = {"stable": .3}
    if n_unk:
        ev["uncertain"] = round(min(1.0, n_unk / n), 3)
    return ev


def surprise(prev: list[str], cur: list[str]) -> float:
    a, b = set(prev), set(cur)
    if not a and not b:
        return 0.0
    union = len(a | b)
    return 1.0 - len(a & b) / union if union else 0.0