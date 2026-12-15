"""Acceptance for the DB cutover parts (Teil 1): bin/mgd db switch, guest unit + MANIFEST, python shim + sitecustomize, systemd/settings drop-ins,
read-only mirror, WAL-aware image dump, and a full PROBE run of mgd-cutover-umschalten + -rueckweg on a tiny sandbox (no systemctl, no qemu, no live path).
Written BEFORE the scripts were debugged; existing tests untouched. Run: python3 -m pytest -q sync/test_mgd_cutover.py"""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import mgd_cutover_dropins as DI  # noqa: E402
import mgd_db_migrate as M  # noqa: E402
import mgd_dbclient as C  # noqa: E402
import mgd_dbd as D  # noqa: E402
import mgd_db_mirror as MI  # noqa: E402
from test_mgd_db_migrate import mk_host  # noqa: E402

SHIM = os.path.join(HERE, "pyshim", "python3")
HOOK = os.path.join(HERE, "pyhook")
TOKEN = "t" * 40
EXT4 = all(shutil.which(x) for x in ("fakeroot", "mke2fs", "e2fsck", "debugfs"))


def run(*a, env=None, **kw):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(list(a), capture_output=True, text=True, env=e, **kw)


# ---------------------------------------------------------------- bin/mgd switch, guest unit, manifest
def test_db_hostfwd_is_its_own_switch(tmp_path):
    home = str(tmp_path)
    base = run("bash", os.path.join(ROOT, "bin", "mgd"), "netdev", env={"MGD_HOME": home}).stdout
    assert "hostfwd=tcp:127.0.0.1:8861-:8851" in base and ":8871" not in base          # off by default
    os.makedirs(os.path.join(home, "db"))
    open(os.path.join(home, "db", "BRUECKE_AN"), "w").close()
    on = run("bash", os.path.join(ROOT, "bin", "mgd"), "netdev", env={"MGD_HOME": home}).stdout
    assert "hostfwd=tcp:127.0.0.1:8871-:8871" in on and "guestfwd=tcp:10.0.2.100:8799" in on
    assert "10.0.2.101" not in on                                                       # cameras stay a separate switch
    os.remove(os.path.join(home, "db", "BRUECKE_AN"))
    envon = run("bash", os.path.join(ROOT, "bin", "mgd"), "netdev", env={"MGD_HOME": home, "MGD_DB_NET": "1"}).stdout
    assert "127.0.0.1:8871-:8871" in envon


def test_guest_unit_manifest_and_image_links():
    man = open(os.path.join(ROOT, "guest", "MANIFEST")).read().splitlines()
    assert "opt/mgd/mgd_dbd.py\t/opt/mgd/mgd_dbd.py\t0755" in man
    assert "mgd-dbd.service\t/etc/systemd/system/mgd-dbd.service\t0644" in man
    assert os.path.isfile(os.path.join(ROOT, "guest", "mgd-dbd.service")) and os.path.isfile(os.path.join(ROOT, "guest", "opt", "mgd", "mgd_dbd.py"))
    unit = open(os.path.join(ROOT, "guest", "mgd-dbd.service")).read()
    assert "User=mg" in unit and "MGD_DBD_TOKEN_FILE=/home/mg/.secret/db.token" in unit and "mgd-brain.service" in unit
    assert "mgd-dbd" in open(os.path.join(ROOT, "image", "inject_welle.py")).read()
    assert "mgd-dbd" in open(os.path.join(ROOT, "image", "inject.py")).read()
    assert "db.token" in open(os.path.join(HERE, "mgd_sync.py")).read()


# ---------------------------------------------------------------- shim + sitecustomize
PROBE_PY = "import sys,sqlite3;print(sys.flags.isolated, getattr(sqlite3.connect,'__name__',''), 'mgd_dbclient' in sys.modules)"


def test_shim_is_transparent_without_the_variable_and_redirects_with_it(tmp_path):
    script = str(tmp_path / "p.py")
    open(script, "w").write(PROBE_PY)
    off = run(SHIM, "-I", script, env={"MGD_DB_BRIDGE_URL": ""}).stdout.split()
    assert off == ["1", "connect", "False"]                                            # plain exec: -I stays, nothing patched
    on = run(SHIM, "-I", script, env={"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1"}).stdout.split()
    assert on == ["0", "patched", "True"]                                              # -I dropped, PYTHONPATH honoured, client installed
    on2 = run(SHIM, "-S", "-E", "-u", script, "arg", env={"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1"}).stdout.split()
    assert on2 == ["0", "patched", "True"]
    assert run(SHIM, "-c", "import sys;print(sys.argv)", "x", env={"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1"}).stdout.strip() == "['-c', 'x']"
    assert run(SHIM, "-I", script, "-I", env={"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1"}).returncode == 0   # script args are not parsed


