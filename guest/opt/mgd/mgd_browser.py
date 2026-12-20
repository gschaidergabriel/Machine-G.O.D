#!/usr/bin/env python3
"""mgd_browser: host-side bridge from Machine God (the VM) to the user's Chrome through the Claude-in-Chrome native-host sockets.
The guest reaches it at http://10.0.2.100:8865 (QEMU guestfwd); it also answers on 127.0.0.1:8865. Stdlib only.
Rules (all enforced here, on the host, not by the guest):
- a host name must be consented first (~/mgd/browser_consent.json: {"hosts": {"web.whatsapp.com": "write"}}); default: nothing
- "read" hosts: navigate + read_page/get_page_text/find/scroll. "write" hosts additionally click/type/key/form_input (this is how a message is sent)
- tabs are only touched when this bridge opened/navigated them itself (tabId -> host map), never a tab it does not know
- no screenshots/zoom (Retina rule: text only), no javascript_tool, no file upload, no tab closing
- every call is logged (host, tool, short args) to ~/mgd/eos/run/browser-audit.jsonl
- ask_user {question, options[], kind, why} opens the animated popup window; ask_result {id, wait<=25} returns the human's choice
- notify_user {message}: desktop popup for the human (log in, captcha); the guest never types passwords\nCLI: mgd_browser.py status | allow HOST read|write | deny HOST | serve [PORT]"""
import base64
import glob
import json, random
import os
import re
import socket
import subprocess
import struct
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_chrome
import mgd_chromeview
import mgd_popup
import mgd_wasend
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

MGD_HOME = os.environ.get("MGD_HOME", os.path.expanduser("~/mgd"))
CONSENT = os.path.join(MGD_HOME, "browser_consent.json")
AUDIT = os.path.join(MGD_HOME, "eos", "run", "browser-audit.jsonl")
READ_TOOLS = {"read_page", "get_page_text", "find", "read_console_messages", "read_network_requests"}
WRITE_TOOLS = {"form_input", "resize_window"}   # javascript_tool stays OFF the list on purpose (owner policy, test_write_host_types_but_no_screenshot_or_js): mgd_chrome.js_tool exists, the bridge refuses it
READ_ACTIONS = {"scroll", "scroll_to", "wait", "hover"}
WRITE_ACTIONS = {"left_click", "right_click", "left_click_drag", "double_click", "triple_click", "type", "key"}
tabs = {}   # tabId -> host, filled only by this bridge's own navigate / tabs_create calls


GUEST_MARK = os.environ.get("MGD_GUEST_MARK", "/opt/mgd/mgd-gui.py")


def in_guest():
    """true inside the VM: consent for host-browser access is Andreas' decision on the HOST (~/mgd/browser_consent.json). A file written in the guest (by the guest agent itself) never counts (bug 12.12.: MGD wrote its own consent files)."""
    return os.path.exists(GUEST_MARK) and not os.environ.get("MGD_CONSENT_HOST")


def consent():
    if in_guest():
        return {}
    try:
        return json.load(open(CONSENT)).get("hosts", {})
    except (OSError, ValueError):
        return {}


def wa_chat_allowed(name):
    if not isinstance(name, str) or not name:
        return False
    try:
        with open(os.path.join(MGD_HOME, "wa_chats.json"), encoding="utf-8") as f:
            names = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(names, list) and name in names


def save_consent(hosts):
    os.makedirs(os.path.dirname(CONSENT), exist_ok=True)
    json.dump({"hosts": hosts}, open(CONSENT, "w"), indent=1)


def audit(**kw):
    try:
        os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
        with open(AUDIT, "a") as f:
            f.write(json.dumps(dict(kw, ts=time.time()), ensure_ascii=False)[:1500] + "\n")
    except OSError:
        pass


BACKEND = os.environ.get("MGD_BROWSER_BACKEND", "own")   # own = Machine God's own Chrome (mgd_chrome.py); claude = the user's Chrome via the Claude extension sockets


def ext_call(tool, args, timeout=60):
    return mgd_chrome.call(tool, args) if BACKEND == "own" else ext_call_claude(tool, args, timeout)


