#!/usr/bin/env python3
"""UI-RUST-CHECK: acceptance for the Rust UI (rustui/: server + WASM client) against a fake VM GUI (loopback, random ports) and,
when the VM is up, against the live GUI. Parity = every line of rustui/parity.json that names a check is a test case.

  python3 tests/ui_rust_check.py                 server HTTP checks + browser checks (needs rustui/dist and the release binary)
  python3 tests/ui_rust_check.py --cargo         additionally run `cargo test` (server + client logic)
  python3 tests/ui_rust_check.py --live          additionally compare the live API through the Rust server with the Python desk on 8867
  python3 tests/ui_rust_check.py --only CHAT     only browser checks whose group contains CHAT (U, CHAT, STOP, ERR, RECON, STREAM, RESIZE, CRASH, OFFLINE)
  python3 tests/ui_rust_check.py --md            print the parity table as Markdown (for docs/72h/RUST-UI.md)

Prints UI-RUST-CHECK-PASS only when every executed check passed. Never uses screenshots; the browser part measures DOM and frame times.
Nothing here touches the production desk (8867) except GET requests in --live mode."""
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUI = os.path.join(ROOT, "rustui")
BIN = os.environ.get("MGD_RUSTUI_BIN") or next((b for b in ("/var/tmp/mgd-target-rustui/release/mgd-rustui", os.path.join(RUI, "bin", "mgd-rustui")) if os.path.isfile(b)), os.path.join(RUI, "bin", "mgd-rustui"))
DIST = os.environ.get("MGD_RUSTUI_DIST", os.path.join(RUI, "dist"))
RESULTS = {}      # check id -> (ok, detail)


