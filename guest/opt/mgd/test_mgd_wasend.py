"""Acceptance tests (controller-written) for the robust WhatsApp self-chat sender: finds the composer through the page (no screen coordinates), types
through CDP, sends once, and proves delivery by reading the chat rows back. Never types outside the self chat and never resends on doubt.
Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_wasend.py"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_wasend as ws


class Page:
    """Fake CDP page: a tiny WhatsApp. ev(expr) dispatches on the module's own script constants."""

    def __init__(self, self_chat=True, composer=True, deliver=True, rows=None):
        self.self_chat, self.composer, self.deliver = self_chat, composer, deliver
        self.rows, self.draft, self.calls, self.sent = list(rows or ["old row"]), "", [], 0

    def ev(self, expr):
        if expr == ws.STATE_JS:
            return {"self_chat": self.self_chat, "composer": self.composer}
        if expr == ws.FOCUS_JS:
            return self.composer
        if expr == ws.COMPOSER_JS:
            return self.draft
        if expr == ws.ROWS_JS:
            return self.rows[-3:]
        raise AssertionError("unexpected script")

    def call(self, method, params=None):
        params = params or {}
        self.calls.append((method, params))
        if method == "Input.dispatchKeyEvent" and params.get("key") == "Backspace" and params.get("type") == "keyDown":
            self.draft = ""
        if method == "Input.insertText":
            self.draft += params["text"]
        if method == "Input.dispatchKeyEvent" and params.get("key") == "Enter" and params.get("type") == "keyDown":
            if params.get("modifiers", 0) & 8:
                self.draft += "\n"
            elif self.draft:
                self.sent += 1
                if self.deliver:
                    self.rows.append(self.draft.strip() + "\n18:50")
                self.draft = ""
        return {}


def send(page, text, **kw):
    t = [0.0]
    return ws.send(page, text, now=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), **kw)


def test_sends_once_and_proves_delivery_from_the_chat_rows():
    p = Page()
    r = send(p, "MG: Hallo Gabriel")
    assert r["ok"] is True and r["verified"] is True and p.sent == 1 and p.rows[-1].startswith("MG: Hallo Gabriel")
    assert not any(m == "Input.dispatchMouseEvent" for m, _ in p.calls)          # no coordinates anywhere


def test_multiline_text_uses_shift_enter_and_is_one_message():
    p = Page()
    r = send(p, "MG: Erste Zeile\nZweite Zeile")
    assert r["ok"] is True and p.sent == 1 and "Zweite Zeile" in p.rows[-1]
    assert any(m == "Input.dispatchKeyEvent" and (a.get("modifiers", 0) & 8) for m, a in p.calls)


def test_refuses_outside_the_self_chat_and_without_a_composer_and_types_nothing():
    for p in (Page(self_chat=False), Page(composer=False)):
        r = send(p, "MG: hi")
        assert r["ok"] is False and p.sent == 0 and not any(m == "Input.insertText" for m, _ in p.calls)


def test_undelivered_send_is_reported_not_faked_and_never_retried():
    p = Page(deliver=False)
    r = send(p, "MG: hi")
    assert r["ok"] is False and r["error"] == "unconfirmed" and p.sent == 1


def test_empty_or_oversized_text_is_refused_or_clipped():
    p = Page()
    assert send(p, "   ")["ok"] is False and p.sent == 0
    r = send(Page(), "MG: " + "x" * 5000)
    assert r["ok"] is True and len(ws.clip("MG: " + "x" * 5000)) <= ws.MAX_CHARS


def test_draft_mismatch_aborts_before_pressing_enter():
    p = Page()
    orig = p.ev
    p.ev = lambda e: "something else" if e == ws.COMPOSER_JS else orig(e)
    r = send(p, "MG: hi")
    assert r["ok"] is False and p.sent == 0


def test_leftover_draft_is_cleared_and_not_sent_together_with_the_new_text():
    p = Page()
    p.draft = "old unsent draft"
    r = send(p, "MG: fresh")
    assert r["ok"] is True and p.sent == 1 and "old unsent" not in p.rows[-1] and p.rows[-1].startswith("MG: fresh")
