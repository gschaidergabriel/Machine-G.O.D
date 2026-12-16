import json, os, subprocess, sys, threading, urllib.request, urllib.error
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


@pytest.fixture
def mb(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    import importlib, mgd_browser
    importlib.reload(mgd_browser)
    mgd_browser.calls = []
    monkeypatch.setattr(mgd_browser, "ext_call", lambda t, a, timeout=60: mgd_browser.calls.append((t, a)) or {"result": {"content": [{"text": "tabId 4711 ok"}]}})
    return mgd_browser


def test_default_is_nothing(mb):
    code, r = mb.handle_call({"tool": "navigate", "args": {"url": "https://web.whatsapp.com"}})
    assert code == 403 and mb.calls == []


def test_read_host_reads_but_never_types(mb):
    mb.save_consent({"example.org": "read"})
    assert mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org/x", "tabId": 4711}})[0] == 200
    assert mb.handle_call({"tool": "get_page_text", "args": {"tabId": 4711}})[0] == 200
    assert mb.handle_call({"tool": "computer", "args": {"tabId": 4711, "action": "type", "text": "hi"}})[0] == 403
    assert mb.handle_call({"tool": "form_input", "args": {"tabId": 4711, "ref": "r", "value": "x"}})[0] == 403


def test_write_host_types_but_no_screenshot_or_js(mb):
    mb.save_consent({"example.org": "write"})
    mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org", "tabId": 4711}})
    assert mb.handle_call({"tool": "computer", "args": {"tabId": 4711, "action": "type", "text": "hallo"}})[0] == 200
    for tool, extra in (("computer", {"action": "screenshot"}), ("javascript_tool", {"text": "1"}), ("file_upload", {}), ("tabs_close_mcp", {})):
        assert mb.handle_call({"tool": tool, "args": dict(extra, tabId=4711)})[0] == 403


def test_unknown_tab_and_withdrawn_consent(mb):
    mb.save_consent({"example.org": "write"})
    assert mb.handle_call({"tool": "get_page_text", "args": {"tabId": 999}})[0] == 403
    mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org", "tabId": 4711}})
    mb.save_consent({})
    assert mb.handle_call({"tool": "get_page_text", "args": {"tabId": 4711}})[0] == 403


def test_http_needs_header_and_refuses_browser_origin(mb):
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), mb.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/call" % srv.server_address[1]
    def post(h):
        req = urllib.request.Request(url, json.dumps({"tool": "tabs_context_mcp", "args": {}}).encode(), h)
        try:
            return urllib.request.urlopen(req, timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code
    assert post({}) == 403 and post({"X-MGD": "1", "Origin": "http://evil"}) == 403 and post({"X-MGD": "1"}) == 200
    srv.shutdown()


def test_audit_logs_calls(mb):
    mb.save_consent({"example.org": "read"})
    mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org", "tabId": 1}})
    assert "example.org" in open(mb.AUDIT).read()


def test_notify_user_popup_without_consent(mb, monkeypatch):
    sent = []
    monkeypatch.setattr(mb.subprocess, "Popen", lambda argv, **k: sent.append(argv))
    code, r = mb.handle_call({"tool": "notify_user", "args": {"message": "please log into WhatsApp"}})
    assert code == 200 and sent and sent[0][0] == "notify-send" and "WhatsApp" in sent[0][-1] and mb.calls == []


def _serve(mb):
    srv = mb.ThreadingHTTPServer(("127.0.0.1", 0), mb.H)
    mb.PORT[0] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % mb.PORT[0]


def _req(url, data=None, headers=None):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=5) as f:
            return f.status, f.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def test_ask_user_popup_roundtrip(mb, monkeypatch):
    opened = []
    monkeypatch.setattr(mb.subprocess, "Popen", lambda argv, **k: opened.append(argv))
    srv, base = _serve(mb)
    code, r = mb.handle_call({"tool": "ask_user", "args": {"question": "Please log into WhatsApp Web", "options": ["I logged in", "Deny"], "why": "login is yours"}})
    a = mb.asks[r["id"]]
    assert code == 200 and mb.calls == [] and opened[0][0] == "google-chrome" and a["token"] in opened[0][1]
    assert mb.handle_call({"tool": "ask_result", "args": {"id": r["id"]}})[1]["answered"] is False
    page = "%s/popup/%s?t=%s" % (base, r["id"], a["token"])
    c, html_ = _req(page)
    assert c == 200 and "MACHINE GOD" in html_ and "Please log into WhatsApp Web" in html_ and "keyframes" in html_
    assert _req("%s/popup/%s?t=wrong" % (base, r["id"]))[0] == 403
    ans = "%s/popup/%s/answer" % (base, r["id"])
    good = {"t": a["token"], "answer": "I logged in"}
    assert _req(ans, good)[0] == 403                                                    # no Origin
    assert _req(ans, good, {"Origin": "http://evil"})[0] == 403
    assert _req(ans, {"t": "x", "answer": "I logged in"}, {"Origin": base})[0] == 403   # bad token
    assert _req(ans, {"t": a["token"], "answer": "Sure, anything"}, {"Origin": base})[0] == 403   # not an offered option
    assert _req(ans, good, {"Origin": base})[0] == 200
    assert mb.handle_call({"tool": "ask_result", "args": {"id": r["id"]}})[1] == {"answered": True, "answer": "I logged in"}
    assert _req(ans, {"t": a["token"], "answer": "Deny"}, {"Origin": base})[0] == 200 and a["answer"] == "I logged in"   # first answer wins
    srv.shutdown()


