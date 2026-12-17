"""Acceptance tests (written by the controller): Machine God's own Chrome backend gets the same tool surface as the documented Claude-in-Chrome interface.
Own code, DevTools protocol only, nothing copied from any extension. Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_chrome_parity.py"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_browser, mgd_chrome


class W:
    def __init__(self, evaluate=None):
        self.calls, self.evaluate = [], evaluate

    def call(self, m, p=None, *a, **k):
        self.calls.append((m, p or {}))
        if m == "Runtime.evaluate":
            return {"result": {"value": self.evaluate(p["expression"]) if self.evaluate else None}}
        if m == "Browser.getWindowForTarget":
            return {"windowId": 7, "bounds": {"width": 1100, "height": 800}}
        return {}

    def of(self, m):
        return [p for mm, p in self.calls if mm == m]


def test_right_click_sends_the_right_button():
    w = W(); mgd_chrome.LAST_POS.clear()
    mgd_chrome.computer(w, {"action": "right_click", "coordinate": [30, 40]})
    pr = [p for p in w.of("Input.dispatchMouseEvent") if p["type"] == "mousePressed"]
    assert pr and pr[0]["button"] == "right" and (pr[0]["x"], pr[0]["y"]) == (30, 40)


def test_click_modifiers_become_the_cdp_bitmask():
    assert mgd_chrome.CLICK_MODS("ctrl+shift") == 2 | 8 and mgd_chrome.CLICK_MODS("alt") == 1
    assert mgd_chrome.CLICK_MODS("cmd") == 4 and mgd_chrome.CLICK_MODS("") == 0
    w = W(); mgd_chrome.LAST_POS.clear()
    mgd_chrome.computer(w, {"action": "left_click", "coordinate": [1, 2], "modifiers": "ctrl"})
    assert [p["modifiers"] for p in w.of("Input.dispatchMouseEvent") if p["type"] == "mousePressed"] == [2]


def test_drag_presses_at_start_moves_and_releases_at_end():
    w = W(); mgd_chrome.LAST_POS.clear()
    mgd_chrome.computer(w, {"action": "left_click_drag", "start_coordinate": [10, 10], "coordinate": [110, 60]})
    ev = [(p["type"], p["x"], p["y"]) for p in w.of("Input.dispatchMouseEvent")]
    i, j = [k for k, e in enumerate(ev) if e[0] == "mousePressed"][0], [k for k, e in enumerate(ev) if e[0] == "mouseReleased"][0]
    assert ev[i][1:] == (10, 10) and ev[j][1:] == (110, 60) and j - i >= 2 and any(e[0] == "mouseMoved" for e in ev[i:j])


def test_key_repeat_repeats_the_sequence():
    w = W()
    mgd_chrome.computer(w, {"action": "key", "text": "ArrowDown", "repeat": 3})
    assert len([p for p in w.of("Input.dispatchKeyEvent") if p["type"] == "keyDown"]) == 3


def test_javascript_tool_returns_the_value_and_reports_errors():
    w = W(evaluate=lambda e: 42)
    assert "42" in mgd_chrome.js_tool(w, "6*7")
    w2 = W(); w2.call = lambda m, p=None: {"exceptionDetails": {"text": "boom", "exception": {"description": "ReferenceError: x is not defined"}}, "result": {}}
    assert "ReferenceError" in mgd_chrome.js_tool(w2, "x")


def test_console_filter_pattern_errors_limit():
    es = [{"type": "log", "text": "app started"}, {"type": "error", "text": "Failed to load x"}, {"type": "warning", "text": "slow app"}, {"type": "error", "text": "other"}]
    out = mgd_chrome.filter_console(es, "app|Failed", False, 100)
    assert "app started" in out and "Failed to load" in out and "other" not in out
    assert "app started" not in mgd_chrome.filter_console(es, "", True, 100) and "other" in mgd_chrome.filter_console(es, "", True, 100)
    assert mgd_chrome.filter_console(es, "", False, 1).count("\n") == 0


def test_network_entries_are_filtered_and_limited():
    es = [{"name": "https://a.example/api/x", "initiatorType": "fetch", "duration": 12.0, "responseStatus": 200}, {"name": "https://a.example/img.png", "initiatorType": "img", "duration": 3.0, "responseStatus": 200}]
    out = mgd_chrome.format_network(es, "/api/", 100)
    assert "api/x" in out and "img.png" not in out
    assert mgd_chrome.format_network(es, "", 1).count("https://") == 1


def test_resize_window_sets_browser_bounds():
    w = W()
    mgd_chrome.resize(w, 800, 600)
    b = w.of("Browser.setWindowBounds")
    assert b and b[0]["windowId"] == 7 and b[0]["bounds"]["width"] == 800 and b[0]["bounds"]["height"] == 600


def test_batch_runs_in_order_stops_on_first_error_and_each_item_is_checked(monkeypatch=None):
    seen = []
    orig = mgd_browser.handle_call
    def fake(body):
        seen.append(body["tool"])
        return (403, {"error": "no consent"}) if body["tool"] == "navigate" else (200, {"ok": body["tool"]})
    mgd_browser.handle_call = fake
    try:
        code, out = mgd_browser.handle_batch([{"name": "find", "input": {}}, {"name": "navigate", "input": {}}, {"name": "get_page_text", "input": {}}])
    finally:
        mgd_browser.handle_call = orig
    assert seen == ["find", "navigate"] and len(out["results"]) == 2 and out["results"][1][0] == 403
    assert mgd_browser.handle_batch([{"name": "browser_batch", "input": {}}])[1]["results"][0][0] == 400   # no nesting
