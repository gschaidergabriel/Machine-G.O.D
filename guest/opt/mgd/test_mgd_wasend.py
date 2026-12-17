"""Acceptance tests (controller-written) for the robust WhatsApp self-chat sender: finds the composer through the page (no screen coordinates), types
through CDP, sends once, and proves delivery by reading the chat rows back. Never types outside the self chat and never resends on doubt.
Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_wasend.py"""
import json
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
            return [{"id": str(index), "text": row.removesuffix("\n18:50").removesuffix("\n18:49")}
                    for index, row in enumerate(self.rows)]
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


class NamedPage(Page):
    def __init__(self, names=("Lena", "Andreas", "Gabriel (You)"), opens=True, **kwargs):
        super().__init__(**kwargs)
        self.names, self.opens = names, opens
        self.header = "Gabriel (You)"
        self.clicked = []

    def ev(self, expr):
        if expr == ws.HEADER_JS:
            return self.header
        if expr.startswith(ws.CHAT_CLICK_JS):
            name = json.loads(expr[len(ws.CHAT_CLICK_JS) + 1:-1])
            matches = [title for title in self.names
                       if (title == name if name is not None else "(You)" in title)]
            if len(matches) != 1:
                return "ambiguous" if matches else "not found"
            self.clicked.append(matches[0])
            if self.opens or name is None:
                self.header = matches[0]
            return None
        return super().ev(expr)


def clock():
    t = [0.0]
    return lambda: t[0], lambda seconds: t.__setitem__(0, t[0] + seconds)


def test_open_chat_matches_exact_name():
    p = NamedPage(names=("andreas", "Andreas 2", "Andreas"))
    assert ws.open_chat(p, "Andreas", *clock()) == {"ok": True}
    assert p.clicked == ["Andreas"]


def test_open_chat_rejects_ambiguous_and_missing_names():
    p = NamedPage(names=("Andreas", "Andreas", "Lena"))
    assert ws.open_chat(p, "Andreas", *clock()) == {"ok": False, "error": "ambiguous"}
    assert ws.open_chat(p, "lena", *clock()) == {"ok": False, "error": "not found"}
    assert p.clicked == []


def test_named_chat_sends_once_verifies_and_returns_to_self():
    p = NamedPage()
    p.draft = "leftover draft"
    assert ws.send_chat(p, "Andreas", "First\nSecond", *clock()) == {"ok": True, "verified": True}
    assert p.sent == 1 and p.rows[-1] == "First\nSecond\n18:50"
    assert p.clicked == ["Andreas", "Gabriel (You)"]
    assert p.header == "Gabriel (You)"


def test_named_chat_never_types_if_header_is_another_chat():
    p = NamedPage(opens=False)
    p.header = "Lena"
    assert ws.send_chat(p, "Andreas", "Hello", *clock()) == {"ok": False, "error": "chat not open"}
    assert p.calls == []
    assert p.header == "Gabriel (You)"


def test_named_chat_unconfirmed_send_is_never_retried_and_returns_to_self():
    p = NamedPage(deliver=False)
    assert ws.send_chat(p, "Andreas", "Hello", *clock()) == {"ok": False, "error": "unconfirmed"}
    assert p.sent == 1 and p.header == "Gabriel (You)"


def test_existing_identical_text_does_not_verify_a_new_send():
    p = Page(deliver=False, rows=["MG: Already there\n18:49"])
    assert send(p, "MG: Already there") == {"ok": False, "error": "unconfirmed"}
    assert p.sent == 1


def test_open_self_is_a_noop_in_the_self_chat_and_navigates_when_the_row_is_missing():
    t = [0.0]
    now, sleep = (lambda: t[0]), (lambda s: t.__setitem__(0, t[0] + s))

    class P:
        def __init__(self, in_self, row_found, wid="4360000000000"):
            self.in_self, self.row_found, self.wid, self.nav = in_self, row_found, wid, []

        def ev(self, expr):
            if expr == ws.STATE_JS:
                return {"self_chat": self.in_self, "composer": self.in_self}
            if "last-wid-md" in expr:
                return self.wid
            return "" if self.row_found else "not found"

        def call(self, method, params=None):
            if method == "Page.navigate":
                self.nav.append(params["url"])
                self.in_self = True
            return {}
    assert ws.open_self(P(True, False), now, sleep) == {"ok": True}
    p = P(False, False)
    assert ws.open_self(p, now, sleep) == {"ok": True} and p.nav == ["https://web.whatsapp.com/send?phone=4360000000000"]
    p = P(False, False, wid="")
    assert ws.open_self(p, now, sleep) == {"ok": False, "error": "own number unknown"} and not p.nav


def test_header_js_skips_the_avatar_initial():
    import shutil, subprocess
    if shutil.which("node") is None:
        return
    def name(header):
        stub = "global.document={querySelector:()=>({innerText:%s})};console.log(%s)" % (__import__("json").dumps(header), ws.HEADER_JS)
        return subprocess.run(["node", "-e", stub], capture_output=True, text=True, timeout=20).stdout.strip()
    assert name("L\nLena\nBusiness Account") == "Lena"
    assert name("Andreas\nBusiness Account") == "Andreas"
    assert name("+43 600 0000000\n(You)\nMessage yourself") == "+43 600 0000000"


