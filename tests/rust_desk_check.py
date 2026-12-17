#!/usr/bin/env python3
"""Contract test for rust/target/release/mgd-desk against a stub GUI. Prints RUST_DESK_PASS."""
import http.client, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.environ.get("MGD_DESK_BIN", os.path.join(ROOT, "rust", "target", "release", "mgd-desk"))
SEEN = []


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Stub(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _send(self, code, body, ctype="application/json", extra=()):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        for k, v in extra: self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)
    def do_GET(self):
        SEEN.append((self.command, self.path, dict(self.headers)))
        if self.path.split("?")[0] == "/":
            return self._send(200, b"<html><head><title>classic</title></head><body>classic-body</body></html>", "text/html; charset=utf-8")
        if self.path.startswith("/assets/"): return self._send(200, b"console.log(1)", "application/javascript")
        if self.path.startswith("/omni/"): return self._send(200, b"body{}", "text/css")
        if self.path.startswith("/static/"): return self._send(200, b"xterm", "application/javascript")
        if self.path.startswith("/api/nolen"):
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.send_header("Connection", "close"); self.end_headers()
            self.wfile.write(b"streamed-until-eof"); self.close_connection = True; return
        if self.path.startswith("/api/chunked"):
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            self.wfile.write(b"5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n"); self.close_connection = True; return
        if self.path.startswith("/api/empty"): return self._send(204, b"")
        self._send(200, b'{"stub": true, "path": "%s"}' % self.path.encode())
    do_HEAD = do_GET
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); b = self.rfile.read(n)
        SEEN.append(("POST", self.path, dict(self.headers)))
        self._send(200, b'{"echo": "%s", "x_mgd": "%s"}' % (b, (self.headers.get("X-MGD") or "").encode()))
    def log_message(self, *a): pass


def raw(port, path, host=None, method="GET", body=None, headers=()):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    c.putheader("Host", host or "127.0.0.1:%d" % port)
    for k, v in headers: c.putheader(k, v)
    if body is not None: c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse(); data = r.read(); h = dict((k.lower(), v) for k, v in r.getheaders()); c.close()
    return r.status, h, data


