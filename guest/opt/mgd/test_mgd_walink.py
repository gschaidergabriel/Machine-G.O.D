"""Acceptance tests (controller-written) for one-click WhatsApp linking of Machine God's own Chrome: the Machine God popup shows the LIVE QR code
itself, closes itself once the phone has scanned it, and the flow needs no helper. Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_walink.py"""
import json, os, sys, threading, urllib.error, urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_walink as wl
import mgd_popup

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
QR = "WhatsApp\nScan to log in\nLink with phone number instead."
LOADING = "WhatsApp\n End-to-end encrypted\nDon't close this window. Your messages are downloading."
READY = "Updates in Status\nAll\nUnread\nAsk Meta AI"


def test_classify_page_states():
    assert wl.classify(QR) == "qr"
    assert wl.classify(LOADING) == "loading"
    assert wl.classify(READY) == "ready"
    assert wl.classify("") == "unknown" and wl.classify(None) == "unknown"


class Env:
    def __init__(self, texts):
        self.texts, self.t, self.shown, self.done_calls = list(texts), 0.0, 0, []

    def page_text(self):
        x = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        if isinstance(x, Exception):
            raise x
        return x

    def show(self):
        self.shown += 1

    def done(self, ok, msg):
        self.done_calls.append((ok, msg))

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def link(self, **kw):
        return wl.link(self.page_text, self.show, self.done, now=self.now, sleep=self.sleep, **kw)


def test_scan_flow_shows_the_popup_once_and_succeeds_after_two_ready_polls():
    e = Env([QR, QR, QR, LOADING, READY, READY])
    r = e.link(timeout=120, poll=3)
    assert r["ok"] is True and r["state"] == "ready" and e.shown == 1
    assert e.done_calls == [(True, e.done_calls[0][1])] and e.done_calls[0][1]


def test_timeout_is_reported_not_faked():
    e = Env([QR])
    r = e.link(timeout=30, poll=3)
    assert r["ok"] is False and r["state"] == "timeout" and e.shown == 1 and e.done_calls[0][0] is False


def test_one_ready_flicker_is_not_success_and_errors_do_not_crash():
    e = Env([QR, READY, QR, OSError("tab gone"), QR])
    r = e.link(timeout=60, poll=3)
    assert r["ok"] is False and e.shown == 1


def test_already_ready_without_qr_succeeds_without_a_popup():
    e = Env([READY, READY])
    r = e.link(timeout=30, poll=3)
    assert r["ok"] is True and e.shown == 0


def test_popup_page_shows_the_live_qr_only_when_asked():
    base = {"id": "a1", "token": "tok", "question": "Scan", "options": ["Cancel", "x"], "why": "", "kind": "question"}
    plain = mgd_popup.render(dict(base))
    assert "qr.png" not in plain
    qr = mgd_popup.render(dict(base, qr=True))
    assert "/popup/" in qr and "qr.png" in qr and "<img" in qr and "setInterval" in qr and "status" in qr
    assert "MACHINE GOD" in qr and "--red:#ff4d55" in qr   # popup palette (mgd_popup.py :root), not the GUI #ef5359


@pytest.fixture
def mb(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    import importlib, mgd_browser
    importlib.reload(mgd_browser)
    monkeypatch.setattr(mgd_browser.subprocess, "Popen", lambda *a, **k: None)
    return mgd_browser


def _serve(mb):
    import http.server
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mb.H)
    mb.PORT[0] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % mb.PORT[0]


def _get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=5) as f:
            return f.status, f.headers.get("Content-Type", ""), f.read()
    except urllib.error.HTTPError as e:
        return e.code, "", b""


def test_qr_png_and_status_endpoints_are_token_guarded(mb):
    srv, base = _serve(mb)
    try:
        code, r = mb.handle_call({"tool": "ask_user", "args": {"question": "Scan the QR", "options": ["Cancel", "Later"], "show": "qr"}})
        a = mb.asks[r["id"]]
        assert code == 200 and a.get("qr") is True
        a["qr_png"] = lambda: PNG
        u = "%s/popup/%s/qr.png" % (base, r["id"])
        c, ct, body = _get(u + "?t=" + a["token"])
        assert c == 200 and ct.startswith("image/png") and body == PNG
        assert _get(u + "?t=wrong")[0] == 403 and _get(u)[0] == 403
        c, ct, body = _get("%s/popup/%s/status?t=%s" % (base, r["id"], a["token"]))
        assert c == 200 and json.loads(body)["answered"] is False
        a["answer"] = "Cancel"
        assert json.loads(_get("%s/popup/%s/status?t=%s" % (base, r["id"], a["token"]))[2])["answered"] is True
        a["qr_png"] = lambda: None
        assert _get(u + "?t=" + a["token"])[0] == 404          # no code available yet: a clean 404, not a crash
    finally:
        srv.shutdown()


def test_ask_without_show_has_no_qr(mb):
    code, r = mb.handle_call({"tool": "ask_user", "args": {"question": "Q", "options": ["a", "b"]}})
    assert code == 200 and not mb.asks[r["id"]].get("qr")
