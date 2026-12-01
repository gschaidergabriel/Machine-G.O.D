#!/usr/bin/env python3
"""Checks for mgd_rl2.py (the guest's small retrieval for the GWT hook). Standalone (used by /api/gwt/selftest): prints {check: [PASS|FAIL, detail]} JSON."""
import json, os, sqlite3, subprocess, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def run(prompt, env_db, home):
    p = subprocess.run([sys.executable, os.path.join(HERE, "mgd_rl2.py"), "q", prompt], capture_output=True, text=True, timeout=20,
                       env=dict(os.environ, MGD_UNIFIED_DB=env_db, HOME=home))
    return p.returncode, p.stdout.splitlines()


def fixture(d):
    db = os.path.join(d, "u.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE durable_memory (memory_id TEXT, kind TEXT, subject TEXT, value TEXT)")
    c.executemany("INSERT INTO durable_memory VALUES (?,?,?,?)", [
        ("m1", "k", "database pulse", "the database pulse watches the unified database for growth and locks"),
        ("m2", "k", "banner animation", "the welcome banner animation can be paused with alt+p"),
        ("m3", "k", "leak", "api_key = sk-abcdefghijklmnopqrstuvwx must never show up in a database pulse")])
    c.commit(), c.close()
    os.makedirs(os.path.join(d, ".claude", "projects", "p", "memory"))
    open(os.path.join(d, ".claude", "projects", "p", "memory", "note.md"), "w").write("Reentry should stay cheap in tokens: one short status line.")
    return db


def test_finds_the_matching_document_in_parse_format():
    with tempfile.TemporaryDirectory() as d:
        rc, out = run("how does the database pulse watch growth", fixture(d), d)
        assert rc == 0 and len(out) == 1 and out[0].startswith("PASS #") and out[0].endswith("| [memory]") and "database pulse watches" in out[0], out


def test_note_files_are_searched_too():
    with tempfile.TemporaryDirectory() as d:
        _, out = run("keep the reentry cheap in tokens", fixture(d), d)
        assert len(out) == 1 and out[0].endswith("| [note]"), out


def test_fail_closed_one_common_word_is_no_hit_and_secrets_never_surface():
    with tempfile.TemporaryDirectory() as d:
        db = fixture(d)
        assert run("pulse", db, d)[1] == []   # one short word: nothing; a single long rare word (8+ letters, in at most 2 documents) is allowed by design
        _, out = run("api_key never show up database pulse", db, d)
        assert all("sk-abc" not in x for x in out), out


def test_missing_db_or_garbage_means_empty_output_rc_0():
    with tempfile.TemporaryDirectory() as d:
        assert run("anything at all here", os.path.join(d, "nope.db"), d) == (0, [])
        assert run("", os.path.join(d, "nope.db"), d) == (0, [])


def main():
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_"):
            continue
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
