#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_store.py: append-only measurement/event tables, deterministic replay of the numeric state engine, hash-addressed VGP receipts (EEA spec 11.8, 11.12)."""
import os, sqlite3, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_store as S


class Clock:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): self.t += 1.0; return self.t


def mk():
    d = tempfile.mkdtemp()
    return S.Store(os.path.join(d, "eea.db"), clock=Clock()), d


def test_tables_exist_with_schema_version_and_epoch():
    s, _ = mk()
    for t in ("state_frames", "internal_events", "emergence_measurements", "ignition_decisions", "workspace_broadcasts", "organ_uptake", "reentry_edges", "intervention_trials", "functional_receipts"):
        i = s.append(t, {"x": 1})
        r = s.rows(t)[-1]
        assert r["id"] == i and r["schema_version"] == S.SCHEMA_VERSION and r["epoch"] == s.epoch and r["ts"] > 0, (t, r)
    try:
        s.append("not_a_table", {}); assert False
    except ValueError:
        pass


def test_append_only_update_and_delete_are_refused_by_the_database():
    s, d = mk()
    s.append("ignition_decisions", {"ignite": True})
    c = sqlite3.connect(os.path.join(d, "eea.db"))
    for sql in ("UPDATE ignition_decisions SET body='{}'", "DELETE FROM ignition_decisions"):
        try:
            c.execute(sql); c.commit(); assert False, sql
        except sqlite3.DatabaseError:
            pass
    assert len(s.rows("ignition_decisions")) == 1


def test_timestamps_are_monotonic_and_parents_are_kept():
    s, _ = mk()
    a = s.append("internal_events", {"type": "AFFECT_CHANGED"})
    b = s.append("ignition_decisions", {"ignite": False}, parent=("internal_events", a))
    ts = [r["ts"] for r in s.rows("internal_events") + s.rows("ignition_decisions")]
    assert ts == sorted(ts) and s.rows("ignition_decisions")[0]["parent"] == "internal_events:%d" % a and b > 0


def test_numeric_replay_is_deterministic():
    inputs = [{"dt": 0.5, "p_info": 0.2 * (i % 3), "p_affect": 0.1 * i % 1.0, "p_novel": 0.5, "learn": 0.4} for i in range(200)]
    p = {"gamma": 0.4, "q0": 0.0}
    a = S.replay_q(inputs, p); b = S.replay_q(inputs, p)
    assert a == b and len(a) == 200 and a[-1] > 0
    s, _ = mk()
    for i, x in enumerate(inputs):
        s.append("state_frames", dict(x, q=a[i]))
    assert [r["body"]["q"] for r in s.rows("state_frames")] == a                  # the log reproduces the final state
    assert S.replay_q([dict(x) for x in inputs], p)[-1] == a[-1]


def test_receipt_is_hash_addressed_and_tamper_evident():
    r = S.receipt("param_change", {"theta": [0.1, 0.2], "j_before": 0.3, "j_after": 0.4})
    assert S.verify_receipt(r) and len(r["hash"]) == 64
    r2 = dict(r, payload=dict(r["payload"], j_after=9.9))
    assert not S.verify_receipt(r2)
    assert S.receipt("param_change", {"b": 1, "a": 2})["hash"] == S.receipt("param_change", {"a": 2, "b": 1})["hash"]       # canonical json


def main():
    import json, traceback
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn(); res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
