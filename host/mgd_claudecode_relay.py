#!/usr/bin/env python3
"""mgd_claudecode_relay - Host-side relay for claudecode model group."""
import http.server
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from typing import Callable, Dict, Tuple, Any


FREE_MODEL = "omnipool-code"
LEARN_N = 3
PROBE_EVERY = 5

MAX_BODY_SIZE = 8 * 1024 * 1024  # 8 MB

CLAUDECODE_MODELS = {
    "claudecode-default",
    "claudecode-auto",
    "claudecode-intelligence",
}


class StrategyLedger:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS strategy_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy TEXT,
                    route TEXT,
                    paid INTEGER,
                    ok INTEGER,
                    ms INTEGER,
                    created_at REAL
                )
            """)

    def log(self, strategy: str, route: str, paid: int, ok: int, ms: int):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO strategy_ledger (strategy, route, paid, ok, ms, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (strategy, route, paid, ok, ms, time.time()),
            )


class RelayHandler(http.server.BaseHTTPRequestHandler):
    _auto_state = {"free_failures": 0, "paid_calls_since_probe": 0}
    _auto_lock = threading.Lock()

    def __init__(self, *args, upstream: str, paid: Callable, ledger: StrategyLedger, **kwargs):
        self.upstream = upstream.rstrip("/")
        self.paid = paid
        self.ledger = ledger
        super().__init__(*args, **kwargs)

    def log_message(self, *args):
        pass

    def _send_json(self, status: int, obj: dict):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        content_length = self.headers.get("Content-Length")
        if not content_length:
            return {}
        length = int(content_length)
        if length > MAX_BODY_SIZE:
            raise ValueError("body too large")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError("bad json")

    def do_GET(self):
        if self.path == "/v1/models":
            self._handle_models()
        else:
            self._proxy_upstream("GET", None)

    def do_POST(self):
        if self.path == "/v1/messages":
            try:
                body = self._read_body()
            except ValueError as e:
                self._send_json(400 if "json" in str(e) else 413, {"error": str(e)})
                return

            model = body.get("model", "")
            if model == "claudecode-default":
                self._handle_default(body)
            elif model == "claudecode-intelligence":
                self._handle_intelligence(body)
            elif model == "claudecode-auto":
                self._handle_auto(body)
            else:
                self._proxy_upstream("POST", body)
        else:
            self._proxy_upstream("POST", None)

    def _handle_models(self):
        try:
            req = urllib.request.Request(self.upstream + "/v1/models")
            with urllib.request.urlopen(req, timeout=10) as r:
                upstream_models = json.loads(r.read())
        except Exception:
            upstream_models = {"data": []}

        data = upstream_models.get("data", [])
        ids = {m.get("id") for m in data}
        for m in CLAUDECODE_MODELS:
            if m not in ids:
                data.append({"id": m})
        self._send_json(200, {"data": data})

    def _handle_default(self, body: dict):
        start = time.time()
        body = dict(body)
        body["model"] = FREE_MODEL
        try:
            status, resp = self._call_upstream(body)
            ok = 1 if status == 200 and self._has_content(resp) else 0
            self.ledger.log("default", "free", 0, ok, int((time.time() - start) * 1000))
            self._send_json(status, resp)
        except Exception:
            self.ledger.log("default", "free", 0, 0, int((time.time() - start) * 1000))
            raise

    def _handle_intelligence(self, body: dict):
        start = time.time()
        try:
            status, resp = self.paid(self.path, body)
            ok = 1 if status == 200 and self._has_content(resp) else 0
            self.ledger.log("intelligence", "paid", 1, ok, int((time.time() - start) * 1000))
            self._send_json(status, resp)
        except Exception:
            # Log paid failure
            self.ledger.log("intelligence", "paid", 1, 0, int((time.time() - start) * 1000))
            # fallback to free
            start = time.time()
            body = dict(body)
            body["model"] = FREE_MODEL
            try:
                status, resp = self._call_upstream(body)
                ok = 1 if status == 200 and self._has_content(resp) else 0
                self.ledger.log("intelligence", "free", 0, ok, int((time.time() - start) * 1000))
                self._send_json(status, resp)
            except Exception:
                self.ledger.log("intelligence", "free", 0, 0, int((time.time() - start) * 1000))
                raise

    def _handle_auto(self, body: dict):
        with self._auto_lock:
            state = self._auto_state
            # Check if we should skip free and go straight to paid
            if state["free_failures"] >= LEARN_N:
                # Try paid directly
                start = time.time()
                try:
                    status, resp = self.paid(self.path, body)
                    ok = 1 if status == 200 and self._has_content(resp) else 0
                    self.ledger.log("auto", "paid", 1, ok, int((time.time() - start) * 1000))
                    state["paid_calls_since_probe"] += 1
                    # Probe check
                    if state["paid_calls_since_probe"] >= PROBE_EVERY:
                        state["paid_calls_since_probe"] = 0
                        # Try free as probe
                        probe_body = dict(body)
                        probe_body["model"] = FREE_MODEL
                        try:
                            probe_status, probe_resp = self._call_upstream(probe_body)
                            if probe_status == 200 and self._has_content(probe_resp):
                                # Probe succeeded, reset to free
                                state["free_failures"] = 0
                                self._send_json(probe_status, probe_resp)
                                return
                        except Exception:
                            pass
                    self._send_json(status, resp)
                    return
                except Exception:
                    self.ledger.log("auto", "paid", 1, 0, int((time.time() - start) * 1000))
                    raise

            # Try free first
            start = time.time()
            free_body = dict(body)
            free_body["model"] = FREE_MODEL
            try:
                status, resp = self._call_upstream(free_body)
                ok = 1 if status == 200 and self._has_content(resp) else 0
                self.ledger.log("auto", "free", 0, ok, int((time.time() - start) * 1000))
                if ok:
                    state["free_failures"] = 0
                    state["paid_calls_since_probe"] = 0
                    self._send_json(status, resp)
                    return
            except Exception:
                self.ledger.log("auto", "free", 0, 0, int((time.time() - start) * 1000))

            # Free failed, escalate to paid
            state["free_failures"] += 1
            start = time.time()
            try:
                status, resp = self.paid(self.path, body)
                ok = 1 if status == 200 and self._has_content(resp) else 0
                self.ledger.log("auto", "paid", 1, ok, int((time.time() - start) * 1000))
                state["paid_calls_since_probe"] = 1
                self._send_json(status, resp)
            except Exception:
                self.ledger.log("auto", "paid", 1, 0, int((time.time() - start) * 1000))
                raise

    def _call_upstream(self, body: dict) -> Tuple[int, dict]:
        data = json.dumps(body).encode()
        req = urllib.request.Request(
            self.upstream + "/v1/messages",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())

    def _proxy_upstream(self, method: str, body: dict | None):
        url = self.upstream + self.path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                resp_body = r.read()
                self.send_response(r.status)
                for k, v in r.headers.items():
                    if k.lower() not in ("transfer-encoding",):
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(resp_body)
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            for k, v in e.headers.items():
                if k.lower() not in ("transfer-encoding",):
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(e.read() or b"")

    @staticmethod
    def _has_content(resp: dict) -> bool:
        content = resp.get("content")
        if not content:
            return False
        for item in content:
            if item.get("type") == "text" and item.get("text", "").strip():
                return True
        return False


def make_server(
    upstream: str,
    db_path: str,
    paid: Callable[[str, dict], Tuple[int, dict]],
    host: str = "127.0.0.1",
    port: int = 0,
) -> http.server.ThreadingHTTPServer:
    ledger = StrategyLedger(db_path)

    class Handler(RelayHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, upstream=upstream, paid=paid, ledger=ledger, **kwargs)

    return http.server.ThreadingHTTPServer((host, port), Handler)


def paid_claude(path: str, body: dict) -> Tuple[int, dict]:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")
    url = "https://api.anthropic.com" + path
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, json.loads(r.read())


def main():
    if len(sys.argv) < 2:
        print("usage: mgd_claudecode_relay.py run|paid", file=sys.stderr)
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "run":
        db_path = os.path.expanduser("~/mgd/immune/unified.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        srv = make_server(
            "http://127.0.0.1:8799",
            db_path,
            paid_claude,
            "127.0.0.1",
            8870,
        )
        print(f"Serving on {srv.server_address[0]}:{srv.server_address[1]}", file=sys.stderr)
        srv.serve_forever()
    elif cmd == "paid":
        if len(sys.argv) < 4:
            print("usage: mgd_claudecode_relay.py paid <path> <json_body>", file=sys.stderr)
            sys.exit(1)
        path = sys.argv[2]
        body = json.loads(sys.argv[3])
        status, resp = paid_claude(path, body)
        print(json.dumps({"status": status, "body": resp}))
    else:
        print(f"unknown command: {cmd}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()