def ext_call_claude(tool, args, timeout=60):
    """One execute_tool round trip on the first native-host socket that answers (4-byte LE length + JSON)."""
    last = "no bridge socket (is Chrome with the Claude extension running? try frank-ext-wake)"
    socks = glob.glob("/tmp/claude-mcp-browser-bridge-%s/*.sock" % os.environ.get("USER", ""))
    for p in sorted(socks, key=os.path.getmtime, reverse=True):
        try:
            s = socket.socket(socket.AF_UNIX)
            s.settimeout(timeout)
            s.connect(p)
            m = json.dumps({"method": "execute_tool", "params": {"tool": tool, "args": args}}).encode()
            s.sendall(struct.pack("<I", len(m)) + m)
            h = b""
            while len(h) < 4:
                c = s.recv(4 - len(h))
                if not c:
                    raise EOFError
                h += c
            n, d = struct.unpack("<I", h)[0], b""
            while len(d) < n:
                c = s.recv(n - len(d))
                if not c:
                    break
                d += c
            return json.loads(d.decode())
        except (OSError, EOFError, ValueError) as e:
            last = "%s: %s" % (p, e)
    return {"error": last}


def host_of(url):
    return (urlparse(url if "://" in url else "https://" + url).hostname or "").lower()


ACTION_ALIASES = {"click": "left_click", "leftclick": "left_click", "left-click": "left_click", "doubleclick": "double_click", "double-click": "double_click", "tripleclick": "triple_click", "keypress": "key", "press": "key", "typing": "type"}


PACE = {"min": 4.0, "jitter": 3.0, "now": time.time, "sleep": time.sleep, "last": {}}


def pace_wait(tool, host):
    """Polite browsing: a person opens one page at a time and reads it. Space page loads to the same host (min + jitter seconds); no identity faking."""
    if tool not in ("navigate", "tabs_create_mcp") or not host:
        return 0.0
    gap = PACE["min"] + random.uniform(0, PACE["jitter"])
    wait = max(0.0, PACE["last"].get(host, 0.0) + gap - PACE["now"]())
    if wait:
        PACE["sleep"](wait)
    PACE["last"][host] = PACE["now"]()
    return wait


def normalize(tool, args):
    """The model guesses names; map the common ones to the real Chrome tool names (the allow-list still applies to the result)."""
    if tool == "computer":
        a = str(args.get("action", "")).strip().lower()
        args["action"] = ACTION_ALIASES.get(a, a)
        c = args.get("coordinate")
        if isinstance(c, str):
            try:
                v = json.loads(c.replace("'", '"'))
                args["coordinate"] = [v["x"], v["y"]] if isinstance(v, dict) else v
            except (ValueError, KeyError, TypeError):
                pass
        elif isinstance(c, dict) and "x" in c and "y" in c:
            args["coordinate"] = [c["x"], c["y"]]
    if tool == "find" and "query" not in args and "text" in args:
        args["query"] = args.pop("text")
    return args


def remember_wa_sent(text):
    """The WhatsApp watcher reads this list: text Machine God sent himself must never come back from the self chat as a new command."""
    path = os.path.join(MGD_HOME, "wachat", "bridge_sent.json")
    try:
        with open(path) as f:
            sent = json.load(f)
    except (OSError, ValueError):
        sent = []
    sent = (sent if isinstance(sent, list) else [])[-49:] + [mgd_wasend.clip(text)]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(sent, f, ensure_ascii=False)
    os.chmod(path + ".tmp", 0o600)
    os.replace(path + ".tmp", path)


def check(tool, args):
    """(host, None) when allowed, else (None, reason)."""
    hosts = consent()
    if tool in ("wa_send_self", "wa_send_chat"):
        h = "web.whatsapp.com"
        if hosts.get(h) != "write":
            return None, "host %r requires write consent (mgd_browser.py allow HOST write)" % h
        if tool == "wa_send_chat" and not wa_chat_allowed(args.get("chat")):
            return None, "chat requires an exact match in wa_chats.json"
        return h, None
    if tool in ("see", "see_screen"):
        return "", None
    if tool in ("navigate", "tabs_create_mcp"):
        if tool == "tabs_create_mcp" and not args.get("url"):
            return "", None
        h = host_of(args.get("url", ""))
        if h == "web.whatsapp.com":    # every navigate reloaded WhatsApp Web (looked like a new login, 'Use here' takeover): only the wa_* tools touch it
            return None, "WhatsApp Web is never navigated or opened by hand: use wa_send_chat / wa_send_self"
        return (h, None) if h in hosts else (None, "host %r has no consent (mgd_browser.py allow HOST read|write)" % h)
    if tool == "tabs_context_mcp":
        return "", None
    h = tabs.get(str(args.get("tabId")))
    if h is None:
        return None, "unknown tab: open it through this bridge first (navigate)"
    mode = hosts.get(h)
    if mode is None:
        return None, "consent for %r was withdrawn" % h
    write = mode == "write"
    if tool in READ_TOOLS or (tool in WRITE_TOOLS and write):
        return h, None
    if tool == "computer":
        a = args.get("action", "")
        if a in READ_ACTIONS or (a in WRITE_ACTIONS and write):
            return h, None
        return None, "computer action %r not allowed on %s (%s)" % (a, h, mode)
    return None, "tool %r not allowed" % tool


