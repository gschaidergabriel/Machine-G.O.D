#!/usr/bin/env python3
"""Acceptance (2nd part of P4) for host/mgd_claudecode_relay.py as the guest's ONLY door to the omnipool (guestfwd 8799 -> relay 8870 -> omnipool).
Written before the code; never edited to pass. Everything that is not a claudecode-* call must look exactly like the omnipool."""
import http.server, json, os, sys, tempfile, threading, traceback, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_claudecode_relay as R  # noqa: E402

SSE = b"event: message_start\ndata: {}\n\nevent: message_stop\ndata: {}\n\n"


def upstream():
    class Hd(http.server.BaseHTTPRequestHandler):
        def _raw(self, code, ctype, b):
            self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            if self.path == "/v1/models":
                return self._raw(200, "application/json", json.dumps({"data": [{"id": "omnipool-code"}]}).encode())
            self._raw(200, "application/json", json.dumps({"path": self.path, "h": self.headers.get("X-Omnipool")}).encode())

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if body.get("stream"):
                return self._raw(200, "text/event-stream", SSE)
            self._raw(200, "application/json", json.dumps({"path": self.path, "content": [{"type": "text", "text": "free"}]}).encode())

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_port


def paid(path, body):
    return 200, {"content": [{"type": "text", "text": "paid"}]}


def start():
    d = tempfile.mkdtemp()
    srv = R.make_server(upstream(), os.path.join(d, "unified.db"), paid, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % srv.server_address[1]


def raw(url, path, body=None, headers=None):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


def test_any_get_path_and_query_pass_through_with_headers():
    url = start()
    code, ctype, b = raw(url, "/api/modelle?x=1", headers={"X-Omnipool": "1"})
    assert code == 200 and json.loads(b) == {"path": "/api/modelle?x=1", "h": "1"}, b


def test_any_post_path_passes_through():
    url = start()
    code, _, b = raw(url, "/api/waehle", {"klasse": "code"})
    assert json.loads(b)["path"] == "/api/waehle"


def test_streamed_answer_keeps_bytes_and_content_type():
    url = start()
    code, ctype, b = raw(url, "/v1/messages", {"model": "nvidia/x", "stream": True, "messages": []})
    assert code == 200 and ctype.startswith("text/event-stream") and b == SSE, (ctype, b)


def test_claudecode_default_streams_from_the_free_route():
    url = start()
    code, ctype, b = raw(url, "/v1/messages", {"model": "claudecode-default", "stream": True, "messages": []})
    assert code == 200 and ctype.startswith("text/event-stream") and b == SSE, (ctype, b)


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("CLAUDECODE_PROXY_OK" if rc == 0 else "CLAUDECODE_PROXY_FAIL"); sys.exit(rc)
