#!/usr/bin/env python3
"""Acceptance (3rd part of P4): pass-through streams. All guest model traffic goes through the relay, so a token stream from the omnipool
must reach the guest chunk by chunk, not after the whole answer. Written before the code; never edited to pass."""
import http.client, http.server, json, os, sys, tempfile, threading, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_claudecode_relay as R  # noqa: E402


def upstream():
    class Hd(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            for part in (b"event: a\ndata: 1\n\n", b"event: b\ndata: 2\n\n"):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part)); self.wfile.flush(); time.sleep(1.5)
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_port


def test_passthrough_stream_arrives_before_the_answer_ends():
    srv = R.make_server(upstream(), os.path.join(tempfile.mkdtemp(), "u.db"), lambda p, b: (500, {}), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    t0 = time.time()
    c.request("POST", "/v1/messages", json.dumps({"model": "nvidia/x", "stream": True}), {"Content-Type": "application/json"})
    r = c.getresponse()
    first = r.read1(100)
    t_first = time.time() - t0
    rest = r.read()
    assert first.startswith(b"event: a") and t_first < 1.2, (first, t_first)
    assert first + rest == b"event: a\ndata: 1\n\nevent: b\ndata: 2\n\n", first + rest
    assert r.getheader("Content-Type") == "text/event-stream"


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("CLAUDECODE_STREAM_OK" if rc == 0 else "CLAUDECODE_STREAM_FAIL"); sys.exit(rc)
