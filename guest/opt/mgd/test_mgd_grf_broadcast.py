#!/usr/bin/env python3
"""Acceptance checks for mgd_grf_broadcast.py. pytest: `pytest test_mgd_grf_broadcast.py`; standalone: `python3 test_mgd_grf_broadcast.py` prints {check: [PASS|FAIL, detail]} JSON."""
import json
import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_grf_broadcast as GB


SAMPLE_GRF = {
    "last": {
        "ts": 1797282439.837,
        "parts": {
            "self_model": {"z_self": [1.825198, 1.419749, 0.506812, -0.279322]},
            "valence": {"tonic_da": 0.500573, "V": 0.130329, "r": -0.003552},
            "narrative": {"regime": "drifting", "text": "regime drifting; z4 rising", "z_hat_next": [1.805303, 1.427794, 0.504402, -0.156599]},
            "meta_grid": {"confidence_self": 0.747500, "cells": {"router": {"a": 1.0, "b": 1.0, "mean": 0.5}, "valence": {"a": 57.0, "b": 45.0, "mean": 0.558824}, "narrative": {"a": 99.0, "b": 2.0, "mean": 0.980198}, "self_model": {"a": 97.0, "b": 5.0, "mean": 0.950980}}},
            "agenda": {"action": "noop", "budget_left": 1},
            "interest": {"topics": [["Self-Awareness In Neural Networks", 0.34], ["Self-supervised consciousness modeling", 0.1]], "reason": "high info gain"},
            "opinion": {"subject": "consciousness", "haltung": "The system exhibits self-modeling behavior consistent with functional consciousness.", "sicherheit": 0.72}
        }
    },
    "last_sleep": {"ts": 1797280000.0, "sleep": {"n": 5, "held_out": 2, "loss_before": 0.045, "loss_after": 0.038}}
}


def test_off_env_switch():
    os.environ["MGD_SELF_BROADCAST"] = "off"
    try:
        assert GB.off() is True
    finally:
        os.environ.pop("MGD_SELF_BROADCAST", None)


def test_off_file_switch():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_GRF_STATE"] = d
        Path = __import__("pathlib").Path
        (Path(d) / "KILL").write_text("")
        try:
            assert GB.off() is True
        finally:
            os.environ.pop("MGD_GRF_STATE", None)


def test_self_line_header_and_content():
    with tempfile.TemporaryDirectory() as d:
        prev = os.path.join(d, "grf_prev.json")
        out = GB.self_line(SAMPLE_GRF, prev)
        assert out.startswith("## GRF self-state (source /api/grf, step [grf ts=2026-"), out[:80]
        assert "weakest cell: router (mean 0.500, evidence 2)" in out
        assert "predicted next z: 1.805, 1.428, 0.504, -0.157" in out
        assert "last sleep: 2026-" in out and "improved" in out
        assert "not answered by this block, say you do not know." in out
        assert out.endswith("how that changes my answer.")   # world knowledge stays allowed (calibration), opinion is voiced


def test_self_line_continuity_dz_and_dtonic():
    with tempfile.TemporaryDirectory() as d:
        prev = os.path.join(d, "grf_prev.json")
        out1 = GB.self_line(SAMPLE_GRF, prev)
        # modify sample with newer ts and different values
        newer = json.loads(json.dumps(SAMPLE_GRF))
        newer["last"]["ts"] = 1797282500.0  # ~60s later
        newer["last"]["parts"]["self_model"]["z_self"] = [1.9, 1.5, 0.6, -0.2]
        newer["last"]["parts"]["valence"]["tonic_da"] = 0.51
        newer["last"]["parts"]["narrative"]["regime"] = "focused"
        out2 = GB.self_line(newer, prev)
        assert "since previous step [grf ts=" in out2
        assert "dz=[" in out2
        assert "dtonic=" in out2
        assert "regime drifting -> focused" in out2


def test_self_line_missing_last_returns_empty():
    assert GB.self_line({"last_sleep": {}}, "/tmp/x") == ""


