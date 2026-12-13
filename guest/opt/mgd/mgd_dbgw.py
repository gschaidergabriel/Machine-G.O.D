#!/usr/bin/env python3
"""DB Gateway (runs inside the EntityOS guest as user mg): narrow HTTP gateway to unified.db.
Env: MGD_DBGW_PORT (default 8852), MGD_UNIFIED_DB, MGD_DBGW_KEY_FILE (default /home/mg/.secret/dbgw.key).
Stdlib only: python3, sqlite3, http.server, urllib, json, hmac, base64, threading, time, os, sys, re."""
import base64
import hmac
import json
import os
import re
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PORT = int(os.environ.get("MGD_DBGW_PORT", "8852"))
HOME = "/home/mg"

def _key_file():
    return os.environ.get("MGD_DBGW_KEY_FILE", os.path.join(HOME, ".secret", "dbgw.key"))

PRIVATE_TABLES = {
    "free_token_calls", "vault_uebersicht", "vault_ereignis", "kb_konto", "kb_zugang",
    "bank_events", "p2p_alerts", "p2p_events", "p2p_orders", "p2p_recon",
    "phone_link_log", "phone_retina_text", "f2_retina_welt_event", "f2_retina_obs",
    "f2_retina_geschehen", "star_telegram_nachricht", "f2_chatgpt_organ_message",
    "f2_chatgpt_organ_run"
}
PRIVATE_PATTERNS = [re.compile(r".*(token|secret|password|apikey|vault|credential|private).*", re.I)]

READ_KEYWORDS = {"SELECT", "WITH", "PRAGMA"}
WRITE_KEYWORDS = {"INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE"}
ALLOWED_PRAGMA_READ = {"table_info", "table_xinfo", "index_list", "foreign_key_list"}

MAX_ROWS = 5000
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_BODY_BYTES = 4_000_000
STATEMENT_TIMEOUT_MS = 10000
MAX_BATCH_STMTS = 200

_key_cache = None
_key_cache_mtime = 0


def _load_key():
    global _key_cache, _key_cache_mtime
    try:
        key_file = _key_file()
        st = os.stat(key_file)
        if _key_cache is None or st.st_mtime > _key_cache_mtime:
            with open(key_file, "rb") as f:
                _key_cache = f.read().strip()
            _key_cache_mtime = st.st_mtime
        return _key_cache
    except OSError:
        return None


def _check_auth(handler):
    key = _load_key()
    if key is None:
        return False, 503
    auth = handler.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return False, 401
    token = auth[7:].strip()
    if not hmac.compare_digest(token.encode(), key):
        return False, 401
    return True, 200


def _log(handler, method, path, status, rows=0, ms=0):
    sys.stderr.write(f"{method} {path} {status} rows={rows} ms={ms}\n")
    sys.stderr.flush()


