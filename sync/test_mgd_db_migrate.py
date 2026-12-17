"""Acceptance for sync/mgd_db_migrate.py (hard move of the host unified.db into the VM brain disk).
Written BEFORE the tool; never edited to make it pass. Fixture DBs only (no host file is touched).
Run: python3 -m pytest -q sync/test_mgd_db_migrate.py
"""
import hashlib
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
import mgd_db_migrate as M  # noqa: E402

TOOL = os.path.join(HERE, "mgd_db_migrate.py")
RT_SCHEMA = os.path.join(ROOT, "guest", "opt", "mgd", "rt_schema.sql")

# secrets are assembled at run time so this file itself holds no key-like literal
SK = "sk-" + "A1b2C3d4" * 4
TOK = "token=" + "q9X8w7E6r5T4y3U2"
BEARER = "Bearer " + "abcdEFGH1234" * 3
JWT = "eyJ" + "hbGciOiJIUzI1" + "." + "eyJzdWIiOiIxMjM0NTY3" + "." + "SflKxwRJSMeKKF2QT4fw"
PEM = "-----BEGIN " + "PRIVATE KEY-----\nMIIBVQIBADANBgkqhkiG9w0BAQEFAASC\n-----END " + "PRIVATE KEY-----"
SECRETS = [SK, "q9X8w7E6r5T4y3U2", "abcdEFGH1234abcdEFGH1234", JWT, "MIIBVQIBADANBgkqhkiG9w0BAQEFAASC"]


