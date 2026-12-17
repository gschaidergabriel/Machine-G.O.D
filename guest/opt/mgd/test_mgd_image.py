import base64, json, os, stat, sys, tempfile, time
sys.path.insert(0, os.path.dirname(__file__))
import mgd_imagehost as H
import mgd_image as G
import mgd_media as M

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def fake_bild(td, rc=0, extra=""):
    p = os.path.join(td, "bild")
    open(p, "w").write("""#!/bin/sh
case "$1" in
 upload) echo '{"name":"src1"}';;
 generate|edit) %s
   if [ %d -ne 0 ]; then echo "$*" >&2; echo "ChatGPT says: please log in" ; exit %d; fi
   printf '\\211PNG\\r\\n\\032\\n0000000000000000' > %s/out.png; echo '{"path":"%s/out.png"}' ; echo "$@" > %s/argv.txt;;
esac
""" % (extra, rc, rc, td, td, td))
    os.chmod(p, 0o755)
    return p


def wait(jid, t=10):
    for _ in range(t * 20):
        c, r = H.job(jid)
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("job stuck")


def test_regions_args_clamps_and_limits():
    rs = [{"x": 95, "y": -5, "w": 20, "h": 10}] + [{"x": 1, "y": 1, "w": 5, "h": 5}] * 9 + [{"x": "a"}]
    a = H.regions_args(rs, "fix it")
    assert len(a) == 12 and a[0] == "--region" and a[1].startswith("95.0%,0.0%,5.0%,10.0%:fix it")


def test_generate_ok_audited_and_single_job(monkeypatch=None):
    with tempfile.TemporaryDirectory() as td:
        os.environ["MGD_IMAGE_BILD"] = fake_bild(td, extra="sleep 0.4")
        log = []
        c, r = H.start("generate", {"prompt": "a red skull"}, lambda **kw: log.append(kw))
        assert c == 200
        c2, r2 = H.start("generate", {"prompt": "second"}, None)
        assert c2 == 429 and r2["code"] == "busy"        # no queue, no batching
        res = wait(r["job"])
        assert res["status"] == "done" and base64.b64decode(res["image_b64"]).startswith(b"\x89PNG")
        assert "path" not in res and [k["outcome"] for k in log] == ["start", "done"]
        assert all(k.get("prompt", "") != "a red skull extra" for k in log)


def test_exit_codes_become_text():
    with tempfile.TemporaryDirectory() as td:
        for rc, frag in ((2, "did not return an image"), (3, "Timed out"), (1, "log in")):
            os.environ["MGD_IMAGE_BILD"] = fake_bild(td, rc=rc)
            c, r = H.start("generate", {"prompt": "x"}, None)
            res = wait(r["job"])
            assert res["status"] == "error" and frag in res["error"], (rc, res)


def test_not_installed_is_honest():
    os.environ["MGD_IMAGE_BILD"] = "/nonexistent/none"
    os.environ["PATH"] = "/usr/bin"
    c, r = H.start("generate", {"prompt": "x"}, None)
    assert c in (200, 503)
    if c == 200:
        assert "not installed" in wait(r["job"])["error"]


def test_edit_passes_regions_and_general():
    with tempfile.TemporaryDirectory() as td:
        os.environ["MGD_IMAGE_BILD"] = fake_bild(td)
        body = {"image_b64": base64.b64encode(PNG).decode(), "instruction": "remove red", "regions": [{"x": 10, "y": 20, "w": 30, "h": 40}]}
        c, r = H.start("edit", body, None)
        assert c == 200 and wait(r["job"])["status"] == "done"
        argv = open(os.path.join(td, "argv.txt")).read()
        assert "--region 10.0%,20.0%,30.0%,40.0%:remove red" in argv and "--json" in argv


def test_edit_rejects_bad_image():
    assert H.start("edit", {"instruction": "x", "image_b64": base64.b64encode(b"GIF89a").decode()}, None)[0] == 400
    assert H.start("edit", {"instruction": "", "image_b64": ""}, None)[0] == 400


def test_guest_poll_stores_once_and_records_version():
    with tempfile.TemporaryDirectory() as td:
        M.INBOX_DIR = td; M.INDEX_FILE = os.path.join(td, "index.jsonl"); M._WATCHED_CACHE_FILE = os.path.join(td, ".w.json")
        G.STUDIO_DIR = os.path.join(td, "studio")
        calls = []

        def fake(method, path, body=None, timeout=20):
            calls.append(path)
            if method == "POST":
                return 200, {"job": "j1794000000abcd"}
            return 200, {"status": "done", "kind": "generate", "secs": 41.0, "image_b64": base64.b64encode(PNG).decode(), "name": "o.png"}
        G.bridge = fake
        c, r = G.start("generate", {"prompt": "skull", "project": "p1"})
        assert c == 200 and r["eta"] == 70
        c, a = G.poll(r["job"]); c, b = G.poll(r["job"])
        assert a["status"] == "done" and a["media"] == b["media"] and len(M.list_media()) == 1
        assert len(G.project("p1")["versions"]) == 1 and calls.count("/image/job?id=" + r["job"]) == 1
        for _ in range(2):
            G._record_duration("generate", 50)
        assert G.eta("generate") == 50    # median of 41, 50, 50


def test_guest_errors_are_text_and_not_retried():
    n = []
    G.bridge = lambda *a, **k: (n.append(1), (502, {"error": "bridge down"}))[1]
    c, r = G.start("generate", {"prompt": "x"})
    assert c == 502 and "bridge down" in r["error"] and len(n) == 1


def test_upload_any_file_and_traversal():
    with tempfile.TemporaryDirectory() as td:
        M.INBOX_DIR = td; M.INDEX_FILE = os.path.join(td, "index.jsonl"); M._WATCHED_CACHE_FILE = os.path.join(td, ".w.json")
        G.UPLOAD_DIR = os.path.join(td, "up")
        c, r = G.save_upload("../../evil.sh", b"echo hi")
        assert c == 200 and os.path.dirname(r["path"]) == G.UPLOAD_DIR and r["name"] == "evil.sh" and "media" not in r
        c, r2 = G.save_upload("evil.sh", b"again")
        assert r2["name"] == "evil-1.sh"
        c, r3 = G.save_upload("p.png", PNG)
        assert "media" in r3 and G.save_upload("x", b"")[0] == 400