def test_send_lock_excludes_independent_file_holder(tmp_path, monkeypatch):
    import fcntl
    import pytest

    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    with ws._SEND_LOCK, (tmp_path / "wa_send.lock").open("a") as contender:
        with pytest.raises(BlockingIOError):
            fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with (tmp_path / "wa_send.lock").open("a") as contender:
        fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_heal_waits_for_send_and_chat_list_does_not_block(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    send_entered, release_send, heal_started, heal_entered = (Event() for _ in range(4))

    def send(*args):
        send_entered.set()
        assert release_send.wait(3)

    def heal(*args):
        heal_entered.set()

    def call_heal():
        heal_started.set()
        ws.open_self_whatsapp()

    monkeypatch.setattr(ws, "_send_whatsapp", lambda fn: fn(None))
    monkeypatch.setattr(ws, "send_chat", send)
    monkeypatch.setattr(ws, "open_self", heal)
    with ThreadPoolExecutor(max_workers=3) as pool:
        sending = pool.submit(ws.send_chat_whatsapp, "Andreas", "hello")
        try:
            assert send_entered.wait(1)
            healing = pool.submit(call_heal)
            assert heal_started.wait(1)
            assert pool.submit(ws.read_chat_list_whatsapp).result(timeout=1) == []
            assert not heal_entered.wait(0.05)
        finally:
            release_send.set()
        sending.result(timeout=1)
        healing.result(timeout=1)
        assert heal_entered.is_set()


def test_chat_list_reads_the_single_tab_and_closes_it(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    rows = [{"name": "Andreas", "preview": "frank!", "unread": 2,
             "time": "10:00", "is_group": False, "is_self": False}]
    closed = []

    class ChatListPage:
        def __init__(self, url, timeout):
            assert (url, timeout) == ("fake", 1)
            self.s = self

        def ev(self, expr):
            assert expr == ws.CHAT_LIST_JS
            return rows

        def close(self):
            closed.append(True)

    monkeypatch.setattr(ws, "_whatsapp_tabs", lambda timeout: [{"webSocketDebuggerUrl": "fake"}])
    monkeypatch.setattr(ws, "_Page", ChatListPage)
    assert ws.read_chat_list_whatsapp() == rows
    assert closed == [True]


def test_same_accepts_a_folded_long_message_but_not_a_different_one():
    long = "Hallo Mama! " + "Ich bin FranKenstein und helfe gern. " * 40
    assert ws._same(long, long)
    assert ws._same(long[:300] + "… Read more", long)
    assert not ws._same("Etwas ganz anderes, das lang genug ist um mehr als sechzig Zeichen zu haben, ja." + "… Read more", long)
    assert not ws._same("Hallo Mama!… Read more", long)    # too short to prove anything


def test_row_and_composer_text_keep_emoji_that_innertext_drops():
    import shutil, subprocess
    if shutil.which("node") is None:
        return
    stub = ("const img={tagName:'IMG',alt:'\U0001F44B',childNodes:[]};"
            "const t=s=>({nodeType:3,nodeValue:s,childNodes:[]});"
            "const el={nodeType:1,tagName:'SPAN',childNodes:[t('Hallo Mama! '),img,t(' ok')]};"
            "console.log((%s)(el))" % ws.TEXT_JS)
    out = subprocess.run(["node", "-e", stub], capture_output=True, text=True, timeout=20).stdout.strip()
    assert out == "Hallo Mama! \U0001F44B ok"


def test_same_ignores_whatsapp_markup_and_text_js_keeps_paragraph_breaks():
    assert ws._same("Done: sent `wa_send_chat` ok", "**Done:** sent `wa_send_chat` ok")
    import shutil, subprocess
    if shutil.which("node") is None:
        return
    stub = ("const t=s=>({nodeType:3,nodeValue:s,childNodes:[]});"
            "const p=s=>({nodeType:1,tagName:'P',childNodes:[t(s)]});"
            "const el={nodeType:1,tagName:'DIV',childNodes:[p('Hello'),p('World')]};"
            "console.log(JSON.stringify((%s)(el)))" % ws.TEXT_JS)
    out = subprocess.run(["node", "-e", stub], capture_output=True, text=True, timeout=20).stdout.strip()
    assert out.strip('"').replace("\\n", " ").split() == ["Hello", "World"]


def test_draft_mismatch_leaves_no_draft_behind():
    # a mismatching draft stayed in the composer and the watcher retyped it every 3 s (2026-12-16): the composer must be empty afterwards
    p = Page()
    p.insert_extra = True
    orig_call = p.call
    p.call = lambda m, params=None: (orig_call(m, params), m == "Input.insertText" and setattr(p, "draft", p.draft + "*"))[0]
    r = send(p, "MG: **bold** text")
    assert r == {"ok": False, "error": "draft mismatch"} and p.sent == 0 and p.draft == ""
