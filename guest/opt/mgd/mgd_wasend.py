#!/usr/bin/env python3
"""Send one WhatsApp message and verify it in the page."""
import argparse
import fcntl
import json
import os
import random
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import mgd_chrome


MAX_CHARS = 4000


class _SendLock:
    def __init__(self):
        self.thread = threading.Lock()

    def acquire(self, blocking=True):
        if not self.thread.acquire(blocking):
            return False
        try:
            home = Path(os.environ.get("MGD_HOME", str(Path.home() / "mgd")))
            home.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(home / "wa_send.lock", os.O_WRONLY | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BaseException:
                os.close(fd)
                raise
        except BlockingIOError:
            self.thread.release()
            if not blocking:
                return False
            raise
        except BaseException:
            self.thread.release()
            raise
        self.fd = fd
        return True

    def release(self):
        try:
            os.close(self.fd)
        finally:
            self.thread.release()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


_SEND_LOCK = _SendLock()
HEADER_JS = r"""(() => {
    const lines = (document.querySelector('#main header')?.innerText ?? '').split(/\r?\n/).filter(Boolean);
    return lines.length > 1 && lines[0].length === 1 ? lines[1] : (lines[0] ?? '');    // a one-letter first line is the avatar initial
})()"""
CHAT_CLICK_JS = """((name) => {
    const matches = Array.from(document.querySelectorAll('#pane-side span[title]'))
        .filter(span => name === null ? span.textContent.includes('(You)') : span.textContent === name);
    if (!matches.length) return 'not found';
    if (matches.length > 1) return 'ambiguous';
    for (const type of ['mousedown', 'mouseup', 'click']) {
        matches[0].dispatchEvent(new MouseEvent(type, {bubbles: true, cancelable: true}));
    }
    return null;
})"""
STATE_JS = """(() => {
    const header = document.querySelector('#main header')?.innerText ?? '';
    return {
        self_chat: header.includes('Message yourself') && header.includes('(You)'),
        composer: !!document.querySelector('#main footer [contenteditable=true]')
    };
})()"""
FOCUS_JS = """(() => {
    const el = document.querySelector('#main footer [contenteditable=true]');
    if (!el) return false;
    el.focus();
    return document.activeElement === el;
})()"""
TEXT_JS = """(el) => { let s = ''; const walk = n => { if (n.nodeType === 3) s += n.nodeValue; else if (n.tagName === 'IMG') s += n.alt || ''; else if (n.tagName === 'BR') s += '\\n'; else { n.childNodes.forEach(walk); if (n.tagName === 'P' || n.tagName === 'DIV') s += '\\n'; } }; walk(el); return s; }"""    # innerText drops emoji (they are <img alt=...>)
COMPOSER_JS = "(() => { const el = document.querySelector('#main footer [contenteditable=true]'); return el ? (" + TEXT_JS + ")(el) : ''; })()"
ROWS_JS = """(() => {
    const textOf = """ + TEXT_JS + """;
    const messages = [];
    for (const row of document.querySelectorAll('#main [data-id]')) {
        const body = row.querySelector('[data-pre-plain-text]');
        if (!body || body.closest('[data-id]') !== row) continue;
        const node = body.querySelector('.selectable-text');
        const text = node ? textOf(node) : undefined;
        if (text?.trim()) messages.push({id: row.dataset.id, text: text.trim()});
    }
    return messages;
})()"""
INBOX_JS = r"""(() => {
    const header = document.querySelector('#main header')?.innerText ?? '';
    const self_chat = header.includes('Message yourself') && header.includes('(You)');
    const messages = self_chat ? """ + ROWS_JS + r""" : [];
    return {header: header.split(/\r?\n/, 1)[0], self_chat, messages};
})()"""
CHAT_LIST_JS = r"""(() => {
    const rows = [];
    for (const row of document.querySelectorAll('#pane-side [role="row"]')) {
        const title = row.querySelector('[data-testid="cell-frame-title"] span[title]')
            ?? row.querySelector('span[title]');
        const name = title?.textContent.trim();
        if (!name) continue;
        const nameLine = title.parentElement?.parentElement;
        const previewLine = row.querySelector('[data-testid="cell-frame-secondary"]')
            ?? nameLine?.nextElementSibling;
        const preview = (previewLine?.firstElementChild?.innerText
            || previewLine?.innerText || '').trim();
        const time = Array.from(nameLine?.children ?? [])
            .filter(cell => !cell.contains(title)).map(cell => cell.innerText.trim()).join(' ');
        const badge = Array.from(row.querySelectorAll('[aria-label]'))
            .map(el => el.getAttribute('aria-label').match(/^(\d+) unread messages?$/i))
            .find(Boolean);
        rows.push({name, preview, unread: badge ? Number(badge[1]) : 0, time,
            is_group: /^[^:\n]{1,40}: /.test(preview),
            is_self: row.innerText.includes('(You)')});
    }
    return rows;
})()"""


RECENT_JS = """(() => {
    const textOf = """ + TEXT_JS + """;
    const out = [];
    for (const row of document.querySelectorAll('#main [data-id]')) {
        const body = row.querySelector('[data-pre-plain-text]');
        if (!body || body.closest('[data-id]') !== row) continue;
        const node = body.querySelector('.selectable-text');
        const text = node ? textOf(node).trim() : '';
        if (text) out.push(body.getAttribute('data-pre-plain-text').trim() + ' ' + text);
    }
    return out;
})()"""


PAGE_STATE_JS = r"""(() => {
    const text = document.body ? document.body.innerText : '';
    return {
        pane: !!document.querySelector('#pane-side'), main: !!document.querySelector('#main'),
        elsewhere: /open in another window/i.test(text), offline: /(computer|phone) not connected|trying to reconnect/i.test(text),
        qr: !document.querySelector('#pane-side') && /scan.*(qr|code)|link with phone number|use whatsapp on your phone/i.test(text),
        loading: !document.querySelector('#pane-side') && /loading your chats|downloading|end-to-end encrypted/i.test(text),
        dialog: (document.querySelector('[role=dialog]')?.innerText ?? '').slice(0, 160)
    };
})()"""
USE_HERE_JS = """(() => {
    const button = Array.from(document.querySelectorAll('button, [role=button]')).find(el => /^use here$/i.test(el.innerText.trim()));
    if (!button) return false;
    button.click();
    return true;
})()"""


def classify(state):
    """One word for the WhatsApp page: ready | elsewhere | qr | loading | offline | unknown (a dialog is reported next to it)."""
    if state.get("elsewhere"):
        return "elsewhere"
    if state.get("qr"):
        return "qr"
    if state.get("pane"):
        return "offline" if state.get("offline") else "ready"
    return "loading" if state.get("loading") else "unknown"


def page_state_whatsapp():
    """Read-only look at the single WhatsApp tab: {"state": word, "dialog": text} or {"state": "no tab"}."""
    tabs = _whatsapp_tabs(timeout=2)
    if len(tabs) != 1:
        return {"state": "multiple tabs" if tabs else "no tab", "dialog": ""}
    page = _Page(tabs[0]["webSocketDebuggerUrl"], timeout=3)
    try:
        raw = page.ev(PAGE_STATE_JS)
        return {"state": classify(raw), "dialog": raw.get("dialog", "")}
    finally:
        page.s.close()


def recover_whatsapp(state):
    """Fix what is safe to fix alone: 'WhatsApp is open in another window' -> Use here (MG's own Chrome profile). Never scans a QR code or accepts terms."""
    if state != "elsewhere":
        return False
    with _SEND_LOCK:
        return bool(_send_whatsapp(lambda page: {"ok": bool(page.ev(USE_HERE_JS))})["ok"])


def dedupe_tabs_whatsapp():
    """Two WhatsApp tabs break every send: keep the first tab that is ready (else the first one) and close the rest."""
    tabs = _whatsapp_tabs(timeout=2)
    if len(tabs) < 2:
        return 0
    ready = None
    for tab in tabs:
        page = _Page(tab["webSocketDebuggerUrl"], timeout=3)
        try:
            if classify(page.ev(PAGE_STATE_JS)) == "ready":
                ready = tab
                break
        except (OSError, ValueError, RuntimeError):
            pass
        finally:
            page.s.close()
    keep = ready or tabs[0]
    closed = 0
    for tab in tabs:
        if tab["id"] != keep["id"]:
            try:
                mgd_chrome.http("/json/close/" + tab["id"], timeout=3)
            except (OSError, ValueError):
                pass    # Chrome answers with plain text, not JSON
            closed += 1
    return closed


def selftest(page):
    """Calibration: does every selector this module relies on still work on the live page? Read-only, no navigation."""
    checks = {}

    def check(name, fn):
        try:
            checks[name] = bool(fn())
        except Exception:
            checks[name] = False
    check("pane_side", lambda: page.ev("!!document.querySelector('#pane-side')"))
    check("chat_titles", lambda: page.ev("document.querySelectorAll('#pane-side span[title]').length > 0"))
    check("chat_list_rows", lambda: all(row.get("name") for row in page.ev(CHAT_LIST_JS)) and page.ev(CHAT_LIST_JS))
    check("text_walker", lambda: page.ev("(" + TEXT_JS + ")({nodeType:1,tagName:'P',childNodes:[{nodeType:3,nodeValue:'ok',childNodes:[]},{tagName:'IMG',alt:'x',nodeType:1,childNodes:[]}]}) === 'ok" + "x\\n'"))
    if page.ev("!!document.querySelector('#main')"):
        check("header", lambda: page.ev(HEADER_JS))
        check("composer", lambda: page.ev("!!document.querySelector('#main footer [contenteditable=true]')"))
        check("message_rows", lambda: page.ev("document.querySelectorAll('#main [data-id]').length === 0 || document.querySelectorAll('#main [data-pre-plain-text]').length > 0"))
        check("rows_parse", lambda: isinstance(page.ev(ROWS_JS), list))
    return {"ok": all(checks.values()), "checks": checks}


def selftest_whatsapp():
    tabs = _whatsapp_tabs(timeout=2)
    if len(tabs) != 1:
        return {"ok": False, "checks": {"single_tab": False}}
    page = _Page(tabs[0]["webSocketDebuggerUrl"], timeout=3)
    try:
        return selftest(page)
    finally:
        page.s.close()


def _whatsapp_tabs(timeout=5):
    return [tab for tab in mgd_chrome.http("/json/list", timeout=timeout)
            if tab.get("type") == "page"
            and urlsplit(tab.get("url", "")).hostname == "web.whatsapp.com"]


def read_whatsapp():
    """Read message bubbles with their DOM IDs without switching tabs or chats."""
    tabs = _whatsapp_tabs(timeout=1)
    if len(tabs) != 1:
        return {"header": "multiple tabs" if tabs else "no tab", "self_chat": False}
    page = _Page(tabs[0]["webSocketDebuggerUrl"], timeout=1)
    try:
        return page.ev(INBOX_JS)
    finally:
        page.s.close()


def read_chat_whatsapp(name, limit=8):
    """The last `limit` messages of one chat as '[time, date] Sender: text' lines, then back to the self chat."""
    with _SEND_LOCK:
        def read(page):
            opened = open_chat(page, name, time.time, time.sleep)
            if not opened["ok"]:
                return opened
            try:
                messages, stable = [], 0
                for _ in range(10):    # the history renders a moment after the header: wait until the row count settles
                    time.sleep(0.4)
                    current = page.ev(RECENT_JS)
                    stable = stable + 1 if len(current) == len(messages) and current else 0
                    messages = current
                    if stable >= 2:
                        break
                return {"ok": True, "messages": messages[-limit:]}
            finally:
                try:
                    page.ev(f"{CHAT_CLICK_JS}(null)")
                except Exception:
                    pass
        return _send_whatsapp(read)


def read_chat_list(page):
    return page.ev(CHAT_LIST_JS)


def read_chat_list_whatsapp():
    """Take a read-only snapshot when the WhatsApp tab is available."""
    if not _SEND_LOCK.acquire(blocking=False):
        return []
    try:
        tabs = _whatsapp_tabs(timeout=1)
        if len(tabs) != 1:
            return []
        page = _Page(tabs[0]["webSocketDebuggerUrl"], timeout=1)
        try:
            return read_chat_list(page)
        finally:
            page.s.close()
    finally:
        _SEND_LOCK.release()


def clip(text):
    return text.strip()[:MAX_CHARS]


def _enter(page, modifiers):
    key = dict(key="Enter", code="Enter", windowsVirtualKeyCode=13, modifiers=modifiers)
    down = {"text": "\r"} if modifiers == 0 else {}
    page.call("Input.dispatchKeyEvent", dict(key, type="keyDown", **down))
    page.call("Input.dispatchKeyEvent", dict(key, type="keyUp"))


def send(page, text, now=time.time, sleep=time.sleep, timeout=10):
    text = clip(text)
    if not text:
        return {"ok": False, "error": "empty"}
    state = page.ev(STATE_JS)
    if not state["self_chat"]:
        return {"ok": False, "error": "not in self chat"}
    if not state["composer"]:
        return {"ok": False, "error": "no composer"}
    return _send(page, text, now, sleep, timeout)


def open_chat(page, name, now, sleep, timeout=8):
    error = page.ev(f"{CHAT_CLICK_JS}({json.dumps(name)})")
    if error:
        return {"ok": False, "error": error}
    deadline = now() + timeout
    while now() < deadline:
        if page.ev(HEADER_JS) == name:
            return {"ok": True}
        sleep(0.5)
    return {"ok": False, "error": "chat not open"}


def send_chat(page, name, text, now, sleep, timeout=10):
    try:
        text = clip(text)
        if not text:
            return {"ok": False, "error": "empty"}
        opened = open_chat(page, name, now, sleep)
        if not opened["ok"]:
            return opened
        return _send(page, text, now, sleep, timeout, name=name)
    finally:
        try:
            page.ev(f"{CHAT_CLICK_JS}(null)")
        except Exception:
            pass  # A failed return to self must not hide the send result.


def _chunks(paragraph, size=90):
    """Split at spaces into pieces of about `size` characters; the pieces join back to the exact paragraph."""
    if len(paragraph) <= 160:
        return [paragraph]
    pieces, current = [], ""
    for word in re.split(r"(?<= )", paragraph):
        if len(current) + len(word) > size and current:
            pieces.append(current)
            current = ""
        current += word
    return pieces + [current] if current else pieces


def _same(row, text):
    """Row text equals the sent text; a long message is folded to its start plus 'Read more', so that start must match (60+ chars)."""
    strip = lambda t: re.sub(r"[*_~`]", "", t).split()    # WhatsApp renders *bold*, _italic_, ~strike~ and `code` without the markers
    got, want = strip(row), strip(text)
    if got == want:
        return True
    if got[-2:] == ["Read", "more"]:
        got = got[:-2]
    folded = " ".join(got).rstrip("…").rstrip(".").rstrip()
    return len(folded) >= 60 and " ".join(want).startswith(folded)


def _send(page, text, now, sleep, timeout, name=None):
    if name is not None and page.ev(HEADER_JS) != name:
        return {"ok": False, "error": "chat not open"}
    if not page.ev(FOCUS_JS):
        return {"ok": False, "error": "no composer"}
    if page.ev(COMPOSER_JS).strip():    # a leftover draft must never be sent together with this text
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": "a", "code": "KeyA", "modifiers": 2, "commands": ["selectAll"]})
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8})
    for index, paragraph in enumerate(text.split("\n")):
        if index:
            _enter(page, modifiers=8)
        for chunk in _chunks(paragraph):
            page.call("Input.insertText", {"text": chunk})
            if len(paragraph) > 160:
                sleep(random.uniform(0.15, 0.45))    # a person does not paste a whole paragraph in one instant
    if page.ev(COMPOSER_JS).split() != text.split():
        for kind in ("keyDown", "keyUp"):    # never leave the half-typed draft standing in the owner's chat
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": "a", "code": "KeyA", "modifiers": 2, "commands": ["selectAll"]})
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8})
        return {"ok": False, "error": "draft mismatch"}
    if name is not None and page.ev(HEADER_JS) != name:
        return {"ok": False, "error": "chat not open"}
    existing = {row["id"] for row in page.ev(ROWS_JS)}
    if name is None and not page.ev(STATE_JS)["self_chat"]:
        return {"ok": False, "error": "not in self chat"}
    _enter(page, modifiers=0)
    deadline = now() + timeout
    while now() < deadline:
        if any(row["id"] not in existing and _same(row["text"], text) for row in page.ev(ROWS_JS)):
            if not page.ev(COMPOSER_JS).strip() and (name is None or page.ev(HEADER_JS) == name):
                return {"ok": True, "verified": True}
        sleep(0.5)
    return {"ok": False, "error": "unconfirmed"}


