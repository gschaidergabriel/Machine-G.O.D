"""Acceptance for the DB bridge: guest/opt/mgd/mgd_dbd.py (server in the VM) + sync/mgd_dbclient.py (sqlite3-shaped client on the host).
Written BEFORE the code; fixture DBs only, server on 127.0.0.1 with an ephemeral port. Run: python3 -m pytest -q sync/test_mgd_dbbridge.py"""
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import mgd_dbclient as C  # noqa: E402
import mgd_dbd as D  # noqa: E402

TOKEN = "t" * 40


@pytest.fixture()
def srv(tmp_path):
    db = str(tmp_path / "unified.db")
    c = sqlite3.connect(db)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, value TEXT, ts REAL);"
                    "CREATE TABLE blobs (id INTEGER PRIMARY KEY AUTOINCREMENT, data BLOB, note TEXT);"
                    "CREATE TABLE counter (n INTEGER);")
    c.execute("INSERT INTO durable_memory VALUES ('m1','fact','hello',1.5)")
    c.commit()
    c.close()
    s = D.serve(db, TOKEN, "127.0.0.1", 0, session_ttl=1.0)
    url = "http://127.0.0.1:%d" % s.server_address[1]
    yield dict(db=db, url=url, srv=s, tmp=tmp_path)
    s.shutdown()
    s.server_close()


def conn(srv, **kw):
    return C.connect(srv["db"], url=srv["url"], token=TOKEN, **kw)