def main():
    if not os.path.exists(BIN):
        print("missing binary", BIN); sys.exit(2)
    gui, port = free_port(), free_port()
    stub = ThreadingHTTPServer(("127.0.0.1", gui), Stub); stub.daemon_threads = True
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp()
    for sub in ("assets", "skin"): os.mkdir(os.path.join(d, sub))
    open(os.path.join(d, "index.html"), "w").write("<html>desk-index gui=<!--GUI_PORT--></html>")
    open(os.path.join(d, "assets", "a.png"), "wb").write(b"\x89PNG\r\n\x1a\nxx")
    open(os.path.join(d, "assets", "a.txt"), "w").write("no")
    open(os.path.join(d, "assets", ".hid.png"), "wb").write(b"x")
    open(os.path.join(d, "skin", "classic.css"), "w").write("body{color:red}")
    open(os.path.join(d, "skin", "classic.js"), "w").write("window.__skin=1")
    open(os.path.join(d, "skin", "x.html"), "w").write("<b>")
    open(os.path.join(d, "x"), "w").write("secret")
    p = subprocess.Popen([BIN, str(port), str(gui), d], stderr=subprocess.DEVNULL)
    fails = []
    def check(name, ok):
        print(("ok   " if ok else "FAIL ") + name)
        if not ok: fails.append(name)
    try:
        for _ in range(50):
            try:
                if raw(port, "/healthz")[0] == 200: break
            except OSError: time.sleep(0.1)
        s, h, b = raw(port, "/"); check("/ serves index with the GUI port filled in", s == 200 and (b"desk-index gui=%d" % gui) in b)
        check("index has frame-ancestors none + no-store", "frame-ancestors 'none'" in h.get("content-security-policy", "") and h.get("cache-control") == "no-store")
        s, h, b = raw(port, "/ui-assets/a.png")
        check("png 200 image/png", s == 200 and h.get("content-type") == "image/png" and b.startswith(b"\x89PNG"))
        check("png Cache-Control public max-age=3600", h.get("cache-control") == "public, max-age=3600")
        s, h, b = raw(port, "/ui-assets/a.png", method="HEAD"); check("HEAD png 200 empty body with length", s == 200 and b == b"" and h.get("content-length") == "10")
        for bad in ("/ui-assets/../x", "/ui-assets/%2e%2e%2fx", "/ui-assets/sub/a.png", "/ui-assets/a.txt", "/ui-assets/.hid.png", "/ui-assets/a%00.png", "/ui-assets/missing.png", "/ui-assets/"):
            check("404 " + bad, raw(port, bad)[0] == 404)
        check("wrong Host on index 403", raw(port, "/", host="evil.example:%d" % port)[0] == 403)
        check("wrong Host on asset 403", raw(port, "/ui-assets/a.png", host="evil.example")[0] == 403)
        check("wrong Host on /api 403 and nothing reached the GUI", raw(port, "/api/x", host="evil.example")[0] == 403 and not any(x[1] == "/api/x" for x in SEEN))
        s, h, b = raw(port, "/skin/classic.css"); check("skin css", s == 200 and h.get("content-type", "").startswith("text/css") and b == b"body{color:red}")
        s, h, b = raw(port, "/skin/classic.js"); check("skin js", s == 200 and "javascript" in h.get("content-type", "") and b"__skin" in b)
        check("skin html refused", raw(port, "/skin/x.html")[0] == 404 and raw(port, "/skin/../x")[0] == 404)
        s, h, b = raw(port, "/classic/?tab=stream")
        check("/classic/ injects the skin before </head>", s == 200 and b"/skin/classic.css" in b and b.index(b"/skin/classic.js") < b.index(b"</head>") and b"classic-body" in b)
        check("/classic/ content-length matches", int(h.get("content-length", -1)) == len(b))
        check("/classic/ query forwarded to GUI root", any(x[1] == "/?tab=stream" for x in SEEN))
        s, h, b = raw(port, "/api/ping?x=1"); check("/api/ proxies", s == 200 and b'"stub": true' in b and b"/api/ping?x=1" in b)
        for pre, want in (("/assets/ui4.js", b"console.log(1)"), ("/omni/mgd-theme.css", b"body{}"), ("/static/xterm.js", b"xterm")):
            s, h, b = raw(port, pre); check("forward " + pre, s == 200 and b == want)
        s, h, b = raw(port, "/api/chat/send", method="POST", body=b'{"a":1}', headers=[("X-MGD", "1"), ("Content-Type", "application/json")])
        check("POST /api forwarded with body and X-MGD", s == 200 and b'{"a":1}' in b and b'"x_mgd": "1"' in b)
        s, h, b = raw(port, "/api/nolen"); check("upstream without length streams until EOF", s == 200 and b == b"streamed-until-eof")
        s, h, b = raw(port, "/api/chunked"); check("upstream chunked arrives decodable (framing relayed intact)", s == 200 and b == b"hello world" and "chunked" in h.get("transfer-encoding", ""))
        s, h, b = raw(port, "/api/empty"); check("204 passes through", s == 204 and b == b"")
        check("POST outside /api 404", raw(port, "/skin/classic.css", method="POST", body=b"x")[0] == 404)
        check("unknown path 404", raw(port, "/nope")[0] == 404 and raw(port, "/classic/x")[0] == 404)
        check("DELETE 405", raw(port, "/api/x", method="DELETE")[0] == 405)
        # keep-alive: three requests on one socket
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5); ok = True
        for i in range(3):
            c.request("GET", "/healthz", headers={"Host": "127.0.0.1:%d" % port}); r = c.getresponse(); ok = ok and r.status == 200 and r.read() == b"ok"
        c.close(); check("keep-alive: 3 requests on one connection", ok)
        # garbage and oversize do not kill the server
        sk = socket.create_connection(("127.0.0.1", port), 3); sk.sendall(b"NOT HTTP AT ALL\r\n\r\n"); first = sk.recv(64); sk.close()
        check("garbage gets 400", first.startswith(b"HTTP/1.1 400"))
        sk = socket.create_connection(("127.0.0.1", port), 3); sk.sendall(b"POST /api/x HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: 99999999\r\n\r\n" % port); first = sk.recv(64); sk.close()
        check("oversize body gets 413", first.startswith(b"HTTP/1.1 413"))
        # 40 parallel requests
        res = []
        def hit(): res.append(raw(port, "/api/p")[0])
        ts = [threading.Thread(target=hit) for _ in range(40)]; [t.start() for t in ts]; [t.join() for t in ts]
        check("40 parallel proxied requests all 200", res.count(200) == 40)
        check("still healthy afterwards", raw(port, "/healthz")[0] == 200)
        stub.shutdown(); stub.server_close(); time.sleep(0.3)
        s, h, b = raw(port, "/api/ping"); check("GUI down -> 502 json, desk stays up", s == 502 and b"not reachable" in b and raw(port, "/healthz")[0] == 200)
        s, h, b = raw(port, "/classic/"); check("classic with GUI down -> 502", s == 502)
    finally:
        p.terminate(); p.wait(5)
    if fails:
        print("RUST_DESK_FAIL", fails); sys.exit(1)
    print("RUST_DESK_PASS")


if __name__ == "__main__":
    main()