class _Page(mgd_chrome.WS):
    def ev(self, expr):
        return mgd_chrome.ev(self, expr)


def open_self(page, now, sleep, timeout=20):
    """Bring the WhatsApp tab back to the self chat: click the self row, else open /send?phone=<own number>."""
    def wait(secs):
        end = now() + secs
        while now() < end:
            if page.ev(STATE_JS)["self_chat"]:
                return True
            sleep(0.5)
        return False
    if page.ev(STATE_JS)["self_chat"]:
        return {"ok": True}
    if not page.ev(f"{CHAT_CLICK_JS}(null)") and wait(4):
        return {"ok": True}
    wid = page.ev("(localStorage.getItem('last-wid-md')||'').split(/[:@]/)[0].replace(/\\D/g,'')")
    if not wid:
        return {"ok": False, "error": "own number unknown"}
    page.call("Page.navigate", {"url": "https://web.whatsapp.com/send?phone=" + wid})
    return {"ok": True} if wait(timeout) else {"ok": False, "error": "self chat not open"}


def open_self_whatsapp():
    with _SEND_LOCK:
        return _send_whatsapp(lambda page: open_self(page, time.time, time.sleep))


def send_whatsapp(text):
    with _SEND_LOCK:
        return _send_whatsapp(lambda page: send(page, text))


def send_chat_whatsapp(name, text):
    with _SEND_LOCK:
        return _send_whatsapp(
            lambda page: send_chat(page, name, text, time.time, time.sleep))


def _send_whatsapp(sender):
    try:
        tabs = _whatsapp_tabs()
        if not tabs:
            return {"ok": False, "error": "no WhatsApp tab"}
        if len(tabs) != 1:
            return {"ok": False, "error": "multiple WhatsApp tabs"}
        page = _Page(tabs[0]["webSocketDebuggerUrl"])
        try:
            return sender(page)
        finally:
            page.s.close()
    except (OSError, ValueError, KeyError, RuntimeError):
        return {"ok": False, "error": "unconfirmed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text")
    result = send_whatsapp(parser.parse_args().text)
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
