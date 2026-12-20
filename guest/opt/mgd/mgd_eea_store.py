#!/usr/bin/env python3
"""Append-only measurement/event tables, deterministic numeric replay and hash-addressed receipts of the FRANKENSTEIN EEA v1.0 spec (11.8, 11.12).
Own sqlite file (never the shared unified.db). Functional design only. Tests: test_mgd_eea_store.py."""
import hashlib, json, sqlite3, time, uuid
from mgd_eea_math import q_step

SCHEMA_VERSION = 1
TABLES = ("state_frames", "internal_events", "emergence_measurements", "ignition_decisions", "workspace_broadcasts", "organ_uptake", "reentry_edges", "intervention_trials", "functional_receipts")


class Store:
    def __init__(self, path, clock=time.time):
        self.clock, self.epoch, self.last_ts = clock, uuid.uuid4().hex[:12], 0.0
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.execute("PRAGMA journal_mode=WAL")
        for t in TABLES:
            self.c.execute("CREATE TABLE IF NOT EXISTS %s (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, epoch TEXT, schema_version INTEGER, parent TEXT, body TEXT)" % t)
            for op in ("UPDATE", "DELETE"):
                self.c.execute("CREATE TRIGGER IF NOT EXISTS %s_no_%s BEFORE %s ON %s BEGIN SELECT RAISE(ABORT, 'append-only'); END" % (t, op.lower(), op, t))
        self.c.commit()

    def append(self, table, body, parent=None):
        if table not in TABLES:
            raise ValueError("unknown table " + str(table))
        ts = max(self.clock(), self.last_ts + 1e-6)
        self.last_ts = ts
        cur = self.c.execute("INSERT INTO %s (ts, epoch, schema_version, parent, body) VALUES (?,?,?,?,?)" % table,
                             (ts, self.epoch, SCHEMA_VERSION, "%s:%d" % parent if parent else None, json.dumps(body, sort_keys=True)))
        self.c.commit()
        return cur.lastrowid

    def rows(self, table):
        if table not in TABLES:
            raise ValueError("unknown table " + str(table))
        cur = self.c.execute("SELECT id, ts, epoch, schema_version, parent, body FROM %s ORDER BY id" % table)
        return [dict(zip(("id", "ts", "epoch", "schema_version", "parent"), r[:5]), body=json.loads(r[5])) for r in cur.fetchall()]


def replay_q(inputs, params):
    """deterministic fold of the numeric state engine over recorded inputs"""
    q, out = params["q0"], []
    for i in inputs:
        q = q_step(q, i["dt"], params["gamma"], i["p_info"], i["p_affect"], i["p_novel"], i["learn"])
        out.append(q)
        q *= i.get("scale", 1.0)            # post-ignition pressure release, logged as an input so the replay is exact
    return out


def _h(kind, payload):
    return hashlib.sha256(json.dumps({"kind": kind, "payload": payload}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def receipt(kind, payload):
    return {"kind": kind, "payload": payload, "hash": _h(kind, payload)}


def verify_receipt(r):
    return r.get("hash") == _h(r.get("kind"), r.get("payload"))
