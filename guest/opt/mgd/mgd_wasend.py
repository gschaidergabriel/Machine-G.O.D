#!/usr/bin/env python3
"""Send one message to the open WhatsApp self-chat and verify it in the page."""
import argparse
import json
import time
from urllib.parse import urlsplit

import mgd_chrome


MAX_CHARS = 1000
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
    if not state["composer"] or not page.ev(FOCUS_JS):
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
    _enter(page, modifiers=0)
    deadline = now() + timeout
    while now() < deadline:
        if any(row.startswith(text[:60]) for row in page.ev(ROWS_JS)):
            if not page.ev(COMPOSER_JS).strip():
                return {"ok": True, "verified": True}
        sleep(0.5)
    return {"ok": False, "error": "unconfirmed"}


class _Page(mgd_chrome.WS):
    def ev(self, expr):
        return mgd_chrome.ev(self, expr)


def send_whatsapp(text):
    try:
        tabs = mgd_chrome.http("/json/list")
        tab = next((tab for tab in tabs
                    if tab.get("type") == "page"
                    and urlsplit(tab.get("url", "")).hostname == "web.whatsapp.com"), None)
        if tab is None:
            return {"ok": False, "error": "no WhatsApp tab"}
        page = _Page(tab["webSocketDebuggerUrl"])
        try:
            return send(page, text)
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