def mk_host(path, wal_rows=True):
    """A miniature host DB: ordinary + WITHOUT ROWID + BLOB + external-content FTS + contentless FTS + immutable trigger + private table."""
    c = sqlite3.connect(path)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, subject TEXT, value TEXT, source_turn_id TEXT, user_id TEXT, ts REAL, provenance TEXT);
    CREATE TABLE artikel_suchtext (id INTEGER PRIMARY KEY, artikel_id TEXT NOT NULL UNIQUE, titel TEXT, text TEXT, blase TEXT, indiziert TEXT);
    CREATE VIRTUAL TABLE fts_index_artikel USING fts5(titel, text, content='artikel_suchtext', content_rowid='id');
    CREATE TABLE mem_doc (doc_id INTEGER PRIMARY KEY, subject TEXT, text TEXT);
    CREATE VIRTUAL TABLE mem_fts USING fts5(subject, text, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2');
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE sicht_evidenz (id INTEGER PRIMARY KEY, text TEXT);
    CREATE TRIGGER sicht_evidenz_kein_aendern BEFORE UPDATE ON sicht_evidenz BEGIN SELECT RAISE(ABORT, 'unveraenderlich'); END;
    CREATE TABLE wr (a TEXT PRIMARY KEY, b TEXT, n INTEGER) WITHOUT ROWID;
    CREATE TABLE blobs (id INTEGER PRIMARY KEY, data BLOB, note TEXT);
    CREATE TABLE vault_uebersicht (id TEXT, url TEXT, konto TEXT, status TEXT);
    CREATE TABLE raum_nachricht (id INTEGER PRIMARY KEY, text TEXT);
    CREATE TABLE empty_t (x INTEGER);
    """)
    c.executemany("INSERT INTO durable_memory VALUES (?,?,?,?,?,?,?,?)", [
        ("m1", "fact", "heartbeat watcher", "the database pulse watches the unified database", None, "o", 1.5, "t"),
        ("m2", "fact", "banner", "welcome banner can be paused with alt plus p", None, "o", 2.5, "t"),
        ("m3", "secret", "provider", "use key %s for the pool and %s later" % (SK, TOK), None, "o", 3.5, "t"),
    ])
    c.executemany("INSERT INTO artikel_suchtext(id, artikel_id, titel, text, blase, indiziert) VALUES (?,?,?,?,?,?)", [
        (1, "a1", "Pulse", "database pulse text", "", "x"), (2, "a2", "Auth", "header %s used" % BEARER, "", "x")])
    c.execute("INSERT INTO fts_index_artikel(fts_index_artikel) VALUES('rebuild')")
    c.executemany("INSERT INTO mem_doc VALUES (?,?,?)", [(1, "alpha subject", "zebra crossing note"), (2, "beta", "contains %s" % JWT)])
    c.executemany("INSERT INTO mem_fts(rowid, subject, text) VALUES (?,?,?)", [(1, "alpha subject", "zebra crossing note"), (2, "beta", "contains jwt")])
    c.execute("INSERT INTO meta VALUES ('entity_id','ent-1')")
    c.execute("INSERT INTO sicht_evidenz VALUES (1, ?)", ("saw a header with %s in it" % TOK,))
    c.executemany("INSERT INTO wr VALUES (?,?,?)", [("k1", "v1", 1), ("k2", "pem %s" % PEM.replace("'", ""), 2)])
    c.execute("INSERT INTO blobs VALUES (1, ?, 'n')", (b"\x00\x01\xffBIN",))
    c.execute("INSERT INTO vault_uebersicht VALUES ('v1', 'https://x.invalid', 'acc', 'ok')")
    c.execute("INSERT INTO raum_nachricht VALUES (1, 'private hello')")
    c.commit()
    return c


def tables(path):
    c = sqlite3.connect(path)
    try:
        return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    finally:
        c.close()


def q(path, sql, *a):
    c = sqlite3.connect(path)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture()
def env(tmp_path):
    src = str(tmp_path / "host" / "unified.db")
    os.makedirs(os.path.dirname(src))
    live = mk_host(src)  # connection stays OPEN
    live.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # schema + base rows into the main file; the next row stays only in the WAL
    live.execute("INSERT INTO durable_memory VALUES ('m4','fact','walonly','only in the wal file',NULL,'o',4.5,'t')")
    live.commit()
    out = str(tmp_path / "out" / "unified.db")
    work = str(tmp_path / "work")
    yield dict(src=src, out=out, work=work, live=live, tmp=tmp_path)
    live.close()


def migrate(env, **kw):
    return M.migrate(env["src"], env["out"], work=env["work"], **kw)


def test_snapshot_uses_backup_api_and_contains_uncheckpointed_wal_rows(env):
    main_only = sqlite3.connect("file:%s?mode=ro&immutable=1" % env["src"], uri=True)
    assert main_only.execute("SELECT count(*) FROM durable_memory WHERE memory_id='m4'").fetchone()[0] == 0  # a raw copy of the main file would miss it
    main_only.close()
    snap = str(env["tmp"] / "snap.db")
    info = M.snapshot(env["src"], snap)
    assert q(snap, "SELECT value FROM durable_memory WHERE memory_id='m4'") == [("only in the wal file",)]
    assert info["integrity"] == "ok" and info["bytes"] > 0 and len(info["sha256"]) == 64
    assert not os.path.exists(snap + "-wal") or os.path.getsize(snap + "-wal") == 0


def test_snapshot_refuses_to_overwrite_the_source_or_live_paths(env):
    with pytest.raises(ValueError):
        M.snapshot(env["src"], env["src"])
    with pytest.raises(ValueError):
        M.migrate(env["src"], env["src"], work=env["work"])
    with pytest.raises(ValueError):
        M.migrate(env["src"], os.path.expanduser("~/.local/share/agentzero/unified.db"), work=env["work"])
    with pytest.raises(ValueError):
        M.migrate(env["src"], "/var/lib/entityos/data/unified.db", work=env["work"])


def test_source_is_never_modified(env):
    env["live"].execute("PRAGMA wal_checkpoint(TRUNCATE)")
    env["live"].commit()
    before = sha(env["src"])
    migrate(env)
    assert sha(env["src"]) == before
    assert q(env["src"], "SELECT count(*) FROM durable_memory") == [(4,)]


def test_secrets_are_replaced_by_name_and_short_hash_everywhere_and_leave_no_bytes(env):
    m = migrate(env)
    out = env["out"]
    val = q(out, "SELECT value FROM durable_memory WHERE memory_id='m3'")[0][0]
    h = hashlib.sha256(SK.encode()).hexdigest()[:8]
    assert SK not in val and "[REDACTED:%s]" % h in val
    assert "token=[REDACTED:" in val                      # the key name stays, the value goes
    assert "[REDACTED:" in q(out, "SELECT text FROM artikel_suchtext WHERE id=2")[0][0]
    assert "[REDACTED:" in q(out, "SELECT text FROM mem_doc WHERE doc_id=2")[0][0]
    assert "[REDACTED:" in q(out, "SELECT text FROM sicht_evidenz")[0][0]
    assert "[REDACTED:" in q(out, "SELECT b FROM wr WHERE a='k2'")[0][0]
    raw = b"".join(open(p, "rb").read() for p in (out, out + "-wal") if os.path.exists(p))   # incl. free pages
    for s in SECRETS:
        assert s.encode() not in raw, s[:6]
    assert m["redacted_cells"] == 5 and sum(m["redacted_by_pattern"].values()) >= 6 and m["redacted_by_table"]["durable_memory"] >= 1
    assert json.dumps(m).count(SK) == 0                      # the manifest never carries a value


def test_immutable_trigger_is_kept_after_redacting_its_table(env):
    migrate(env)
    names = {r[0] for r in q(env["out"], "SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert "sicht_evidenz_kein_aendern" in names
    c = sqlite3.connect(env["out"])
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("UPDATE sicht_evidenz SET text='x'")
    c.close()


def test_external_content_fts_is_rebuilt_and_contentless_fts_is_kept(env):
    migrate(env)
    out = env["out"]
    assert q(out, "SELECT rowid FROM fts_index_artikel WHERE fts_index_artikel MATCH 'pulse'") == [(1,)]
    assert q(out, "SELECT rowid FROM mem_fts WHERE mem_fts MATCH 'zebra'") == [(1,)]
    assert q(out, "INSERT INTO fts_index_artikel(fts_index_artikel) VALUES('integrity-check')") == []


def test_blob_and_without_rowid_and_empty_tables_are_carried(env):
    migrate(env)
    assert q(env["out"], "SELECT data FROM blobs") == [(b"\x00\x01\xffBIN",)]
    assert q(env["out"], "SELECT count(*) FROM wr") == [(2,)]
    assert "empty_t" in tables(env["out"])


def test_rt_schema_fts_and_meta_compat(env):
    migrate(env)
    out = env["out"]
    assert {"rt_fts", "rt_alias", "rt_gold", "rt_log", "rt_feedback", "rt_eval", "rt_exp", "rt_param_hist"} <= tables(out)
    assert q(out, "SELECT count(*) FROM rt_fts") == q(out, "SELECT count(*) FROM durable_memory") == [(4,)]
    assert q(out, "SELECT memory_id FROM rt_fts WHERE rt_fts MATCH 'walonly'") == [("m4",)]
    c = sqlite3.connect(out)                                    # trigger keeps the index live
    c.execute("INSERT INTO durable_memory(memory_id,kind,subject,value) VALUES ('m9','fact','new','gateways here')")
    c.commit()
    assert c.execute("SELECT memory_id FROM rt_fts WHERE rt_fts MATCH 'gateways'").fetchall() == [("m9",)]
    c.close()
    # rl2 reads meta(k,v); host tools read meta(key,value): both must work on the same table
    assert q(out, "SELECT v FROM meta WHERE k='rt_version'") == [("1",)]
    assert q(out, "SELECT value FROM meta WHERE key='rt_version'") == [("1",)]
    assert q(out, "SELECT value FROM meta WHERE key='entity_id'") == [("ent-1",)]
    c = sqlite3.connect(out)
    c.execute("INSERT INTO meta VALUES ('x','y')")              # host style insert keeps working
    c.close()


def test_row_counts_and_table_digests_match_and_verify_catches_tampering(env):
    m = migrate(env)
    assert m["ok"] is True and m["integrity"] == "ok"
    for t, e in m["tables"].items():
        if e["status"] == "compared":
            assert e["rows_src"] + e["rows_added"] == e["rows_dst"], t      # meta gains exactly the rt_version row
            assert e["digest_expected"] == e["digest_dst"], t
    assert m["tables"]["durable_memory"]["rows_src"] == 4
    assert m["tables"]["blobs"]["status"] == "compared"
    snap = str(env["tmp"] / "snap2.db")
    M.snapshot(env["src"], snap)
    assert M.verify(snap, env["out"])["ok"] is True
    c = sqlite3.connect(env["out"])
    c.execute("DELETE FROM durable_memory WHERE memory_id='m2'")
    c.commit()
    c.close()
    bad = M.verify(snap, env["out"])
    assert bad["ok"] is False and "durable_memory" in bad["mismatch"]


def test_idempotent_same_source_same_digests_and_remigrating_the_output_is_stable(env):
    a = migrate(env)
    out2 = str(env["tmp"] / "out2" / "unified.db")
    b = M.migrate(env["src"], out2, work=str(env["tmp"] / "work2"))
    assert {t: e.get("digest_dst") for t, e in a["tables"].items()} == {t: e.get("digest_dst") for t, e in b["tables"].items()}
    out3 = str(env["tmp"] / "out3" / "unified.db")
    c = M.migrate(out2, out3, work=str(env["tmp"] / "work3"))     # already-migrated DB as source
    assert c["ok"] is True
    for t in ("durable_memory", "artikel_suchtext", "mem_doc", "wr", "blobs", "meta"):
        assert c["tables"][t]["digest_dst"] == b["tables"][t]["digest_dst"], t
    assert q(out3, "SELECT count(*) FROM rt_fts") == [(4,)]
    assert q(out3, "SELECT count(*) FROM meta WHERE key='rt_version'") == [(1,)]


def test_probe_run_leaves_no_unredacted_work_copy(env):
    migrate(env)
    left = [f for f in os.listdir(env["work"])] if os.path.isdir(env["work"]) else []
    for f in left:
        raw = open(os.path.join(env["work"], f), "rb").read()
        assert SK.encode() not in raw, f


def test_carry_over_of_guest_only_rows(env):
    guest = str(env["tmp"] / "guest.db")
    g = sqlite3.connect(guest)
    g.executescript("""CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, subject TEXT, value TEXT, source_turn_id TEXT, user_id TEXT, ts REAL, provenance TEXT);
    CREATE TABLE rt_log(id INTEGER PRIMARY KEY, ts REAL, asker TEXT, q TEXT, k INTEGER, hits TEXT, n INTEGER, top REAL, us INTEGER, chars INTEGER, ver INTEGER);
    CREATE TABLE guest_only_t (a TEXT PRIMARY KEY, b TEXT);""")
    g.execute("INSERT INTO durable_memory VALUES ('boot-00','grundfakt','identity','{}',NULL,'owner',1.0,'bootstrap')")
    g.execute("INSERT INTO durable_memory VALUES ('m1','fact','heartbeat watcher','GUEST VERSION',NULL,'o',1.5,'t')")  # host wins on conflict
    g.execute("INSERT INTO rt_log VALUES (7, 1.0, 'a', 'learned query', 3, '[]', 0, 0.0, 10, 0, 1)")
    g.execute("INSERT INTO guest_only_t VALUES ('x','y')")
    g.commit()
    g.close()
    m = migrate(env, carry=guest)
    out = env["out"]
    assert q(out, "SELECT provenance FROM durable_memory WHERE memory_id='boot-00'") == [("bootstrap",)]
    assert q(out, "SELECT value FROM durable_memory WHERE memory_id='m1'") != [("GUEST VERSION",)]
    assert q(out, "SELECT q FROM rt_log WHERE id=7") == [("learned query",)]
    assert q(out, "SELECT b FROM guest_only_t") == [("y",)]
    assert q(out, "SELECT memory_id FROM rt_fts WHERE rt_fts MATCH 'identity'") != []
    assert m["carried"]["durable_memory"] == 1 and m["ok"] is True


def test_private_mode_drop_removes_private_tables_and_keep_redacts_them(env):
    migrate(env)                                                  # default: keep (same machine), secrets still filtered
    assert q(env["out"], "SELECT count(*) FROM vault_uebersicht") == [(1,)]
    out2 = str(env["tmp"] / "o2" / "unified.db")
    m = M.migrate(env["src"], out2, work=str(env["tmp"] / "w2"), private="drop")
    assert "vault_uebersicht" not in tables(out2) and "raum_nachricht" not in tables(out2)
    assert m["tables"]["vault_uebersicht"]["status"] == "dropped_private" and m["ok"] is True


def test_scan_reports_counts_but_never_values(env, capsys):
    rc = subprocess.run([sys.executable, TOOL, "scan", "--source", env["src"]], capture_output=True, text=True)
    assert rc.returncode == 0, rc.stderr
    for s in SECRETS:
        assert s not in rc.stdout and s not in rc.stderr
    assert "durable_memory" in rc.stdout and "SCAN_DONE" in rc.stdout


def test_fit_sizes_the_image_and_flags_a_resize_step(env):
    big = M.fit(db_bytes=806_100_992, image_bytes=3 << 30, growth_bytes_per_day=20_000_000)
    assert big["need_bytes"] > 806_100_992 * 2 and big["recommended_bytes"] >= big["need_bytes"]
    assert big["recommended_bytes"] % (1 << 30) == 0
    small = M.fit(db_bytes=100_000_000, image_bytes=8 << 30, growth_bytes_per_day=1_000_000)
    assert small["fits"] is True and small["resize_needed"] is False
    tight = M.fit(db_bytes=2_000_000_000, image_bytes=3 << 30, growth_bytes_per_day=20_000_000)
    assert tight["fits"] is False and tight["resize_needed"] is True
    joined = "\n".join(tight["steps"])
    assert "truncate" in joined and "e2fsck" in joined and "resize2fs" in joined


@pytest.mark.skipif(not all(shutil.which(x) for x in ("fakeroot", "mke2fs", "e2fsck", "debugfs")), reason="ext4 tools missing")
def test_image_build_and_dump_roundtrip_on_a_small_image(env):
    migrate(env)
    img = str(env["tmp"] / "brain.new.img")
    r = M.build_image(env["out"], img, size_bytes=64 << 20)
    assert r["ok"] and os.path.getsize(img) == 64 << 20
    assert subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode == 0
    back = str(env["tmp"] / "back.db")
    M.dump_from_image(img, "/agentzero/unified.db", back)
    assert os.stat(img).st_mode & 0o077 == 0 and os.stat(back).st_mode & 0o077 == 0     # image and dump hold the whole brain
    assert sha(back) == sha(env["out"])
    assert q(back, "SELECT count(*) FROM durable_memory") == [(4,)]


def test_cli_migrate_prints_marker_and_writes_manifest(env):
    rc = subprocess.run([sys.executable, TOOL, "migrate", "--source", env["src"], "--out", env["out"], "--work", env["work"]], capture_output=True, text=True)
    assert rc.returncode == 0, rc.stderr + rc.stdout
    assert rc.stdout.strip().splitlines()[-1] == "MIGRATE_OK"
    man = json.load(open(env["out"] + ".manifest.json"))
    assert man["ok"] and man["source_sha256"] and "durable_memory" in man["tables"]
    for s in SECRETS:
        assert s not in rc.stdout and s not in open(env["out"] + ".manifest.json").read()


def test_natural_key_carry_assigns_fresh_ids_instead_of_losing_rows(env):
    guest = str(env["tmp"] / "guest2.db")
    g = sqlite3.connect(guest)
    g.executescript("CREATE TABLE artikel_suchtext (id INTEGER PRIMARY KEY, artikel_id TEXT NOT NULL UNIQUE, titel TEXT, text TEXT, blase TEXT, indiziert TEXT);")
    g.execute("INSERT INTO artikel_suchtext VALUES (1, 'arch:what-am-i', 'What', 'guest article text', '', 'bootstrap')")   # id 1 is taken by the host row a1
    g.execute("INSERT INTO artikel_suchtext VALUES (2, 'a1', 'Pulse', 'same key as host', '', 'x')")                          # same natural key: host wins
    g.commit()
    g.close()
    m = migrate(env, carry=guest)
    out = env["out"]
    assert q(out, "SELECT text FROM artikel_suchtext WHERE artikel_id='arch:what-am-i'") == [("guest article text",)]
    assert q(out, "SELECT text FROM artikel_suchtext WHERE artikel_id='a1'") == [("database pulse text",)]
    assert m["carry_remapped"] == {"artikel_suchtext": 1} and m["carry_conflicts"] == {"artikel_suchtext": 1}
    assert m["carry_conflicts_differing"] == {"artikel_suchtext": 1} and m["ok"] is True
    assert q(out, "SELECT rowid FROM fts_index_artikel WHERE fts_index_artikel MATCH 'guest'") != []


def test_all_created_files_are_private(env):
    migrate(env)
    for p in (env["out"], env["out"] + ".manifest.json"):
        assert os.stat(p).st_mode & 0o077 == 0, p
    assert not [f for f in os.listdir(os.path.dirname(env["out"])) if f.endswith(("-wal", "-shm", ".tmp"))]


def test_stale_external_content_index_of_the_source_is_rebuilt_and_reported(env):
    env["live"].execute("UPDATE artikel_suchtext SET text='header was removed' WHERE id=2")   # no secret left, so the redaction rebuild does not mask the stale index
    env["live"].execute("INSERT INTO fts_index_artikel(fts_index_artikel) VALUES('delete-all')")   # empties the index, content table keeps its rows
    env["live"].commit()
    m = migrate(env)
    assert m["fts_stale_in_source_rebuilt"] == ["fts_index_artikel"] and m["ok"] is True
    assert q(env["out"], "SELECT rowid FROM fts_index_artikel WHERE fts_index_artikel MATCH 'pulse'") == [(1,)]


def test_carry_with_a_missing_file_fails_without_creating_it(env):
    ghost = str(env["tmp"] / "nope.db")
    with pytest.raises(FileNotFoundError):
        migrate(env, carry=ghost)
    assert not os.path.exists(ghost) and not os.path.exists(env["out"])


def test_carry_refuses_a_torn_guest_db(env):
    torn = str(env["tmp"] / "torn.db")
    g = sqlite3.connect(torn)
    g.execute("CREATE TABLE t (a TEXT PRIMARY KEY)")
    g.executemany("INSERT INTO t VALUES (?)", [("x%d" % i * 20,) for i in range(2000)])
    g.commit()
    g.close()
    raw = bytearray(open(torn, "rb").read())
    raw[8192:8192 + 4096] = os.urandom(4096)
    open(torn, "wb").write(bytes(raw))
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        migrate(env, carry=torn)
    assert not os.path.exists(env["out"])
    assert not os.path.exists(os.path.join(env["work"], "snapshot.db")) and not os.path.exists(os.path.join(env["work"], "stage.db"))


def test_guest_rows_that_lose_a_key_clash_are_kept_for_review(env):
    guest = str(env["tmp"] / "guest3.db")
    g = sqlite3.connect(guest)
    g.execute("CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, subject TEXT, value TEXT, source_turn_id TEXT, user_id TEXT, ts REAL, provenance TEXT)")
    g.execute("INSERT INTO durable_memory VALUES ('m1','fact','heartbeat watcher','GUEST VERSION " + TOK + "',NULL,'o',1.5,'t')")
    g.commit()
    g.close()
    m = migrate(env, carry=guest)
    assert m["ok"] is True and m["carry_conflicts_differing"] == {"durable_memory": 1}
    rows = q(env["out"], "SELECT tbl, key_json, guest_json FROM mgd_carry_conflict")
    assert len(rows) == 1 and rows[0][0] == "durable_memory" and "GUEST VERSION" in rows[0][2] and json.loads(rows[0][1]) == ["m1"]
    assert TOK.split("=")[1] not in rows[0][2] and "[REDACTED:" in rows[0][2]


def test_remigrating_does_not_bloat_the_retrieval_index(env):
    migrate(env)
    out2 = str(env["tmp"] / "o2b" / "unified.db")
    M.migrate(env["out"], out2, work=str(env["tmp"] / "w2b"))
    n1 = q(env["out"], "SELECT sum(pgsize) FROM dbstat WHERE name LIKE 'rt_fts%'")[0][0]
    n2 = q(out2, "SELECT sum(pgsize) FROM dbstat WHERE name LIKE 'rt_fts%'")[0][0]
    assert n2 <= n1 * 1.05
    assert q(out2, "SELECT count(*) FROM rt_vocab") != [(0,)]
