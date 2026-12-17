#!/usr/bin/env python3
"""Check bin/mgd-desk: index, /ui-assets/, host guard, /api/ proxy. Prints DESK_SERVE_CHECK_PASS."""
import http.client, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Stub(BaseHTTPRequestHandler):
    def do_GET(self):
        b = b'{"stub": true, "path": "%s"}' % self.path.encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


def get(port, path, host=None, method="GET"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    c.putheader("Host", host or "127.0.0.1:%d" % port); c.endheaders()
    r = c.getresponse(); body = r.read(); h = dict((k.lower(), v) for k, v in r.getheaders()); c.close()
    return r.status, h, body


def main():
    gui, port = free_port(), free_port()
    stub = HTTPServer(("127.0.0.1", gui), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp()
    os.mkdir(os.path.join(d, "assets"))
    open(os.path.join(d, "index.html"), "w").write("<html>desk-index</html>")
    open(os.path.join(d, "assets", "a.png"), "wb").write(b"\x89PNG\r\n\x1a\nxx")
    open(os.path.join(d, "assets", "a.txt"), "w").write("no")
    open(os.path.join(d, "assets", ".hid.png"), "wb").write(b"x")
    open(os.path.join(d, "x"), "w").write("secret")
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "bin", "mgd-desk"), str(port), str(gui), d])
    fails = []
    def check(name, ok):
        print(("ok   " if ok else "FAIL ") + name)
        if not ok: fails.append(name)
    try:
        for _ in range(50):
            try:
                if get(port, "/healthz")[0] == 200: break
            except OSError: time.sleep(0.1)
        s, h, b = get(port, "/"); check("/ serves index", s == 200 and b"desk-index" in b)
        s, h, b = get(port, "/ui-assets/a.png")
        check("png 200 image/png", s == 200 and h.get("content-type") == "image/png" and b.startswith(b"\x89PNG"))
        check("png Cache-Control public max-age=3600 (single header)", h.get("cache-control") == "public, max-age=3600")
        s, h, b = get(port, "/ui-assets/a.png", method="HEAD"); check("HEAD png 200 empty body", s == 200 and b == b"")
        check("/ui-assets/../x 404", get(port, "/ui-assets/../x")[0] == 404)
        check("/ui-assets/%2e%2e%2fx 404", get(port, "/ui-assets/%2e%2e%2fx")[0] == 404)
        check("/ui-assets/sub/a.png 404", get(port, "/ui-assets/sub/a.png")[0] == 404)
        check("/ui-assets/a.txt 404", get(port, "/ui-assets/a.txt")[0] == 404)
        check("/ui-assets/.hid.png 404", get(port, "/ui-assets/.hid.png")[0] == 404)
        check("/ui-assets/a%00.png 404", get(port, "/ui-assets/a%00.png")[0] == 404)
        check("/ui-assets/missing.png 404", get(port, "/ui-assets/missing.png")[0] == 404)
        check("wrong Host on index 403", get(port, "/", host="evil.example:%d" % port)[0] == 403)
        check("wrong Host on asset 403", get(port, "/ui-assets/a.png", host="evil.example")[0] == 403)
        s, h, b = get(port, "/api/ping?x=1"); check("/api/ proxies to stub", s == 200 and b'"stub": true' in b and b"/api/ping?x=1" in b)
    finally:
        p.terminate(); p.wait(5); stub.shutdown()
    if fails:
        print("DESK_SERVE_CHECK_FAIL", fails); sys.exit(1)
    print("DESK_SERVE_CHECK_PASS")


if __name__ == "__main__":
    main()
