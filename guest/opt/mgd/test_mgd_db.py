"""Acceptance for docs/MGD_DB_SPEC.md: Machine God's unified.db retrieval ledger (rt_*), mgd_rl2 on FTS5, brain build, pulse wiring. Fixture DBs only."""
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RL2 = os.path.join(HERE, "mgd_rl2.py")
SCHEMA = os.path.join(HERE, "rt_schema.sql")
PASS = re.compile(r"^PASS #(\d+) \| (.*) \| \[(\w+)\]$")

RT_COLUMNS = {
    "rt_alias": ["term", "alt", "n", "weight", "status", "ts", "src"],
    "rt_eval": ["id", "ts", "variant", "accepted", "rows", "n", "mrr", "hit", "empty", "p50_us", "chars", "note"],
    "rt_exp": ["memory_id", "text", "src", "ts"],
    "rt_feedback": ["id", "ts", "log_id", "memory_id", "signal"],
    "rt_gold": ["id", "q", "memory_id", "split", "src"],
    "rt_log": ["id", "ts", "asker", "q", "k", "hits", "n", "top", "us", "chars", "ver"],
    "rt_param_hist": ["ver", "json", "ts", "why"],
}
MEM = [
    ("m_a", "fact", "heartbeat watcher", "the database pulse is a heartbeat that watches the unified database for growth and locks"),
    ("m_b", "fact", "banner animation", "the welcome banner animation can be paused with alt plus p"),
    ("m_c", "fact", "bridge to copilot", "the pool brain connects to copilot and gemini through consented bridges"),
    ("m_d", "fact", "phone bridge", "machine god reaches the android phone over adb after the user allows each capability"),
]


def mkdb(path, rows=MEM, with_rt=True):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE durable_memory (memory_id TEXT, kind TEXT, subject TEXT, value TEXT)")
    c.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
    c.execute("INSERT INTO meta VALUES ('rt_version','1')")
    if with_rt:
        c.executescript(open(SCHEMA).read())
    c.executemany("INSERT INTO durable_memory VALUES (?,?,?,?)", rows)
    c.commit()
    c.close()
    return path


def run(db, home, *args, env=None):
    e = dict(os.environ, MGD_UNIFIED_DB=db, HOME=str(home))
    e.update(env or {})
    p = subprocess.run([sys.executable, RL2] + list(args), capture_output=True, text=True, timeout=30, env=e)
    return p


def q(db, home, prompt, **kw):
    p = run(db, home, "q", prompt, **kw)
    assert p.returncode == 0 and "Traceback" not in p.stderr
    return p.stdout.splitlines()