def raw(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def test_health_is_open_but_everything_else_needs_the_token(srv):
    h = json.load(urllib.request.urlopen(srv["url"] + "/v1/health"))
    assert h["ok"] is True and "token" not in json.dumps(h)
    req = urllib.request.Request(srv["url"] + "/v1/q", data=b'{"sql":"select 1"}', headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 401
    req = urllib.request.Request(srv["url"] + "/v1/q", data=b'{"sql":"select 1"}', headers={"Authorization": "Bearer wrong" + "x" * 35})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 401


def test_read_write_roundtrip_with_sqlite3_shaped_api(srv):
    c = conn(srv)
    assert c.execute("SELECT memory_id, value FROM durable_memory").fetchall() == [("m1", "hello")]
    cur = c.execute("INSERT INTO durable_memory VALUES (?,?,?,?)", ("m2", "fact", "second", 2.5))
    assert cur.rowcount == 1
    c.commit()
    assert raw(srv["db"], "SELECT value FROM durable_memory WHERE memory_id='m2'") == [("second",)]
    c.execute("UPDATE durable_memory SET value=:v WHERE memory_id=:i", {"v": "changed", "i": "m2"})
    c.commit()
    assert c.execute("SELECT value FROM durable_memory WHERE memory_id='m2'").fetchone() == ("changed",)
    c.close()


def test_blob_none_float_and_big_int_survive_json(srv):
    c = conn(srv)
    cur = c.execute("INSERT INTO blobs (data, note) VALUES (?, ?)", (b"\x00\xff\x10bin", None))
    assert cur.lastrowid == 1
    c.execute("INSERT INTO counter VALUES (?)", (2 ** 62,))
    c.execute("INSERT INTO durable_memory VALUES ('f','x','y',?)", (float("inf"),))
    c.commit()
    assert c.execute("SELECT data, note FROM blobs").fetchall() == [(b"\x00\xff\x10bin", None)]
    assert c.execute("SELECT n FROM counter").fetchone() == (2 ** 62,)
    assert c.execute("SELECT ts FROM durable_memory WHERE memory_id='f'").fetchone() == (float("inf"),)


def test_transaction_semantics_match_sqlite3(srv):
    a, b = conn(srv), conn(srv)
    a.execute("INSERT INTO durable_memory VALUES ('t1','k','v',0)")
    assert a.in_transaction is True
    assert a.execute("SELECT count(*) FROM durable_memory").fetchone() == (2,)       # read your own write
    assert b.execute("SELECT count(*) FROM durable_memory").fetchone() == (1,)       # invisible to others before commit
    a.rollback()
    assert a.execute("SELECT count(*) FROM durable_memory").fetchone() == (1,)
    a.execute("INSERT INTO durable_memory VALUES ('t2','k','v',0)")
    a.commit()
    assert b.execute("SELECT count(*) FROM durable_memory").fetchone() == (2,)
    auto = conn(srv, isolation_level=None)                                            # autocommit mode
    auto.execute("INSERT INTO durable_memory VALUES ('t3','k','v',0)")
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory") == [(3,)]


def test_context_manager_commits_or_rolls_back(srv):
    c = conn(srv)
    with c:
        c.execute("INSERT INTO durable_memory VALUES ('cm1','k','v',0)")
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory WHERE memory_id='cm1'") == [(1,)]
    with pytest.raises(RuntimeError):
        with c:
            c.execute("INSERT INTO durable_memory VALUES ('cm2','k','v',0)")
            raise RuntimeError("boom")
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory WHERE memory_id='cm2'") == [(0,)]


def test_row_factory_row_and_description(srv):
    c = conn(srv)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT memory_id, value AS v FROM durable_memory").fetchone()
    assert r["memory_id"] == "m1" and r["v"] == "hello" and r[1] == "hello" and list(r.keys()) == ["memory_id", "v"]
    cur = c.execute("SELECT memory_id, value FROM durable_memory")
    assert [d[0] for d in cur.description] == ["memory_id", "value"]
    c.row_factory = lambda cur, row: {d[0]: v for d, v in zip(cur.description, row)}
    assert c.execute("SELECT memory_id FROM durable_memory").fetchone() == {"memory_id": "m1"}


def test_executemany_executescript_iteration_fetchmany(srv):
    c = conn(srv)
    c.executemany("INSERT INTO counter VALUES (?)", [(i,) for i in range(50)])
    c.commit()
    assert c.execute("SELECT count(*), sum(n) FROM counter").fetchone() == (50, sum(range(50)))
    cur = c.execute("SELECT n FROM counter ORDER BY n")
    assert [r[0] for r in cur.fetchmany(3)] == [0, 1, 2]
    assert sum(1 for _ in cur) == 47
    c.executescript("CREATE TABLE IF NOT EXISTS extra (a TEXT); INSERT INTO extra VALUES ('x');")
    assert raw(srv["db"], "SELECT a FROM extra") == [("x",)]


def test_errors_map_to_sqlite3_exception_classes(srv):
    c = conn(srv)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO durable_memory VALUES ('m1','k','dup',0)")
    c.rollback()
    with pytest.raises(sqlite3.OperationalError):
        c.execute("SELECT * FROM no_such_table")
    with pytest.raises(sqlite3.Error):
        c.execute("SELEC nonsense")


def test_dangerous_statements_are_denied_by_the_authorizer(srv):
    c = conn(srv)
    for sql in ("ATTACH DATABASE '/tmp/x.db' AS x", "PRAGMA writable_schema=1", "SELECT load_extension('x')", "VACUUM INTO '/tmp/leak.db'"):
        with pytest.raises(sqlite3.DatabaseError):
            c.execute(sql)
    assert not os.path.exists("/tmp/leak.db") and not os.path.exists("/tmp/x.db")
    c.execute("CREATE TABLE IF NOT EXISTS hook_table (a TEXT)")        # what hooks legitimately do keeps working
    c.commit()


def test_many_concurrent_writers_lose_nothing(srv):
    errs = []

    def work(k):
        try:
            c = conn(srv)
            for i in range(40):
                c.execute("INSERT INTO counter VALUES (?)", (k * 1000 + i,))
                c.commit()
        except Exception as e:  # noqa
            errs.append(repr(e))
    ts = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert errs == []
    assert raw(srv["db"], "SELECT count(*) FROM counter") == [(320,)]


def test_idle_session_is_rolled_back_so_it_cannot_hold_the_write_lock(srv):
    a = conn(srv)
    a.execute("INSERT INTO counter VALUES (1)")                       # opens a write transaction, then goes silent
    time.sleep(2.5)                                                   # session_ttl is 1 s
    b = conn(srv)
    b.execute("INSERT INTO counter VALUES (2)")
    b.commit()
    assert raw(srv["db"], "SELECT n FROM counter") == [(2,)]
    with pytest.raises(sqlite3.OperationalError):
        a.commit()                                                    # the client learns that its transaction is gone


def test_install_redirects_only_the_unified_db_path(srv, monkeypatch, tmp_path):
    other = str(tmp_path / "other.db")
    sqlite3.connect(other).execute("CREATE TABLE o (a)").connection.commit()
    real_connect = sqlite3.connect
    try:
        monkeypatch.setenv("MGD_DB_BRIDGE_URL", srv["url"])
        monkeypatch.setenv("MGD_DB_BRIDGE_TOKEN", TOKEN)
        C.install(paths=[srv["db"]])
        c = sqlite3.connect(srv["db"])
        assert type(c).__module__ == "mgd_dbclient"
        assert c.execute("SELECT value FROM durable_memory").fetchone() == ("hello",)
        o = sqlite3.connect(other)
        assert type(o).__module__ == "sqlite3"
        ro = sqlite3.connect("file:%s?mode=ro" % srv["db"], uri=True)
        assert type(ro).__module__ == "mgd_dbclient"
    finally:
        sqlite3.connect = real_connect
        C._installed = False


def test_install_is_a_noop_without_bridge_env(srv, monkeypatch):
    monkeypatch.delenv("MGD_DB_BRIDGE_URL", raising=False)
    real = sqlite3.connect
    C.install(paths=[srv["db"]])
    assert sqlite3.connect is real


def test_bridge_down_reads_fail_fast_and_writes_are_spooled_then_replayed_once_in_order(srv, tmp_path):
    spool = str(tmp_path / "spool")
    dead = "http://127.0.0.1:1"                                       # nothing listens there
    c = C.connect(srv["db"], url=dead, token=TOKEN, spool_dir=spool, timeout=0.5)
    t0 = time.time()
    with pytest.raises(sqlite3.OperationalError):
        c.execute("SELECT 1 FROM durable_memory")
    assert time.time() - t0 < 3
    for i in range(3):
        c.execute("INSERT INTO counter VALUES (?)", (100 + i,))
        c.commit()
    assert len(os.listdir(spool)) >= 1
    assert raw(srv["db"], "SELECT count(*) FROM counter") == [(0,)]
    live = C.connect(srv["db"], url=srv["url"], token=TOKEN, spool_dir=spool)
    live.execute("SELECT 1")                                          # first contact flushes the spool
    assert raw(srv["db"], "SELECT n FROM counter ORDER BY rowid") == [(100,), (101,), (102,)]
    live.execute("SELECT 1")
    assert raw(srv["db"], "SELECT count(*) FROM counter") == [(3,)]   # exactly once
    assert os.listdir(spool) == []


def test_server_rejects_oversize_bodies(srv):
    req = urllib.request.Request(srv["url"] + "/v1/q", data=b"x" * (D.MAX_BODY + 10), headers={"Authorization": "Bearer " + TOKEN})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code in (400, 413)


def test_snapshot_endpoint_streams_a_consistent_copy_including_wal_rows(srv, tmp_path):
    c = conn(srv)
    c.execute("INSERT INTO durable_memory VALUES ('s1','k','only-in-wal',0)")
    c.commit()
    out = str(tmp_path / "snap" / "copy.db")
    info = c.snapshot(out)
    assert info["integrity"] == "ok" and len(info["sha256"]) == 64 and os.stat(out).st_mode & 0o077 == 0
    assert raw(out, "SELECT value FROM durable_memory WHERE memory_id='s1'") == [("only-in-wal",)]
    assert raw(out, "PRAGMA integrity_check") == [("ok",)]
    with pytest.raises(FileExistsError):
        c.snapshot(out)
    assert [f for f in os.listdir(os.path.dirname(srv["db"])) if f.startswith(".snap")] == []     # the server's temp copy is gone


def test_snapshot_needs_the_token(srv):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(srv["url"] + "/v1/snapshot")
    assert e.value.code == 401


def test_reads_fall_back_to_the_stale_mirror_when_the_bridge_is_down(srv, tmp_path):
    mirror = str(tmp_path / "mirror.db")
    m = sqlite3.connect(mirror)
    m.execute("CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, value TEXT, ts REAL)")
    m.execute("INSERT INTO durable_memory VALUES ('old','k','stale but readable',0)")
    m.commit()
    m.close()
    c = C.connect(srv["db"], url="http://127.0.0.1:1", token=TOKEN, timeout=0.5, mirror=mirror)
    assert c.execute("SELECT value FROM durable_memory").fetchall() == [("stale but readable",)]
    with pytest.raises(sqlite3.OperationalError):
        c.execute("INSERT INTO durable_memory VALUES ('w','k','v',0)")                  # no spool configured: a lost write must be loud
    live = C.connect(srv["db"], url=srv["url"], token=TOKEN, mirror=mirror)
    assert live.execute("SELECT value FROM durable_memory").fetchall() == [("hello",)]    # bridge up: the truth, not the mirror


def test_cli_sql_prints_tab_separated_rows(srv):
    import subprocess
    env = dict(os.environ, MGD_DB_BRIDGE_URL=srv["url"], MGD_DB_BRIDGE_TOKEN=TOKEN)
    p = subprocess.run([sys.executable, os.path.join(HERE, "mgd_dbclient.py"), "sql", "SELECT memory_id, value FROM durable_memory"], capture_output=True, text=True, env=env)
    assert p.returncode == 0 and p.stdout == "m1\thello\n", p.stderr


def test_explicit_sql_transaction_statements_in_autocommit_mode(srv):
    """retina-zentrale style: isolation_level=None and BEGIN IMMEDIATE / COMMIT / ROLLBACK sent as SQL text (found 2026-12-11 after the cutover)"""
    a, b = conn(srv, isolation_level=None), conn(srv, isolation_level=None)
    a.execute("BEGIN IMMEDIATE")
    a.execute("INSERT INTO durable_memory VALUES ('x1','k','v',0)")
    a.execute("INSERT INTO durable_memory VALUES ('x2','k','v',0)")
    assert b.execute("SELECT count(*) FROM durable_memory").fetchone() == (1,)         # not visible before COMMIT
    a.execute("COMMIT")
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory") == [(3,)]
    a.execute("BEGIN IMMEDIATE")
    a.execute("INSERT INTO durable_memory VALUES ('x3','k','v',0)")
    a.execute("ROLLBACK")                                                              # really rolls back
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory") == [(3,)]


def test_rollback_without_transaction_is_a_noop_like_sqlite3_wrapper(srv):
    a = conn(srv, isolation_level=None)
    a.execute("ROLLBACK")                                                              # must not raise "no transaction is active"
    a.execute("COMMIT")
    assert a.execute("SELECT count(*) FROM durable_memory").fetchone() == (1,)


def test_failed_statement_inside_explicit_transaction_can_be_rolled_back(srv):
    a = conn(srv, isolation_level=None)
    a.execute("BEGIN IMMEDIATE")
    a.execute("INSERT INTO durable_memory VALUES ('y1','k','v',0)")
    try:
        a.execute("INSERT INTO no_such_table VALUES (1)")
    except sqlite3.OperationalError:
        a.execute("ROLLBACK")
    assert raw(srv["db"], "SELECT count(*) FROM durable_memory") == [(1,)]


def test_pragma_query_only_is_enforced_by_the_client_not_sent_to_the_bridge(srv):
    """12.12. bug: the bridge authorizer denies PRAGMA query_only (878 'not authorized' hook errors); the client now enforces it itself."""
    c = conn(srv)
    c.execute("PRAGMA query_only=ON")
    assert c.execute("SELECT count(*) FROM durable_memory").fetchone()[0] >= 1
    with pytest.raises(sqlite3.OperationalError):
        c.execute("INSERT INTO durable_memory VALUES (?,?,?,?)", ("m9", "fact", "x", 1.0))
    c.execute("PRAGMA query_only=OFF")
    c.execute("INSERT INTO durable_memory VALUES (?,?,?,?)", ("m9", "fact", "x", 1.0))
    c.commit()
    assert raw(srv["db"], "SELECT value FROM durable_memory WHERE memory_id='m9'") == [("x",)]
    c.close()


def test_connection_has_the_sqlite3_methods_tools_call_for_budgets(srv):
    """13.12. bug: frank3_status.py calls set_progress_handler on its unified.db connection -> AttributeError on the bridge client (9 FAIL checks). No-op compat methods now exist; unsupported ones raise NotSupportedError, never AttributeError."""
    c = conn(srv)
    assert c.set_progress_handler(lambda: 0, 20000) is None
    c.set_trace_callback(None)
    c.interrupt()
    assert c.execute("SELECT count(*) FROM durable_memory").fetchone()[0] >= 1
    for name, args in (("create_function", ("f", 1, lambda x: x)), ("backup", (None,)), ("serialize", ())):
        with pytest.raises(sqlite3.NotSupportedError):
            getattr(c, name)(*args)
    c.close()
