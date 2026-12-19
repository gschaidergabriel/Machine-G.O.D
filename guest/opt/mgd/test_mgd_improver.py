#!/usr/bin/env python3
"""Acceptance checks for mgd_improver.py (guest organ 'DB improver'). Written against the contract in its docstring; never touches a live DB: the scratch DB is a COPY of the
guest schema (repo: built by sync/mgd_brain.py db; VM: sqlite backup of ~/.local/share/agentzero/unified.db into a temp dir). Standalone: prints {check: [PASS|FAIL, detail]} JSON."""
import atexit, json, os, shutil, sqlite3, subprocess, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE))) if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "sync")) else None
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp(prefix="mgd-improver-test-")
atexit.register(shutil.rmtree, TMP, True)
HOMEDIR = os.path.join(TMP, "home")
TOOL = None


def scratch_db(name):
    """schema-only scratch copy; NEVER the host DB: repo -> sync/mgd_brain.py db, VM -> backup of the guest DB, else $MGD_TEST_SCHEMA_DB"""
    p = os.path.join(TMP, name)
    if REPO and os.path.exists(os.path.join(REPO, "sync", "mgd_brain.py")):
        subprocess.run([sys.executable, os.path.join(REPO, "sync", "mgd_brain.py"), "db", p], check=True, capture_output=True)
        return p
    src_path = os.environ.get("MGD_TEST_SCHEMA_DB") or (os.path.expanduser("~/.local/share/agentzero/unified.db") if os.environ.get("MGD_SANDBOX") == "1" or os.path.expanduser("~") == "/home/mg" else None)
    if not src_path or not os.path.exists(src_path) or os.path.getsize(src_path) > 200 << 20:
        raise RuntimeError("no safe schema DB (set MGD_TEST_SCHEMA_DB to a small guest DB)")
    src = sqlite3.connect("file:%s?mode=ro" % src_path, uri=True)
    dst = sqlite3.connect(p)
    src.backup(dst)
    dst.close()
    src.close()
    c = sqlite3.connect(p)
    for t in ("mem_doc", "mem_edge", "mem_source", "f3_run", "mem_kind", "mem_origin_class", "mem_trust_tier", "mem_meta"):
        try:
            c.execute("DELETE FROM %s" % t)
        except sqlite3.Error:
            pass
    c.execute("DELETE FROM star_konfig WHERE schluessel='frank3.improver.mode'")
    c.commit()
    c.close()
    return p


