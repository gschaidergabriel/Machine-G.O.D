#!/usr/bin/env python3
"""Android workstation bridge (host side, stdlib only).

Two loopback ports:
  user port  (default 8877): the Machine God page in the user's browser. Full control, incl. /android/approve.
  agent port (default 8878): reached by the in-VM agent through guestfwd. No approve, no prompt answers, no forced phone start.
Nothing is downloaded before the user clicks Approve on the user port.

  python3 sync/mgd_android.py serve [USER_PORT [AGENT_PORT]]
"""
import json, os, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mgd_android_core import Workstation, default_sink  # noqa: E402
import mgd_android_kit as kit  # noqa: E402

USER_ONLY = {"/android/approve", "/android/prompt/dismiss", "/android/setup/run"}
GUI_PORT = os.environ.get("MGD_GUI_PORT", "8861")
DESK_PORT = os.environ.get("MGD_DESK_PORT", "8874")   # the Desk page (127.0.0.1:8874) embeds the workstation page


def routes(ws, mode):
    user = mode == "user"
    cur = lambda: ws.sessions()["current"]

    def status(q, b):
        return {**ws.status(), "sessions": ws.sessions(), "phone": ws.phone_state(), "sink_error": ws.welt.sink_error, "mode": mode}

    def events(q, b):
        ev, last = ws.events_after(int(q.get("after", ["-1"])[0]))
        return {"events": ev, "last": last, "installing": ws.installing}

    def phone_start(q, b):
        return ws.phone_start(force=bool(b.get("force")) and user)

    def update_links(q, b):
        r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "tools/update_android_links.py"),
                            "--in", str(ws.links_file)], capture_output=True, text=True, timeout=90)
        ws.welt.emit("links_update", ok=r.returncode == 0)
        return {"ok": r.returncode == 0, "out": (r.stdout + r.stderr)[-600:]}

    def welt(q, b):
        tail = ws.welt.ledger.read_text().splitlines()[-50:] if ws.welt.ledger.exists() else []
        return {"summary": ws.welt.summary(), "ledger_tail": [json.loads(x) for x in tail], "sink_error": ws.welt.sink_error}

    def need_phone(fn):
        def go(q, b):
            ser = (q.get("serial") or [b.get("serial")])[0] if q.get("serial") else b.get("serial")
            ser = ser or ws.phone_state().get("serial")
            return fn(ser, q, b) if ser else {"error": "the phone is not running"}
        return go

    if not hasattr(ws, "setup"):
        ws.setup = kit.Setup(ws)   # one runner shared by both ports, so the page sees the same live steps
    g = {"/android/setup": lambda q, b: ws.setup.state(), "/android/templates": lambda q, b: {"templates": kit.templates(ws.root)},
         "/android/status": status, "/android/events": events, "/android/sessions": lambda q, b: ws.sessions(),
         "/android/phone": lambda q, b: ws.phone_state(), "/android/profile": lambda q, b: ws.profile_get(),
         "/android/metrics": lambda q, b: ws.metrics(ai_load=float(q.get("ai", ["0"])[0] or 0)), "/android/devices": lambda q, b: getattr(ws, "last_scan", {"devices": [], "prompts": []}),
         "/android/geo": need_phone(lambda s, q, b: ws.geo(s)), "/android/welt": welt,
         "/android/files": lambda q, b: ws.file_list(q.get("path", [""])[0]),
         "/android/file": lambda q, b: {"text": ws.file_read(q["path"][0])},
         "/android/job": lambda q, b: ws.job(q.get("id", [""])[0]), "/android/links": lambda q, b: ws.links()}
    p = {"/android/setup/run": lambda q, b: ws.setup.run(),
         "/android/project/new": lambda q, b: kit.create_project(ws, str(b.get("template", "")), str(b.get("name", "My app"))),
         "/android/approve": lambda q, b: ws.approve(),
         "/android/session/new": lambda q, b: ws.session_new(str(b.get("name", "New session")), bool(b.get("own_phone"))),
         "/android/session/use": lambda q, b: ws.session_use(str(b.get("id", ""))),
         "/android/phone/start": phone_start, "/android/profile/set": lambda q, b: ws.profile_set(str(b.get("id", ""))) if user else {"error": "owner only"}, "/android/phone/stop": lambda q, b: ws.phone_stop(),
         "/android/input": need_phone(lambda s, q, b: ws.tap(s, str(b.get("kind")), **{k: v for k, v in b.items() if k != "kind"})),
         "/android/prompt/dismiss": lambda q, b: ws.dismiss(str(b.get("id", ""))),
         "/android/geo/set": need_phone(lambda s, q, b: ws.set_geo(s, b["lat"], b["lon"])),
         "/android/app/install": lambda q, b: ws.install_app(str(b.get("app", "frankenstein")), b.get("serial")),
         "/android/app/run": lambda q, b: ws.run_app(str(b.get("package", "")), b.get("serial") or ws.phone_state().get("serial")),
         "/android/file": lambda q, b: ws.file_write(str(b["path"]), str(b.get("text", ""))),
         "/android/build": lambda q, b: ws.build(str(b.get("sub", "")), str(b.get("task", "assembleDebug"))),
         "/android/apk/install": lambda q, b: ws.install_apk(str(b["path"]), b.get("serial")),
         "/android/links/update": update_links}
    return g, p