def test_children_started_with_sys_executable_and_dash_I_also_reach_the_bridge(tmp_path):
    script = str(tmp_path / "parent.py")
    open(script, "w").write("import subprocess,sys\nprint(subprocess.run([sys.executable,'-I','-c','import sqlite3;print(sqlite3.connect.__name__)'],capture_output=True,text=True).stdout.strip())\n")
    on = run(SHIM, script, env={"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1"})
    assert on.stdout.strip() == "patched", on.stderr
    off = run(sys.executable, script, env={"MGD_DB_BRIDGE_URL": ""})
    assert off.stdout.strip() == "connect"


def test_sitecustomize_does_nothing_without_the_variable_and_chains_others(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (other / "sitecustomize.py").write_text("import os;os.environ['CHAINED']='1'\n")
    r = run(sys.executable, "-c", "import os,sys;print(os.environ.get('CHAINED'), 'mgd_dbclient' in sys.modules)", env={"PYTHONPATH": HOOK + os.pathsep + str(other), "MGD_DB_BRIDGE_URL": ""})
    assert r.stdout.split() == ["1", "False"], r.stderr


# ---------------------------------------------------------------- drop-ins
def mkunits(tmp_path):
    d = tmp_path / "units"
    d.mkdir()
    (d / "uu-sync.service").write_text("[Service]\nExecStart=/usr/bin/python3 -I %h/unified_upgrade/uu.py --db %h/.local/share/agentzero/unified.db sync\n")
    (d / "retina-sichtd.service").write_text("[Service]\nExecStartPre=%h/.local/bin/mem-guard --wait 60\nExecStart=%h/.local/share/retina-venv/bin/python -u %h/vision/sichtd_lite.py\n")
    (d / "okulus.service").write_text("[Service]\nExecStart=/usr/bin/python3 -I %h/okulus/okulus.py --daemon\n")
    (d / "okulus.service.d").mkdir()
    (d / "okulus.service.d" / "x.conf").write_text("[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I %h/okulus/okulus.py --daemon --neu\n")
    (d / "shell.service").write_text("[Service]\nExecStart=/bin/bash -c true\n")
    return str(d)


def test_unit_dropins_plan_rewrite_skip_and_roundtrip(tmp_path):
    ud = mkunits(tmp_path)
    out = str(tmp_path / "plan")
    for u in ("uu-sync", "retina-sichtd", "okulus", "shell", "gibtsnicht"):
        r = DI.plan_unit(u, out, "/var/lib/entityos/data/unified.db", unitdir=ud, home="/home/x")
        if u in ("shell", "gibtsnicht"):
            assert r.startswith("SKIP"), r
    conf = open(os.path.join(out, "uu-sync.service.d", "mgd-db.conf")).read()
    assert "ExecStart=\n" in conf and "ExecStart=" + SHIM + " -I %h/unified_upgrade/uu.py" in conf
    assert 'MGD_DB_BRIDGE_URL=http://127.0.0.1:8871' in conf and "MGD_DB_BRIDGE_TOKEN_FILE=/home/x/mgd/secret/db.token" in conf
    assert "MGD_PY_REAL" not in conf and TOKEN not in conf
    venv = open(os.path.join(out, "retina-sichtd.service.d", "mgd-db.conf")).read()
    assert "MGD_PY_REAL=%h/.local/share/retina-venv/bin/python" in venv
    assert "--neu" in open(os.path.join(out, "okulus.service.d", "mgd-db.conf")).read()      # the LAST ExecStart (from a drop-in) is the one rewritten
    assert not os.path.exists(os.path.join(out, "shell.service.d"))
    dest = tmp_path / "dest"
    (dest / "okulus.service.d").mkdir(parents=True)
    (dest / "okulus.service.d" / "keep.conf").write_text("keep")
    assert DI.units_install(out, str(dest)) == 3
    assert (dest / "okulus.service.d" / "keep.conf").read_text() == "keep"
    assert DI.units_remove(["uu-sync", "okulus", "retina-sichtd"], str(dest)) == 3
    assert not (dest / "uu-sync.service.d").exists() and (dest / "okulus.service.d" / "keep.conf").exists()


def test_gate_dropin_uses_the_frozen_flag(tmp_path):
    DI.gate_install(["frank-db-wache"], "/x/FLAG", str(tmp_path))
    assert "ConditionPathExists=!/x/FLAG" in open(tmp_path / "frank-db-wache.service.d" / "mgd-db-gate.conf").read()
    assert DI.units_remove(["frank-db-wache"], str(tmp_path), "mgd-db-gate.conf") == 1


@pytest.mark.parametrize("had_path", [True, False])
def test_settings_env_add_remove_restores_the_file(tmp_path, had_path):
    p = str(tmp_path / "settings.json")
    env = {"UDB_DB_PATH": "/x"}
    if had_path:
        env["PATH"] = "/a:/b"
    orig = {"env": env, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 -I /h.py"}]}]}, "model": "m"}
    json.dump(orig, open(p, "w"), indent=2)
    os.chmod(p, 0o600)
    bak = DI.settings_add(p, "/var/lib/entityos/data/unified.db", home="/home/x")
    new = json.load(open(p))
    assert new["env"]["PATH"].startswith(os.path.dirname(SHIM) + ":") and new["env"]["MGD_DB_BRIDGE_URL"] == "http://127.0.0.1:8871"
    assert new["hooks"] == orig["hooks"] and json.load(open(bak)) == orig and (os.stat(p).st_mode & 0o777) == 0o600
    DI.settings_remove(p)
    assert json.load(open(p)) == orig


# ---------------------------------------------------------------- mirror
@pytest.fixture()
def bridge(tmp_path):
    db = str(tmp_path / "vm" / "unified.db")
    os.makedirs(os.path.dirname(db))
    c = sqlite3.connect(db)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, value TEXT)")
    c.execute("INSERT INTO durable_memory VALUES ('a','one')")
    c.commit()
    c.close()
    tf = tmp_path / "db.token"
    tf.write_text(TOKEN)
    os.chmod(tf, 0o600)
    s = D.serve(db, TOKEN, "127.0.0.1", 0, session_ttl=1.0)
    yield dict(url="http://127.0.0.1:%d" % s.server_address[1], tf=str(tf), db=db, tmp=tmp_path)
    s.shutdown()
    s.server_close()


def test_mirror_is_readonly_rollback_mode_atomic_and_refuses_live(bridge):
    t = str(bridge["tmp"] / "mir" / "unified.db")
    r = MI.mirror(t, url=bridge["url"], token_file=bridge["tf"], backup_dir=str(bridge["tmp"] / "bk"))
    assert os.stat(t).st_mode & 0o777 == 0o444 and r["bytes"] == os.path.getsize(t)
    c = sqlite3.connect("file:%s?mode=ro" % t, uri=True)
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete" and c.execute("SELECT value FROM durable_memory").fetchall() == [("one",)]
    c.close()
    ino1 = os.stat(t).st_ino
    c = sqlite3.connect(bridge["db"])
    c.execute("INSERT INTO durable_memory VALUES ('b','two')")
    c.commit()
    c.close()
    MI.mirror(t, url=bridge["url"], token_file=bridge["tf"], backup_dir=str(bridge["tmp"] / "bk"))
    assert os.stat(t).st_ino != ino1                                                  # replaced, not modified in place
    assert sqlite3.connect("file:%s?mode=ro" % t, uri=True).execute("SELECT count(*) FROM durable_memory").fetchone() == (2,)
    bk = os.listdir(bridge["tmp"] / "bk")
    assert len(bk) == 1 and bk[0].startswith("unified-")                              # one backup per day, never overwritten
    assert sqlite3.connect("file:%s?mode=ro" % (bridge["tmp"] / "bk" / bk[0]), uri=True).execute("SELECT count(*) FROM durable_memory").fetchone() == (1,)
    assert not [f for f in os.listdir(os.path.dirname(t)) if f.startswith(".mirror-")]  # no temp dir left
    with pytest.raises(SystemExit):
        MI.mirror("/var/lib/entityos/data/unified.db", url=bridge["url"], token_file=bridge["tf"])
    os.environ["MGD_MIRROR_ALLOW_LIVE"] = "1"
    os.environ["MGD_MIRROR_FROZEN_FLAG"] = str(bridge["tmp"] / "no-such-frozen-flag")      # independent of the real flag ~/mgd/db/HOST_DB_STILLGELEGT (exists after the 11.12. cutover)
    try:
        with pytest.raises(SystemExit) as e:                                              # allowed by env but the host DB is not frozen: still refused
            MI.mirror("/var/lib/entityos/data/unified.db", url=bridge["url"], token_file=bridge["tf"])
        assert "not frozen" in str(e.value)
    finally:
        del os.environ["MGD_MIRROR_ALLOW_LIVE"]
        del os.environ["MGD_MIRROR_FROZEN_FLAG"]
    unit = open(os.path.join(HERE, "systemd", "mgd-db-mirror.service")).read()
    assert "ConditionPathExists=%h/mgd/db/HOST_DB_STILLGELEGT" in unit and "--target /var/lib/entityos/data/unified.db" in unit


def test_mirror_keeps_the_old_file_when_the_bridge_is_down_or_a_wal_sidecar_is_not_empty(bridge):
    t = str(bridge["tmp"] / "mir" / "unified.db")
    MI.mirror(t, url=bridge["url"], token_file=bridge["tf"])
    before = open(t, "rb").read()
    assert MI.main(["--target", t, "--url", "http://127.0.0.1:1", "--token-file", bridge["tf"]]) == 1
    assert open(t, "rb").read() == before
    open(t + "-wal", "wb").write(b"x" * 10)
    with pytest.raises(SystemExit):
        MI.mirror(t, url=bridge["url"], token_file=bridge["tf"])
    assert open(t, "rb").read() == before


# ---------------------------------------------------------------- dump with WAL
@pytest.mark.skipif(not EXT4, reason="ext4 tools missing")
def test_dump_with_wal_recovers_rows_that_only_live_in_the_wal(tmp_path):
    tree = tmp_path / "tree" / "agentzero"
    tree.mkdir(parents=True)
    db = str(tree / "unified.db")
    c = sqlite3.connect(db)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA wal_autocheckpoint=0")
    c.execute("CREATE TABLE t (a TEXT)")
    c.execute("INSERT INTO t VALUES ('base')")
    c.commit()
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute("INSERT INTO t VALUES ('only-in-wal')")
    c.commit()
    img = str(tmp_path / "g.img")
    assert os.path.getsize(db + "-wal") > 0                                                # image is built while the connection is open: the row is only in the WAL
    subprocess.run(["fakeroot", "mke2fs", "-q", "-t", "ext4", "-d", str(tmp_path / "tree"), img, "16M"], check=True, capture_output=True)
    c.close()
    plain = str(tmp_path / "plain.db")
    M.dump_from_image(img, "/agentzero/unified.db", plain)
    assert sqlite3.connect(plain).execute("SELECT count(*) FROM t").fetchone() == (1,)          # without the WAL the committed row is missing
    full = str(tmp_path / "full.db")
    M.dump_from_image(img, "/agentzero/unified.db", full, with_wal=True)
    assert not os.path.exists(full + "-wal") and not os.path.exists(full + "-shm")           # folded in and sidecars removed
    c = sqlite3.connect(full)
    assert c.execute("SELECT a FROM t ORDER BY a").fetchall() == [("base",), ("only-in-wal",)]
    c.close()


# ---------------------------------------------------------------- full PROBE of umschalten + rueckweg on a tiny sandbox
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture()
def sandbox(tmp_path):
    sb = tmp_path / "sb"
    for d in ("host", "backups", "mgd/secret", "mgd/db", "userunits", "claude"):
        (sb / d).mkdir(parents=True)
    live = mk_host(str(sb / "host" / "unified.db"))
    live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    live.close()
    os.chmod(sb / "host" / "unified.db", 0o600)
    guest = tmp_path / "gtree" / "agentzero"
    guest.mkdir(parents=True)
    g = sqlite3.connect(str(guest / "unified.db"))
    g.execute("CREATE TABLE guest_only_t (a TEXT PRIMARY KEY, b TEXT)")
    g.execute("INSERT INTO guest_only_t VALUES ('x','y')")
    g.commit()
    g.close()
    M.build_image(str(guest / "unified.db"), str(sb / "mgd" / "brain.img"), size_bytes=64 << 20)
    (sb / "mgd" / "secret" / "db.token").write_text(TOKEN)
    os.chmod(sb / "mgd" / "secret" / "db.token", 0o600)
    json.dump({"env": {"X": "1"}}, open(sb / "claude" / "settings.json", "w"))
    return str(sb)


def env_for():
    return {"MGD_CUTOVER_IMG_SIZE": "64M", "MGD_CUTOVER_MIN_GIB": "1", "MGD_DB_PORT": str(free_port()), "MGD_CUTOVER_GROW_TABLE": "durable_memory"}


@pytest.mark.skipif(not EXT4, reason="ext4 tools missing")
def test_probe_umschalten_then_rueckweg_a_and_b(sandbox):
    e = env_for()
    live = os.path.join(sandbox, "host", "unified.db")
    src_sha = M.sha256_file(live)
    r = run(os.path.join(HERE, "mgd-cutover-umschalten"), "--probe", sandbox, env=e)
    assert r.returncode == 0 and "UMSCHALTEN_OK" in r.stdout, r.stderr[-3000:]
    state = [ln.split("=", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("STATE=")][0]
    assert os.stat(live).st_mode & 0o777 == 0o444                                        # mirror (VM copy) replaced the frozen file
    c = sqlite3.connect("file:%s?mode=ro" % live, uri=True)
    assert c.execute("SELECT count(*) FROM guest_only_t").fetchone() == (1,)               # guest rows were carried into the VM DB and its mirror
    assert c.execute("SELECT count(*) FROM rt_fts").fetchone()[0] >= 0
    c.close()
    ts = [ln.split("=", 1)[1] for ln in open(state) if ln.startswith("TS=")][0].strip()
    bak = os.path.join(sandbox, "backups", "unified.db.vor-cutover-" + ts)
    assert M.sha256_file(bak) != "" and os.path.isfile(os.path.join(sandbox, "backups", "brain.img.vor-cutover-" + ts))
    assert os.path.isfile(os.path.join(sandbox, "mgd", "brain.img.vor-umzug-" + ts))      # old image kept
    assert os.path.exists(os.path.join(sandbox, "mgd", "db", "BRUECKE_AN")) and os.path.exists(os.path.join(sandbox, "mgd", "db", "HOST_DB_STILLGELEGT"))
    calls = open(os.path.join(sandbox, "systemctl.calls")).read()
    assert "stop frank-db-wache.timer" in calls and "daemon-reload" in calls
    assert not any(n in calls for n in ("entityos", "frank-grid-standby", "gespraechsmodus"))   # Regel 8
    # A without --ja only compares
    ra = run(os.path.join(HERE, "mgd-cutover-rueckweg"), "--state", state, "A", env=e)
    assert ra.returncode == 0 and "RUECKWEG_OK" not in ra.stdout and os.stat(live).st_mode & 0o777 == 0o444
    # B first (keeps VM data): the bridge of the probe VM is gone after A/B, so run B with the VM up = right after umschalten
    rb = run(os.path.join(HERE, "mgd-cutover-rueckweg"), "--state", state, "B", "--ja", env=e)
    assert rb.returncode == 0 and "RUECKWEG_OK" in rb.stdout, rb.stderr[-3000:]
    assert os.stat(live).st_mode & 0o777 == 0o600 and not os.path.exists(os.path.join(sandbox, "mgd", "db", "HOST_DB_STILLGELEGT"))
    c = sqlite3.connect(live)
    assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",) and c.execute("SELECT count(*) FROM guest_only_t").fetchone() == (1,)
    c.close()
    assert os.path.isfile(live + ".nach-cutover-" + ts)                                   # replaced file kept, nothing deleted
    ra = run(os.path.join(HERE, "mgd-cutover-rueckweg"), "--state", state, "A", "--ja", env=e)
    assert ra.returncode == 0 and "RUECKWEG_OK" in ra.stdout, ra.stderr[-3000:]
    a, b = sqlite3.connect(live), sqlite3.connect("file:%s?mode=ro" % bak, uri=True)       # same CONTENT (the copy is switched to WAL mode, so the bytes differ in the header)
    names = lambda c: sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%\\_%' ESCAPE '\\'"))
    assert names(a) == names(b) and "guest_only_t" not in names(a)                          # host state as frozen, VM-only tables gone
    assert a.execute("SELECT * FROM durable_memory ORDER BY 1").fetchall() == b.execute("SELECT * FROM durable_memory ORDER BY 1").fetchall()
    assert a.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    a.close()
    b.close()
    assert json.load(open(os.path.join(sandbox, "claude", "settings.json"))) == {"env": {"X": "1"}}


@pytest.mark.skipif(not EXT4, reason="ext4 tools missing")
def test_probe_failure_before_the_swap_restores_the_start_state(sandbox):
    e = env_for()
    os.chmod(os.path.join(sandbox, "backups"), 0o555)                                      # the safety copy cannot be written: fails AFTER the freeze, before the swap
    live = os.path.join(sandbox, "host", "unified.db")
    before = M.sha256_file(live)
    brain_before = M.sha256_file(os.path.join(sandbox, "mgd", "brain.img"))
    r = run(os.path.join(HERE, "mgd-cutover-umschalten"), "--probe", sandbox, env=e)
    assert r.returncode != 0 and "Ausgangszustand wiederhergestellt" in r.stderr, r.stderr[-2000:]
    assert os.stat(live).st_mode & 0o777 == 0o600 and M.sha256_file(live) == before
    assert M.sha256_file(os.path.join(sandbox, "mgd", "brain.img")) == brain_before       # never swapped
    assert not os.path.exists(os.path.join(sandbox, "mgd", "db", "HOST_DB_STILLGELEGT"))
    assert "start uu-sync.timer" in open(os.path.join(sandbox, "systemctl.calls")).read()      # everything that was stopped is started again
    os.chmod(os.path.join(sandbox, "backups"), 0o755)


def test_umschalten_real_needs_the_approval_file_and_refuses_without_flags(tmp_path):
    r = run(os.path.join(HERE, "mgd-cutover-umschalten"), env={"HOME": str(tmp_path)})
    assert r.returncode == 2
    r = run(os.path.join(HERE, "mgd-cutover-umschalten"), "--echt", env={"HOME": str(tmp_path)})
    assert r.returncode != 0 and "keine Freigabe" in r.stderr
    for s in ("mgd-cutover-lib.sh", "mgd-cutover-umschalten", "mgd-cutover-vorbereiten", "mgd-cutover-rueckweg"):
        assert run("bash", "-n", os.path.join(HERE, s)).returncode == 0


def test_client_cli_exec_commits_one_write_statement(bridge):
    e = {"MGD_DB_BRIDGE_URL": bridge["url"], "MGD_DB_BRIDGE_TOKEN_FILE": bridge["tf"], "MGD_DB_SPOOL_DIR": str(bridge["tmp"] / "spool")}
    r = run(sys.executable, os.path.join(HERE, "mgd_dbclient.py"), "exec", "UPDATE durable_memory SET value='changed' WHERE memory_id='a'", env=e)
    assert r.returncode == 0 and "rowcount=1" in r.stdout, r.stderr
    assert sqlite3.connect(bridge["db"]).execute("SELECT value FROM durable_memory WHERE memory_id='a'").fetchone() == ("changed",)


def test_carry_of_a_keyless_table_uses_the_whole_row_as_key(tmp_path):
    host = str(tmp_path / "host.db")
    c = sqlite3.connect(host)
    c.execute("CREATE TABLE durable_memory (memory_id TEXT PRIMARY KEY, kind TEXT, subject TEXT, value TEXT, source_turn_id TEXT, user_id TEXT, ts REAL, provenance TEXT)")
    c.execute("CREATE TABLE f3_strain_state(ts REAL NOT NULL, discomfort REAL NOT NULL, n_open INTEGER NOT NULL)")
    c.executemany("INSERT INTO f3_strain_state VALUES (?,?,?)", [(1.0, 0.0, 0), (2.0, 0.5, 3)])
    c.commit()
    c.close()
    guest = str(tmp_path / "guest.db")
    g = sqlite3.connect(guest)
    g.execute("CREATE TABLE f3_strain_state(ts REAL NOT NULL, discomfort REAL NOT NULL, n_open INTEGER NOT NULL)")
    g.executemany("INSERT INTO f3_strain_state VALUES (?,?,?)", [(2.0, 0.5, 3), (9.0, 0.0, 0), (10.0, 0.1, 1)])    # first row identical to a host row
    g.commit()
    g.close()
    out = str(tmp_path / "out" / "unified.db")
    m = M.migrate(host, out, work=str(tmp_path / "work"), carry=guest)
    assert m["ok"] and m["carry_skipped"] == {}
    r = sqlite3.connect(out).execute("SELECT ts FROM f3_strain_state ORDER BY ts").fetchall()
    assert r == [(1.0,), (2.0,), (9.0,), (10.0,)]                                       # 2 new guest rows, the identical one not doubled
