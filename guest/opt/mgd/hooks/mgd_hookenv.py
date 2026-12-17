#!/usr/bin/env python3
"""MGD hook environment (imported first by every ported hook; stdlib only, never raises, no output).
The host settings carry host paths in env (UDB_DB_PATH, MERKE_DB, FRANK3_DATA, ... pointing into the host). Those must NEVER win inside the VM (and never reach a host DB
when a hook is run on the host for a test): every DB variable is forced to the ONE guest unified.db (MGD_UNIFIED_DB, default ~/.local/share/agentzero/unified.db = the
brain disk). Escape hatch for a deliberate override: MGD_HOOKS_KEEP_ENV=1.
Model calls never go anywhere but the omnipool (see mgd_omni.py); this module sets no model path, port or key."""
import os

HOME = os.path.expanduser("~")
DB = os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
DB_VARS = ("UDB_DB_PATH", "MERKE_DB", "RAUM_SICHT_DB", "FREEZWANG_DB")


def apply(environ=None):
    e = os.environ if environ is None else environ
    try:
        if e.get("MGD_HOOKS_KEEP_ENV") != "1":
            for v in DB_VARS:
                e[v] = DB
            e["FRANK3_DATA"] = os.path.dirname(DB)
            e["BRAIN_DB"] = os.path.join(HOME, ".mgd", "andreas-brain.db")
            e["ORCH_HOME"] = os.path.join(HOME, ".claude", "orchestrator")
        e.setdefault("MGD_HOOKS_DIR", os.path.dirname(os.path.abspath(__file__)))
    except Exception:
        pass
    return e


apply()