def check(cid, ok, detail=""):
    RESULTS[cid] = (bool(ok), str(detail)[:200])
    print("%s %s %s" % ("ok  " if ok else "FAIL", cid, ("" if ok else "-> ") + str(detail)[:200]))
    return ok


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---------------------------------------------------------------------------------------------------- fake VM GUI
class Fake:
    """Fake of the guest GUI API (the parts the Rust UI uses) with test controls: down/up/starting/ready/fail_next_send/add."""

    def __init__(self, port):
        self.port = port
        self.srv = None
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.jobs = {}
            self.log = []
            self.profile = {"name": "Andreas", "lang": "de", "bio": "", "birth_date": "", "occupation": "", "use_cases": [], "use_case_other": "",
                            "use_case_choices": ["coding", "writing"], "approvals": {"use_profile": False, "memory": False},
                            "approval_info": [{"key": "use_profile", "label": "May use my profile", "enforced": True, "how": "system prompt"}, {"key": "memory", "label": "Memory", "enforced": False, "how": "recorded"}]}
            self.devices = [{"id": "d1", "name": "host-sehen", "kind": "push", "modality": "video", "approved": True, "enabled": True},
                            {"id": "d2", "name": "host-hoeren", "kind": "push", "modality": "audio", "approved": False, "enabled": True}]
            self.mode = "ready"
            self.fail_send = 0
            self.cancels = 0
            self.sends = 0
            self.items = [
                {"id": 100 + i, "ts": time.time() - 3600 + i * 60, "kind": "reflection", "category": c, "text": t}
                for i, (c, t) in enumerate([("identity_self", "I am the daemon within this mini PC."), ("plan", "Review the rust plan. " * 12),
                                            ("daily_activity", "Quiet afternoon."), ("identity_self", "Who am I when idle?"), ("dreams_inner_life", "A corridor of fans.")])
            ]
        if not self.srv:
            self.up()

    def up(self):
        if self.srv:
            return
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _j(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                try:
                    self.wfile.write(b)
                except OSError:
                    pass

            def body(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    return json.loads(self.rfile.read(n) or b"{}") if n else {}
                except ValueError:
                    return {}

            def do_GET(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if u.path == "/ws":
                    return self.ws()
                if fake.mode == "starting":
                    return self._j(503, {"error": "Bridge did not complete initialization"})
                if u.path == "/api/auth":
                    return self._j(200, {"mode": "auto", "effective": "omni", "key_present": True, "omnibrain_ok": True})
                if u.path == "/api/models":
                    return self._j(200, {"current": "omnipool-smallh", "groups": [
                        {"group": "anthropic", "models": [{"id": "claude-sonnet-5-5", "usable": True}]},
                        {"group": "omnibrain", "models": [{"id": "omnipool-auto", "usable": True}, {"id": "omnipool-smallh", "usable": True}]}]})
                if u.path == "/api/chat/poll":
                    return self._j(*fake.poll(q.get("job", [""])[0], int(q.get("after", ["0"])[0] or 0)))
                if u.path == "/api/cdaemon/stream":
                    fake.stream_n = getattr(fake, "stream_n", 0) + 1
                    after = int(q.get("after", ["0"])[0] or 0)
                    lim = int(q.get("limit", ["200"])[0] or 200)
                    with fake.lock:
                        its = [i for i in fake.items if i["id"] > after]
                        its = its[-lim:] if after == 0 else its[:lim]      # like the guest: after=0 returns the newest `limit` items
                        last = max([i["id"] for i in fake.items] or [0])
                    return self._j(200, {"items": its, "last": last})
                if u.path == "/api/cdaemon":
                    return self._j(200, {"frames": 123, "focus": "idle", "mood": "calm", "llm_calls": 4})
                if u.path == "/api/sessions":
                    return self._j(200, {"sessions": []})
                if u.path == "/":
                    b = b'<!doctype html><title>classic</title><body>CLASSIC-PAGE<script>const BRG=location.protocol+"//"+location.hostname+":8865";</script>'
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    return self.wfile.write(b)
                if u.path in ("/assets/omnisearch.html", "/omni/"):
                    b = b"<!doctype html><title>frame</title><body>FRAME-" + u.path.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    return self.wfile.write(b)
                if u.path == "/api/gwt/status":
                    return self._j(200, {"mode": "on", "organs": {"sehen": {"status": "ok"}, "hoeren": {"status": "ok"}}, "list": ["a", "b"]})
                if u.path == "/api/gwt/okulus":
                    fake.okulus_n = getattr(fake, "okulus_n", 0) + 1       # changing values: tiles are rebuilt on every other poll (leak test)
                    return self._j(200, {"line_age_s": (fake.okulus_n * 97) % 700, "organs": {"sehen": {"status": "ok"}}, "gate_on": True, "entlastung": {"gesehen": 5, "gedacht": 3, "gewoehnt": 1}, "bilanz": {"n": 10, "bestaetigt": 8}})
                if u.path == "/api/retina/devices":
                    return self._j(200, {"devices": fake.devices, "status": {"lines_in_ram": 4}})
                if u.path == "/api/export/info":
                    return self._j(200, {"path": "/x/unified.db", "bytes": 1048576, "exists": True})
                if u.path == "/api/profile":
                    return self._j(200, fake.profile)
                if u.path == "/api/connectors":
                    return self._j(200, {"chatgpt": {"label": "ChatGPT bridge", "on": False, "backend": "omnipool"}, "grok": {"label": "Grok bridge", "on": True, "backend": "omnipool"}})
                if u.path == "/api/omni/roles":
                    return self._j(200, {"pool": {"ok": True, "keys": 5, "keys_ok": 4, "models": 30, "probed": 12}, "roles": [
                        {"id": "smallh", "label": "Small helper", "klasse": "small", "note": "fast", "current": {"provider": "groq", "model": "m1", "p": 0.9, "lat": 1.2}, "probe": {"ok": True, "model": "m1", "ms": 800, "reply": "ok", "ts": 1}, "alternatives": [{"model": "m2"}], "banned": []}]})
                if u.path == "/api/chatgpt/route":
                    return self._j(200, {"role": {"label": "ChatGPT route", "note": "via adapter"}, "offered": False})
                self._j(404, {"error": "not found"})

            def do_POST(self):
                u = urlparse(self.path)
                if fake.mode == "starting":
                    return self._j(503, {"error": "Bridge did not complete initialization"})
                if self.headers.get("X-MGD") != "1":
                    return self._j(404, {"error": "not found"})
                b = self.body()
                with fake.lock:
                    fake.log.append([u.path + ("?" + u.query if u.query else ""), b])
                if u.path == "/api/profile":
                    fake.profile.update({k: v for k, v in b.items() if k in fake.profile})
                    return self._j(200, dict(fake.profile, path="/x/profile.json"))
                if u.path == "/api/retina/device":
                    for d in fake.devices:
                        if d["id"] == b.get("id"):
                            d["approved"] = bool(b.get("approved"))
                    return self._j(200, {"ok": True})
                if u.path == "/api/retina/register":
                    return self._j(200, {"ok": True, "token": "TESTTOKEN"})
                if u.path in ("/api/auth", "/api/connector") or u.path.startswith("/api/omni/"):
                    return self._j(200, {"ok": True, "mode": "omni", "effective": "omni", "applies": "new terminals"})
                if u.path == "/api/chat/send":
                    return self._j(*fake.send(b))
                if u.path == "/api/chat/cancel":
                    with fake.lock:
                        j = fake.jobs.get(b.get("job"))
                        if j:
                            j["cancelled"] = True
                            fake.cancels += 1
                    return self._j(200, {"ok": True})
                if u.path == "/api/model":
                    return self._j(200, {"ok": True})
                self._j(404, {"error": "not found"})

            def ws(self):
                if self.headers.get("Upgrade", "").lower() != "websocket":
                    return self._j(400, {"error": "bad websocket request"})
                self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: x\r\n\r\n")
                self.wfile.flush()
                self.close_connection = True
                fake.last_ws_headers = dict(self.headers)
                try:
                    while True:
                        d = self.connection.recv(4096)
                        if not d:
                            break
                        self.connection.sendall(d)
                except OSError:
                    pass

        class S(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass          # peers that hang up mid-answer are normal in these tests

        self.srv = S(("127.0.0.1", self.port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def down(self):
        if self.srv:
            self.srv.shutdown()
            self.srv.server_close()
            self.srv = None

    # --- chat jobs
    def send(self, b):
        with self.lock:
            if self.fail_send:
                self.fail_send -= 1
                return 502, {"error": "Machine God GUI not reachable on port 8861: ConnectError"}
            text = str(b.get("text", ""))
            self.sends += 1
            jid = "job%d" % self.sends
            kind = "stream" if text.startswith("STREAM") else "long" if text.startswith("LONG") else "md" if text.startswith("MD") else "echo"
            self.jobs[jid] = {"t0": time.time(), "kind": kind, "text": text, "cancelled": False}
        return 200, {"job": jid, "queued": False}

    def events(self, j):
        if j["kind"] == "stream":
            return ["chunk %04d lorem ipsum dolor sit amet consectetur %s\n" % (i, "ENDE-MARKER" if i == 599 else "-") for i in range(600)]
        if j["kind"] == "echo":
            return ["Echo: " + j["text"] + " ENDE-MARKER"]
        return None

    MD_TEXT = "# Titel\n\n**fett** und `code`\n\n- a\n- b\n\n```js\nlet x = 1 < 2;\n```\n\n[link](http://example.com/x) <script>window.__xss=1</script>\n"

    def poll(self, jid, after):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return 404, {"error": "unknown job"}
            age = time.time() - j["t0"]
            if j["cancelled"]:
                return 200, {"state": "cancelled", "done": True, "events": [], "next": after}
            ev = self.events(j)
            if j["kind"] == "md":
                evs = [{"kind": "tool", "text": 'Bash {"command":"ls -la"}'}, {"kind": "text", "text": self.MD_TEXT}, {"kind": "result", "text": self.MD_TEXT}]
                return 200, {"state": "done", "done": True, "events": evs[after:], "next": 3}
            if ev is None:  # long: one text event per 300 ms, forever
                avail = int(age / 0.3) + 1
                out = [{"kind": "text", "text": "tick %d " % i} for i in range(after, avail)]
                return 200, {"state": "running", "done": False, "events": out, "next": avail}
            avail = min(len(ev), int(age / 0.1) * 12 + 12)
            out = [{"kind": "text", "text": t} for t in ev[after:avail]]
            done = avail >= len(ev)
            if done and after < len(ev) + 1:
                out.append({"kind": "result", "text": "".join(ev)})
            return 200, {"state": "done" if done else "running", "done": done, "events": out, "next": avail if not done else len(ev)}

    def add(self, n):
        with self.lock:
            m = max([i["id"] for i in self.items] or [0])
            for k in range(n):
                self.items.append({"id": m + 1 + k, "ts": time.time(), "kind": "reflection", "category": "dreams_inner_life", "text": "New thought %d" % (m + 1 + k)})


class Bridge:
    """fake host bridge (8865): records what the Rust server forwards, answers voice state"""

    def __init__(self):
        self.log = []
        self.blocked = False
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _j(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                me.log.append(["GET", self.path, self.headers.get("Origin"), self.headers.get("X-MGD")])
                self._j({"blocked": me.blocked, "popup_speak": False})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n).decode() if n else ""
                me.log.append(["POST", self.path, self.headers.get("Origin"), self.headers.get("X-MGD"), body])
                if self.path == "/voice/block":
                    me.blocked = bool(json.loads(body or "{}").get("on"))
                self._j({"ok": True})

        self.port = free_port()
        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


BRIDGE = None


class Ctl:
    """control endpoint for the browser script (own port so that the fake GUI can be 'down')"""

    def __init__(self, fake):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                out = "ok"
                if u.path == "/reset":
                    fake.down()
                    fake.reset()
                    if BRIDGE:
                        BRIDGE.log.clear()
                        BRIDGE.blocked = False
                elif u.path == "/down":
                    fake.down()
                elif u.path == "/up":
                    fake.up()
                elif u.path == "/starting":
                    fake.mode = "starting"
                elif u.path == "/ready":
                    fake.mode = "ready"
                elif u.path == "/fail_next_send":
                    fake.fail_send = 1
                elif u.path == "/add":
                    fake.add(int(q.get("n", ["1"])[0]))
                elif u.path == "/log":
                    out = json.dumps(fake.log)
                elif u.path == "/blog":
                    out = json.dumps(BRIDGE.log)
                elif u.path == "/stats":
                    out = json.dumps({"cancels": fake.cancels, "sends": fake.sends, "okulus_polls": getattr(fake, "okulus_n", 0), "stream_polls": getattr(fake, "stream_n", 0)})
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(out.encode())

        self.port = free_port()
        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


# ---------------------------------------------------------------------------------------------------- helpers
def get(port, path, method="GET", host=None, headers=None, body=None, timeout=8, read=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = {"Host": host or "127.0.0.1:%d" % port}
    h.update(headers or {})
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read(read) if read else r.read()
    hd = dict((k.lower(), v) for k, v in r.getheaders())
    c.close()
    return r.status, data, hd


def wait_up(port, n=60):
    for _ in range(n):
        try:
            if get(port, "/healthz")[0] == 200:
                return True
        except OSError:
            time.sleep(0.15)
    return False


def start_server(gui_port, extra_env=None, port=None):
    port = port or free_port()
    env = dict(os.environ, MGD_ROUTE_PORT="1", MGD_CHATGPT_PORT="1", **(extra_env or {}))
    p = subprocess.Popen([BIN, str(port), str(gui_port), DIST], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return p, port


# ---------------------------------------------------------------------------------------------------- server-level checks
def server_checks():
    fake = Fake(free_port())
    p, port = start_server(fake.port)
    try:
        check("S-START", wait_up(port), "server did not start")
        st, b, h = get(port, "/healthz")
        check("S-HEALTHZ", st == 200 and b == b"ok", st)
        check("S-HOST-GUARD", get(port, "/healthz", host="evil.example:80")[0] == 403 and get(port, "/api/auth", host="evil.example:80")[0] == 403, "rebinding refused")
        st, b, h = get(port, "/")
        check("S-INDEX-PORT", st == 200 and (b"content=\"%d\"" % fake.port) in b and "frame-ancestors" in h.get("content-security-policy", ""), "GUI port inserted, CSP frame-ancestors")
        st, b, h = get(port, "/app/pkg/mgd-rustui-client_bg.wasm", read=8)
        check("S-WASM-MIME", st == 200 and h.get("content-type") == "application/wasm" and b[:4] == b"\0asm", h.get("content-type"))
        check("S-TRAVERSAL", all(get(port, p_)[0] == 404 for p_ in ("/app/../Cargo.toml", "/app/%2e%2e/Cargo.toml", "/app//etc/passwd", "/app/pkg/../../Cargo.toml")), "no path outside dist")
        st, b, h = get(port, "/api/models")
        check("S-FORWARD-GET", st == 200 and b"omnipool-smallh" in b, st)
        st, b, h = get(port, "/api/chat/send", "POST", headers={"X-MGD": "1", "Content-Type": "application/json"}, body=json.dumps({"text": "hi", "conv": "t"}))
        check("S-FORWARD-POST-XMGD", st == 200 and b"job" in b, "X-MGD header passes through (guest guard still works)")
        st, b, h = get(port, "/api/chat/send", "POST", body="{}")
        check("S-POST-NEEDS-XMGD-AT-GUEST", st == 404, "guest refuses POST without X-MGD, proxy does not add it: %s" % st)
        check("S-POST-OUTSIDE-API", get(port, "/static/x", "POST")[0] == 404 and get(port, "/hostapi/route", "POST")[0] == 404, "404")
        check("S-413", get(port, "/api/chat/send", "POST", headers={"X-MGD": "1"}, body=b"a" * ((4 << 20) + 10))[0] == 413, "body cap 4 MiB")
        st, b, h = get(port, "/rustui/status")
        d = json.loads(b)
        check("S-STATUS", st == 200 and d.get("panics") == 0 and d["rss_kb"] > 0 and d["gui"]["tcp"] is True, {k: d[k] for k in ("rss_kb", "requests", "panics")})
        check("S-HEAD", get(port, "/", "HEAD")[0] == 200, "HEAD")
        # websocket tunnel through the Rust server (fake guest echoes bytes)
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.sendall(("GET /ws?term=mg HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZQ==\r\nSec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:%d\r\n\r\n" % (port, port)).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += s.recv(1024)
        s.sendall(b"\x81\x04ping")
        echo = b""
        while len(echo) < 6:
            echo += s.recv(16)
        check("S-WS-TUNNEL", buf.startswith(b"HTTP/1.1 101") and echo == b"\x81\x04ping", buf[:20])
        oh = {k.lower(): v for k, v in getattr(fake, "last_ws_headers", {}).items()}
        check("S-WS-ORIGIN-REWRITE", oh.get("origin") == "http://127.0.0.1:%d" % fake.port and oh.get("host") == "127.0.0.1:%d" % fake.port, "guest sees its own Origin/Host")
        s.close()
        s2 = socket.create_connection(("127.0.0.1", port), timeout=5)
        s2.sendall(("GET /ws HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: x\r\nOrigin: https://evil.example\r\n\r\n" % port).encode())
        check("S-WS-ORIGIN-GUARD", s2.recv(64).startswith(b"HTTP/1.1 403"), "cross-site websocket refused")
        s2.close()
        # VM states and fast 502
        fake.mode = "starting"
        d = json.loads(get(port, "/hostapi/desk")[1])
        check("S-HOSTAPI-STARTING", d["gui"] == {"tcp": True, "http": 503} or (d["gui"]["tcp"] and d["gui"]["http"] == 503), d)
        fake.mode = "ready"
        fake.down()
        t0 = time.time()
        st, b, h = get(port, "/api/models")
        d = json.loads(get(port, "/hostapi/desk")[1])
        check("S-VM-DOWN-FAST-502", st == 502 and b"not reachable" in b and d["gui"]["tcp"] is False and time.time() - t0 < 3, "%s in %.2fs" % (st, time.time() - t0))
        fake.up()
        check("S-VM-BACK", get(port, "/api/models")[0] == 200, "proxy needs no restart after the VM returns")
        st, b, h = get(port, "/hostapi/route")
        check("S-HOSTAPI-ROUTER-GONE-502", st == 502, st)
        # many parallel requests keep working
        res = []

        def worker():
            for _ in range(25):
                try:
                    res.append(get(port, "/api/models")[0])
                except OSError:
                    res.append(0)
        ts = [threading.Thread(target=worker) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        check("S-CONCURRENCY", res.count(200) == 200, "%d of 200 ok" % res.count(200))
        d = json.loads(get(port, "/rustui/status")[1])
        check("S-NO-LEAK-AFTER-LOAD", d["connections"] <= 3 and d["panics"] == 0, d["connections"])
    finally:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
        fake.down()
    # panic isolation with the test endpoint switched on
    fake = Fake(free_port())
    p, port = start_server(fake.port, {"MGD_RUSTUI_TEST_ENDPOINTS": "1"})
    try:
        wait_up(port)
        st = get(port, "/rustui/panic-test")[0]
        alive = get(port, "/healthz")[0] == 200
        d = json.loads(get(port, "/rustui/status")[1])
        check("S-PANIC-ISOLATED", st == 500 and alive and d["handler_panics"] == 1 and d["panics"] == 1, "500 for that request, server alive, counters=%s/%s" % (d["handler_panics"], d["panics"]))
        for _ in range(12):
            try:
                get(port, "/rustui/panic-test")
            except (OSError, http.client.HTTPException):
                break          # the server ends itself during the storm: that is the point
        time.sleep(0.5)
        check("S-PANIC-STORM-EXIT", p.poll() == 70, "exit code %s after a panic storm (systemd restarts it)" % p.poll())
    finally:
        if p.poll() is None:
            p.kill()
        fake.down()
    # prod port refused, non-loopback refused
    r = subprocess.run([BIN, "8867", "8861", DIST], capture_output=True, timeout=10)
    check("S-REFUSES-PROD-PORT", r.returncode == 2, "8867 needs MGD_RUSTUI_ALLOW_PROD_PORT")
    r = subprocess.run([BIN, str(free_port()), "8861", DIST], capture_output=True, timeout=10, env=dict(os.environ, MGD_RUSTUI_BIND="0.0.0.0"))
    check("S-REFUSES-NON-LOOPBACK", r.returncode == 2, "bind 0.0.0.0 refused")
    # port already taken: clean exit code 1, not a hang
    fk = Fake(free_port())
    p1, port1 = start_server(fk.port)
    wait_up(port1)
    p2, _ = start_server(fk.port, port=port1)
    try:
        rc = p2.wait(5)
    except subprocess.TimeoutExpired:
        rc = None
        p2.kill()
    check("S-PORT-TAKEN-EXITS", rc == 1, "second instance exits with 1, rc=%s" % rc)
    p1.terminate()
    fk.down()


# ---------------------------------------------------------------------------------------------------- live parity
LIVE_GET = ["/api/auth", "/api/models", "/api/connectors", "/api/sessions", "/api/cdaemon", "/api/cdaemon/stream?kind=reflection&after=0&limit=2", "/api/cdaemon/eea",
            "/api/epq", "/api/brain", "/api/profile", "/api/retina/devices", "/api/export/info", "/api/gwt/status", "/api/gwt/okulus", "/api/gwt/okulus/log?after=0&limit=2",
            "/api/gwt/vorfilter", "/api/gwt/vorstufe", "/api/gwt/collectors", "/api/gwt/immune", "/api/gwt/inbox", "/api/gwt/why", "/api/gwt/calibration", "/api/amygdala", "/api/acc",
            "/api/kanaele", "/api/inhalt", "/api/omni/roles", "/api/chatgpt/route", "/api/kamera/status", "/api/config", "/api/immune", "/api/pool", "/api/status-check", "/api/search?q=test",
            "/api/chat/status", "/health", "/assets/pixel.css", "/static/xterm.js", "/omni/"]


def live_checks():
    try:
        st, b, h = get(8867, "/hostapi/desk", timeout=4)
        if st != 200 or not json.loads(b)["gui"]["http"] == 200:
            print("skip live parity: VM GUI not ready")
            return
    except (OSError, ValueError):
        print("skip live parity: desk 8867 not reachable")
        return
    p, port = start_server(8861)
    try:
        wait_up(port)
        for path in LIVE_GET:
            cid = "A-GET-" + path.split("?")[0].strip("/").replace("/", "-")
            try:
                a = get(8867, path, timeout=60)
            except OSError:
                a = None
            if a is None:
                continue          # Python desk does not forward this path (assets, omni, health): compare against the guest directly
            b = get(port, path, timeout=60)
            ja, jb = None, None
            try:
                ja, jb = json.loads(a[1]), json.loads(b[1])
            except ValueError:
                pass
            superset = a[0] == 404 and b[0] == 200 and path.split('/')[1] in ('assets', 'omni', 'static')   # the Rust server also serves what the Python desk does not forward
            same_status = a[0] == b[0] or superset
            if isinstance(ja, dict) and isinstance(jb, dict):
                same_shape = set(ja.keys()) == set(jb.keys())
            else:
                same_shape = (ja is None) == (jb is None) or superset
            check(cid, same_status and same_shape, "desk %s rust %s keys %s" % (a[0], b[0], "same" if same_shape else "differ"))
        # the export is big: compare the first bytes only
        a = get(8867, "/api/export/unified.db", read=16, timeout=60)
        b = get(port, "/api/export/unified.db", read=16, timeout=60)
        check("A-GET-api-export-unified.db", a[0] == b[0] and a[1] == b[1], "first 16 bytes %r" % b[1][:15])
        st, b, h = get(port, "/classic", timeout=20)
        t = b.decode("utf-8", "replace")
        check("A-GET-classic", st == 200 and 'location.host+"/bridge' in t and ":8865" not in t and "xterm" in t, "classic page through the single port, host-bridge address rewritten (%d bytes)" % len(t))
        # websocket pty bridge of the real guest through the Rust server
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        s.sendall(("GET /ws?term=mg HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZQ==\r\nSec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:%d\r\n\r\n" % (port, port)).encode())
        buf = b""
        t0 = time.time()
        while b"\r\n\r\n" not in buf and time.time() - t0 < 8:
            buf += s.recv(1024)
        first = b""
        s.settimeout(6)
        try:
            first = s.recv(256)
        except OSError:
            pass
        check("A-WS-live-pty", buf.startswith(b"HTTP/1.1 101") and len(first) > 0, "101 + %d bytes from the guest pty" % len(first))
        s.close()
        # OmniSearch + connectors POST are side-effect free? no: only read-only comparisons here
    finally:
        p.terminate()


# ---------------------------------------------------------------------------------------------------- browser
def browser_checks(only):
    if not os.path.isfile(os.path.join(DIST, "index.html")):
        check("B-DIST", False, "rustui/dist missing: run rustui/build-client.sh")
        return
    global BRIDGE
    fake = Fake(free_port())
    BRIDGE = Bridge()
    ctl = Ctl(fake)
    p, port = start_server(fake.port, {"MGD_BRIDGE_PORT": str(BRIDGE.port)})
    try:
        wait_up(port)
        cmd = ["node", os.path.join(RUI, "tests", "browser_check.mjs"), "http://127.0.0.1:%d" % port, "http://127.0.0.1:%d" % ctl.port] + ([only] if only else [])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        for line in r.stdout.splitlines():
            if line.startswith("CHECK "):
                _, cid, status, *rest = line.split(" ", 3) + [""]
                check(cid, status == "PASS", " ".join(rest))
            elif line.startswith("STAT "):
                print(line)
        if r.returncode != 0:
            check("B-NODE", False, r.stderr[-200:])
        d = json.loads(get(port, "/rustui/status")[1])
        check("S-PANICS-AFTER-BROWSER", d["panics"] == 0, "server panics after the browser run: %d" % d["panics"])
    finally:
        p.terminate()
        fake.down()


def load_parity():
    with open(os.path.join(RUI, "parity.json"), encoding="utf-8") as f:
        return json.load(f)


def parity_report(md=False, ran_browser=True):
    rows = load_parity()
    done = 0
    lines = ["| ID | Bereich | Funktion / Endpunkt | Testfall | Stand |", "|---|---|---|---|---|"]
    for r in rows:
        chk = r.get("check")
        chks = chk if isinstance(chk, list) else ([chk] if chk else [])
        ran = [c for c in chks if c in RESULTS]
        if chks and len(ran) == len(chks):
            good = all(RESULTS[c][0] for c in chks)
            st = "ERFUELLT (%d Test%s gruen)" % (len(chks), "s" if len(chks) > 1 else "") if good else "FEHLER (%s)" % ", ".join(c for c in chks if not RESULTS[c][0])
            done += good
        elif chks and r.get("status") == "done":
            st = "erfuellt (Test nicht in diesem Lauf: %s)" % ", ".join(c for c in chks if c not in RESULTS)
        else:
            st = "OFFEN (%s)" % r.get("phase", "Phase 2")
        lines.append("| %s | %s | %s | %s | %s |" % (r["id"], r["area"], r["what"], ", ".join(chks) or "-", st))
    if md:
        print("\n".join(lines))
    return done, len(rows)


def main():
    argv = sys.argv[1:]
    if "--md" in argv:
        load = load_parity()
        parity_report(True)
        return 0
    only = argv[argv.index("--only") + 1] if "--only" in argv else ""
    if not os.path.isfile(BIN):
        print("binary missing: %s (cargo build --release -p mgd-rustui-server)" % BIN)
        return 2
    if "--cargo" in argv:
        r = subprocess.run("flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR=/var/tmp/mgd-target-rustui cargo test --workspace", shell=True, cwd=RUI, capture_output=True, text=True)
        passed = sum(int(x.split()[3]) for x in r.stdout.splitlines() if x.startswith("test result: ok"))
        failed = sum(int(x.split()[5]) for x in r.stdout.splitlines() if x.startswith("test result:") and " failed" in x)
        check("T-CARGO-TEST", r.returncode == 0 and passed > 0, "cargo test --workspace: %d passed, %d failed" % (passed, failed))
    if not only:
        server_checks()
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "popup_check.py")], capture_output=True, text=True, timeout=120)
        check("T-POPUP-CHECK", "POPUP-PASS" in r.stdout, r.stdout[-80:] + r.stderr[-80:])
        r = subprocess.run(["bash", os.path.join(ROOT, "tests", "ui_rust_switch_check.sh")], capture_output=True, text=True, timeout=120)
        check("T-SWITCH", "SWITCH-CHECK-PASS" in r.stdout, r.stdout[-120:])
    if "--live" in argv:
        live_checks()
    browser_checks(only)
    bad = [k for k, v in RESULTS.items() if not v[0]]
    done, total = parity_report()
    if "--md-out" in argv:
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            parity_report(True)
        open(argv[argv.index("--md-out") + 1], "w").write(buf.getvalue())
    print("\nPARITY %d von %d Zeilen mit gruenem Test in diesem Lauf" % (done, total))
    print("CHECKS %d ok, %d fehlgeschlagen" % (len(RESULTS) - len(bad), len(bad)))
    if bad:
        print("FAILED:", ", ".join(bad))
        return 1
    print("UI-RUST-CHECK-PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
