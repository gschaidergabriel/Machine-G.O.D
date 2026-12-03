#!/usr/bin/env python3
"""mgd_browser: host-side bridge from Machine God (the VM) to the user's Chrome through the Claude-in-Chrome native-host sockets.
The guest reaches it at http://10.0.2.100:8865 (QEMU guestfwd); it also answers on 127.0.0.1:8865. Stdlib only.
Rules (all enforced here, on the host, not by the guest):
- a host name must be consented first (~/mgd/browser_consent.json: {"hosts": {"web.whatsapp.com": "write"}}); default: nothing
- "read" hosts: navigate + read_page/get_page_text/find/scroll. "write" hosts additionally click/type/key/form_input (this is how a message is sent)
- tabs are only touched when this bridge opened/navigated them itself (tabId -> host map), never a tab it does not know
- no screenshots/zoom (Retina rule: text only), no javascript_tool, no file upload, no tab closing
- every call is logged (host, tool, short args) to ~/mgd/eos/run/browser-audit.jsonl
- notify_user {message}: desktop popup for the human (log in, captcha); the guest never types passwords\nCLI: mgd_browser.py status | allow HOST read|write | deny HOST | serve [PORT]"""
import glob
import json
import os
import re
import socket
import subprocess
import struct
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

MGD_HOME = os.environ.get("MGD_HOME", os.path.expanduser("~/mgd"))
CONSENT = os.path.join(MGD_HOME, "browser_consent.json")
AUDIT = os.path.join(MGD_HOME, "eos", "run", "browser-audit.jsonl")
READ_TOOLS = {"read_page", "get_page_text", "find", "read_console_messages"}
WRITE_TOOLS = {"form_input"}
READ_ACTIONS = {"scroll", "scroll_to", "wait", "hover"}
WRITE_ACTIONS = {"left_click", "double_click", "triple_click", "type", "key"}
tabs = {}   # tabId -> host, filled only by this bridge's own navigate / tabs_create calls


def consent():
    try:
        return json.load(open(CONSENT)).get("hosts", {})
    except (OSError, ValueError):
        return {}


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


def ext_call(tool, args, timeout=60):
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


def check(tool, args):
    """(host, None) when allowed, else (None, reason)."""
    hosts = consent()
    if tool in ("navigate", "tabs_create_mcp"):
        if tool == "tabs_create_mcp" and not args.get("url"):
            return "", None
        h = host_of(args.get("url", ""))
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


def handle_call(body):
    tool, args = body.get("tool", ""), dict(body.get("args") or {})
    if tool == "notify_user":
        return notify_user(args.get("message", ""))
    host, why = check(tool, args)
    short = {k: str(v)[:160] for k, v in args.items()}
    if why:
        audit(tool=tool, args=short, denied=why)
        return 403, {"error": why}
    r = ext_call(tool, args)
    audit(tool=tool, host=host, args=short, ok="error" not in r)
    if tool in ("navigate", "tabs_create_mcp") and host and "error" not in r:
        ids = {str(args.get("tabId", ""))} | set(re.findall(r"[Tt]ab\s?(?:[Ii][Dd])?\D{0,6}(\d{3,})", json.dumps(r)))
        for tid in ids - {""}:
            tabs[tid] = host
    return 200, r


class H(BaseHTTPRequestHandler):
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
        if self.headers.get("Origin"):   # a web page in the host browser must never drive this
            return self._send(403, {"error": "forbidden"})
        path = urlparse(self.path).path
        if path == "/health":
            return self._send(200, {"ok": True})
        if path == "/consent":
            return self._send(200, {"hosts": consent(), "tabs": tabs})
        self._send(404, {"error": "not found"})

    def do_POST(self):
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
        ThreadingHTTPServer(("127.0.0.1", int(argv[1]) if len(argv) > 1 else 8865), H).serve_forever()
    elif cmd == "allow" and len(argv) == 3 and argv[2] in ("read", "write"):
        save_consent(dict(consent(), **{argv[1].lower(): argv[2]}))
        print("allowed", argv[1], argv[2])
    elif cmd == "deny" and len(argv) == 2:
        save_consent({k: v for k, v in consent().items() if k != argv[1].lower()})
        print("denied", argv[1])
    else:
        print(json.dumps({"consent": consent(), "audit": AUDIT}))


if __name__ == "__main__":
    main(sys.argv[1:])
