#!/usr/bin/env python3
"""Host relay 127.0.0.1:8880 in front of the omnipool (8799): the guest's door to models, plus the UI group "claudecode".
Everything that is not a claudecode-* call passes through byte for byte. Keys live only here on the host, never in the VM.
  claudecode-default       free route (FREE_MODEL on the omnipool), never paid
  claudecode-intelligence  paid route (the host's logged-in `claude` CLI, no API key); on failure the free route
  claudecode-auto          free first, paid only when free fails; after LEARN_N free failures in a row it goes straight to paid,
                           probing the free route every PROBE_EVERY calls (Gabriel 2026-12-15: no cap, Claude as little as possible)
Every claudecode call is one row per route tried in strategy_ledger.
Pass-through streams chunk by chunk. shortcut: claudecode-* answers are buffered (one route may be retried on another); upgrade if they need live tokens."""
import http.server, json, os, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

FREE_MODEL, LEARN_N, PROBE_EVERY = "omnipool-code", 3, 5
MAX_BODY = 8 * 1024 * 1024
IDS = ("claudecode-default", "claudecode-auto", "claudecode-intelligence")
HOP = {"connection", "keep-alive", "transfer-encoding", "content-length", "host", "proxy-connection", "upgrade", "te", "trailer"}


def _ok(status, ctype, data):
    if status != 200 or not data:
        return False
    if "event-stream" in (ctype or ""):
        return True
    try:
        j = json.loads(data)
    except ValueError:
        return False
    return any(c.get("text", "").strip() for c in j.get("content") or [] if isinstance(c, dict)) or bool(j.get("choices"))


def make_server(upstream, db_path, paid, host="127.0.0.1", port=0):
    upstream = upstream.rstrip("/")
    with sqlite3.connect(db_path) as c:
        c.execute("CREATE TABLE IF NOT EXISTS strategy_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, strategy TEXT, route TEXT, paid INTEGER, ok INTEGER, ms INTEGER, created_at REAL)")
    auto, lock = {"fails": 0, "since": 0}, threading.Lock()

    def log(strategy, route, ok, t0):
        with sqlite3.connect(db_path) as c:
            c.execute("INSERT INTO strategy_ledger (strategy, route, paid, ok, ms, created_at) VALUES (?,?,?,?,?,?)",
                      (strategy, route, int(route == "paid"), int(ok), int((time.time() - t0) * 1000), time.time()))

    def fwd(method, path, data, headers):
        req = urllib.request.Request(upstream + path, data=data, method=method, headers={k: v for k, v in headers.items() if k.lower() not in HOP})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return r.status, list(r.headers.items()), r.read()
        except urllib.error.HTTPError as e:
            return e.code, list(e.headers.items()), e.read() or b""
        except Exception as e:
            return 502, [("Content-Type", "application/json")], json.dumps({"error": "upstream: %s" % type(e).__name__}).encode()

    def call_paid(path, body):
        try:
            r = paid(path, body)
        except Exception:
            return None
        if len(r) == 3:
            return r[0], [("Content-Type", r[2])], r[1]
        return r[0], [("Content-Type", "application/json")], json.dumps(r[1]).encode()

    def ctype(hdrs):
        return next((v for k, v in hdrs if k.lower() == "content-type"), "")

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def reply(self, status, hdrs, data):
            self.send_response(status)
            for k, v in hdrs:
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def err(self, code, msg):
            self.reply(code, [("Content-Type", "application/json")], json.dumps({"error": msg}).encode())

        def stream(self, method, data):
            """pass-through, chunk by chunk (token streams stay live for every model)"""
            req = urllib.request.Request(upstream + self.path, data=data, method=method, headers={k: v for k, v in self.headers.items() if k.lower() not in HOP})
            try:
                r = urllib.request.urlopen(req, timeout=600)
            except urllib.error.HTTPError as e:
                r = e
            except Exception as e:
                return self.err(502, "upstream: %s" % type(e).__name__)
            with r:
                self.send_response(r.status)
                for k, v in r.headers.items():
                    if k.lower() not in HOP:
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                read = getattr(r, "read1", r.read)
                while True:
                    chunk = read(65536)
                    if not chunk:
                        break
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")

        def ausbau(self, fn):
            """Hyperbrain Ausbau tickets (host/mgd_ausbau.py); fail-open: when the module is missing the request is not ours"""
            try:
                import mgd_ausbau
                st, j = fn(mgd_ausbau)
            except Exception as e:
                return self.err(500, "ausbau: %s" % type(e).__name__)
            self.reply(st, [("Content-Type", "application/json")], json.dumps(j).encode())

        def do_GET(self):
            if self.path.startswith("/ausbau/status"):
                from urllib.parse import parse_qs, urlparse
                return self.ausbau(lambda m: m.status(parse_qs(urlparse(self.path).query).get("id", [""])[0]))
            if self.path.split("?")[0] != "/v1/models":
                return self.stream("GET", None)
            st, hd, data = fwd("GET", self.path, None, self.headers)
            if self.path.split("?")[0] == "/v1/models" and st == 200:
                try:
                    j = json.loads(data)
                    have = {m.get("id") for m in j.get("data", [])}
                    j.setdefault("data", []).extend({"id": i} for i in IDS if i not in have)
                    data = json.dumps(j).encode()
                except ValueError:
                    pass
            self.reply(st, hd, data)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self.err(413, "body too large")
            raw = self.rfile.read(n)
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                return self.err(400, "bad json")
            if self.path == "/ausbau/ticket":
                return self.ausbau(lambda m: m.intake(body))
            model = body.get("model", "") if isinstance(body, dict) else ""
            if model not in IDS:
                return self.stream("POST", raw)
            self.reply(*getattr(self, "s_" + model.split("-", 1)[1])(body))

        def free(self, strategy, body):
            t0 = time.time()
            data = json.dumps(dict(body, model=FREE_MODEL)).encode()
            hdrs = {k: v for k, v in self.headers.items() if k.lower() != "content-length"}
            r = fwd("POST", self.path, data, hdrs)
            good = _ok(r[0], ctype(r[1]), r[2])
            log(strategy, "free", good, t0)
            return r, good

        def paid(self, strategy, body):
            t0 = time.time()
            r = call_paid(self.path, body)
            good = r is not None and _ok(r[0], ctype(r[1]), r[2])
            log(strategy, "paid", good, t0)
            return r, good

        def s_default(self, body):
            return self.free("default", body)[0]

        def s_intelligence(self, body):
            r, good = self.paid("intelligence", body)
            return r if good else self.free("intelligence", body)[0]

        def s_auto(self, body):
            with lock:
                skip = auto["fails"] >= LEARN_N
                if skip:
                    auto["since"] += 1
                    probe = auto["since"] >= PROBE_EVERY
                    if probe:
                        auto["since"] = 0
            fr = None
            if not skip or probe:
                fr, good = self.free("auto", body)
                with lock:
                    auto["fails"] = 0 if good else auto["fails"] + 1
                if good:
                    return fr
            pr, good = self.paid("auto", body)
            if good or fr is None:
                return pr or (502, [("Content-Type", "application/json")], b'{"error": "no route answered"}')
            return fr

    return http.server.ThreadingHTTPServer((host, port), H)


