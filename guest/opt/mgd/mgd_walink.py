#!/usr/bin/env python3
"""Link WhatsApp in Machine God's Chrome through the local QR popup."""
import argparse
import base64
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlparse

import mgd_chrome
import mgd_wasend

ORIGIN = "https://web.whatsapp.com"
QR_MARKERS = ("Scan to log in", "Zum Anmelden scannen")


def classify(text):
    text = text or ""
    if any(marker in text for marker in QR_MARKERS):
        return "qr"
    if any(marker in text for marker in ("messages are downloading", "Nachrichten werden heruntergeladen")):
        return "loading"
    if any(marker in text for marker in ("Ask Meta AI", "Updates in Status", "Search or start a new chat", "__MGD_CHATLIST__")):
        return "ready"
    return "unknown"


def link(page_text, show, done, now=time.time, sleep=time.sleep, timeout=300, poll=3):
    start = now()
    shown = False
    ready = 0
    while now() - start < timeout:
        try:
            state = classify(page_text())
        except Exception:
            state = "unknown"
        if state == "qr" and not shown:
            shown = True
            show()
        ready = ready + 1 if state == "ready" else 0
        if ready == 2:
            done(True, "WhatsApp is linked.")
            return {"ok": True, "state": "ready", "waited": now() - start}
        remaining = timeout - (now() - start)
        if remaining > 0:
            sleep(min(poll, remaining))
    done(False, "Timed out waiting for WhatsApp to link.")
    return {"ok": False, "state": "timeout", "waited": now() - start}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clear", action="store_true", help="clear WhatsApp Web site data before linking")
    parser.add_argument("--confirm", action="store_true", help="after linking, send one verified line into the owner's self chat")
    args = parser.parse_args()
    directory = Path(mgd_chrome.HOME) / "walink"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    qr_file = directory / "qr.png"
    qr_file.unlink(missing_ok=True)

    def publish(path, data):
        # Replace the file only after writing it, so the bridge sees a complete response.
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
            temp = Path(f.name)
            try:
                f.write(data)
                f.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)

    mgd_chrome.ensure()
    tab = next((t for t in mgd_chrome.http("/json/list")
                if t.get("type") == "page" and urlparse(t["url"]).hostname == "web.whatsapp.com"), None)
    if tab is None:
        tab = mgd_chrome.http("/json/new?" + ORIGIN, method="PUT")
    url = tab["webSocketDebuggerUrl"]
    page = mgd_chrome.WS(url, timeout=5)
    stop = threading.Event()
    worker = None

    def page_text():
        return mgd_chrome.ev(page, "document.body.innerText + (document.querySelector('#pane-side') ? '\\n__MGD_CHATLIST__' : '')")

    def qr_png():
        # Use a separate socket so both threads can receive their own CDP replies.
        capture = mgd_chrome.WS(url, timeout=5)
        try:
            clip = mgd_chrome.ev(capture, """(()=>{
                if(location.origin!=="https://web.whatsapp.com" ||
                   !["Scan to log in","Zum Anmelden scannen"].some(m=>document.body?.innerText.includes(m))) return null;
                const box=document.querySelector("canvas")?.getBoundingClientRect();
                if(!box?.width || !box.height) return null;
                const left=box.left+scrollX, top=box.top+scrollY;
                const x=Math.max(0,left-20), y=Math.max(0,top-20);
                return {x,y,width:left+box.width+20-x,height:top+box.height+20-y,scale:3};
            })()""")
            if clip:
                screenshot = capture.call("Page.captureScreenshot", {"format": "png", "clip": clip})
                return base64.b64decode(screenshot["data"])
            return None
        finally:
            capture.s.close()

    def refresh():
        while not stop.is_set():
            try:
                png = qr_png()
            except (OSError, EOFError, RuntimeError, ValueError, KeyError):
                png = None
            if png:
                publish(qr_file, png)
            else:
                qr_file.unlink(missing_ok=True)
            stop.wait(2)

    def show():
        nonlocal worker
        body = {"tool": "ask_user", "args": {
            "question": "Scan the QR code with your phone: WhatsApp > Settings > Linked devices > Link a device",
            "options": ["Cancel", "Later"], "show": "qr", "why": "only you can scan this",
        }}
        request = urllib.request.Request("http://127.0.0.1:8865/call", json.dumps(body).encode(),
                                         {"X-MGD": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5):
            pass
        worker = threading.Thread(target=refresh, daemon=True)
        worker.start()

    def done(ok, msg):
        publish(directory / "result.json", json.dumps({"ok": ok, "msg": msg}).encode())
        print(msg)

    try:
        if args.clear:
            page.call("Storage.clearDataForOrigin", {"origin": ORIGIN, "storageTypes": "all"})
            page.call("Page.reload")
        page.call("Page.bringToFront")
        if not link(page_text, show, done, timeout=1800)["ok"]:
            return 1
        if args.confirm:    # own account, one line, delivery proven by mgd_wasend before it says ok
            wid = mgd_chrome.ev(page, "(localStorage.getItem('last-wid-md')||'').split(/[:@]/)[0].replace(/\\D/g,'')")
            page.call("Page.navigate", {"url": ORIGIN + "/send?phone=" + wid})
            time.sleep(12)
            sender = mgd_wasend._Page(url, timeout=5)
            r = mgd_wasend.send(sender, "MG: WhatsApp ist verbunden. Du kannst mir hier jederzeit schreiben, ich antworte.")
            sender.s.close()
            print("confirm:", r)
            return 0 if r.get("ok") else 2
        return 0
    finally:
        stop.set()
        if worker is not None:
            worker.join()
        qr_file.unlink(missing_ok=True)
        page.s.close()


if __name__ == "__main__":
    raise SystemExit(main())
