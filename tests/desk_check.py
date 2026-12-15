#!/usr/bin/env python3
"""DESK-CHECK: bin/mgd-desk against fake GUI / router / adapter servers (loopback, random ports). Prints DESK-CHECK-PASS.
Checks: /healthz, /hostapi/desk states (VM off / starting / ready), whitelist of /hostapi/route and /hostapi/chatgpt (no token, no error text),
502 when the targets are gone, POST to /hostapi refused, bad Host refused, /api forwarding, missing page = HTML with auto-reload (never empty)."""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def fake(routes):
    class F(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            code, body = routes.get(self.path.split("?")[0], (404, {"error": "not found"}))
            b = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), F)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def get(port, path, host=None, method="GET"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    c.request(method, path, headers={"Host": host or "127.0.0.1:%d" % port})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


def wait_up(port):
    for _ in range(40):
        try:
            if get(port, "/healthz")[0] == 200:
                return
        except OSError:
            time.sleep(0.15)
    raise SystemExit("desk server did not start")


def start(port, gui, page_dir, env):
    return subprocess.Popen([sys.executable, os.path.join(ROOT, "bin", "mgd-desk"), str(port), str(gui), page_dir], env=dict(os.environ, **env), stderr=subprocess.DEVNULL)


def main():
    fails = []

    def check(name, cond):
        print(("ok   " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    route = {"totals": {"n": 3, "saved_usd_est": 0.1, "secret_extra": "NOPE"}, "by_stage": {"omnipool": {"served": 2, "fail": 0, "skipped": 1, "tin": 1, "tout": 2, "saved_usd_est": 0.1, "prompt": "GEHEIM"}}, "breakers": {"codex": {"open": True, "reopens_in_s": 30}}, "chain": ["omnipool", "codex"], "by_route": {"x": 1}}
    adapter = {"ok": True, "off": False, "transport": "chain", "runner_alive": True, "mode": "chat-only", "token_required": True, "token": "SECRET-TOKEN",
               "ways": {"codex": {"alive": True, "ok": 1, "fail": 0, "last_error": "SECRET-FEHLER"}}, "budget_left": {"hour": 18, "day": 117}, "limits": {"per_hour": 20}}
    rsrv = fake({"/route/stats": (200, route)})
    asrv = fake({"/health": (200, adapter)})
    gui_state = {"auth": (200, {"effective": "omni", "omnibrain_ok": True})}
    gsrv = fake({"/api/auth": gui_state["auth"], "/api/ping": (200, {"pong": 1})})
    port, td = free_port(), tempfile.mkdtemp(prefix="deskcheck-")
    open(os.path.join(td, "index.html"), "w").write("<html>desk GUI_PORT=<!--GUI_PORT--></html>")
    env = {"MGD_ROUTE_PORT": str(rsrv.server_address[1]), "MGD_CHATGPT_PORT": str(asrv.server_address[1])}
    p = start(port, gsrv.server_address[1], td, env)
    try:
        wait_up(port)
        st, b = get(port, "/hostapi/desk")
        d = json.loads(b)
        check("desk: gui ready (tcp + http 200)", st == 200 and d["desk"] is True and d["gui"] == {"tcp": True, "http": 200})
        st, b = get(port, "/hostapi/route")
        txt = b.decode()
        d = json.loads(b)
        check("route: 200, stages and breakers copied", st == 200 and d["by_stage"]["omnipool"]["served"] == 2 and d["breakers"]["codex"]["open"] is True)
        check("route: whitelist drops unknown keys", "NOPE" not in txt and "GEHEIM" not in txt and "by_route" not in txt)
        st, b = get(port, "/hostapi/chatgpt")
        txt = b.decode()
        check("chatgpt: public numbers only", st == 200 and "SECRET" not in txt and "token" not in txt and json.loads(b)["budget_left"]["hour"] == 18)
        check("page: GUI_PORT substituted", get(port, "/")[1].decode().endswith("GUI_PORT=%d</html>" % gsrv.server_address[1]))
        check("api forward works", json.loads(get(port, "/api/ping")[1]) == {"pong": 1})
        check("POST to /hostapi refused", get(port, "/hostapi/route", method="POST")[0] == 404)
        check("unknown /hostapi path refused", get(port, "/hostapi/secret")[0] == 404)
        check("bad Host refused (rebinding)", get(port, "/hostapi/route", host="evil.example:80")[0] == 403)
        gui_state_was = gsrv
        gsrv.shutdown()
        gsrv.server_close()
        st, b = get(port, "/hostapi/desk")
        check("VM off: tcp false", json.loads(b)["gui"]["tcp"] is False)
        st, b = get(port, "/api/auth")
        check("VM off: /api gives 502 JSON error", st == 502 and "error" in json.loads(b))
        rsrv.shutdown()
        rsrv.server_close()
        asrv.shutdown()
        asrv.server_close()
        check("route gone: 502 json", get(port, "/hostapi/route")[0] == 502)
        check("adapter gone: 502 json", get(port, "/hostapi/chatgpt")[0] == 502)
        # VM starting: port open, but /api/auth answers 503
        g2 = fake({"/api/auth": (503, {"error": "Connection failed: Bridge did not complete initialization"})})
        p2port = free_port()
        p2 = start(p2port, g2.server_address[1], td, env)
        try:
            wait_up(p2port)
            check("VM starting: tcp true, http 503", json.loads(get(p2port, "/hostapi/desk")[1])["gui"] == {"tcp": True, "http": 503})
        finally:
            p2.terminate()
            p2.wait(5)
            g2.shutdown()
        # missing page: HTML, auto reload, never empty
        p3port = free_port()
        p3 = start(p3port, 1, td + "-gibtsnicht", env)
        try:
            wait_up(p3port)
            st, b = get(p3port, "/")
            check("missing page: 503 HTML with reload script", st == 503 and b"location.reload" in b and b"Machine God" in b)
        finally:
            p3.terminate()
            p3.wait(5)
    finally:
        p.terminate()
        p.wait(5)
    if fails:
        print("DESK-CHECK-FAIL", fails)
        return 1
    print("DESK-CHECK-PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
