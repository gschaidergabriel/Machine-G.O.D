#!/usr/bin/env python3
"""Acceptance for P4 (host/mgd_claudecode_relay.py): the UI model group "claudecode" with three strategies, served on the HOST so keys never enter the VM.
Written before the code; never edited to pass. Gabriel 2026-12-15: no cap, but Claude as little as possible.

make_server(upstream, db_path, paid, host="127.0.0.1", port=0) -> ThreadingHTTPServer
  upstream: base URL of the omnipool (free).  paid(path, body_dict) -> (status, body_dict): the host-side paid Claude route.
  GET  /v1/models          upstream list + claudecode-default, claudecode-auto, claudecode-intelligence
  POST any other model     forwarded unchanged to upstream (same path, same body, same status and body back)
  claudecode-default       free: upstream with model FREE_MODEL ("omnipool-code"); never paid
  claudecode-intelligence  paid route; if it fails, falls back to the free route
  claudecode-auto          free first; paid only when the free answer failed (non-200 or empty); learns: after the free route failed
                           LEARN_N times in a row for auto, auto goes straight to paid until a probe every PROBE_EVERY calls succeeds free again
  every claudecode call    one row in strategy_ledger(strategy, route, paid, ok, ms, created_at)"""
import http.server, json, os, sqlite3, sys, tempfile, threading, traceback, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_claudecode_relay as R  # noqa: E402

UP = {"calls": [], "fail": False}


def upstream():
    class Hd(http.server.BaseHTTPRequestHandler):
        def _out(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            self._out(200, {"data": [{"id": "omnipool-code"}, {"id": "nvidia/x"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            UP["calls"].append((self.path, body))
            if UP["fail"]:
                return self._out(502, {"error": "pool down"})
            self._out(200, {"content": [{"type": "text", "text": "free:" + body["model"]}]})

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_port


class Paid:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, path, body):
        self.calls.append((path, body))
        if self.fail:
            raise RuntimeError("no paid route")
        return 200, {"content": [{"type": "text", "text": "paid"}]}


def start(paid=None):
    UP["calls"].clear(); UP["fail"] = False
    d = tempfile.mkdtemp()
    paid = paid or Paid()
    srv = R.make_server(upstream(), os.path.join(d, "unified.db"), paid, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % srv.server_address[1], d, paid, srv


def call(url, path, body=None):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def msg(model):
    return {"model": model, "max_tokens": 50, "messages": [{"role": "user", "content": "fix it"}]}


def ledger(d):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute("SELECT strategy, route, paid, ok FROM strategy_ledger ORDER BY id").fetchall()
    finally:
        c.close()


def test_binds_loopback_only():
    _, _, _, srv = start()
    assert srv.server_address[0] == "127.0.0.1"


def test_models_lists_the_claudecode_group_on_top_of_upstream():
    url, *_ = start()
    code, m = call(url, "/v1/models")
    ids = [x["id"] for x in m["data"]]
    assert code == 200 and "nvidia/x" in ids and {"claudecode-default", "claudecode-auto", "claudecode-intelligence"} <= set(ids), ids


def test_other_models_pass_through_unchanged():
    url, d, paid, _ = start()
    code, r = call(url, "/v1/messages", msg("nvidia/x"))
    assert code == 200 and r["content"][0]["text"] == "free:nvidia/x"
    assert UP["calls"] == [("/v1/messages", msg("nvidia/x"))] and paid.calls == [] and ledger(d) == []


def test_upstream_errors_pass_through():
    url, d, paid, _ = start(); UP["fail"] = True
    assert call(url, "/v1/messages", msg("nvidia/x"))[0] == 502


def test_default_is_free_and_never_paid():
    url, d, paid, _ = start()
    code, r = call(url, "/v1/messages", msg("claudecode-default"))
    assert code == 200 and r["content"][0]["text"] == "free:" + R.FREE_MODEL and paid.calls == []
    assert ledger(d) == [("default", "free", 0, 1)]


def test_intelligence_uses_the_paid_route():
    url, d, paid, _ = start()
    code, r = call(url, "/v1/messages", msg("claudecode-intelligence"))
    assert code == 200 and r["content"][0]["text"] == "paid" and len(paid.calls) == 1 and UP["calls"] == []
    assert ledger(d) == [("intelligence", "paid", 1, 1)]


def test_intelligence_falls_back_to_free_when_paid_fails():
    url, d, paid, _ = start(Paid(fail=True))
    code, r = call(url, "/v1/messages", msg("claudecode-intelligence"))
    assert code == 200 and r["content"][0]["text"].startswith("free:")
    assert ledger(d) == [("intelligence", "paid", 1, 0), ("intelligence", "free", 0, 1)]


def test_auto_is_free_when_free_works():
    url, d, paid, _ = start()
    for _ in range(3):
        assert call(url, "/v1/messages", msg("claudecode-auto"))[1]["content"][0]["text"].startswith("free:")
    assert paid.calls == [] and ledger(d) == [("auto", "free", 0, 1)] * 3


def test_auto_escalates_to_paid_only_when_free_fails():
    url, d, paid, _ = start(); UP["fail"] = True
    code, r = call(url, "/v1/messages", msg("claudecode-auto"))
    assert code == 200 and r["content"][0]["text"] == "paid"
    assert ledger(d) == [("auto", "free", 0, 0), ("auto", "paid", 1, 1)]


def test_auto_learns_to_skip_a_failing_free_route_and_probes_back():
    url, d, paid, _ = start(); UP["fail"] = True
    for _ in range(R.LEARN_N):
        call(url, "/v1/messages", msg("claudecode-auto"))
    n_free = len(UP["calls"])
    call(url, "/v1/messages", msg("claudecode-auto"))
    assert len(UP["calls"]) == n_free, "after LEARN_N free failures auto goes straight to paid"
    UP["fail"] = False
    for _ in range(R.PROBE_EVERY):
        call(url, "/v1/messages", msg("claudecode-auto"))
    assert len(UP["calls"]) > n_free, "a probe tries the free route again"
    p = len(paid.calls)
    call(url, "/v1/messages", msg("claudecode-auto"))
    assert len(paid.calls) == p, "after a successful probe auto is free again"


def test_bad_json_is_400():
    url, *_ = start()
    req = urllib.request.Request(url + "/v1/messages", data=b"{nope", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5); code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    assert code == 400


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("CLAUDECODE_RELAY_OK" if rc == 0 else "CLAUDECODE_RELAY_FAIL"); sys.exit(rc)
