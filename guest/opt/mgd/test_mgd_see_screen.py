"""Acceptance tests for the whole-computer scope of mgd_see (host Retina text, switchable, redacted). Written by the controller, not the builders."""
import os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_browser, mgd_see


def test_switch_off_never_reads_the_screen():
    calls = []
    d = tempfile.mkdtemp()
    r = mgd_see.screen_view(lambda: calls.append(1) or "private text", os.path.join(d, "screen_see"))
    assert r["on"] is False and r["text"] == "" and calls == []


def test_switch_on_reads_redacts_and_caps():
    d = tempfile.mkdtemp()
    sw = os.path.join(d, "screen_see")
    open(sw, "w").write("on")
    raw = "Terminal: password: hunter2\nChrome: Dahua SD8A840 449 EUR\n" + "line of screen text\n" * 400
    r = mgd_see.screen_view(lambda: raw, sw, limit=500)
    assert r["on"] is True and "hunter2" not in r["text"] and "Dahua SD8A840 449 EUR" in r["text"]
    assert len(r["text"]) <= 500 + 200 and r["hash"]


def test_reader_failure_is_reported_not_raised():
    d = tempfile.mkdtemp()
    sw = os.path.join(d, "screen_see")
    open(sw, "w").write("on")
    def boom():
        raise OSError("retina socket down")
    r = mgd_see.screen_view(boom, sw)
    assert r["on"] is True and r["text"] == "" and "retina socket down" in r["error"]


def test_default_switch_path_and_bridge_and_docs():
    assert mgd_see.SCREEN_SWITCH.endswith(os.path.join("mgd", "screen_see"))
    assert mgd_browser.check("see_screen", {}) == ("", None)
    here = os.path.dirname(os.path.abspath(__file__))
    doc = open(os.path.join(here, "..", "..", "..", "sync", "guest-CLAUDE.md")).read()
    assert "mgd-browser-call see_screen" in doc and "reflect" in doc.lower()
