"""Tests for mgd_grf_data.py"""
import json
import math
import sqlite3
import tempfile
import time

import mgd_grf_data as md


def _make_db():
    """Create a temporary sqlite DB with the required schema."""
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE f3_grid_v2_log (
            ts REAL, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER,
            max_score REAL, thresh REAL
        )
    """)
    conn.execute("""
        CREATE TABLE aktion_log (
            ts REAL, ev TEXT, tool TEXT, ok INTEGER, inp TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE f2_retina_obs (
            ts REAL, konf REAL
        )
    """)
    conn.execute("""
        CREATE TABLE udb_nvidia_embedding (
            id INTEGER PRIMARY KEY, embedding_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE workspace_broadcasts (
            ts REAL
        )
    """)
    conn.commit()
    return conn, path


def test_window_boundaries():
    """Rows with ts > t-W and ts <= t are included; others excluded."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    lo = t - W  # 900.0

    # Inside window (900, 1000]
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'a', 'a', 0, 1.0, 1.0)")
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (1000, 'a', 'a', 0, 1.0, 1.0)")
    # Outside window
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (900, 'a', 'a', 0, 1.0, 1.0)")   # ts == lo -> excluded
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (899, 'a', 'a', 0, 1.0, 1.0)")   # ts < lo -> excluded
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (1001, 'a', 'a', 0, 1.0, 1.0)")  # ts > t -> excluded
    conn.commit()

    f, flags = md.features(conn, t=t, W=W)
    assert f["grid_n"] == math.log1p(2), f"expected 2 rows in window, got {f['grid_n']}"
    assert "f3_grid_v2_log" not in flags
    conn.close()


def test_abstain_rate():
    """grid_abstain = fraction of rows with abstain=1 in window."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    # 3 rows, 1 abstain
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'a', 'a', 0, 1.0, 1.0)")
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (960, 'b', 'b', 1, 1.0, 1.0)")
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (970, 'c', 'c', 0, 1.0, 1.0)")
    conn.commit()

    f, _ = md.features(conn, t=t, W=W)
    assert abs(f["grid_abstain"] - 1/3) < 1e-9
    conn.close()


def test_agree_rate():
    """grid_agree = fraction where legacy_winner == v2_winner among rows with v2_winner not null."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    # 4 rows with v2_winner: 3 agree, 1 disagree
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'a', 'a', 0, 1.0, 1.0)")  # agree
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (960, 'b', 'b', 0, 1.0, 1.0)")  # agree
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (970, 'c', 'd', 0, 1.0, 1.0)")  # disagree
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (980, 'e', 'e', 0, 1.0, 1.0)")  # agree
    # 1 row without v2_winner (should not count in denominator)
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (990, 'f', NULL, 0, 1.0, 1.0)")
    conn.commit()

    f, _ = md.features(conn, t=t, W=W)
    assert abs(f["grid_agree"] - 3/4) < 1e-9
    conn.close()


def test_ok_rate():
    """act_ok = fraction of oks among rows where ok is not null."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    conn.execute("INSERT INTO aktion_log VALUES (950, 'e1', 't1', 1, 'x')")
    conn.execute("INSERT INTO aktion_log VALUES (960, 'e2', 't2', 0, 'y')")
    conn.execute("INSERT INTO aktion_log VALUES (970, 'e3', 't3', 1, 'z')")
    conn.execute("INSERT INTO aktion_log VALUES (980, 'e4', 't4', NULL, 'w')")  # ignored
    conn.commit()

    f, _ = md.features(conn, t=t, W=W)
    assert abs(f["act_ok"] - 2/3) < 1e-9
    conn.close()


def test_missing_tables_give_flags_and_defaults():
    """Missing tables produce flags and default feature values."""
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    conn = sqlite3.connect(path)
    # No tables created
    conn.commit()

    f, flags = md.features(conn, t=1000.0, W=3600.0)
    assert flags.get("f3_grid_v2_log") == "missing"
    assert flags.get("aktion_log") == "missing"
    assert flags.get("f2_retina_obs") == "missing"
    # Defaults
    assert f["grid_n"] == 0.0
    assert f["grid_abstain"] == 0.0
    assert f["grid_ratio"] == 0.0
    assert f["grid_entropy"] == 0.0
    assert f["grid_agree"] == 0.0  # default when table missing (initialized to 0.0)
    assert f["act_n"] == 0.0
    assert f["act_ok"] == 1.0
    assert f["act_tools"] == 0.0
    assert f["user_n"] == 0.0
    assert f["user_len"] == 0.0
    assert f["ret_n"] == 0.0
    assert f["ret_konf"] == 0.0
    assert f["ret_age"] == math.log1p(3600.0 * 24)
    assert f["ws_n"] == 0.0
    for i in range(4):
        assert f[f"emb_p{i}"] == 0.0
    conn.close()


def test_features_are_floats_no_string_leaks():
    """All feature values are floats; no inp text or strings leak into features."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'winner_a', 'winner_a', 0, 1.0, 1.0)")
    conn.execute("INSERT INTO aktion_log VALUES (960, 'UserPromptSubmit', 'tool1', 1, 'secret user input text')")
    conn.execute("INSERT INTO f2_retina_obs VALUES (970, 0.8)")
    conn.execute("INSERT INTO udb_nvidia_embedding VALUES (1, '[1.0, 2.0, 3.0]')")
    conn.execute("INSERT INTO workspace_broadcasts VALUES (980)")
    conn.commit()

    f, _ = md.features(conn, t=t, W=W)
    for k, v in f.items():
        assert isinstance(v, float), f"feature {k} is not float: {type(v)} = {v!r}"
    # Extra check: inp length used, not content
    assert f["user_len"] == math.log1p(len("secret user input text"))
    conn.close()


