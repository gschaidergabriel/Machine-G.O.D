#!/usr/bin/env python3
"""Send one WhatsApp message and verify it in the page."""
import argparse
import json
import threading
import time
from urllib.parse import urlsplit

import mgd_chrome


MAX_CHARS = 1000
_SEND_LOCK = threading.Lock()
HEADER_JS = r"""(document.querySelector('#main header')?.innerText ?? '').split(/\r?\n/, 1)[0]"""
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
COMPOSER_JS = """document.querySelector('#main footer [contenteditable=true]')?.innerText ?? ''"""
ROWS_JS = """Array.from(document.querySelectorAll('#main [role=row]'))
    .slice(-3).map(row => row.innerText)"""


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
        page.call("Input.insertText", {"text": paragraph})
    if page.ev(COMPOSER_JS).split() != text.split():
        return {"ok": False, "error": "draft mismatch"}
    if name is not None and page.ev(HEADER_JS) != name:
        return {"ok": False, "error": "chat not open"}
    _enter(page, modifiers=0)
    deadline = now() + timeout
    while now() < deadline:
        if any(row.startswith(text[:60]) for row in page.ev(ROWS_JS)):
            if not page.ev(COMPOSER_JS).strip() and (name is None or page.ev(HEADER_JS) == name):
                return {"ok": True, "verified": True}
        sleep(0.5)
    return {"ok": False, "error": "unconfirmed"}


class _Page(mgd_chrome.WS):
    def ev(self, expr):
        return mgd_chrome.ev(self, expr)


def send_whatsapp(text):
    with _SEND_LOCK:
        return _send_whatsapp(lambda page: send(page, text))


def send_chat_whatsapp(name, text):
    with _SEND_LOCK:
        return _send_whatsapp(
            lambda page: send_chat(page, name, text, time.time, time.sleep), single_tab=True)


def _send_whatsapp(sender, single_tab=False):
    try:
        tabs = (tab for tab in mgd_chrome.http("/json/list")
                if tab.get("type") == "page"
                and urlsplit(tab.get("url", "")).hostname == "web.whatsapp.com")
        tab = next(tabs, None)
        if tab is None:
            return {"ok": False, "error": "no WhatsApp tab"}
        if single_tab and next(tabs, None) is not None:
            return {"ok": False, "error": "multiple WhatsApp tabs"}
        page = _Page(tab["webSocketDebuggerUrl"])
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