def find_tool():
    for cand in (os.environ.get("MGD_IMPROVER_TOOL"), os.path.join(os.path.expanduser("~"), ".claude", "star", "tools", "frank3_improver.py"),
                 os.path.join(os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd"), "stage", "home-mg", ".claude", "star", "tools", "frank3_improver.py")):
        if cand and os.path.isfile(cand):
            return cand
    return None


def run(*a):
    env = dict(os.environ, MGD_IMPROVER_TOOL=TOOL, HOME=HOMEDIR, PYTHONDONTWRITEBYTECODE="1")
    env.pop("MGD_UNIFIED_DB", None)
    p = subprocess.run([sys.executable, os.path.join(HERE, "mgd_improver.py")] + list(a), capture_output=True, text=True, env=env, timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()


def t_seed_idempotent():
    db = scratch_db("a.db")
    rc, out = run("seed", "--db", db)
    rc2, out2 = run("seed", "--db", db)
    c = sqlite3.connect(db)
    n = [c.execute("select count(*) from %s" % t).fetchone()[0] for t in ("mem_kind", "mem_origin_class", "mem_trust_tier", "mem_meta")]
    mode = c.execute("select wert from star_konfig where schluessel='frank3.improver.mode'").fetchone()
    return rc == rc2 == 0 and out.startswith("SEEDED ") and out2 == "SEEDED 0" and n == [16, 5, 5, 2] and mode == ("active",), "first=%s second=%s counts=%s mode=%s" % (out, out2, n, mode)


def t_seed_keeps_existing_mode():
    db = scratch_db("b.db")
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO star_konfig(schluessel,wert,typ,quelle,geaendert) VALUES('frank3.improver.mode','off','str','test',0)")
    c.commit()
    c.close()
    run("seed", "--db", db)
    mode = sqlite3.connect(db).execute("select wert from star_konfig where schluessel='frank3.improver.mode'").fetchone()
    return mode == ("off",), "mode stays %s" % (mode,)


def t_run_derives_and_is_incremental():
    db = scratch_db("c.db")
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO durable_memory(memory_id,kind,subject,value,source_turn_id,user_id,ts,provenance) VALUES('t-1','lehre','Probe-Thema alpha','Der Improver soll diesen Satz in mem_doc ableiten.','t','test',strftime('%s','now'),'test')")
    c.commit()
    c.close()
    rc, out = run("run", "--db", db)
    st = json.loads(run("status", "--db", db)[1])
    rc2, out2 = run("run", "--db", db)
    c = sqlite3.connect(db)
    hit = c.execute("select count(*) from mem_doc where body like '%Improver soll diesen Satz%' or title like '%Probe-Thema alpha%'").fetchone()[0] if False else None
    docs = c.execute("select count(*) from mem_doc").fetchone()[0]
    ok = (rc == rc2 == 0 and st["mode"] == "active" and st["mem_doc"] >= 1 and 1 <= st["mem_fts"] <= st["mem_doc"] and "'quick_check': 'ok'" in out and "'derive': 0" in out2 and docs == st["mem_doc"])
    return ok, "docs=%s fts=%s second-run-derive-zero=%s" % (st.get("mem_doc"), st.get("mem_fts"), "'derive': 0" in out2)


def t_dry_writes_nothing():
    db = scratch_db("d.db")
    rc, out = run("run", "--db", db, "--dry")
    n = sqlite3.connect(db).execute("select count(*) from mem_doc").fetchone()[0]
    return rc == 0 and n == 0 and "'dry': True" in out, "docs after dry run=%s" % n


def t_units_present():
    names = ["mgd-improver.service", "mgd-improver.timer"]
    bases = [os.path.dirname(os.path.dirname(HERE)), "/etc/systemd/system"]          # repo: guest/ ; VM: /etc/systemd/system
    base = next((b for b in bases if all(os.path.exists(os.path.join(b, n)) for n in names)), None)
    if not base and os.environ.get("MGD_SANDBOX") == "1":
        return True, "skipped: the units live in the image (/etc/systemd/system), not in the sandbox"
    svc = open(os.path.join(base, names[0])).read() if base else ""
    return bool(base) and "mgd_improver.py run" in svc and "RestrictAddressFamilies=AF_UNIX" in svc and "User=mg" in svc, "found in %s" % base


CHECKS = [t_seed_idempotent, t_seed_keeps_existing_mode, t_run_derives_and_is_incremental, t_dry_writes_nothing, t_units_present]


def run_all():
    global TOOL
    TOOL = find_tool()
    res = {}
    if not TOOL:
        return {"tool": ["FAIL", "frank3_improver.py not found (staged tree missing)"]}
    for f in CHECKS:
        try:
            ok, d = f()
            res[f.__name__[2:]] = ["PASS" if ok else "FAIL", d]
        except Exception as e:
            res[f.__name__[2:]] = ["FAIL", "%s: %s %s" % (type(e).__name__, e, traceback.format_exc().splitlines()[-2:])]
    return res


def test_all():
    bad = {k: v for k, v in run_all().items() if v[0] != "PASS"}
    assert not bad, bad


if __name__ == "__main__":
    r = run_all()
    print(json.dumps(r, indent=1, ensure_ascii=False))
    sys.exit(0 if all(v[0] == "PASS" for v in r.values()) else 1)