def test_emb_features_deterministic_and_l2_norm():
    """emb_features returns deterministic 4-vector with L2 norm 1 (or zeros)."""
    conn, path = _make_db()
    # Insert 20 embeddings (only newest 16 used)
    for i in range(20):
        vec = [float(i + j) for j in range(3)]
        conn.execute("INSERT INTO udb_nvidia_embedding VALUES (?, ?)", (i, json.dumps(vec)))
    conn.commit()

    e1 = md.emb_features(conn)
    e2 = md.emb_features(conn)
    assert e1 == e2, "emb_features not deterministic"
    norm = math.sqrt(sum(x*x for x in e1))
    assert abs(norm - 1.0) < 1e-6, f"L2 norm not 1: {norm}"
    assert len(e1) == 4
    conn.close()


def test_emb_features_empty_table_returns_zeros():
    """emb_features returns [0,0,0,0] when table missing or empty."""
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE udb_nvidia_embedding (id INTEGER, embedding_json TEXT)")
    conn.commit()

    e = md.emb_features(conn)
    assert e == [0.0, 0.0, 0.0, 0.0]
    conn.close()


def test_read_only_connect_refuses_writes():
    """Read-only connection raises on write attempts."""
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    # Create a table first with a write connection
    wconn = sqlite3.connect(path)
    wconn.execute("CREATE TABLE test (x INTEGER)")
    wconn.execute("INSERT INTO test VALUES (1)")
    wconn.commit()
    wconn.close()

    # Now open read-only
    ro = md.connect(path, write=False)
    with pytest_raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO test VALUES (2)")
    ro.close()

    # Write connection should work
    rw = md.connect(path, write=True)
    rw.execute("INSERT INTO test VALUES (3)")
    rw.commit()
    rw.close()


def test_std_z_scores_clip_to_minus5_5():
    """Std.z clips z-scores to [-5, 5]."""
    std = md.Std(1)
    # Feed many identical values -> mean=5, var~0
    for _ in range(100):
        std.update([5.0])
    # Value far from mean should clip to 5 or -5
    z = std.z([5.0 + 1000.0])  # huge positive
    assert z[0] == 5.0
    z = std.z([5.0 - 1000.0])  # huge negative
    assert z[0] == -5.0
    # Value at mean
    z = std.z([5.0])
    assert z[0] == 0.0


def test_std_snapshot_round_trip():
    """Std.snapshot() and restore() preserve state exactly."""
    std = md.Std(3)
    for v in [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]]:
        std.update(v)
    snap = std.snapshot()

    std2 = md.Std(3)
    std2.restore(snap)
    # Compare internal state
    assert std2.n == std.n
    assert std2.mean == std.mean
    assert std2.m2 == std.m2
    # Compare outputs
    test_vec = [10.0, 11.0, 12.0]
    assert std.z(test_vec) == std2.z(test_vec)


def test_features_extra_overrides():
    """extra dict overrides specific keys."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'a', 'a', 0, 1.0, 1.0)")
    conn.commit()

    f, _ = md.features(conn, t=t, W=W, extra={"grid_agree": 0.5, "confidence_self": 0.9})
    assert f["grid_agree"] == 0.5
    assert f["confidence_self"] == 0.9
    conn.close()


def test_features_emb_precomputed():
    """Precomputed emb vector is used instead of querying DB."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    # DB has no embedding table
    conn.execute("INSERT INTO f3_grid_v2_log VALUES (950, 'a', 'a', 0, 1.0, 1.0)")
    conn.commit()

    pre = [0.1, 0.2, 0.3, 0.4]
    f, _ = md.features(conn, t=t, W=W, emb=pre)
    for i in range(4):
        assert f[f"emb_p{i}"] == pre[i]
    conn.close()


def test_ret_age_computation():
    """ret_age uses newest observation timestamp."""
    conn, path = _make_db()
    t = 1000.0
    W = 100.0
    conn.execute("INSERT INTO f2_retina_obs VALUES (900, 0.5)")   # older
    conn.execute("INSERT INTO f2_retina_obs VALUES (990, 0.9)")   # newest <= t
    conn.execute("INSERT INTO f2_retina_obs VALUES (1001, 0.1)")  # > t, ignored
    conn.commit()

    f, _ = md.features(conn, t=t, W=W)
    expected_age = math.log1p(t - 990)
    assert abs(f["ret_age"] - expected_age) < 1e-9
    conn.close()


# Helper for pytest.raises without importing pytest at module level
def pytest_raises(exc_type):
    class _Ctx:
        def __enter__(self):
            return self
        def __exit__(self, et, ev, tb):
            return isinstance(ev, exc_type) if ev else False
    return _Ctx()


if __name__ == "__main__":
    import sys
    # Run all test_* functions
    for name, obj in list(globals().items()):
        if name.startswith("test_") and callable(obj):
            try:
                obj()
                print(f"PASS {name}")
            except Exception as e:
                print(f"FAIL {name}: {e}")
                sys.exit(1)
    print("All tests passed")