def test_chat_event_writes_numbers_only():
    with tempfile.TemporaryDirectory() as d:
        GB.chat_event("hello world", "I don't know the answer [grf ts=2026-01-01T00:00:00Z]", state_dir=d)
        path = os.path.join(d, "chat_events.jsonl")
        assert os.path.exists(path)
        with open(path) as f:
            line = f.readline().strip()
        rec = json.loads(line)
        assert set(rec.keys()) == {"ts", "prompt_len", "answer_len", "dontknow", "cites_grf", "threat"}
        assert rec["prompt_len"] == 11
        assert rec["answer_len"] > 0
        assert rec["dontknow"] == 1
        assert rec["cites_grf"] == 1
        # no prompt text in file
        assert "hello" not in line


def test_chat_event_respects_off():
    os.environ["MGD_SELF_BROADCAST"] = "off"
    try:
        with tempfile.TemporaryDirectory() as d:
            GB.chat_event("x", "y", state_dir=d)
            assert not os.path.exists(os.path.join(d, "chat_events.jsonl"))
    finally:
        os.environ.pop("MGD_SELF_BROADCAST", None)


def test_features_counts_chat_rows_in_user_n():
    import sqlite3
    import mgd_grf_data as MD
    with tempfile.TemporaryDirectory() as d:
        # temp sqlite with empty aktion_log
        db_path = os.path.join(d, "test.db")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE aktion_log (ts REAL, ev TEXT, tool TEXT, ok INTEGER, inp TEXT)")
        conn.execute("CREATE TABLE f3_grid_v2_log (ts REAL, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL)")
        conn.execute("CREATE TABLE f2_retina_obs (ts REAL, konf REAL)")
        conn.execute("CREATE TABLE udb_nvidia_embedding (id INTEGER PRIMARY KEY, embedding_json TEXT)")
        conn.execute("CREATE TABLE workspace_broadcasts (ts REAL)")
        conn.commit()
        # chat events file
        chat_path = os.path.join(d, "chat_events.jsonl")
        t = 1000.0
        with open(chat_path, "w") as f:
            f.write(json.dumps({"ts": 950.0, "threat": 0.8, "prompt_len": 10, "answer_len": 20, "dontknow": 0, "cites_grf": 0}) + "\n")
            f.write(json.dumps({"ts": 960.0, "prompt_len": 30, "answer_len": 40, "dontknow": 1, "cites_grf": 1}) + "\n")
        f, flags = MD.features(conn, t=t, W=100.0, chat_path=chat_path)
        # user_n = log1p(0 + 2) = log1p(2)
        import math
        assert abs(f["user_n"] - math.log1p(2)) < 1e-9
        # user_len = log1p(mean(10, 30)) = log1p(20)
        assert abs(f["user_len"] - math.log1p(20)) < 1e-9
        # act_n also counts them
        assert abs(f["act_n"] - math.log1p(2)) < 1e-9
        assert flags.get("chat_events") == 2
        assert flags["chat_threat"] == 0.8
        conn.close()


def test_hook_prompt_shadow_with_selffn_injects_exactly_self_line():
    import mgd_gwt_hook as H
    captured = {}
    def fake_selffn(prompt):
        assert prompt == "test"
        return "X"
    def fake_rl2(p):
        return ""
    class FakeSrv:
        def __init__(self):
            self.seen = []
        def url(self):
            return "http://127.0.0.1:9999"
    with tempfile.TemporaryDirectory() as d:
        out = H.run("prompt", {"session_id": "s1", "prompt": "test"}, "http://127.0.0.1:9999", d, fake_rl2, fake_selffn)
        assert out != ""
        parsed = json.loads(out)
        assert parsed["hookSpecificOutput"]["additionalContext"] == "X"


def test_hook_prompt_shadow_with_empty_selffn_injects_nothing():
    import mgd_gwt_hook as H
    def fake_selffn(prompt):
        assert prompt == "test"
        return ""
    def fake_rl2(p):
        return ""
    with tempfile.TemporaryDirectory() as d:
        out = H.run("prompt", {"session_id": "s2", "prompt": "test"}, "http://127.0.0.1:9999", d, fake_rl2, fake_selffn)
        assert out == ""


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
