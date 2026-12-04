"""Acceptance tests for mgd_see (Retina for Machine God's OWN Chrome window: text only, no image ever stored). Written by the controller, not the builders.
Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_see.py"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_browser, mgd_see

TABS = [{"id": "t1", "url": "https://web.whatsapp.com/", "title": "WhatsApp", "active": True},
        {"id": "t2", "url": "https://bank.example.org/login", "title": "My Bank", "active": False}]
CONSENT = {"web.whatsapp.com": "write"}


def test_redact_removes_secrets_keeps_normal_text():
    s = mgd_see.redact("login password: hunter2 token sk-abcdefghijklmnopqrstuvwxyz0123456789 and 4111 1111 1111 1111 but price 449 EUR")
    assert "hunter2" not in s and "sk-abcdefghijklmnopqrstuvwxyz" not in s and "4111 1111 1111 1111" not in s
    assert "price 449 EUR" in s


def test_scope_hides_tabs_without_consent():
    out = mgd_see.scope(TABS, CONSENT)
    assert out[0]["url"] == "https://web.whatsapp.com/" and out[0]["title"] == "WhatsApp"
    assert "bank.example.org" not in str(out[1]) and "My Bank" not in str(out[1])
    assert out[1]["id"] == "t2" and out[1]["consent"] is False


def test_ocr_png_uses_runner_in_memory_and_survives_failure():
    seen = []
    assert mgd_see.ocr_png(b"\x89PNGdata", lambda b: seen.append(b) or "Hello 449 EUR") == "Hello 449 EUR"
    assert seen == [b"\x89PNGdata"]
    def boom(b):
        raise OSError("no tesseract")
    assert mgd_see.ocr_png(b"x", boom) == ""


def test_view_text_only_scoped_and_capped():
    texts = {"t1": "Andreas: wann kommen die Kameras? " * 200, "t2": "SECRET BANK PAGE"}
    v = mgd_see.view(TABS, CONSENT, text_fn=lambda tid: texts[tid], ocr_fn=lambda tid: "ocr words", limit=1000)
    assert isinstance(v["text"], str) and len(v["text"]) <= 1000 + 400
    assert "WhatsApp" in v["text"] and "Andreas" in v["text"] and "ocr words" in v["text"]
    assert "SECRET BANK PAGE" not in v["text"] and "bank.example.org" not in v["text"]
    assert v["hash"] and v["tabs"] == 2


def test_watcher_reports_change_once():
    state = {"n": 0}
    w = mgd_see.Watcher(lambda: {"text": "page %d" % state["n"], "hash": "h%d" % state["n"], "tabs": 1})
    a, b = w.poll(), w.poll()
    assert a["changed"] is True and b["changed"] is False
    state["n"] = 1
    assert w.poll()["changed"] is True and "page 1" in w.poll()["text"]


def test_bridge_allows_see_without_a_tab_id_and_docs_mention_it():
    assert mgd_browser.check("see", {}) == ("", None)
    here = os.path.dirname(os.path.abspath(__file__))
    doc = open(os.path.join(here, "..", "..", "..", "sync", "guest-CLAUDE.md")).read()
    assert "mgd-browser-call see" in doc and "Retina" in doc


def test_ocr_runs_only_for_the_active_tab():
    calls = []
    tabs = [{"id": "t1", "url": "https://web.whatsapp.com/", "title": "A", "active": False}, {"id": "t3", "url": "https://web.whatsapp.com/x", "title": "B", "active": True}]
    mgd_see.view(tabs, CONSENT, text_fn=lambda tid: "txt", ocr_fn=lambda tid: calls.append(tid) or "o", limit=500)
    assert calls == ["t3"]


def test_model_guessed_action_names_are_normalised_but_still_gated():
    a = mgd_browser.normalize("computer", {"action": "click", "coordinate": "{'x': 5, 'y': 6}", "tabId": "1"})
    assert a["action"] == "left_click" and a["coordinate"] == [5, 6]
    assert mgd_browser.normalize("find", {"text": "Andreas"}) == {"query": "Andreas"}
    mgd_browser.tabs["77"] = "example.org"
    assert mgd_browser.check("computer", mgd_browser.normalize("computer", {"action": "click", "tabId": "77"}))[1]


def test_page_loads_to_one_host_are_spaced_like_a_person():
    t = [100.0]; slept = []
    mgd_browser.PACE.update({"now": lambda: t[0], "sleep": lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), "last": {}, "jitter": 0.0, "min": 4.0})
    assert mgd_browser.pace_wait("navigate", "a.example") == 0.0
    assert mgd_browser.pace_wait("navigate", "a.example") >= 4.0 and slept
    assert mgd_browser.pace_wait("navigate", "b.example") == 0.0
    assert mgd_browser.pace_wait("get_page_text", "a.example") == 0.0