def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict))


def paid_cli(path, body):
    """Paid route over the host's logged-in `claude` CLI (subscription login, Gabriel 2026-12-15): no API key anywhere,
    hooks and tools off, the conversation on stdin. Raises on any CLI failure so the caller falls back to free."""
    sys_txt = _text(body.get("system", "")) or "\n".join(_text(m.get("content")) for m in body.get("messages", []) if m.get("role") == "system")
    turns = "\n\n".join("%s: %s" % (m.get("role", "user"), _text(m.get("content"))) for m in body.get("messages", []) if m.get("role") != "system")
    prompt = ("System: %s\n\n" % sys_txt if sys_txt else "") + turns
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    cmd = ["claude", "-p", "--output-format", "json", "--no-session-persistence", "--tools", "", "--settings", json.dumps({"disableAllHooks": True})]
    model = os.environ.get("MGD_CLAUDECODE_CLI_MODEL")
    if model:
        cmd += ["--model", model]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=600, env=env, cwd=tempfile.gettempdir())
    out = json.loads(r.stdout)
    if r.returncode != 0 or out.get("is_error") or not str(out.get("result", "")).strip():
        raise RuntimeError("claude cli failed")
    text = out["result"]
    if path.endswith("/chat/completions"):
        return 200, {"object": "chat.completion", "model": "claudecode-cli", "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}
    return 200, {"type": "message", "role": "assistant", "model": "claudecode-cli", "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}


def main():
    if sys.argv[1:2] != ["run"]:
        sys.exit("usage: mgd_claudecode_relay.py run")
    db = os.path.join(os.environ.get("MGD_IMMUNE_HOST_DIR", os.path.expanduser("~/mgd/immune")), "unified.db")
    os.makedirs(os.path.dirname(db), exist_ok=True)
    port = int(os.environ.get("MGD_CLAUDECODE_PORT", "8880"))
    make_server(os.environ.get("MGD_OMNI_URL", "http://127.0.0.1:8799"), db, paid_cli, "127.0.0.1", port).serve_forever()


if __name__ == "__main__":
    main()
