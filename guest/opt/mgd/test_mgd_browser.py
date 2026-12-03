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
    mb.save_consent({"web.whatsapp.com": "write"})
    mb.handle_call({"tool": "navigate", "args": {"url": "https://web.whatsapp.com", "tabId": 4711}})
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