def test_ask_user_needs_question_and_two_options(mb):
    assert mb.handle_call({"tool": "ask_user", "args": {"question": "", "options": ["a", "b"]}})[0] == 400
    assert mb.handle_call({"tool": "ask_user", "args": {"question": "x", "options": ["only"]}})[0] == 400
    assert mb.handle_call({"tool": "ask_result", "args": {"id": "nope"}})[0] == 404


def test_own_chrome_backend_shapes(mb, monkeypatch):
    import mgd_chrome
    monkeypatch.setattr(mgd_chrome, "ensure", lambda: None)
    r = mgd_chrome.call("tabs_close_mcp", {"tabId": 1})
    assert "not allowed" in r["error"]
    assert "unknown tabId" in mgd_chrome.call("get_page_text", {"tabId": 4242})["error"]
    mgd_chrome.ids["1001"] = "t1"
    monkeypatch.setattr(mgd_chrome, "http", lambda path, **k: [{"id": "t1", "webSocketDebuggerUrl": "ws://127.0.0.1:1/x"}])
    assert "OSError" in mgd_chrome.call("get_page_text", {"tabId": 1001})["error"] or "Error" in mgd_chrome.call("get_page_text", {"tabId": 1001})["error"]
    assert mb.BACKEND == "own"


def test_chromeview_inject_and_url_rules():
    import mgd_chromeview as cv
    page = cv.inject("<html><head></head><body><div id=bar></div></body></html>")
    assert "p-chrome" in page and "/view/stream" in page and page.count("<script>") == 1
    assert cv.inject(None) is None
    assert cv.to_url("example.org/x") == "https://example.org/x" and cv.to_url("http://a.b") == "http://a.b"
    assert cv.to_url("cheap ptz camera").startswith("https://www.google.com/search?q=cheap%20ptz")


def test_view_routes_only_for_gui_origin(mb, monkeypatch):
    monkeypatch.setattr(mb.mgd_chromeview, "tabs", lambda: [{"id": "T1", "title": "t", "url": "u"}])
    monkeypatch.setattr(mb.mgd_chromeview, "do_input", lambda b: {"ok": True, "got": b["type"]})
    srv, base = _serve(mb)
    gui = {"Origin": "http://127.0.0.1:%d" % mb.GUI_PORT}
    assert _req(base + "/view/tabs")[0] in (403, 404)                                   # no origin (other local process / page)
    assert _req(base + "/view/tabs", headers={"Origin": "http://evil"})[0] == 403
    c, body = _req(base + "/view/tabs", headers=gui)
    assert c == 200 and json.loads(body)["tabs"][0]["id"] == "T1"
    assert _req(base + "/view/input", {"type": "key", "id": "T1"}, gui)[0] == 403   # missing X-MGD
    c, body = _req(base + "/view/input", {"type": "key", "id": "T1"}, dict(gui, **{"X-MGD": "1"}))
    assert c == 200 and json.loads(body)["got"] == "key"
    srv.shutdown()


def test_whatsapp_web_is_never_navigated_by_hand(mb):
    # 2026-12-16: the agent navigated WhatsApp Web ~20 times in 10 min (reloads looked like new logins); only the wa_* tools may touch it
    mb.save_consent({"web.whatsapp.com": "write"})
    for tool, url in (("navigate", "https://web.whatsapp.com"), ("navigate", "https://web.whatsapp.com/send?phone=1"), ("tabs_create_mcp", "https://web.whatsapp.com")):
        code, r = mb.handle_call({"tool": tool, "args": {"url": url, "tabId": 4711}})
        assert code == 403 and "wa_send_chat" in r["error"]
    assert mb.calls == []


def test_wa_send_chat_text_is_remembered_for_the_watcher(mb, monkeypatch, tmp_path):
    mb.save_consent({"web.whatsapp.com": "write"})
    monkeypatch.setattr(mb, "wa_chat_allowed", lambda chat: True)
    monkeypatch.setattr(mb.mgd_wasend, "send_chat_whatsapp", lambda chat, text: {"ok": True, "verified": True})
    assert mb.handle_call({"tool": "wa_send_chat", "args": {"chat": "Andreas", "text": "FranKenstein hier."}})[0] == 200
    assert json.loads((tmp_path / "wachat" / "bridge_sent.json").read_text()) == ["FranKenstein hier."]