def sql(db, query, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(query, a).fetchall()
    finally:
        c.close()


def test_schema_file_is_idempotent_and_matches_the_stick(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    c = sqlite3.connect(db)
    c.executescript(open(SCHEMA).read())          # second application
    for t, cols in RT_COLUMNS.items():
        assert [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)] == cols, t
    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master")}
    assert {"rt_fts", "rt_vocab", "rt_log_ts", "rt_ai", "rt_au", "rt_ad"} <= names
    c.execute("UPDATE durable_memory SET value='new words about gateways' WHERE memory_id='m_b'")
    assert c.execute("SELECT memory_id FROM rt_fts WHERE rt_fts MATCH 'gateways'").fetchall() == [("m_b",)]
    assert c.execute("SELECT memory_id FROM rt_fts WHERE rt_fts MATCH 'paused'").fetchall() == []
    c.close()


def test_q_keeps_the_pass_format_and_ranks_by_meaning(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    lines = q(db, tmp_path, "how does the database pulse watch growth and locks")
    assert 1 <= len(lines) <= 3 and all(PASS.match(x) for x in lines)
    assert "heartbeat" in lines[0] and PASS.match(lines[0]).group(3) == "memory"
    assert "android" in q(db, tmp_path, "android phone adb capability")[0]
    assert q(db, tmp_path, "zzzz qqqq xxxx") == []


def test_prefix_and_stemming(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    assert "heartbeat" in q(db, tmp_path, "watching growth")[0] or "heartbeat" in " ".join(q(db, tmp_path, "growth lock"))
    assert "copilot" in " ".join(q(db, tmp_path, "connect copilot gemini"))


def test_db_from_before_the_ledger_is_upgraded_and_indexed(tmp_path):
    db = mkdb(str(tmp_path / "u.db"), with_rt=False)
    assert "heartbeat" in q(db, tmp_path, "database pulse heartbeat growth")[0]
    assert sql(db, "SELECT count(*) FROM rt_fts")[0][0] == len(MEM)
    assert sql(db, "SELECT count(*) FROM rt_log")[0][0] == 1


def test_log_row_and_redaction(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    q(db, tmp_path, "android phone adb sk-abcdefghijklmnopqrstuvwxyz0123", env={"MGD_ASKER": "gui"})
    row = sql(db, "SELECT asker, q, k, hits, n, top, us, chars, ver FROM rt_log")[0]
    assert row[0] == "gui" and "sk-abcdef" not in row[1] and "android" in row[1] and row[2] == 3
    hits = json.loads(row[3])
    assert hits and hits[0].startswith("memory:") and row[4] == len(hits) and row[5] > 0 and row[6] >= 0 and row[7] > 0 and row[8] == 1


def test_q_writes_only_rt_tables_and_survives_a_read_only_db(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    before = sql(db, "SELECT memory_id, value FROM durable_memory ORDER BY 1")
    q(db, tmp_path, "banner animation paused")
    assert sql(db, "SELECT memory_id, value FROM durable_memory ORDER BY 1") == before
    os.chmod(db, stat.S_IRUSR)
    assert "banner" in q(db, tmp_path, "banner animation paused")[0]
    os.chmod(db, stat.S_IRUSR | stat.S_IWUSR)
    assert sql(db, "SELECT count(*) FROM rt_log")[0][0] == 1


def test_alias_on_and_off(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    assert q(db, tmp_path, "smartphone") == []
    c = sqlite3.connect(db)
    c.execute("INSERT INTO rt_alias VALUES ('smartphone','android',3,1.0,'off',0,'t')")
    c.commit()
    assert q(db, tmp_path, "smartphone") == []
    c.execute("UPDATE rt_alias SET status='on'")
    c.commit()
    c.close()
    assert "android" in q(db, tmp_path, "smartphone")[0]


def test_expansion_text_makes_a_memory_findable_after_rebuild(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    assert q(db, tmp_path, "telemetry") == []
    sql_c = sqlite3.connect(db)
    sql_c.execute("INSERT INTO rt_exp VALUES ('m_b','telemetry splash greeting','t',0)")
    sql_c.commit()
    sql_c.close()
    p = run(db, tmp_path, "rebuild")
    assert p.returncode == 0 and re.search(r"REBUILT 4", p.stdout)
    assert "banner" in q(db, tmp_path, "telemetry")[0]


def test_feedback_moves_ranking_but_never_hides(tmp_path):
    twin = [("m_x", "fact", "gateway timeout", "retry with backoff after a gateway timeout"), ("m_y", "fact", "gateway timeout", "retry with backoff after a gateway timeout")]
    db = mkdb(str(tmp_path / "u.db"), rows=twin)
    first = q(db, tmp_path, "gateway timeout backoff")
    assert len(first) == 2
    first_id = PASS.match(first[0]).group(1)
    for _ in range(3):
        q(db, tmp_path, "gateway timeout backoff")
        p = run(db, tmp_path, "fb", first_id, "bad")
        assert p.stdout.strip() == "OK"
    again = q(db, tmp_path, "gateway timeout backoff")
    assert PASS.match(again[0]).group(1) != first_id and len(again) == 2
    for _ in range(40):
        run(db, tmp_path, "fb", first_id, "bad")
    assert len(q(db, tmp_path, "gateway timeout backoff")) == 2
    assert run(db, tmp_path, "fb", "1", "good").stdout.strip() == "NOLOG"
    assert {r[0] for r in sql(db, "SELECT signal FROM rt_feedback")} <= {"+1", "-1"}


def test_gold_eval_and_regression_gate(tmp_path):
    db = mkdb(str(tmp_path / "u.db"))
    assert re.search(r"GOLD 4", run(db, tmp_path, "seed-gold").stdout)
    assert re.search(r"GOLD 4", run(db, tmp_path, "seed-gold").stdout)          # idempotent
    out = json.loads(run(db, tmp_path, "eval").stdout.strip().splitlines()[-1])
    assert out["n"] == 4 and out["mrr"] >= 0.9 and out["hit"] == 1.0 and out["accepted"] == 1 and out["p50_us"] >= 0
    assert sql(db, "SELECT count(*), max(accepted) FROM rt_eval")[0] == (1, 1)
    assert sql(db, "SELECT count(*) FROM rt_log")[0][0] == 0                     # eval does not log
    c = sqlite3.connect(db)
    c.execute("DELETE FROM durable_memory WHERE memory_id IN ('m_a','m_b')")
    c.commit()
    c.close()
    bad = json.loads(run(db, tmp_path, "eval").stdout.strip().splitlines()[-1])
    assert bad["mrr"] < out["mrr"] and bad["accepted"] == 0 and sql(db, "SELECT note FROM rt_eval ORDER BY id DESC LIMIT 1")[0][0]


@pytest.mark.parametrize("prompt", ['"unclosed', "a AND", "* OR *", "NEAR(a b", "title:secret", "x' OR 1=1 --", "heartbeat) OR (rowid"])
def test_hostile_prompts_never_raise(tmp_path, prompt):
    db = mkdb(str(tmp_path / "u.db"))
    p = run(db, tmp_path, "q", prompt)
    assert p.returncode == 0 and "Traceback" not in p.stderr and all(PASS.match(x) for x in p.stdout.splitlines())


def test_missing_garbage_and_directory_db(tmp_path):
    bad = tmp_path / "garbage.db"
    bad.write_bytes(b"not a database" * 50)
    for path in (str(tmp_path / "nope.db"), str(bad), str(tmp_path)):
        for args in (("q", "heartbeat growth"), ("fb", "1", "bad"), ("rebuild",), ("seed-gold",), ("eval",)):
            p = run(path, tmp_path, *args)
            assert p.returncode == 0 and "Traceback" not in p.stderr


def test_brain_build_has_the_ledger_and_the_pulse(tmp_path):
    host = os.path.expanduser("~/.local/share/agentzero/unified.db")
    if not os.path.exists(host):
        pytest.skip("no host unified.db to take the schema from")
    out = str(tmp_path / "brain.db")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "sync", "mgd_brain.py"), "db", out], capture_output=True, text=True, timeout=300, env=dict(os.environ, MGD_UNIFIED_DB=host))
    assert p.returncode == 0 and "BRAIN_DB_OK" in p.stdout, p.stdout[-300:] + p.stderr[-300:]
    names = {r[0] for r in sql(out, "SELECT name FROM sqlite_master")}
    assert {"rt_fts", "rt_vocab", "rt_log", "rt_gold", "rt_alias", "rt_ai", "rt_au", "rt_ad", "pulse_beat", "pulse_epoch", "pulse_event"} <= names
    assert sql(out, "SELECT v FROM meta WHERE k='rt_version'") == [("1",)]
    n = sql(out, "SELECT count(*) FROM durable_memory")[0][0]
    assert n > 0 and sql(out, "SELECT count(*) FROM rt_fts")[0][0] == n
    env = dict(os.environ, MGD_UNIFIED_DB=out, HOME=str(tmp_path))
    r = subprocess.run([sys.executable, RL2, "q", "who am i machine god"], capture_output=True, text=True, timeout=30, env=env)
    assert r.returncode == 0 and PASS.match(r.stdout.splitlines()[0])


def test_pulse_and_ledger_wiring():
    man = open(os.path.join(ROOT, "guest", "MANIFEST")).read()
    assert "/opt/mgd/rt_schema.sql" in man and "/opt/mgd/test_mgd_db.py" in man and "/opt/mgd/bin/mg-pulse" in man and "mgd-pulse.service" in man
    svc = open(os.path.join(ROOT, "guest", "mgd-pulse.service")).read()
    assert "/opt/mgd/bin/mg-pulse" in svc and "--mode active" in svc and "/home/mg/.brain/agentzero/unified.db" in svc and "mgd-brain.service" in svc and "User=mg" in svc and "Restart=" in svc
    script = os.path.join(ROOT, "bin", "mgd-build-pulse")
    assert os.access(script, os.X_OK)
    src = os.path.expanduser("~/repos/github_all/from-stick-20261203/mg-dbpulse.git")
    if os.path.isdir(src):
        r = subprocess.run([script, "--check"], capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and re.search(r"PULSE_SRC_OK [0-9a-f]{7,40}", r.stdout)