def _connect_db():
    db_path = os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
    conn = sqlite3.connect(db_path, isolation_level=None, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _is_private_table(name):
    if name in PRIVATE_TABLES:
        return True
    for pat in PRIVATE_PATTERNS:
        if pat.match(name):
            return True
    return False


def _authorizer(action, arg1, arg2, dbname, trigger):
    if action == sqlite3.SQLITE_ATTACH or action == sqlite3.SQLITE_DETACH:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        if arg1 and arg1.lower() in ("writable_schema", "journal_mode", "page_size", "cache_size", "temp_store",
                                      "synchronous", "locking_mode", "auto_vacuum", "secure_delete", "max_page_count"):
            if arg2 is not None:
                return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_DROP_TABLE or action == sqlite3.SQLITE_DROP_INDEX or action == sqlite3.SQLITE_DROP_VIEW or action == sqlite3.SQLITE_DROP_TRIGGER:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_ALTER_TABLE:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION:
        if (arg2 or "").lower() in ("load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"):
            return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ:
        if arg1 and _is_private_table(arg1):
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _first_keyword(sql):
    m = re.match(r"^\s*(\w+)", sql, re.I)
    return m.group(1).upper() if m else ""


def _validate_statement(sql, write_flag):
    sql_stripped = sql.rstrip()
    if not sql_stripped:
        return False, "empty statement", 400
    if not sqlite3.complete_statement(sql_stripped + ";"):
        return False, "incomplete statement", 400
    if sql_stripped.count(";") > 1 or (sql_stripped.count(";") == 1 and not sql_stripped.endswith(";")):
        return False, "multiple statements", 400
    kw = _first_keyword(sql)
    if not kw:
        return False, "empty statement", 400

    # Policy violations -> 403
    if re.search(r"\b(DROP|ALTER|ATTACH|DETACH|VACUUM|load_extension)\b", sql, re.I):
        return False, "forbidden keyword", 403
    if re.search(r"sqlite_master", sql, re.I):
        return False, "sqlite_master access forbidden", 403
    for pt in PRIVATE_TABLES:
        if re.search(rf"\b{re.escape(pt)}\b", sql, re.I):
            return False, f"private table {pt} referenced", 403
    for pat in PRIVATE_PATTERNS:
        if pat.search(sql):
            return False, "private table pattern matched", 403

    # Write flag validation
    if write_flag:
        if kw == "PRAGMA":
            return False, "PRAGMA not allowed with write:true", 403
        if kw not in WRITE_KEYWORDS:
            return False, f"write flag but statement starts with {kw}", 403
        if kw == "CREATE":
            if not re.match(r"^\s*CREATE\s+(TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\b", sql, re.I):
                return False, "CREATE must be IF NOT EXISTS", 400
    else:
        if kw == "PRAGMA":
            pragma_name = re.match(r"^\s*PRAGMA\s+(\w+)\b", sql, re.I)
            if pragma_name and pragma_name.group(1).lower() not in ALLOWED_PRAGMA_READ:
                return False, f"PRAGMA {pragma_name.group(1)} not allowed", 403
        if kw not in READ_KEYWORDS:
            return False, f"read statement starts with {kw}", 403
    return True, "", 200


def _progress_handler(conn):
    def handler():
        raise sqlite3.OperationalError("statement timeout")
    conn.set_progress_handler(handler, 100000)


def _encode_value(v):
    if isinstance(v, bytes):
        return {"$b64": base64.b64encode(v).decode()}
    return v


def _decode_value(v):
    if isinstance(v, dict) and "$b64" in v and len(v) == 1:
        try:
            return base64.b64decode(v["$b64"])
        except Exception:
            return v
    return v


def _execute_query(conn, sql, params, write, commit=True):
    cur = conn.cursor()
    cur.execute(sql, params)
    if write:
        if commit:
            conn.commit()
        return {"cols": [], "rows": [], "n": 0, "rowcount": cur.rowcount, "last_id": cur.lastrowid}
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = []
    total_bytes = 0
    truncated = False
    for i, row in enumerate(cur):
        if i >= MAX_ROWS:
            truncated = True
            break
        encoded = [_encode_value(v) for v in row]
        row_json = json.dumps(encoded, separators=(",", ":"), ensure_ascii=False)
        if total_bytes + len(row_json) > MAX_RESPONSE_BYTES:
            truncated = True
            break
        rows.append(encoded)
        total_bytes += len(row_json)
    return {"cols": cols, "rows": rows, "n": len(rows), "rowcount": cur.rowcount, "last_id": cur.lastrowid, "truncated": truncated}


class GatewayHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, status, data):
        body = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        cl = self.headers.get("Content-Length")
        if not cl:
            return None
        length = int(cl)
        if length > MAX_BODY_BYTES:
            left = min(length, 32 * 1024 * 1024)  # drain (bounded) so the client can read the 413 instead of a broken pipe
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            return None
        return self.rfile.read(length)

    def do_GET(self):
        start = time.monotonic()
        if self.path != "/health":
            _log(self, "GET", self.path, 404, 0, int((time.monotonic() - start) * 1000))
            self._send_json(404, {"ok": False, "error": "NotFound: not found"})
            return
        ok, code = _check_auth(self)
        if not ok:
            _log(self, "GET", self.path, code, 0, int((time.monotonic() - start) * 1000))
            self._send_json(code, {"ok": False, "error": "Unauthorized: invalid or missing token" if code == 401 else "ServiceUnavailable: no key file"})
            return
        try:
            conn = _connect_db()
            conn.set_authorizer(_authorizer)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'")
            tables = cur.fetchone()[0]
            cur.execute("PRAGMA journal_mode")
            wal = cur.fetchone()[0] == "wal"
            conn.close()
            data = {"ok": True, "tables": tables, "wal": wal}
            _log(self, "GET", self.path, 200, 1, int((time.monotonic() - start) * 1000))
            self._send_json(200, data)
        except Exception as e:
            import traceback
            sys.stderr.write(f"HEALTH ERROR: {type(e).__name__}: {e}\n{traceback.format_exc()}\n")
            sys.stderr.flush()
            _log(self, "GET", self.path, 500, 0, int((time.monotonic() - start) * 1000))
            self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})

    def do_POST(self):
        start = time.monotonic()
        if self.path not in ("/q", "/batch"):
            _log(self, "POST", self.path, 404, 0, int((time.monotonic() - start) * 1000))
            self._send_json(404, {"ok": False, "error": "NotFound: not found"})
            return
        ok, code = _check_auth(self)
        if not ok:
            _log(self, "POST", self.path, code, 0, int((time.monotonic() - start) * 1000))
            self._send_json(code, {"ok": False, "error": "Unauthorized: invalid or missing token" if code == 401 else "ServiceUnavailable: no key file"})
            return
        body = self._read_body()
        if body is None:
            _log(self, "POST", self.path, 413, 0, int((time.monotonic() - start) * 1000))
            self._send_json(413, {"ok": False, "error": "PayloadTooLarge: body too large"})
            return
        try:
            req = json.loads(body.decode())
        except json.JSONDecodeError:
            _log(self, "POST", self.path, 400, 0, int((time.monotonic() - start) * 1000))
            self._send_json(400, {"ok": False, "error": "BadRequest: invalid JSON"})
            return
        conn = None
        try:
            conn = _connect_db()
            conn.set_authorizer(_authorizer)
            _progress_handler(conn)
            if self.path == "/q":
                sql = req.get("sql", "")
                params = req.get("params", [])
                write = bool(req.get("write", False))
                valid, err, status = _validate_statement(sql, write)
                if not valid:
                    _log(self, "POST", self.path, status, 0, int((time.monotonic() - start) * 1000))
                    self._send_json(status, {"ok": False, "error": f"BadRequest: {err}"})
                    return
                params = [_decode_value(v) for v in params]
                result = _execute_query(conn, sql, params, write)
                _log(self, "POST", self.path, 200, result.get("n", 0), int((time.monotonic() - start) * 1000))
                self._send_json(200, {"ok": True, **result})
            else:
                stmts = req.get("stmts", [])
                if not isinstance(stmts, list) or len(stmts) == 0 or len(stmts) > MAX_BATCH_STMTS:
                    _log(self, "POST", self.path, 400, 0, int((time.monotonic() - start) * 1000))
                    self._send_json(400, {"ok": False, "error": "BadRequest: stmts must be 1-200 items"})
                    return
                conn.execute("BEGIN IMMEDIATE")
                results = []
                for i, stmt in enumerate(stmts):
                    sql = stmt.get("sql", "")
                    params = stmt.get("params", [])
                    write = bool(stmt.get("write", False))
                    valid, err, status = _validate_statement(sql, write)
                    if not valid:
                        conn.execute("ROLLBACK")
                        _log(self, "POST", self.path, status, 0, int((time.monotonic() - start) * 1000))
                        self._send_json(status, {"ok": False, "error": f"BadRequest: stmt {i}: {err}"})
                        return
                    params = [_decode_value(v) for v in params]
                    res = _execute_query(conn, sql, params, write, commit=False)
                    results.append(res)
                conn.execute("COMMIT")
                _log(self, "POST", self.path, 200, sum(r.get("n", 0) for r in results), int((time.monotonic() - start) * 1000))
                self._send_json(200, {"ok": True, "results": results})
        except sqlite3.OperationalError as e:
            if conn:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
            if "not authorized" in str(e).lower():
                _log(self, "POST", self.path, 403, 0, int((time.monotonic() - start) * 1000))
                self._send_json(403, {"ok": False, "error": "Forbidden: statement not authorized"})
            elif "timeout" in str(e).lower():
                _log(self, "POST", self.path, 408, 0, int((time.monotonic() - start) * 1000))
                self._send_json(408, {"ok": False, "error": "RequestTimeout: statement timeout"})
            else:
                _log(self, "POST", self.path, 400, 0, int((time.monotonic() - start) * 1000))
                self._send_json(400, {"ok": False, "error": f"OperationalError: {str(e)[:200]}"})
        except sqlite3.Error as e:
            if conn:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
            _log(self, "POST", self.path, 403 if "denied" in str(e).lower() or "authorization" in str(e).lower() else 400, 0, int((time.monotonic() - start) * 1000))
            self._send_json(403 if "denied" in str(e).lower() or "authorization" in str(e).lower() else 400, {"ok": False, "error": f"SqliteError: {str(e)[:200]}"})
        except Exception as e:
            if conn:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
            _log(self, "POST", self.path, 500, 0, int((time.monotonic() - start) * 1000))
            self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
        finally:
            if conn:
                conn.close()


def run():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), GatewayHandler)
    sys.stderr.write(f"mgd_dbgw listening on 0.0.0.0:{PORT}\n")
    sys.stderr.flush()
    server.serve_forever()


if __name__ == "__main__":
    run()