#!/usr/bin/env python3
"""Acceptance checks for mgd_sessions.py. Standalone: prints {check: [PASS|FAIL, detail]}, then SESSIONS_CHECK_OK if all pass."""
import json
import os
import sys
import tempfile
import traceback
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_sessions as S


def test_slug_and_empty():
    # API slug examples
    assert S.slug("/home/mg/workspace") == "-home-mg-workspace"
    assert S.slug("/a/b.c_d") == "-a-b-c-d"
    assert S.slug("simple") == "simple"
    assert S.slug("with spaces") == "with-spaces"
    assert S.slug("UPPER") == "UPPER"
    assert S.slug("123") == "123"
    assert S.slug("") == ""

    # Rule 9: missing transcript directory gives []
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        os.makedirs(proj)
        s = S.Sessions(reg, proj, "/home/user/project", now=lambda: 1000.0)
        assert s.list() == []


def test_list_reads_titles_newest_first():
    # Rules 1, 2: three transcripts with mtimes 500/700/600
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        # Transcript 1: id=aaa1, mtime=500, two title lines (last wins)
        t1 = os.path.join(slug_dir, "aaa1.jsonl")
        with open(t1, "w") as f:
            f.write('{"type":"custom-title","customTitle":"First Title","sessionId":"aaa1"}\n')
            f.write('{"type":"custom-title","customTitle":"Last Title","sessionId":"aaa1"}\n')
        os.utime(t1, (500, 500))

        # Transcript 2: id=bbb1, mtime=700, 100-char user text as block list
        t2 = os.path.join(slug_dir, "bbb1.jsonl")
        long_text = "x" * 100
        with open(t2, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": long_text}]}}) + "\n")
        os.utime(t2, (700, 700))

        # Transcript 3: id=ccc1, mtime=600, no title or user line
        t3 = os.path.join(slug_dir, "ccc1.jsonl")
        with open(t3, "w") as f:
            f.write('{"type":"assistant","message":{"content":"hello"}}\n')
        os.utime(t3, (600, 600))

        # Invalid files: --evil.jsonl and notes.txt
        with open(os.path.join(slug_dir, "--evil.jsonl"), "w") as f:
            f.write('{"type":"user","message":{"content":"evil"}}\n')
        with open(os.path.join(slug_dir, "notes.txt"), "w") as f:
            f.write("notes\n")

        s = S.Sessions(reg, proj, cwd, now=lambda: 1000.0)
        lst = s.list()

        # Should have 3 entries, newest first by updated (mtime)
        assert len(lst) == 3, lst
        # Order: bbb1 (700), ccc1 (600), aaa1 (500)
        assert lst[0]["id"] == "bbb1" and lst[0]["updated"] == 700.0, lst[0]
        assert lst[1]["id"] == "ccc1" and lst[1]["updated"] == 600.0, lst[1]
        assert lst[2]["id"] == "aaa1" and lst[2]["updated"] == 500.0, lst[2]

        # Names: bbb1 = first 60 chars of long_text, ccc1 = "Session ccc1", aaa1 = "Last Title"
        assert lst[0]["name"] == "x" * 60, lst[0]["name"]
        assert lst[1]["name"] == "Session ccc1", lst[1]["name"]
        assert lst[2]["name"] == "Last Title", lst[2]["name"]

        # Keys should be the ids
        assert lst[0]["key"] == "bbb1"
        assert lst[1]["key"] == "ccc1"
        assert lst[2]["key"] == "aaa1"

        # All pending=False
        for e in lst:
            assert e["pending"] is False, e

        # argv on unregistered transcript id returns --resume
        assert s.argv("aaa1") == ["--resume", "aaa1"]
        assert s.argv("bbb1") == ["--resume", "bbb1"]
        assert s.argv("ccc1") == ["--resume", "ccc1"]

        # plain list() did not create registry file
        assert not os.path.exists(reg)

    # Large transcript (>200 KiB) with umlauts in middle and last line custom-title "Büro Übung"
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        big_t = os.path.join(slug_dir, "big123.jsonl")
        # Build a file > 200 KiB: filler lines with umlauts, then last line with custom-title
        filler_line = '{"type":"user","message":{"content":"Müller Straße Büro Übung ÄÖÜ äöüß\n"}}\n'
        # Each line ~50 bytes, need ~4000 lines for >200KB
        with open(big_t, "w") as f:
            for _ in range(4500):
                f.write(filler_line)
            # Last line: custom-title with the target name
            f.write('{"type":"custom-title","customTitle":"Büro Übung","sessionId":"big123"}\n')
        os.utime(big_t, (1000, 1000))

        s = S.Sessions(reg, proj, cwd, now=lambda: 2000.0)
        lst = s.list()
        assert len(lst) == 1
        assert lst[0]["id"] == "big123"
        assert lst[0]["name"] == "Büro Übung"


def test_create_validates_and_persists():
    # Rule 3: validate name
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        os.makedirs(proj)
        s = S.Sessions(reg, proj, cwd, now=lambda: 1000.0)

        # Invalid names
        for bad in ["", "   ", "a" * 81, "a\nb", "-rf", None, 7]:
            try:
                s.create(bad)
                assert False, f"should have raised for {bad!r}"
            except ValueError:
                pass

        # Valid create
        entry = s.create("  My Session  ")
        assert entry["name"] == "My Session"
        assert entry["id"] is None
        assert entry["pending"] is True
        assert entry["updated"] == 1000.0
        assert len(entry["key"]) == 32  # uuid4().hex

        # Rule 4, 5: second instance lists the entry
        s2 = S.Sessions(reg, proj, cwd, now=lambda: 1000.0)
        lst = s2.list()
        assert len(lst) == 1
        assert lst[0]["key"] == entry["key"]
        assert lst[0]["name"] == "My Session"
        assert lst[0]["id"] is None
        assert lst[0]["pending"] is True
        assert lst[0]["updated"] == 1000.0


def test_new_session_binds_to_its_transcript():
    # Rule 6: binding logic
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        # Older transcript with same title (mtime 900) - must NOT bind
        old_t = os.path.join(slug_dir, "old123.jsonl")
        with open(old_t, "w") as f:
            f.write('{"type":"custom-title","customTitle":"My Session","sessionId":"old123"}\n')
        os.utime(old_t, (900, 900))

        # Clock at 1000 for create + argv
        clock = {"t": 1000.0}
        def now():
            return clock["t"]

        s = S.Sessions(reg, proj, cwd, now=now)
        entry = s.create("My Session")
        argv = s.argv(entry["key"])  # This sets opened_at = 1000

        assert argv == ["--name", "My Session"]
        assert entry["id"] is None

        # Now new transcript appears with mtime 1008 (within 5 seconds of opened_at)
        clock["t"] = 1008.0
        new_t = os.path.join(slug_dir, "new456.jsonl")
        with open(new_t, "w") as f:
            f.write('{"type":"custom-title","customTitle":"My Session","sessionId":"new456"}\n')
        os.utime(new_t, (1008, 1008))

        # list() should trigger binding
        lst = s.list()
        assert len(lst) == 2, lst

        # First entry should be the registry key with new id
        assert lst[0]["key"] == entry["key"]
        assert lst[0]["id"] == "new456"
        assert lst[0]["name"] == "My Session"
        assert lst[0]["pending"] is False
        assert lst[0]["updated"] == 1008.0

        # Second entry should be the old transcript
        assert lst[1]["key"] == "old123"
        assert lst[1]["id"] == "old123"
        assert lst[1]["name"] == "My Session"
        assert lst[1]["pending"] is False
        assert lst[1]["updated"] == 900.0

        # argv now gives --resume
        argv = s.argv(entry["key"])
        assert argv == ["--resume", "new456"]

    # Second scenario: binding happens through argv() alone (without list())
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        clock = {"t": 1000.0}
        def now():
            return clock["t"]

        s = S.Sessions(reg, proj, cwd, now=now)
        entry = s.create("Another Session")
        argv = s.argv(entry["key"])  # opened_at = 1000
        assert argv == ["--name", "Another Session"]

        # Now new transcript appears with mtime 1008 (within 5 seconds of opened_at)
        clock["t"] = 1008.0
        new_t = os.path.join(slug_dir, "bound789.jsonl")
        with open(new_t, "w") as f:
            f.write('{"type":"custom-title","customTitle":"Another Session","sessionId":"bound789"}\n')
        os.utime(new_t, (1008, 1008))

        # Call argv again WITHOUT list() - should trigger binding
        argv = s.argv(entry["key"])
        assert argv == ["--resume", "bound789"], argv

        # Verify registry has the binding
        with open(reg, "r") as f:
            data = json.load(f)
        assert data["entries"][0]["id"] == "bound789"


def test_rename_existing_and_pending():
    # Rules 7, 8
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        # Create a transcript
        t1 = os.path.join(slug_dir, "abc123.jsonl")
        with open(t1, "w") as f:
            f.write('{"type":"custom-title","customTitle":"Old Name","sessionId":"abc123"}\n')
        os.utime(t1, (500, 500))

        clock = {"t": 1000.0}
        def now():
            return clock["t"]

        s = S.Sessions(reg, proj, cwd, now=now)

        # Rename by transcript id (creates registry entry)
        entry = s.rename("abc123", "New Name")
        assert entry["key"] == "abc123"
        assert entry["id"] == "abc123"
        assert entry["name"] == "New Name"
        assert entry["pending"] is False
        # list() rows have NO rename key (keys are exactly key, id, name, updated, pending)
        assert set(entry.keys()) == {"key", "id", "name", "updated", "pending"}

        # argv should include --name for pending rename
        argv = s.argv("abc123")
        assert argv == ["--resume", "abc123", "--name", "New Name"]

        # Rename registry entry without id (pending)
        pending_entry = s.create("Pending Session")
        renamed = s.rename(pending_entry["key"], "Renamed Pending")
        assert renamed["name"] == "Renamed Pending"
        assert renamed["id"] is None
        assert renamed["pending"] is True
        assert set(renamed.keys()) == {"key", "id", "name", "updated", "pending"}

        # argv for pending entry
        argv = s.argv(pending_entry["key"])
        assert argv == ["--name", "Renamed Pending"]

        # Rename cleared once transcript carries the new title
        clock["t"] = 2000.0
        with open(t1, "w") as f:
            f.write('{"type":"custom-title","customTitle":"New Name","sessionId":"abc123"}\n')
        os.utime(t1, (2000, 2000))

        lst = s.list()
        # Find the abc123 entry
        e = next(x for x in lst if x["id"] == "abc123")
        assert e["name"] == "New Name"
        assert set(e.keys()) == {"key", "id", "name", "updated", "pending"}

        # argv now without --name
        argv = s.argv("abc123")
        assert argv == ["--resume", "abc123"]

        # KeyError for unknown key
        try:
            s.rename("nope", "x")
            assert False
        except KeyError:
            pass

        # KeyError for --evil (invalid transcript id)
        try:
            s.rename("--evil", "x")
            assert False
        except KeyError:
            pass

        # ValueError for name starting with "-"
        try:
            s.rename("abc123", "-x")
            assert False
        except ValueError:
            pass

    # With TWO transcripts (the other one newer), rename(old_id, "X") returns the row with key == old_id (not the newest row)
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        slug_dir = os.path.join(proj, S.slug(cwd))
        os.makedirs(slug_dir)

        # Create two transcripts, one newer
        t_old = os.path.join(slug_dir, "old456.jsonl")
        with open(t_old, "w") as f:
            f.write('{"type":"custom-title","customTitle":"Old Title","sessionId":"old456"}\n')
        os.utime(t_old, (500, 500))

        t_new = os.path.join(slug_dir, "new789.jsonl")
        with open(t_new, "w") as f:
            f.write('{"type":"custom-title","customTitle":"Newer Title","sessionId":"new789"}\n')
        os.utime(t_new, (1000, 1000))

        s = S.Sessions(reg, proj, cwd, now=lambda: 2000.0)

        # Rename the OLD transcript by its id
        renamed = s.rename("old456", "Renamed Old")
        # Should return the entry with key == "old456", not the newest (new789)
        assert renamed["key"] == "old456"
        assert renamed["id"] == "old456"
        assert renamed["name"] == "Renamed Old"


def test_corrupt_registry_is_survived():
    # Rule 4: corrupt registry file counts as empty
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        os.makedirs(proj)

        # Write corrupt JSON
        with open(reg, "w") as f:
            f.write("{not json")

        s = S.Sessions(reg, proj, cwd, now=lambda: 1000.0)
        lst = s.list()
        assert lst == []

        # Create should work and replace corrupt file
        entry = s.create("Test")
        assert entry["name"] == "Test"

        # Verify registry is now valid JSON
        with open(reg, "r") as f:
            data = json.load(f)
        assert data["v"] == 1
        assert len(data["entries"]) == 1


def test_handle_routes():
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        os.makedirs(proj)
        clock = {"t": 1000.0}
        def now():
            return clock["t"]
        s = S.Sessions(reg, proj, cwd, now=now)

        # GET list empty
        code, body = S.handle(s, "GET", "/api/sessions", None)
        assert code == 200
        assert body == {"sessions": []}

        # POST create "Alpha"
        code, body = S.handle(s, "POST", "/api/sessions", {"name": "Alpha"})
        assert code == 200
        assert body["session"]["name"] == "Alpha"
        assert body["session"]["pending"] is True
        alpha_key = body["session"]["key"]

        # create "-x" -> 400
        code, body = S.handle(s, "POST", "/api/sessions", {"name": "-x"})
        assert code == 400
        assert "error" in body

        # rename unknown key -> 404
        code, body = S.handle(s, "POST", "/api/sessions/rename", {"key": "nope", "name": "X"})
        assert code == 404

        # rename the created key to "Beta" -> 200
        code, body = S.handle(s, "POST", "/api/sessions/rename", {"key": alpha_key, "name": "Beta"})
        assert code == 200
        assert body["session"]["name"] == "Beta"

        # body None and body [] -> 400
        code, body = S.handle(s, "POST", "/api/sessions", None)
        assert code == 400
        code, body = S.handle(s, "POST", "/api/sessions", [])
        assert code == 400

        # DELETE -> 404
        code, body = S.handle(s, "DELETE", "/api/sessions", {})
        assert code == 404


def test_safe_argv_never_raises():
    with tempfile.TemporaryDirectory() as tmp:
        reg = os.path.join(tmp, "registry.json")
        proj = os.path.join(tmp, "projects")
        cwd = "/home/mg/workspace"
        os.makedirs(proj)
        s = S.Sessions(reg, proj, cwd, now=lambda: 1000.0)

        assert S.safe_argv(s, "") == []
        assert S.safe_argv(s, None) == []
        assert S.safe_argv(s, 7) == []
        assert S.safe_argv(s, "nope") == []
        assert S.safe_argv(s, "--evil") == []

        entry = s.create("Test Session")
        argv = S.safe_argv(s, entry["key"])
        assert argv == ["--name", "Test Session"]


def test_inject_places_ui():
    page = '<html><head><title>x</title></head><body><div id="bar"><button id="sb"></button></div></body></html>'
    result = S.inject(page)
    assert 'id="ssp"' in result
    # style before </head>
    style_pos = result.find('<style>')
    head_end = result.find('</head>')
    assert style_pos != -1 and style_pos < head_end
    # script before </body>
    script_pos = result.find('<script>')
    body_end = result.rfind('</body>')
    assert script_pos != -1 and script_pos < body_end

    assert S.inject("plain") == "plain"

    assert "innerHTML" not in S.UI_JS
    assert "mgd.session" in S.UI_JS
    assert "/api/sessions/rename" in S.UI_JS

    # Node syntax check if node available
    import shutil
    import subprocess
    if shutil.which("node"):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".js", delete=False) as f:
            f.write(S.UI_JS)
            js_path = f.name
        try:
            rc = subprocess.run(["node", "--check", js_path], capture_output=True).returncode
            assert rc == 0, f"node --check failed: {subprocess.run(['node','--check',js_path],capture_output=True).stderr.decode()}"
        finally:
            os.unlink(js_path)


def main():
    res = {}
    rc = 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-500:]]
    print(json.dumps(res))
    if rc == 0:
        print("SESSIONS_CHECK_OK")
    return rc


if __name__ == "__main__":
    sys.exit(main())