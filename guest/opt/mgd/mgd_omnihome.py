#!/usr/bin/env python3
"""mgd_omnihome: Omnisearchy as the start page of Machine God's Chrome, served on the host (127.0.0.1:8873), independent of the VM.
GET / = page (desk/src/omni.js, light theme, blue icon), /omni.js, /icon.svg, /api/search?q= (host-side mgd_omnisearch, the host has DNS). Stdlib only."""
import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PORT = int(os.environ.get("MGD_OMNIHOME_PORT", "8873"))
URL = "http://127.0.0.1:%d/" % PORT
OMNI_JS = os.environ.get("MGD_OMNI_JS") or os.path.join(HERE, "..", "..", "..", "desk", "src", "omni.js")
HOSTS = {"127.0.0.1:%d" % PORT, "localhost:%d" % PORT}       # no other Host header: blocks DNS rebinding
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#0d489d"/><stop offset="1" stop-color="#49a0f3"/></linearGradient></defs>'
        '<rect width="24" height="24" rx="6" fill="url(#g)"/><circle cx="10.6" cy="10.6" r="5.2" fill="none" stroke="#fff" stroke-width="2.2"/>'
        '<path d="M14.6 14.6l4.6 4.6" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/></svg>')
# Bookmarks shown as tiles in the lower half of the start page (hidden while results are shown). Icons: inline SVG in the icon's blues.
BOOKMARKS = [
    ("Omni Brain", "http://127.0.0.1:8799/", '<circle cx="12" cy="12" r="3" fill="#fff"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9M5.6 18.4l2.9-2.9M15.5 8.5l2.9-2.9" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/>'),
    ("EntityTube", "http://entitytube.localhost:8872/", '<rect x="4" y="6" width="16" height="12" rx="3" fill="none" stroke="#fff" stroke-width="1.8"/><path d="M10.5 9.5v5l4.5-2.5z" fill="#fff"/>'),
]


def tiles():
    import html as h
    out = []
    for name, url, svg in BOOKMARKS:
        out.append('<a class="bm" href="%s"><span class="bi"><svg viewBox="0 0 24 24" width="30" height="30">%s</svg></span><span class="bl">%s</span></a>'
                   % (h.escape(url, True), svg, h.escape(name)))
    return '<nav id="bm" aria-label="Lesezeichen">' + "".join(out) + "</nav>"


PAGE = ('<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Omnisearchy</title><link rel="icon" type="image/svg+xml" href="/icon.svg">'
        '<style>html,body{margin:0;min-height:100%;background:linear-gradient(160deg,#eaf3fe 0%,#d6e8fc 55%,#b4d4f7 100%)}#o{min-height:100vh}'
        '#bm{position:fixed;left:0;right:0;top:62vh;display:flex;justify-content:center;flex-wrap:wrap;gap:28px;padding:0 24px;z-index:5}'
        'body:has(.gs-res) #bm{display:none}'
        '.bm{display:flex;flex-direction:column;align-items:center;gap:8px;width:112px;padding:14px 6px;border-radius:18px;text-decoration:none;color:#0a2f66;'
        'font:600 14px system-ui,sans-serif;transition:background .15s,transform .15s}.bm:hover,.bm:focus-visible{background:rgba(255,255,255,.55);transform:translateY(-2px)}'
        '.bi{display:grid;place-items:center;width:58px;height:58px;border-radius:50%;background:linear-gradient(135deg,#0d489d,#49a0f3);'
        'box-shadow:0 4px 14px rgba(13,72,157,.35)}</style>'
        '</head><body><div id="o"></div>' + tiles() + '<script src="/omni.js"></script>'
        '<script>MGOmni.mount(document.getElementById("o"),{lang:(navigator.language||"de").slice(0,2)==="de"?"de":"en",theme:"light",api:"/api/search"})</script>'
        '</body></html>')


def search(q):
    import mgd_omnisearch
    return mgd_omnisearch.search(q)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "max-age=300" if ctype.startswith(("image/", "application/javascript")) else "no-store")   # the page itself is never stale
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.headers.get("Host") not in HOSTS:
            return self._send(403, "forbidden", "text/plain")
        u = urlparse(self.path)
        if u.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/icon.svg":
            return self._send(200, ICON, "image/svg+xml")
        if u.path == "/omni.js":
            try:
                return self._send(200, open(OMNI_JS, "rb").read(), "application/javascript; charset=utf-8")
            except OSError:
                return self._send(404, "omni.js missing", "text/plain")
        if u.path == "/api/search":
            q = (parse_qs(u.query).get("q") or [""])[0].strip()[:300]
            if not q:
                return self._send(400, json.dumps({"error": "empty query"}), "application/json")
            try:
                return self._send(200, json.dumps(search(q)), "application/json")
            except Exception as e:
                return self._send(502, json.dumps({"error": "%s: %s" % (type(e).__name__, str(e)[:200])}), "application/json")
        self._send(404, "not found", "text/plain")


def serve(port=PORT):
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    serve()