def make_handler(ws, mode, port):
    get_routes, post_routes = routes(ws, mode)
    origins = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (GUI_PORT, DESK_PORT)}
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            o = self.headers.get("Origin")
            if o in origins:
                self.send_header("Access-Control-Allow-Origin", o)
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()
            self.wfile.write(data)

        def _guard(self):
            if self.headers.get("Host", "") not in hosts:           # DNS-rebinding guard
                self._send(403, {"error": "bad host"})
                return False
            return True

        def do_OPTIONS(self):
            if self._guard():
                self._send(204, b"")

        def do_GET(self):
            if not self._guard():
                return
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/health":
                    return self._send(200, {"ok": True, "mode": mode})
                if u.path == "/android/screen.png":
                    ser = (q.get("serial") or [ws.phone_state().get("serial")])[0]
                    png = ws.screen(ser) if ser else b""
                    return self._send(200 if png else 404, png or b"", "image/png")
                fn = get_routes.get(u.path)
                return self._send(200, fn(q, {})) if fn else self._send(404, {"error": "unknown route"})
            except Exception as e:
                self._send(500, {"error": f"{type(e).__name__}: {str(e)[:200]}"})

        def do_POST(self):
            if not self._guard():
                return
            u = urlparse(self.path)
            if u.path in USER_ONLY and mode != "user":
                return self._send(403, {"error": "only the user's page may do this"})
            if self.headers.get("X-MGD") != "1":
                return self._send(403, {"error": "missing X-MGD header"})
            o = self.headers.get("Origin")
            if o and o not in origins:
                return self._send(403, {"error": "origin not allowed"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 4_000_000)) or b"{}")
                fn = post_routes.get(u.path)
                return self._send(200, fn(parse_qs(u.query), body)) if fn else self._send(404, {"error": "unknown route"})
            except (ValueError, KeyError) as e:
                self._send(400, {"error": f"{type(e).__name__}: {str(e)[:200]}"})
            except Exception as e:
                self._send(500, {"error": f"{type(e).__name__}: {str(e)[:200]}"})
    return H


def serve(ws, user_port, agent_port):
    servers = [ThreadingHTTPServer(("127.0.0.1", p), make_handler(ws, m, p)) for m, p in (("user", user_port), ("agent", agent_port))]
    for s in servers[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return servers


def main(argv):
    if len(argv) < 2 or argv[1] != "serve":
        print(__doc__)
        return 2
    up = int(argv[2]) if len(argv) > 2 else int(os.environ.get("MGD_ANDROID_PORT", 8877))
    ap = int(argv[3]) if len(argv) > 3 else int(os.environ.get("MGD_ANDROID_AGENT_PORT", 8878))
    try:
        sink = default_sink() if not os.environ.get("MGD_ANDROID_NO_WELT_DB") else None
    except Exception as e:
        print("world-model DB sink unavailable:", e, file=sys.stderr)
        sink = None
    ws = Workstation(sink=sink)
    ws.start_background()
    servers = serve(ws, up, ap)
    print(f"android bridge: user 127.0.0.1:{up}, agent 127.0.0.1:{ap}", flush=True)
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
