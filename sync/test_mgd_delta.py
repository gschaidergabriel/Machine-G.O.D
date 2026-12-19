"""Acceptance for sync/mgd_db_delta.py (delta follow-up between two host snapshots; replaces the "host DB must not change" check of the cutover).
Written BEFORE the module was debugged; existing tests are untouched. Fixture DBs only. Run: python3 -m pytest -q sync/test_mgd_delta.py
Oracle for the central property: migrate(S1) + delta(S1->S2) must equal migrate(S2) table by table (secret filter included)."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import mgd_db_delta as DL  # noqa: E402
import mgd_db_migrate as M  # noqa: E402
import mgd_dbd as D  # noqa: E402
from test_mgd_db_migrate import mk_host, SK  # noqa: E402

TOKEN = "t" * 40


def table_digests(path, skip=("rt_", "mgd_")):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    tabs, virt, shadow = M.schema_info(c)
    out = {}
    for n, t in tabs.items():
        if n in shadow or n.startswith(skip):
            continue
        out[n] = M.digest_table(c, n, t["cols"], False)
    c.close()
    return out


class Env:
    """host DB (WAL, open writer), S1, N1 = migrate(S1)"""
    def __init__(self, tmp):
        self.tmp = tmp
        self.host = str(tmp / "host.db")
        self.w = mk_host(self.host)
        self.s1 = str(tmp / "s1.db")
        M.snapshot(self.host, self.s1)
        self.n1 = str(tmp / "n1.db")
        self.man = M.migrate(self.s1, self.n1, work=str(tmp / "w1"))
        assert self.man["ok"]

    def s2(self, name="s2.db"):
        p = str(self.tmp / name)
        M.snapshot(self.host, p)
        return p

    def n2(self, s2):
        p = str(self.tmp / ("n2-%d.db" % len(os.listdir(self.tmp))))
        assert M.migrate(s2, p, work=str(self.tmp / ("w-%d" % len(os.listdir(self.tmp)))))["ok"]
        return p

    def run(self, **kw):
        kw.setdefault("max_pct", 100.0)                      # the fixture DBs are tiny: the 5 % default is tested on its own
        s2 = self.s2()
        out = DL.nachspielen(self.s1, s2, self.n1, manifest=self.n1 + ".manifest.json", **kw)
        return s2, out


@pytest.fixture()
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.w.close()


def equal_to_fresh_migration(env, s2):
    a, b = table_digests(env.n1), table_digests(env.n2(s2))
    diff = {k: (a.get(k), b.get(k)) for k in set(a) | set(b) if a.get(k) != b.get(k)}
    return diff


# ---------------------------------------------------------------- plain operations per table kind
def test_nothing_changed_is_an_empty_delta(env):
    s2, out = env.run()
    assert out["ok"] and out["delta"]["ops"] == 0 and out["applied"]["inserted"] == 0
    assert not equal_to_fresh_migration(env, s2)


def test_insert_update_delete_in_every_table_kind_equals_a_fresh_migration(env):
    w = env.w
    w.execute("INSERT INTO durable_memory VALUES ('m9','fact','new subject','new value',NULL,'o',9.5,'t')")     # text pk
    w.execute("UPDATE durable_memory SET value='changed value' WHERE memory_id='m1'")
    w.execute("DELETE FROM durable_memory WHERE memory_id='m2'")
    w.execute("INSERT INTO blobs VALUES (2, ?, 'second')", (b"\x00\xff\x10",))                                   # alias id + blob
    w.execute("UPDATE blobs SET data=?, note='upd' WHERE id=1", (b"\x01\x02",))
    w.execute("INSERT INTO wr VALUES ('k3','v3',3)")                                                              # WITHOUT ROWID
    w.execute("UPDATE wr SET b='v1x' WHERE a='k1'")
    w.execute("DELETE FROM wr WHERE a='k2'")
    w.execute("INSERT INTO meta VALUES ('later','x')")
    w.execute("INSERT INTO raum_nachricht VALUES (2,'second private')")
    w.execute("DELETE FROM raum_nachricht WHERE id=1")
    w.commit()
    s2, out = env.run()
    a = out["applied"]
    assert out["ok"], out
    assert a["inserted"] == 5 and a["updated"] == 3 and a["deleted"] == 3 and a["conflicts"] == 0 and not a["losses"], a
    assert not equal_to_fresh_migration(env, s2)
    c = sqlite3.connect(env.n1)
    assert c.execute("SELECT value FROM durable_memory WHERE memory_id='m1'").fetchone() == ("changed value",)
    assert c.execute("SELECT data FROM blobs WHERE id=1").fetchone() == (b"\x01\x02",)
    assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert c.execute("SELECT count(*) FROM rt_fts").fetchone()[0] == c.execute("SELECT count(*) FROM durable_memory").fetchone()[0]    # rt_ triggers kept the index in step
    c.close()


def test_keyless_tables_use_the_whole_row_with_duplicates(env):
    w = env.w
    w.execute("INSERT INTO vault_uebersicht VALUES ('v1', 'https://x.invalid', 'acc', 'ok')")       # a second identical row
    w.execute("INSERT INTO vault_uebersicht VALUES ('v2', 'https://y.invalid', 'acc2', 'ok')")
    w.execute("INSERT INTO empty_t VALUES (1)")
    w.execute("INSERT INTO empty_t VALUES (1)")
    w.execute("INSERT INTO empty_t VALUES (NULL)")
    w.commit()
    s2, out = env.run()
    assert out["ok"] and out["applied"]["inserted"] == 5 and not out["applied"]["losses"], out
    assert not equal_to_fresh_migration(env, s2)
    # now remove one of the two identical rows and the unique one
    env.w.execute("DELETE FROM vault_uebersicht WHERE rowid = (SELECT max(rowid) FROM vault_uebersicht WHERE id='v1')")
    env.w.execute("DELETE FROM vault_uebersicht WHERE id='v2'")
    env.w.commit()
    s3 = env.s2("s3.db")
    out2 = DL.nachspielen(s2, s3, env.n1, manifest=env.n1 + ".manifest.json", max_pct=100.0)
    assert out2["ok"] and out2["applied"]["deleted"] == 2, out2
    assert not equal_to_fresh_migration(env, s3)
    assert sqlite3.connect(env.n1).execute("SELECT count(*) FROM vault_uebersicht WHERE id='v1'").fetchone() == (1,)


def test_external_content_fts_is_rebuilt_and_contentless_fts_is_kept_in_step(env):
    w = env.w
    w.execute("INSERT INTO artikel_suchtext(id, artikel_id, titel, text, blase, indiziert) VALUES (3,'a3','Kolibri','flying hummingbird text','','x')")
    w.execute("INSERT INTO fts_index_artikel(rowid, titel, text) VALUES (3,'Kolibri','flying hummingbird text')")
    w.execute("INSERT INTO mem_doc VALUES (3,'gamma','giraffe note')")
    w.execute("INSERT INTO mem_fts(rowid, subject, text) VALUES (3,'gamma','giraffe note')")
    w.execute("DELETE FROM mem_fts WHERE rowid=1")
    w.execute("DELETE FROM mem_doc WHERE doc_id=1")
    w.commit()
    s2, out = env.run()
    a = out["applied"]
    assert out["ok"] and "fts_index_artikel" in a["fts_rebuilt"], out
    assert a["fts_deleted"] == 1 and a["fts_reindex_missing"] == 1          # mem_fts row 3 cannot be copied (no fts flag column in the fixture): counted, not hidden
    c = sqlite3.connect(env.n1)
    assert c.execute("SELECT rowid FROM fts_index_artikel WHERE fts_index_artikel MATCH 'hummingbird'").fetchall() == [(3,)]
    assert c.execute("SELECT count(*) FROM mem_fts WHERE mem_fts MATCH 'zebra'").fetchone() == (0,)      # row 1 is gone from the contentless index too
    assert c.execute("SELECT count(*) FROM mem_fts_docsize").fetchone()[0] == 1
    c.close()


def test_reindex_flag_is_set_for_contentless_rows_that_cannot_be_copied(tmp_path):
    def mk(p, extra):
        c = sqlite3.connect(p)
        c.executescript("CREATE TABLE mem_doc (doc_id INTEGER PRIMARY KEY, subject TEXT, text TEXT, fts INTEGER NOT NULL DEFAULT 0);"
                        "CREATE VIRTUAL TABLE mem_fts USING fts5(subject, text, content='', contentless_delete=1);")
        c.execute("INSERT INTO mem_doc VALUES (1,'a','alpha',1)")
        c.execute("INSERT INTO mem_fts(rowid, subject, text) VALUES (1,'a','alpha')")
        if extra:
            c.execute("INSERT INTO mem_doc VALUES (2,'b','beta',1)")
            c.execute("INSERT INTO mem_fts(rowid, subject, text) VALUES (2,'b','beta')")
        c.commit()
        c.close()
    s1, s2, t = str(tmp_path / "s1.db"), str(tmp_path / "s2.db"), str(tmp_path / "t.db")
    mk(s1, False)
    mk(s2, True)
    shutil.copy(s1, t)
    d = DL.compute(s1, s2, max_pct=100)
    tg = DL.LocalTarget(t)
    res, _ = DL.apply_delta(tg, d, "t")
    tg.close()
    assert res["fts_reindex_marked"] == 1 and not res["losses"]
    assert sqlite3.connect(t).execute("SELECT doc_id, fts FROM mem_doc ORDER BY 1").fetchall() == [(1, 1), (2, 0)]      # doc 2 is queued for re-indexing by its pipeline


def test_a_row_that_a_live_writer_changed_after_the_apply_is_not_called_a_loss(env, vm):
    env.w.execute("UPDATE wr SET b='host-new' WHERE a='k1'")
    env.w.execute("INSERT INTO durable_memory VALUES ('m9','fact','n','nv',NULL,'o',9.5,'t')")
    env.w.commit()
    d = DL.compute(env.s1, env.s2(), max_pct=100)
    tg = DL.BridgeTarget(vm["url"], vm["tf"])
    ap = DL.Applier(tg, "live", d)
    ap.run()
    v = sqlite3.connect(vm["db"])
    v.execute("UPDATE wr SET b='vm-even-newer' WHERE a='k1'")                 # the redirected writer was faster than the read-back
    v.commit()
    assert ap.losses() == [] and ap.changed_later == 1
    v.execute("DELETE FROM durable_memory WHERE memory_id='m9'")             # a row that vanished without any delete in the delta IS reported
    v.commit()
    assert [x[:2] for x in ap.losses()] == [("durable_memory", "ins")]
    v.close()
    tg.close()


# ---------------------------------------------------------------- triggers
def test_triggers_are_suspended_while_applying_and_come_back(tmp_path):
    def mk(p, rows):
        c = sqlite3.connect(p)
        c.executescript("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT); CREATE TABLE log (id INTEGER PRIMARY KEY, what TEXT);"
                        "CREATE TRIGGER t_ai AFTER INSERT ON t BEGIN INSERT INTO log(what) VALUES ('ins ' || new.v); END;"
                        "CREATE TRIGGER t_guard BEFORE UPDATE ON t BEGIN SELECT RAISE(ABORT, 'no update'); END;")
        for i in range(rows):
            c.execute("INSERT INTO t(v) VALUES (?)", ("r%d" % i,))
        c.commit()
        c.close()
    s1, s2, tgt = str(tmp_path / "s1.db"), str(tmp_path / "s2.db"), str(tmp_path / "tgt.db")
    mk(s1, 2)
    mk(s2, 4)
    shutil.copy(s1, tgt)
    d = DL.compute(s1, s2, max_pct=100)
    tg = DL.LocalTarget(tgt)
    res, _ = DL.apply_delta(tg, d, "t")
    tg.close()
    c = sqlite3.connect(tgt)
    assert c.execute("SELECT what FROM log ORDER BY id").fetchall() == [("ins r0",), ("ins r1",), ("ins r2",), ("ins r3",)]      # log rows came from the delta, not doubled by the trigger
    assert sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")) == ["t_ai", "t_guard"]
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE t SET v='x'")                                                                                       # the guard works again
    assert res["inserted"] == 4 and not res["conflicts"]


# ---------------------------------------------------------------- secrets
def test_a_secret_in_the_delta_never_reaches_the_target(env):
    env.w.execute("INSERT INTO durable_memory VALUES ('m8','fact','leaky','use key %s now',NULL,'o',8.5,'t')" % SK)
    env.w.execute("UPDATE durable_memory SET value='rotated %s' WHERE memory_id='m1'" % SK.replace("A1b2", "Z9y8"))
    env.w.commit()
    s2, out = env.run()
    assert out["ok"], out
    raw = b"".join(open(env.n1 + suf, "rb").read() for suf in ("", "-wal") if os.path.exists(env.n1 + suf))
    assert SK.encode() not in raw and SK.replace("A1b2", "Z9y8").encode() not in raw
    v = sqlite3.connect(env.n1).execute("SELECT value FROM durable_memory WHERE memory_id='m8'").fetchone()[0]
    assert "[REDACTED:" in v
    assert not equal_to_fresh_migration(env, s2)


# ---------------------------------------------------------------- conflicts
def test_conflicts_are_counted_kept_and_never_silent(env):
    w = env.w
    w.execute("UPDATE durable_memory SET value='host side' WHERE memory_id='m1'")
    w.execute("DELETE FROM durable_memory WHERE memory_id='m2'")
    w.execute("INSERT INTO durable_memory VALUES ('mX','fact','host new','host new value',NULL,'o',5.5,'t')")
    w.commit()
    t = sqlite3.connect(env.n1)                                           # the target changed the same keys independently (guest wrote there)
    t.execute("UPDATE durable_memory SET value='target side' WHERE memory_id='m1'")
    t.execute("UPDATE durable_memory SET value='target edit of m2' WHERE memory_id='m2'")
    t.execute("INSERT INTO durable_memory VALUES ('mX','fact','guest new','guest new value',NULL,'o',5.6,'t')")
    t.commit()
    t.close()
    s2, out = env.run()
    a = out["applied"]
    assert a["conflicts"] == 3 and a["inserted"] == 0 and a["updated"] == 0 and a["deleted"] == 0, a
    assert not a["losses"]                                                 # a conflict is accounted for, not lost
    assert out["ok"] and out["verify"]["explained"], out["verify"]
    c = sqlite3.connect(env.n1)
    assert c.execute("SELECT value FROM durable_memory WHERE memory_id='m1'").fetchone() == ("target side",)      # the independent change is kept
    rows = c.execute("SELECT tbl, op, key_json, theirs_json, ours_json FROM mgd_delta_conflict ORDER BY op").fetchall()
    assert [r[1] for r in rows] == ["delete", "insert", "update"] and all(r[0] == "durable_memory" for r in rows)
    upd = [r for r in rows if r[1] == "update"][0]
    assert "host side" in upd[3] and "target side" in upd[4]                # both versions are in the audit table


def test_id_clash_on_a_pure_integer_id_is_remapped_not_dropped(env):
    w = env.w
    w.execute("INSERT INTO blobs VALUES (2, ?, 'host row')", (b"h",))
    w.commit()
    t = sqlite3.connect(env.n1)
    t.execute("INSERT INTO blobs VALUES (2, ?, 'vm row')", (b"v",))       # the VM side handed out id 2 to a different row
    t.commit()
    t.close()
    s2, out = env.run()
    a = out["applied"]
    assert a["remapped"] == 1 and a["conflicts"] == 0 and not a["losses"], a
    assert sorted(r[0] for r in sqlite3.connect(env.n1).execute("SELECT note FROM blobs")) == ["host row", "n", "vm row"]      # nothing lost: both rows live on
    c = sqlite3.connect(env.n1)
    assert c.execute("SELECT op FROM mgd_delta_conflict").fetchall() == [("insert-remap",)]
    # applying the same delta again must not remap a second time
    d = DL.compute(env.s1, s2, max_pct=100)
    tg = DL.LocalTarget(env.n1)
    res, _ = DL.apply_delta(tg, d, "phase1")
    tg.close()
    assert res["remapped"] == 0 and res["conflicts"] == 0
    assert sqlite3.connect(env.n1).execute("SELECT count(*) FROM blobs").fetchone() == (3,)


def test_unique_value_clash_is_a_conflict(env):
    env.w.execute("INSERT INTO artikel_suchtext(id, artikel_id, titel, text, blase, indiziert) VALUES (7,'a-same','host','h','','x')")
    env.w.commit()
    t = sqlite3.connect(env.n1)
    t.execute("INSERT INTO artikel_suchtext(id, artikel_id, titel, text, blase, indiziert) VALUES (70,'a-same','vm','v','','x')")
    t.commit()
    t.close()
    s2, out = env.run()
    assert out["applied"]["conflicts"] == 1 and out["applied"]["inserted"] == 0 and not out["applied"]["losses"]
    assert sqlite3.connect(env.n1).execute("SELECT op, note FROM mgd_delta_conflict").fetchone()[0] == "insert"


# ---------------------------------------------------------------- limits, rollback, idempotence, schema
def test_limit_by_percentage_aborts_and_leaves_the_target_untouched(env):
    for i in range(30):
        env.w.execute("INSERT INTO raum_nachricht VALUES (?, 'x')", (100 + i,))
    env.w.commit()
    s2 = env.s2()
    before = M.sha256_file(env.n1)
    with pytest.raises(DL.TooBig):
        DL.nachspielen(env.s1, s2, env.n1, max_pct=5.0)
    assert M.sha256_file(env.n1) == before


def test_apply_time_limit_rolls_everything_back(env):
    env.w.execute("INSERT INTO raum_nachricht VALUES (50,'x')")
    env.w.execute("INSERT INTO durable_memory VALUES ('mQ','fact','s','v',NULL,'o',1.0,'t')")
    env.w.commit()
    s2 = env.s2()
    ref = table_digests(env.n1)
    with pytest.raises(DL.TooBig):
        DL.nachspielen(env.s1, s2, env.n1, max_pct=100, max_seconds=-1)
    assert table_digests(env.n1) == ref
    c = sqlite3.connect(env.n1)
    assert c.execute("SELECT count(*) FROM durable_memory WHERE memory_id='mQ'").fetchone() == (0,)
    assert sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'") if r[0].startswith("rt_")) == ["rt_ad", "rt_ai", "rt_au"]


def test_applying_the_same_delta_twice_gives_the_same_database(env):
    w = env.w
    w.execute("INSERT INTO durable_memory VALUES ('m9','fact','n','nv',NULL,'o',9.5,'t')")
    w.execute("UPDATE durable_memory SET value='u' WHERE memory_id='m1'")
    w.execute("DELETE FROM wr WHERE a='k1'")
    w.execute("INSERT INTO vault_uebersicht VALUES ('v1', 'https://x.invalid', 'acc', 'ok')")
    w.execute("INSERT INTO blobs VALUES (5, ?, 'b5')", (b"5",))
    w.commit()
    s2, out = env.run()
    assert out["ok"]
    first = table_digests(env.n1)
    d = DL.compute(env.s1, s2, max_pct=100)
    tg = DL.LocalTarget(env.n1)
    res, _ = DL.apply_delta(tg, d, "phase1")
    tg.close()
    assert table_digests(env.n1) == first
    assert res["inserted"] == res["updated"] == res["deleted"] == 0 and res["already"] >= 5 and res["conflicts"] == 0 and not res["losses"]


def test_a_new_table_is_carried_but_an_altered_schema_is_refused(env):
    env.w.execute("CREATE TABLE neu_t (k TEXT PRIMARY KEY, v INTEGER)")
    env.w.execute("INSERT INTO neu_t VALUES ('a', 1)")
    env.w.commit()
    s2, out = env.run()
    assert out["ok"] and out["delta"]["new_tables"] == ["neu_t"]
    assert sqlite3.connect(env.n1).execute("SELECT * FROM neu_t").fetchall() == [("a", 1)]
    env.w.execute("ALTER TABLE blobs ADD COLUMN extra TEXT")
    env.w.commit()
    s3 = env.s2("s3.db")
    with pytest.raises(DL.SchemaChanged):
        DL.compute(s2, s3)


def test_autoincrement_counter_never_goes_back(tmp_path):
    def mk(p):
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE a (id INTEGER PRIMARY KEY AUTOINCREMENT, v TEXT)")
        c.execute("INSERT INTO a(v) VALUES ('x')")
        c.commit()
        return c
    s1, s2, t = str(tmp_path / "s1.db"), str(tmp_path / "s2.db"), str(tmp_path / "t.db")
    mk(s1).close()
    c = mk(s2)
    c.execute("INSERT INTO a(v) VALUES ('y')")
    c.execute("DELETE FROM a WHERE v='y'")
    c.commit()
    c.close()
    shutil.copy(s1, t)
    d = DL.compute(s1, s2, max_pct=100)
    tg = DL.LocalTarget(t)
    DL.apply_delta(tg, d, "t")
    tg.close()
    assert sqlite3.connect(t).execute("SELECT seq FROM sqlite_sequence WHERE name='a'").fetchone() == (2,)


# ---------------------------------------------------------------- phase 2 over the bridge
@pytest.fixture()
def vm(tmp_path, env):
    """the VM DB = N1 served by the bridge daemon"""
    db = str(tmp_path / "vm.db")
    shutil.copy(env.n1, db)
    tf = tmp_path / "db.token"
    tf.write_text(TOKEN)
    os.chmod(tf, 0o600)
    s = D.serve(db, TOKEN, "127.0.0.1", 0, session_ttl=1.0)
    yield dict(url="http://127.0.0.1:%d" % s.server_address[1], tf=str(tf), db=db)
    s.shutdown()
    s.server_close()


def test_catchup_through_the_bridge_in_rounds_with_conflict_and_remap(env, vm, tmp_path):
    w = env.w
    w.execute("INSERT INTO durable_memory VALUES ('g1','fact','gap1','written in the gap',NULL,'o',20.0,'t')")
    w.execute("UPDATE durable_memory SET value='gap update' WHERE memory_id='m1'")
    w.execute("DELETE FROM wr WHERE a='k1'")
    w.execute("INSERT INTO blobs VALUES (2, ?, 'gap blob')", (b"g",))
    w.execute("INSERT INTO vault_uebersicht VALUES ('gap', 'u', 'k', 's')")
    w.commit()
    v = sqlite3.connect(vm["db"])                                         # after the redirect the VM was written too
    v.execute("UPDATE durable_memory SET value='VM later value' WHERE memory_id='m1'")
    v.execute("INSERT INTO blobs VALUES (2, ?, 'vm blob')", (b"v",))
    v.commit()
    v.close()
    r = DL.nachfuehren(env.host, env.s1, str(tmp_path / "cu"), vm["url"], vm["tf"], rounds=3, report=str(tmp_path / "rep.json"))
    assert r["ok"] and r["verluste"] == 0 and r["offen"] is False, r
    assert r["konflikte"] == 1 and r["umnummeriert"] == 1 and r["nachgefuehrt"] == 3, r         # (insert g1, insert gap row, delete k1) update of m1 conflicts (VM value is newer: kept), blob id 2 remapped
    c = sqlite3.connect(vm["db"])
    assert c.execute("SELECT value FROM durable_memory WHERE memory_id='m1'").fetchone() == ("VM later value",)
    assert c.execute("SELECT value FROM durable_memory WHERE memory_id='g1'").fetchone() == ("written in the gap",)
    assert c.execute("SELECT count(*) FROM wr WHERE a='k1'").fetchone() == (0,)
    assert sorted(x[0] for x in c.execute("SELECT note FROM blobs")) == ["gap blob", "n", "vm blob"]
    assert c.execute("SELECT count(*) FROM vault_uebersicht WHERE id='gap'").fetchone() == (1,)
    assert json.load(open(tmp_path / "rep.json"))["verluste"] == 0
    # a second run with the same base must be a no-op: the chunks are exactly-once
    before = table_digests(vm["db"])
    r2 = DL.nachfuehren(env.host, env.s1, str(tmp_path / "cu2"), vm["url"], vm["tf"], rounds=3)
    assert r2["ok"] and r2["nachgefuehrt"] == 0 and r2["umnummeriert"] == 0 and r2["verluste"] == 0, json.dumps(r2, default=str)
    assert table_digests(vm["db"]) == before


def test_catchup_second_round_catches_a_straggler_write(env, vm, tmp_path, monkeypatch):
    env.w.execute("INSERT INTO raum_nachricht VALUES (10,'first')")
    env.w.commit()
    real = DL.apply_delta
    calls = []

    def hooked(target, delta, phase, **kw):
        out = real(target, delta, phase, **kw)
        if not calls:
            calls.append(1)
            env.w.execute("INSERT INTO raum_nachricht VALUES (11,'straggler')")      # an open handle writes after the first snapshot
            env.w.commit()
        return out
    monkeypatch.setattr(DL, "apply_delta", hooked)
    r = DL.nachfuehren(env.host, env.s1, str(tmp_path / "cu"), vm["url"], vm["tf"], rounds=3)
    assert r["ok"] and [x["ops"] for x in r["rounds"]] == [1, 1, 0], r
    assert sqlite3.connect(vm["db"]).execute("SELECT id FROM raum_nachricht ORDER BY 1").fetchall() == [(1,), (10,), (11,)]


def test_catchup_with_a_writer_that_never_stops_is_reported_as_open(env, vm, tmp_path, monkeypatch):
    real = DL.apply_delta
    n = [100]

    def hooked(target, delta, phase, **kw):
        out = real(target, delta, phase, **kw)
        n[0] += 1
        env.w.execute("INSERT INTO raum_nachricht VALUES (?,'more')", (n[0],))
        env.w.commit()
        return out
    env.w.execute("INSERT INTO raum_nachricht VALUES (99,'first')")
    env.w.commit()
    monkeypatch.setattr(DL, "apply_delta", hooked)
    r = DL.nachfuehren(env.host, env.s1, str(tmp_path / "cu"), vm["url"], vm["tf"], rounds=2)
    assert r["offen"] is True and r["ok"] is False and r["verluste"] == 0


def test_cli_prints_the_markers(env):
    env.w.execute("INSERT INTO raum_nachricht VALUES (77,'cli')")
    env.w.commit()
    s2 = env.s2()
    r = subprocess.run([sys.executable, os.path.join(HERE, "mgd_db_delta.py"), "nachspielen", "--base", env.s1, "--new", s2, "--target", env.n1,
                        "--manifest", env.n1 + ".manifest.json", "--max-pct", "50"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "DELTA_OK", r.stdout + r.stderr
    assert "Verluste 0" in r.stdout and "KONFLIKTE 0" in r.stdout and "WARNUNG" not in r.stdout
    big = subprocess.run([sys.executable, os.path.join(HERE, "mgd_db_delta.py"), "nachspielen", "--base", env.s1, "--new", s2, "--target", env.n1, "--max-pct", "0.001"],
                         capture_output=True, text=True)
    assert big.returncode == 1 and big.stdout.strip().splitlines()[-1] == "DELTA_FAILED"


def test_a_bridge_chunk_with_big_rows_stays_below_the_body_limit(env, vm, tmp_path):
    big = "x" * 3_000_000
    for i in range(4):
        env.w.execute("INSERT INTO raum_nachricht VALUES (?, ?)", (200 + i, big + str(i)))
    env.w.commit()
    r = DL.nachfuehren(env.host, env.s1, str(tmp_path / "cu"), vm["url"], vm["tf"], rounds=2)
    assert r["ok"] and r["nachgefuehrt"] == 4 and r["verluste"] == 0, r
    assert sqlite3.connect(vm["db"]).execute("SELECT count(*) FROM raum_nachricht WHERE length(text) > 2000000").fetchone() == (4,)


# ---------------------------------------------------------------- the whole cutover (PROBE) under load
from test_mgd_cutover import sandbox, env_for, run as runcmd, EXT4  # noqa: E402,F401


def _stop_probe_vm(sandbox):
    """the PROBE leaves its VM stand-in (mgd_dbd on the extracted DB) running for the rollback tests: end it here so no process outlives the test"""
    import signal
    f = os.path.join(sandbox, "vmdata", "dbd.pid")
    if os.path.exists(f):
        try:
            os.kill(int(open(f).read().strip()), signal.SIGTERM)
        except (OSError, ValueError):
            pass


@pytest.mark.skipif(not EXT4, reason="ext4 tools missing")
@pytest.mark.parametrize("straggler,konflikt", [(0.0, None), (1.5, "m1")])
def test_probe_cutover_under_continuous_load_loses_nothing(sandbox, straggler, konflikt, request):
    e = env_for()
    e["MGD_CUTOVER_SETTLE"] = "1"
    e["MGD_DELTA_ROUND_PAUSE"] = "0.5"
    e["MGD_DELTA_MAX_PCT"] = "100"                                       # the fixture DB is tiny: 5 % is tested on its own
    stop = os.path.join(sandbox, "stop")
    lw = os.path.join(HERE, "mgd_delta_lastschreiber.py")
    cmd = [sys.executable, lw, "run", "--profile", "mini", "--db", os.path.join(sandbox, "host", "unified.db"), "--log", os.path.join(sandbox, "lw.jsonl"), "--stop-file", stop,
           "--redirect-file", os.path.join(sandbox, "writers-redirected"), "--url", "http://127.0.0.1:%s" % e["MGD_DB_PORT"],
           "--token-file", os.path.join(sandbox, "mgd", "secret", "db.token"), "--rate", "100", "--straggler", str(straggler)]
    if konflikt:
        cmd += ["--konflikt-key", konflikt]
    w = subprocess.Popen(cmd)
    try:
        import time
        time.sleep(1.0)
        r = runcmd(os.path.join(HERE, "mgd-cutover-umschalten"), "--probe", sandbox, env=e)
        time.sleep(2.5)                                                    # the writer keeps running a little after the cutover
    finally:
        open(stop, "w").close()
        w.wait(timeout=60)
    request.addfinalizer(lambda: _stop_probe_vm(sandbox))
    assert r.returncode == 0 and "UMSCHALTEN_OK" in r.stdout, r.stderr[-3000:]
    assert "nachgefuehrt" in r.stderr and "Verluste 0" in r.stderr and "DELTA_OK" in r.stderr and "CATCHUP_OK" in r.stderr
    chk = subprocess.run([sys.executable, lw, "pruefen", "--profile", "mini", "--log", os.path.join(sandbox, "lw.jsonl"), "--db", os.path.join(sandbox, "vmdata", "unified.db")],
                         capture_output=True, text=True)          # the VM result DB: the probe VM stand-in is still running, the writer went on writing after the mirror was taken
    assert chk.returncode == 0 and "PRUEFUNG_OK" in chk.stdout, chk.stdout[-2500:]


def test_the_old_frozen_check_is_gone_from_the_cutover_script():
    s = open(os.path.join(HERE, "mgd-cutover-umschalten")).read()
    assert "FZ_STAT" not in s and "seit dem Einfrieren veraendert" not in s
    assert "nachspielen" in s and "nachfuehren" in s and s.index("--- 7 Delta") < s.index("--- 8 TAUSCH") < s.index("--- 10b")


@pytest.mark.skipif(not EXT4, reason="ext4 tools missing")
def test_probe_delta_over_the_limit_aborts_and_restores_everything(sandbox):
    e = env_for()
    e["MGD_DELTA_MAX_PCT"] = "0.01"
    stop = os.path.join(sandbox, "stop")
    live = os.path.join(sandbox, "host", "unified.db")
    brain = M.sha256_file(os.path.join(sandbox, "mgd", "brain.img"))
    w = subprocess.Popen([sys.executable, os.path.join(HERE, "mgd_delta_lastschreiber.py"), "run", "--profile", "mini", "--db", live, "--log", os.path.join(sandbox, "lw.jsonl"),
                          "--stop-file", stop, "--rate", "200"])
    try:
        import time
        time.sleep(1.0)
        r = runcmd(os.path.join(HERE, "mgd-cutover-umschalten"), "--probe", sandbox, env=e)
    finally:
        open(stop, "w").close()
        w.wait(timeout=60)
    _stop_probe_vm(sandbox)
    assert r.returncode != 0 and "delta too big" in r.stdout + r.stderr and "Ausgangszustand wiederhergestellt" in r.stderr, r.stderr[-1500:]
    assert os.stat(live).st_mode & 0o777 == 0o600 and M.sha256_file(os.path.join(sandbox, "mgd", "brain.img")) == brain      # nothing swapped, host DB still writable
    assert not os.path.exists(os.path.join(sandbox, "mgd", "db", "HOST_DB_STILLGELEGT"))
    assert "start uu-sync.timer" in open(os.path.join(sandbox, "systemctl.calls")).read()
