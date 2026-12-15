"""Files bridge + GUI file cards, end to end without the VM (run: python3 -m pytest tests/test_mgd_files.py).

Real bridge process, real engines for pdf/txt; a failing conversion must give ok:false and leave no file behind.
"""
import importlib.util, json, os, socket, subprocess, sys, time, urllib.request, urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-I", str(ROOT / "sync" / "mgd_files.py")]


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def run(*a, env=None):
    r = subprocess.run(CLI + list(a), capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=120)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


@pytest.fixture()
def desk(tmp_path):
    d = tmp_path / "Desktop"; d.mkdir(); return d


@pytest.fixture()
def bridge(desk):
    port = free_port()
    p = subprocess.Popen(CLI + ["serve", str(port)], env={**os.environ, "MGD_DESKTOP": str(desk)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1); break
        except Exception:
            time.sleep(0.1)
    yield "http://127.0.0.1:%d" % port
    p.terminate(); p.wait(5)


def test_create_pdf_is_real(desk):
    rc, r = run("create", "--type", "pdf", "--name", "hello", "--text", "Hello world", "--dest", str(desk))
    assert rc == 0 and r["ok"] and r["verified"]
    f = Path(r["path"]); assert f.read_bytes()[:5] == b"%PDF-" and f.stat().st_size == r["bytes"]


def test_failed_convert_leaves_nothing_and_is_not_ok(desk):
    bad = desk / "x.docx"; bad.write_bytes(b"not a zip at all")
    rc, r = run("convert", str(bad), "--to", "pdf", "--dest", str(desk))
    assert rc != 0 and r["ok"] is False
    assert not list(desk.glob("*.pdf"))


def test_exists_and_thumb_over_the_bridge(desk, bridge):
    rc, r = run("create", "--type", "txt", "--name", "note", "--text", "hi", "--dest", str(desk))
    h = {"X-MGD": "1", "content-type": "application/json"}
    rq = urllib.request.Request(bridge + "/file/exists", json.dumps({"path": r["path"]}).encode(), h)
    assert json.load(urllib.request.urlopen(rq))["exists"] is True
    th = urllib.request.urlopen(urllib.request.Request(bridge + "/file/thumb?path=" + urllib.parse.quote(r["path"]), headers=h))
    assert th.read(8) == b"\x89PNG\r\n\x1a\n"


def test_gui_cards_only_for_real_files(desk, bridge, monkeypatch):
    rc, r = run("create", "--type", "txt", "--name", "note", "--text", "hi", "--dest", str(desk))
    monkeypatch.setenv("MGD_FILES_URL", bridge)
    sys.path.insert(0, str(ROOT / "guest" / "opt" / "mgd"))
    spec = importlib.util.spec_from_file_location("mgdgui", ROOT / "guest" / "opt" / "mgd" / "mgd-gui.py")
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    ghost = str(desk / "ghost.pdf")
    c, out = g.filecards_post({"text": "Saved %s and also %s" % (r["path"], ghost)})
    assert [x["path"] for x in out["cards"]] == [r["path"]]          # the invented file gets no card
    c, o = g.filecards_open({"path": r["path"]})
    assert c == 200 and o["ok"] and "/viewer?path=" in o["url"]
    c, body, ct = g.filecards_thumb(r["path"])
    assert c == 200 and body[:4] == b"\x89PNG"
    assert g.filecards_thumb(ghost)[0] == 404
