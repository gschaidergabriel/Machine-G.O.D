"""pytest tests for mgd_grf.py persistence and CLI behavior. Stdlib + pytest only."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import stat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_grf as GRF


def _mk_db(path):
    """Create a temp sqlite db with required tables and a few rows."""
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE f3_grid_v2_log (
            ts REAL, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL
        )
    """)
    cur.execute("""
        CREATE TABLE aktion_log (
            ts REAL, ev TEXT, tool TEXT, ok INTEGER, inp TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE dopamine_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            tonic_da REAL NOT NULL DEFAULT 0.5,
            updated REAL NOT NULL
        )
    """)
    now = __import__('time').time()
    for i in range(5):
        cur.execute("INSERT INTO f3_grid_v2_log VALUES (?, ?, ?, ?, ?, ?)",
                    (now - 3600 * i, "a", "a", 0, 0.9, 0.5))
        cur.execute("INSERT INTO aktion_log VALUES (?, ?, ?, ?, ?)",
                    (now - 3600 * i, "UserPromptSubmit", "chat", 1, "hello"))
    cur.execute("INSERT INTO dopamine_state VALUES (1, 0.5, ?)", (now,))
    con.commit()
    con.close()


def _run_cli(args, env=None, cwd=None):
    """Run mgd_grf.main via subprocess and return (stdout, stderr, rc)."""
    cmd = [sys.executable, "-m", "mgd_grf"] + args
    e = os.environ.copy()
    if env:
        e.update(env)
    proc = subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd or os.path.dirname(os.path.abspath(__file__)))
    return proc.stdout.strip(), proc.stderr.strip(), proc.returncode


def test_warm_start_and_restore(tmp_path):
    """First run warm_start False, second run warm_start True and z_self matches."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    # First run
    out1, _, rc1 = _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )
    assert rc1 == 0
    rec1 = json.loads(out1)
    assert rec1["warm_start"] is False
    assert rec1["warm_reason"] == "absent"
    z_self_1 = rec1["parts"]["self_model"]["z_self"]

    # Second run
    out2, _, rc2 = _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )
    assert rc2 == 0
    rec2 = json.loads(out2)
    assert rec2["warm_start"] is True
    assert rec2["warm_reason"] == "ok"
    # run 2 restores run 1's model and then takes one more step: the restored z_self must equal run 1's output
    assert rec2["restored_z_self"] == z_self_1


def test_state_file_mode_600(tmp_path):
    """grf_state.json must have mode 0o600."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )
    state_file = sd / "grf_state.json"
    assert state_file.exists()
    mode = stat.S_IMODE(state_file.stat().st_mode)
    assert mode == 0o600


def test_corrupt_state_triggers_warm_start_false(tmp_path):
    """Appending garbage to state file -> next run warm_start False, warm_reason sha_mismatch or corrupt."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    # First run creates state
    _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )

    # Corrupt the state file
    state_file = sd / "grf_state.json"
    with open(state_file, "a") as f:
        f.write("garbage")

    # Next run
    out, _, rc = _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )
    assert rc == 0
    rec = json.loads(out)
    assert rec["warm_start"] is False
    assert rec["warm_reason"].startswith("sha_mismatch") or rec["warm_reason"].startswith("corrupt")


def test_mgd_grf_off_prints_grf_off_and_no_state_dir(tmp_path):
    """MGD_GRF=off prints GRF_OFF and creates no state dir."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    out, _, rc = _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "off"}
    )
    assert rc == 0
    assert out == "GRF_OFF"
    assert not sd.exists()


def test_kill_file_in_state_dir(tmp_path):
    """KILL file in state dir -> killed JSON, no further processing."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    # Create state dir and KILL file
    sd.mkdir(mode=0o700, parents=True, exist_ok=True)
    (sd / "KILL").write_text("")

    out, _, rc = _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )
    assert rc == 0
    rec = json.loads(out)
    assert rec["killed"] is True
    assert rec["state"] == str(sd)


def test_boot_command_prints_json_with_sleep_key(tmp_path):
    """boot command prints JSON with key 'sleep'."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    out, _, rc = _run_cli(
        ["boot", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--seconds", "0.1"],
        env={"MGD_GRF": "on"}
    )
    assert rc == 0
    rec = json.loads(out)
    assert "sleep" in rec


def test_status_prints_z_self(tmp_path):
    """status prints z_self when state exists."""
    db = tmp_path / "test.db"
    db2 = tmp_path / "test2.db"
    sd = tmp_path / "state"
    _mk_db(db)
    _mk_db(db2)

    # First create state
    _run_cli(
        ["live", "--db", str(db), "--write-db", str(db2), "--state", str(sd), "--no-llm"],
        env={"MGD_GRF": "on"}
    )

    # status command
    out, _, rc = _run_cli(
        ["status", "--state", str(sd)],
        env={"MGD_GRF": "on"}
    )
    assert rc == 0
    rec = json.loads(out)
    assert "z_self" in rec
    assert isinstance(rec["z_self"], list)
    assert len(rec["z_self"]) == 4


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))