def notify_user(message):
    """A popup on the host desktop: the guest asks the human for something only he can do (log in, solve a captcha)."""
    msg = " ".join(str(message).split())[:300] or "Machine God needs you"
    audit(tool="notify_user", message=msg)
    try:
        subprocess.Popen(["notify-send", "-a", "Machine God", "-u", "critical", "Machine God needs you", msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
    return 200, {"result": "popup sent", "message": msg}


asks = {}   # id -> ask dict; the human answers in the popup window, the guest polls ask_result
PORT = [8865]


def open_popup(a):
    """Animated terminal-style window (Chrome --app, own profile) + a desktop notification as backup."""
    url = "http://127.0.0.1:%d/popup/%s?t=%s" % (PORT[0], a["id"], a["token"])
    size = "900,1000" if a.get("qr") else "620,780"
    try:
        subprocess.Popen(["google-chrome", "--app=" + url, "--window-size=" + size, "--user-data-dir=" + os.path.join(MGD_HOME, "popup-profile"),
                          "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass
    msg = (a["question"][:200] + " (popup window: " + url.split("?")[0] + ")")
    try:
        subprocess.Popen(["notify-send", "-a", "Machine God", "-u", "critical", "Machine God needs you", msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def open_own_chrome(url, runner=subprocess.Popen):
    """The owner's own Chrome (default profile, new window); only http(s) URLs or the blank start page."""
    u = (url or "").strip()
    if u and not re.match(r"https?://[^\s]+$", u):
        return 400, {"error": "only http(s) urls"}
    try:
        runner(["google-chrome", "--new-window"] + ([u] if u else []), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return 500, {"error": "chrome not found: %s" % e}
    return 200, {"ok": True}


def show_mgd_chrome(url=None, runner=subprocess.Popen, launcher=None):
    """Machine God's own Chrome as its own, separate window (not embedded in the Desk): start it if needed, else bring it forward; optional http(s) URL as new tab."""
    u = (url or "").strip()
    if u and not re.match(r"https?://[^\s]+$", u):
        return 400, {"error": "only http(s) urls"}
    launcher = launcher or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "bin", "mgd-chrome")
    if not os.path.isfile(launcher):
        return 500, {"error": "launcher missing"}
    try:
        runner([launcher] + ([u] if u else []), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return 500, {"error": "launcher failed: %s" % e}
    return 200, {"ok": True}


def ask_user(args, opener=open_popup):
    q = " ".join(str(args.get("question", "")).split())[:600]
    opts = [" ".join(str(o).split())[:80] for o in (args.get("options") or ["Allow", "Deny"])][:6]
    if not q or len(opts) < 2:
        return 400, {"error": "ask_user needs question and at least two options"}
    a = {"id": "a%d" % int(time.time() * 1000), "token": os.urandom(12).hex(), "question": q, "options": opts,
         "kind": str(args.get("kind", "question"))[:20], "why": str(args.get("why", ""))[:300], "answer": None}
    if args.get("show") == "qr":
        a["qr"] = True
    asks[a["id"]] = a
    audit(tool="ask_user", id=a["id"], question=q[:200], options=opts)
    opener(a)
    return 200, {"id": a["id"], "result": "asked; call ask_result with this id until answered"}


def ask_result(args):
    a, end = asks.get(str(args.get("id", ""))), time.time() + min(float(args.get("wait", 0) or 0), 25)
    while a and a["answer"] is None and time.time() < end:
        time.sleep(0.5)
    if not a:
        return 404, {"error": "unknown ask id"}
    return 200, {"answered": a["answer"] is not None, "answer": a["answer"]}


MAX_CHAT = 2000
VOICE_BLOCKED = os.path.join(MGD_HOME, "voice_blocked")      # owner kill switch (docs/VOICE-DESIGN.md section 16): the GUI creates/removes it through /voice/block
POPUP_SPEAK = os.path.join(MGD_HOME, "popup_speak")          # setting: speak the question aloud when a popup appears (off by default)


def _voice_up():
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 8872), timeout=1):
            return True
    except OSError:
        return False


def voice_state():
    return {"blocked": os.path.exists(VOICE_BLOCKED), "popup_speak": os.path.exists(POPUP_SPEAK), "live": "stub"}


def voice_set(which, on):
    """create/remove one of the two owner flags; only the GUI origin reaches this (checked in the handler), never the guest"""
    path = {"block": VOICE_BLOCKED, "popup-speak": POPUP_SPEAK}.get(which)
    if not path:
        return 404, {"error": "unknown switch"}
    if on:
        open(path, "a").close()
    elif os.path.exists(path):
        os.remove(path)
    audit(tool="voice_switch", switch=which, on=bool(on))
    return 200, voice_state()


def gui_forward(aid, timeout=150):
    """Default forwarder of the popup chat: one Machine God chat conversation per popup (the GUI's own /api/chat job channel)."""
    import urllib.request

    def call(path, body=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (GUI_PORT, path), data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")

    def forward(text):
        r = call("/api/chat/send", {"text": text, "conv": "popup-" + aid})
        job, after, out, end = r.get("job"), 0, [], time.time() + timeout
        if not job:
            return {"reply": "(chat unavailable: %s)" % str(r.get("error", "no job"))[:120]}
        while time.time() < end:
            p = call("/api/chat/poll?job=%s&after=%d" % (job, after))
            out += [e.get("text", "") for e in p.get("events", []) if e.get("kind") == "text"]
            after = p.get("next", after)
            if p.get("done"):
                break
            time.sleep(1)
        return {"reply": "\n".join(t for t in out if t).strip() or "(no answer yet)"}
    return forward


def popup_chat(aid, token, text, forward=None):
    """POST /popup/<id>/chat: the human talks to Machine God from inside the popup. Token-bound to one open ask; text is capped; returns (status, json)."""
    a = asks.get(str(aid))
    if not a or not token or token != a.get("token"):
        return 403, {"error": "forbidden"}
    text = " ".join(str(text or "").split()) if "\n" not in str(text or "") else str(text).strip()
    if not text:
        return 400, {"error": "empty message"}
    if len(text) > MAX_CHAT:
        return 400, {"error": "message too long (max %d)" % MAX_CHAT}
    audit(tool="popup_chat", id=aid, chars=len(text))
    try:
        return 200, (forward or gui_forward(aid))(text)
    except Exception as e:
        return 502, {"error": "chat failed: " + str(e)[:120]}


# ---- the owner's view of what Machine God is doing in his Chrome (read by the Machine God extension about once a second, loopback only) ----
AGENT = {"stop": False, "last": 0.0, "busy": 0, "tabs": {}, "now": time.time}   # tabs: CDP target id -> last touch
IDLE = 6.0            # seconds after the last browser call during which he still counts as working
TAB_TTL = 1800.0      # a tab he touched stays in the blue group this long
STOP_BLOCKS = (WRITE_TOOLS | {"navigate", "tabs_create_mcp", "wa_send_self", "wa_send_chat"})
SETUP_BASE = "http://127.0.0.1:%d" % int(os.environ.get("MGD_SETUP_PORT", "8879"))


def stop_blocks(tool, args):
    """while the owner's Stop is on, everything that changes anything is refused (reading stays possible)"""
    if tool in STOP_BLOCKS:
        return True
    return tool == "computer" and str(args.get("action", "")) in WRITE_ACTIONS | {"scroll", "scroll_to"}


def gui_json(path, body=None, timeout=1.5):
    import urllib.request
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (GUI_PORT, path), data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


_GUI = {"t": 0.0, "running": []}


def gui_running():
    """chat jobs that are running right now (GUI /api/chat/status), asked at most once a second"""
    if AGENT["now"]() - _GUI["t"] > 1.0:
        _GUI["t"] = AGENT["now"]()
        try:
            _GUI["running"] = list(gui_json("/api/chat/status").get("running") or [])
        except Exception:
            _GUI["running"] = []
    return _GUI["running"]


def agent_touch(tool, args):
    t = mgd_chrome.ids.get(str(args.get("tabId", "")))
    if t:
        AGENT["tabs"][t] = AGENT["now"]()


def agent_state(tab_list=None):
    """{active, stopped, tabs:[{id,url}]}: active = a browser call is running, ran a moment ago, or a chat job is running"""
    now = AGENT["now"]()
    for k in [k for k, v in AGENT["tabs"].items() if now - v > TAB_TTL]:
        AGENT["tabs"].pop(k, None)
    try:
        listed = tab_list if tab_list is not None else mgd_chrome.http("/json/list", timeout=1.5)
    except Exception:
        listed = []
    tabs = [{"id": x["id"], "url": x.get("url", "")} for x in listed if x.get("id") in AGENT["tabs"] and x.get("type", "page") == "page"]
    running = gui_running()
    return {"active": (AGENT["busy"] > 0 or now - AGENT["last"] < IDLE or bool(running)) and not AGENT["stop"], "stopped": AGENT["stop"], "chat_running": bool(running), "tabs": tabs}


def agent_stop():
    """the owner's Stop: refuse every write action from now on, end a running move/type at once, cancel the running chat jobs"""
    AGENT["stop"] = True
    mgd_chrome.ABORT.set()
    cancelled = 0
    for jid in list(gui_running()):
        try:
            gui_json("/api/chat/cancel", {"job": jid})
            cancelled += 1
        except Exception:
            pass
    _GUI["t"] = 0.0
    audit(tool="agent_stop", cancelled=cancelled)
    return {"stopped": True, "cancelled": cancelled}


def agent_resume():
    AGENT["stop"] = False
    mgd_chrome.ABORT.clear()
    audit(tool="agent_resume")
    return {"stopped": False}


def setup_proxy(path, body=None):
    """The extension's 'import cookies' button talks to the setup API (127.0.0.1:8879) through here: that API only accepts the Machine God page origins. Cookie VALUES never pass
    this bridge (the setup API answers with domains and counts only); only counts are written to the audit log."""
    import urllib.request
    hdr = {"X-MGD": "1", "Origin": "http://127.0.0.1:%d" % GUI_PORT, "Content-Type": "application/json"}
    req = urllib.request.Request(SETUP_BASE + path, data=None if body is None else json.dumps(body).encode(), headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read() or b"{}")
    except Exception as e:
        return 502, {"error": "setup service not reachable: %s" % str(e)[:120]}
    if path.endswith("/import"):
        audit(tool="cookie_import", imported=out.get("imported"), sent=out.get("sent"), skipped=out.get("skipped"), profiles=out.get("profiles"))
    return 200, out


def handle_batch(actions):
    """Chrome-style browser_batch: [{name, input}] run one after the other, stop at the first error; EACH item goes through handle_call, so consent and audit apply per item.
    Nesting is refused. -> (200, {"results": [[code, result], ...]})"""
    results = []
    for it in (actions if isinstance(actions, list) else [])[:50]:
        name = (it or {}).get("name", "") if isinstance(it, dict) else ""
        if name == "browser_batch":
            results.append([400, {"error": "browser_batch cannot be nested"}])
            break
        code, r = handle_call({"tool": name, "args": (it.get("input") or {}) if isinstance(it, dict) else {}})
        results.append([code, r])
        if code != 200 or (isinstance(r, dict) and "error" in r):
            break
    return 200, {"results": results}


def handle_call(body):
    tool, args = body.get("tool", ""), dict(body.get("args") or {})
    if tool == "browser_batch":
        return handle_batch(args.get("actions"))
    if tool == "notify_user":
        return notify_user(args.get("message", ""))
    if tool == "ask_user":
        return ask_user(args)
    if tool == "ask_result":
        return ask_result(args)
    args = normalize(tool, args)
    host, why = check(tool, args)
    if tool in ("wa_send_self", "wa_send_chat"):
        text = args.get("text")
        text = text if isinstance(text, str) else ""
        short = {"chars": len(mgd_wasend.clip(text))}
        if tool == "wa_send_chat":
            chat = args.get("chat")
            short["chat"] = chat if isinstance(chat, str) else ""
    else:
        short = {k: str(v)[:160] for k, v in args.items()}
    if why:
        audit(tool=tool, args=short, denied=why)
        return 403, {"error": why}
    if AGENT["stop"] and stop_blocks(tool, args):
        audit(tool=tool, args=short, denied="stopped by the owner")
        return 423, {"error": "stopped by the owner (Stop button in the Machine God side panel); he has to press resume or write a new message"}
    if tool not in ("tabs_context_mcp", "see", "see_screen"):
        AGENT["last"] = AGENT["now"]()
    if tool in ("wa_send_self", "wa_send_chat"):
        if not short["chars"]:
            result = {"ok": False, "error": "empty"}
        elif tool == "wa_send_chat":
            result = mgd_wasend.send_chat_whatsapp(chat, text)
        else:
            result = mgd_wasend.send_whatsapp(text)
        audit(tool=tool, host=host, args=short, ok=result["ok"])
        return 200, result
    if tool == "see":
        audit(tool="see", host="", args=short)
        return 200, _handle_see()
    if tool == "see_screen":
        audit(tool="see_screen", host="", args=short)
        return 200, _handle_see_screen()
    pace_wait(tool, host)
    AGENT["busy"] += 1
    try:
        r = ext_call(tool, args)
    finally:
        AGENT["busy"] -= 1
        AGENT["last"] = AGENT["now"]()
    audit(tool=tool, host=host, args=short, ok="error" not in r)
    if tool in ("navigate", "tabs_create_mcp") and host and "error" not in r:
        ids = {str(args.get("tabId", ""))} | set(re.findall(r"[Tt]ab\s?(?:[Ii][Dd])?\D{0,6}(\d{3,})", json.dumps(r)))
        for tid in ids - {""}:
            tabs[tid] = host
            agent_touch(tool, {"tabId": tid})
    agent_touch(tool, args)
    return 200, r


def _handle_see():
    """Return mgd_see.view for consented tabs: tabs, page text, OCR of active consented tab."""
    import mgd_chromeview
    import mgd_see
    hosts = consent()
    all_tabs = mgd_chromeview.tabs()
    if all_tabs and not any(t.get("active") for t in all_tabs):
        all_tabs[0]["active"] = True          # Chrome's /json/list puts the most recently used page first
    # page text for consented tabs
    def text_fn(tid):
        try:
            mc, x = mgd_chromeview._page(tid)
            w = mc.WS(x["webSocketDebuggerUrl"])
            try:
                return (w.call("Runtime.evaluate", {"expression": "document.body.innerText", "returnByValue": True})["result"].get("value") or "")[:50000]
            finally:
                w.s.close()
        except Exception:
            return ""
    # OCR of active consented tab screenshot
    def ocr_fn(tid):
        try:
            mc, x = mgd_chromeview._page(tid)
            w = mc.WS(x["webSocketDebuggerUrl"])
            try:
                png_b64 = w.call("Page.captureScreenshot", {"format": "png"})["data"]
                import base64
                png_bytes = base64.b64decode(png_b64)
                return mgd_see.ocr_png(png_bytes, lambda b: _run_tesseract(b))
            finally:
                w.s.close()
        except Exception:
            return ""
    return mgd_see.view(all_tabs, hosts, text_fn, ocr_fn, limit=3000)


def _handle_see_screen():
    """Return mgd_see.screen_view using the retina unix socket."""
    import mgd_see
    return mgd_see.screen_view(mgd_see.read_retina_text)


def _run_tesseract(png_bytes):
    import subprocess
    try:
        p = subprocess.Popen(["tesseract", "stdin", "stdout", "-l", "deu+eng"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        out, _ = p.communicate(png_bytes, timeout=10)
        return out.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


GUI_PORT = int(os.environ.get("MGD_GUI_PORT", "8861"))
DESK_PORT = int(os.environ.get("MGD_DESK_PORT", "8867"))   # the Desk page (mgd-desk.service) embeds the same Chrome view


class H(BaseHTTPRequestHandler):
    def gui(self):
        """The GUI page (the only web origin allowed to see/drive the Chrome view)."""
        return self.headers.get("Origin") in tuple("http://%s:%d" % (h, port) for port in (GUI_PORT, DESK_PORT) for h in ("127.0.0.1", "localhost"))

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin"))
        self.send_header("Vary", "Origin")

    def ext_ok(self):
        """the Machine God extension (chrome-extension://<its id>): a web page cannot forge this origin"""
        o = self.headers.get("Origin", "")
        eid = mgd_chrome.ext_id()
        return o == "chrome-extension://" + eid

    def agent_ok(self):
        """/agent/*: custom header X-MGD (a web page cannot send it without a preflight that is refused) and no foreign origin"""
        o = self.headers.get("Origin")
        return self.headers.get("X-MGD") == "1" and (not o or self.gui() or self.ext_ok())

    def agent(self, method, path):
        if not self.agent_ok():
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20000)) or b"{}") if method == "POST" else {}
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if method == "GET" and path == "/agent/state":
            code, r = 200, agent_state()
        elif method == "POST" and path == "/agent/stop":
            code, r = 200, agent_stop()
        elif method == "POST" and path == "/agent/resume":
            code, r = 200, agent_resume()
        elif method == "GET" and path in ("/agent/setup/state", "/agent/setup/browsers"):
            code, r = setup_proxy("/setup/chrome/" + path.rsplit("/", 1)[1])
        elif method == "POST" and path == "/agent/setup/import":
            code, r = setup_proxy("/setup/chrome/import", {"nonce": body.get("nonce"), "selection": body.get("selection")})
        else:
            code, r = 404, {"error": "not found"}
        b = json.dumps(r).encode()
        self.send_response(code)
        if self.headers.get("Origin"):
            self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        if not (self.gui() or (urlparse(self.path).path.startswith("/agent/") and self.ext_ok())):
            return self._send(403, {"error": "forbidden"})
        self.send_response(204)
        self.cors()
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.end_headers()

    def view_get(self, path, qs):
        if path == "/view/tabs":
            b = json.dumps({"tabs": mgd_chromeview.tabs()}).encode()
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            return self.end_headers() or self.wfile.write(b)
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        def write(b):
            self.wfile.write(b)
            self.wfile.flush()
        try:
            mgd_chromeview.stream(write, qs.get("id", [""])[0])
        except (OSError, EOFError, KeyError, RuntimeError):
            pass

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        path0 = urlparse(self.path).path
        if path0.startswith("/agent/"):
            return self.agent("GET", path0)
        if path0 in ("/view/tabs", "/view/stream") and self.gui():
            return self.view_get(path0, parse_qs(urlparse(self.path).query))
        if path0 == "/voice/state" and self.gui():
            return self._voice(path0)
        if self.headers.get("Origin"):   # a web page in the host browser must never drive this
            return self._send(403, {"error": "forbidden"})
        path, qs = urlparse(self.path).path, parse_qs(urlparse(self.path).query)
        m = re.fullmatch(r"/popup/(a\d+)(?:/(qr\.png|status))?", path)
        if m:
            a = asks.get(m.group(1))
            if not a or qs.get("t", [""])[0] != a["token"]:
                return self._send(403, {"error": "forbidden"})
            resource = m.group(2)
            if resource == "qr.png":
                if not a.get("qr"):
                    return self._send(404, {"error": "not found"})
                capture = a.get("qr_png")
                try:
                    if callable(capture):
                        b = capture()
                    else:
                        with open(os.path.join(MGD_HOME, "walink", "qr.png"), "rb") as f:
                            b = f.read()
                except Exception:
                    b = None
                if not b:
                    return self._send(404, {"error": "QR unavailable"})
                content_type = "image/png"
            elif resource == "status":
                answered = a["answer"] is not None
                if a.get("qr") and not answered:
                    try:
                        with open(os.path.join(MGD_HOME, "walink", "result.json")) as f:
                            if os.fstat(f.fileno()).st_mtime > int(a["id"][1:]) / 1000:
                                result = json.load(f)
                                answered = isinstance(result, dict) and result.get("ok") is True
                    except (OSError, ValueError):
                        pass
                b = json.dumps({"answered": answered}).encode()
                content_type = "application/json"
            else:
                b = mgd_popup.render(dict(a, **{k: voice_state()[k] for k in ("blocked", "popup_speak")})).encode()
                content_type = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(b)
        if path == "/health":
            return self._send(200, {"ok": True})
        if path == "/consent":
            return self._send(200, {"hosts": consent(), "tabs": tabs})
        self._send(404, {"error": "not found"})

    def _chat(self, aid):
        """The popup page chats with a same-origin POST (token-bound); the guest never sends Origin."""
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 16384)) or b"{}")
        except ValueError:
            body = {}
        if self.headers.get("Origin") != "http://127.0.0.1:%d" % PORT[0]:
            return self._send(403, {"error": "forbidden"})
        self._send(*popup_chat(aid, body.get("t"), body.get("text")))

    def _voice(self, path, body=None):
        """Voice switches for the GUI (and only the GUI origin): state, block, popup-speak, live (stub until the voice backend lands)."""
        if path == "/voice/state":
            code, r = 200, voice_state()
        elif path in ("/voice/block", "/voice/popup-speak"):
            code, r = voice_set(path.rsplit("/", 1)[1], bool((body or {}).get("on")))
        else:   # /voice/live
            code, r = (403, {"error": "voice is blocked by the owner switch"}) if os.path.exists(VOICE_BLOCKED) else (200, {"url": "http://127.0.0.1:8872"}) if _voice_up() else (501, {"error": "live voice backend not ready"})
        b = json.dumps(r).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _answer(self, aid):
        """The popup page answers with a same-origin POST; the guest never sends Origin, so the two paths cannot be confused."""
        a = asks.get(aid)
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
        except ValueError:
            body = {}
        if self.headers.get("Origin") != "http://127.0.0.1:%d" % PORT[0] or not a or body.get("t") != a["token"] or body.get("answer") not in a["options"]:
            return self._send(403, {"error": "forbidden"})
        if a["answer"] is None:
            a["answer"] = body["answer"]
            audit(tool="ask_answer", id=aid, answer=a["answer"])
        self._send(200, {"ok": True})

    def do_POST(self):
        if urlparse(self.path).path.startswith("/agent/"):
            return self.agent("POST", urlparse(self.path).path)
        if urlparse(self.path).path == "/view/input" and self.gui() and self.headers.get("X-MGD") == "1":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20000)) or b"{}")
                if body.get("type") == "open":   # a link clicked in the Desk: open it in Machine God's Chrome (the tab the Browser view shows), never in the Desk's own Chrome
                    url = str(body.get("url", ""))
                    if not re.match(r"https?://", url):
                        raise ValueError("only http/https links")
                    t = mgd_chromeview.tabs()
                    r = mgd_chromeview.do_input({"type": "nav", "url": url, "id": t[0]["id"]}) if t else {"tab": mgd_chrome.new_tab(url)}
                else:
                    r = mgd_chromeview.do_input(body)
            except Exception as e:
                r = {"error": str(e)[:200]}
            b = json.dumps(r).encode()
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            return self.end_headers() or self.wfile.write(b)
        m = re.fullmatch(r"/popup/(a\d+)/answer", urlparse(self.path).path)
        if m:
            return self._answer(m.group(1))
        m = re.fullmatch(r"/popup/(a\d+)/chat", urlparse(self.path).path)
        if m:
            return self._chat(m.group(1))
        if urlparse(self.path).path == "/chrome/open" and self.gui() and self.headers.get("X-MGD") == "1":
            try:
                cb = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 3000)) or b"{}")
            except ValueError:
                cb = {}
            return self._send(*open_own_chrome(cb.get("url")))
        if urlparse(self.path).path == "/mgdchrome/show" and self.gui() and self.headers.get("X-MGD") == "1":
            try:
                cb = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 3000)) or b"{}")
            except ValueError:
                cb = {}
            code, r = show_mgd_chrome(cb.get("url"))
            b = json.dumps(r).encode()
            self.send_response(code)
            self.cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            return self.end_headers() or self.wfile.write(b)
        if urlparse(self.path).path in ("/voice/block", "/voice/popup-speak", "/voice/live") and self.gui() and self.headers.get("X-MGD") == "1":
            try:
                vb = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1000)) or b"{}")
            except ValueError:
                vb = {}
            return self._voice(urlparse(self.path).path, vb)
        if urlparse(self.path).path == "/search" and not self.headers.get("Origin") and self.headers.get("X-MGD") == "1":
            try:
                q = str(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2000)) or b"{}").get("q", ""))
                import mgd_omnisearch   # the guest has no DNS: the host runs the engines, the guest only asks
                return self._send(200, mgd_omnisearch.search(q))
            except Exception as e:
                return self._send(500, {"error": str(e)[:200]})
        if self.headers.get("Origin") or self.headers.get("X-MGD") != "1" or urlparse(self.path).path != "/call":
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        try:
            code, r = handle_call(body)
        except Exception as e:   # the guest must get an answer, not a hung socket
            code, r = 500, {"error": str(e)[:200]}
        self._send(code, r)


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "serve":
        PORT[0] = int(argv[1]) if len(argv) > 1 else 8865
        ThreadingHTTPServer(("127.0.0.1", PORT[0]), H).serve_forever()
    elif cmd in ("allow", "deny") and in_guest():
        print("refused: consent is given by Andreas on the host only")
        return 3
    elif cmd == "allow" and len(argv) == 3 and argv[2] in ("read", "write"):
        save_consent(dict(consent(), **{argv[1].lower(): argv[2]}))
        print("allowed", argv[1], argv[2])
    elif cmd == "deny" and len(argv) == 2:
        save_consent({k: v for k, v in consent().items() if k != argv[1].lower()})
        print("denied", argv[1])
    else:
        print(json.dumps({"consent": consent(), "audit": AUDIT}))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
