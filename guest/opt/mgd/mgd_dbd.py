#!/usr/bin/env python3
"""mgd_dbd: the guest-side DB bridge. The VM's unified.db is the only truth; host writers (hooks, daemons) reach it through this small HTTP/JSON
API instead of opening a file. Same semantics as sqlite3: implicit transaction on the first write, commit/rollback, rowcount, lastrowid.

  GET  /v1/health                       no token; counters only
  POST /v1/q        {sql, params|many, sid?}      one statement; without sid it is a one-shot autocommit connection
  POST /v1/script   {sql, sid?}                   executescript
  POST /v1/session  {}                  -> {sid}  a connection with a real (lazy) transaction, the client's "in_transaction" state
  POST /v1/commit | /v1/rollback | /v1/close {sid}
  POST /v1/tx       {key, statements:[{sql, params|many}]}   atomic batch, exactly once per key (spool replay)

Auth: Authorization: Bearer <token> (file MGD_DBD_TOKEN_FILE, mode 600; never logged). Values: blob = {"$b": base64}, inf/nan = {"$f": "inf"}.
Safety: sqlite authorizer allows normal DML/DDL and a short PRAGMA allow-list; ATTACH/DETACH, VACUUM, load_extension, writable_schema are denied.
An idle session is rolled back after MGD_DBD_SESSION_TTL seconds (default 30), so a dead client can never hold the write lock.
Env: MGD_DBD_DB (default /home/mg/.brain/agentzero/unified.db), MGD_DBD_BIND (0.0.0.0), MGD_DBD_PORT (8871), MGD_DBD_TOKEN_FILE (/home/mg/.secret/db.token)."""
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_sqlite_connect = sqlite3.connect          # bound at import: never the bridge client's patched connect
MAX_BODY = 8 << 20
MAX_ROWS = int(os.environ.get("MGD_DBD_MAX_ROWS", "500000"))
PRAGMA_OK = {"table_info", "table_xinfo", "table_list", "index_list", "index_info", "index_xinfo", "foreign_key_list", "foreign_keys", "busy_timeout",
             "user_version", "integrity_check", "quick_check", "wal_checkpoint", "data_version", "page_count", "page_size", "freelist_count", "database_list",
             "cache_size", "synchronous", "journal_mode", "temp_store", "mmap_size", "wal_autocheckpoint", "compile_options", "collation_list", "function_list",
             "encoding", "max_page_count", "optimize", "analysis_limit", "case_sensitive_like", "recursive_triggers", "defer_foreign_keys", "read_uncommitted"}
_FIRST_KW = re.compile(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*([A-Za-z]+)", re.S)


def enc(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"$b": base64.b64encode(bytes(v)).decode()}
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return {"$f": "nan" if v != v else ("inf" if v > 0 else "-inf")}
    return v


def dec(v):
    if isinstance(v, dict):
        if "$b" in v:
            return base64.b64decode(v["$b"])
        if "$f" in v:
            return float(v["$f"])
        return {k: dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [dec(x) for x in v]
    return v


def _authorizer(action, a1, a2, dbname, source):
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        name = (a1 or "").lower()
        if name not in PRAGMA_OK:
            return sqlite3.SQLITE_DENY
        if name == "journal_mode" and a2 and a2.lower() not in ("wal",):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (a2 or "").lower() in ("load_extension", "readfile", "writefile", "edit"):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


class _Lock:
    """The session lock; leaving it counts as activity, so a request that waited long for the DB lock is not reaped before its commit arrives."""
    def __init__(self, s):
        self.s, self.l = s, threading.Lock()

    def acquire(self, blocking=True):
        return self.l.acquire(blocking)

    def release(self):
        self.s.last = time.time()
        self.l.release()

    def __enter__(self):
        self.l.acquire()

    def __exit__(self, *a):
        self.release()


class Session:
    def __init__(self, conn):
        self.conn = conn
        self.last = time.time()
        self.lock = _Lock(self)


class State:
    def __init__(self, db, token, ttl):
        self.db, self.token, self.ttl = db, token, ttl
        self.sessions, self.expired = {}, set()
        self.lock = threading.Lock()
        self.started = time.time()
        self.requests = self.errors = 0
        self.stop = threading.Event()
        c = self.connect(isolation_level=None)
        c.execute("CREATE TABLE IF NOT EXISTS mgd_dbd_replay (key TEXT PRIMARY KEY, ts REAL)")
        c.close()

    def connect(self, isolation_level=""):
        c = _sqlite_connect(self.db, timeout=30, isolation_level=isolation_level, check_same_thread=False)
        c.execute("PRAGMA busy_timeout=30000")
        c.set_authorizer(_authorizer)
        return c

    def new_session(self):
        sid = uuid.uuid4().hex
        with self.lock:
            self.sessions[sid] = Session(self.connect(""))
        return sid

    def get(self, sid):
        with self.lock:
            s = self.sessions.get(sid)
            gone = sid in self.expired
        if not s:
            raise sqlite3.OperationalError("session expired (idle too long), the transaction was rolled back" if gone else "unknown session")
        s.last = time.time()
        return s

    def drop(self, sid, commit=False):
        with self.lock:
            s = self.sessions.pop(sid, None)
        if s:
            with s.lock:
                try:
                    s.conn.commit() if commit else s.conn.rollback()
                finally:
                    s.conn.close()

    def reap(self):
        while not self.stop.wait(max(0.05, self.ttl / 4)):
            now = time.time()
            with self.lock:
                old = [k for k, s in self.sessions.items() if now - s.last > self.ttl and s.lock.acquire(False)]
            for k in old:
                with self.lock:
                    s = self.sessions.pop(k, None)
                    self.expired.add(k)
                    if len(self.expired) > 4096:
                        self.expired.clear()
                if s:
                    try:
                        s.conn.rollback()
                        s.conn.close()
                    except sqlite3.Error:
                        pass


def _check_sql(sql):
    m = _FIRST_KW.match(sql or "")
    if m and m.group(1).upper() in ("VACUUM",):
        raise sqlite3.DatabaseError("VACUUM is not allowed through the bridge")


def run_stmt(conn, st):
    sql = st["sql"]
    _check_sql(sql)
    if "many" in st:
        cur = conn.executemany(sql, [tuple(dec(p)) if isinstance(p, list) else dec(p) for p in st["many"]])
    else:
        p = dec(st.get("params", []))
        cur = conn.execute(sql, tuple(p) if isinstance(p, list) else p)
    out = dict(ok=True, rowcount=cur.rowcount, lastrowid=cur.lastrowid, in_tx=conn.in_transaction)
    if cur.description:
        out["cols"] = [d[0] for d in cur.description]
        rows = cur.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            raise sqlite3.OperationalError("result larger than %d rows, use LIMIT or run the job inside the VM" % MAX_ROWS)
        out["rows"] = [[enc(v) for v in r] for r in rows]
    return out


def make_handler(state):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True          # headers + body leave in one segment: no 40 ms delayed-ACK stall per request
        wbufsize = 1 << 16

        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def do_GET(self):
            if self.path == "/v1/health":
                try:
                    c = state.connect(None)
                    dv = c.execute("PRAGMA data_version").fetchone()[0]
                    c.close()
                except sqlite3.Error:
                    dv = None
                return self._send(200, dict(ok=True, db=os.path.basename(state.db), sessions=len(state.sessions), requests=state.requests, errors=state.errors,
                                            uptime=round(time.time() - state.started), data_version=dv))
            if self.path == "/v1/snapshot":
                return self.snapshot()
            self._send(404, dict(ok=False, msg="not found"))

        def _auth(self):
            h = self.headers.get("Authorization") or ""
            return h.startswith("Bearer ") and hmac.compare_digest(h[7:].encode(), state.token.encode())

        def snapshot(self):
            """Consistent copy through the backup API (WAL rows included), streamed with its sha256. Needs one DB-size of free space on the brain disk."""
            if not self._auth():
                return self._send(401, dict(ok=False, msg="unauthorized"))
            tmp = os.path.join(os.path.dirname(state.db), ".snap-" + uuid.uuid4().hex)
            try:
                src = _sqlite_connect(state.db, timeout=30)
                dst = _sqlite_connect(tmp)
                try:
                    src.backup(dst, pages=-1)
                    dst.commit()
                    dst.execute("PRAGMA journal_mode=DELETE")
                    integ = dst.execute("PRAGMA integrity_check").fetchone()[0]
                finally:
                    dst.close()
                    src.close()
                h = hashlib.sha256()
                with open(tmp, "rb") as f:
                    for blk in iter(lambda: f.read(1 << 22), b""):
                        h.update(blk)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(tmp)))
                self.send_header("X-Sha256", h.hexdigest())
                self.send_header("X-Integrity", integ)
                self.end_headers()
                with open(tmp, "rb") as f:
                    for blk in iter(lambda: f.read(1 << 20), b""):
                        self.wfile.write(blk)
                self.wfile.flush()
            except sqlite3.Error as e:
                self._send(200, dict(ok=False, etype=type(e).__name__, msg=str(e)[:300]))
            finally:
                for suf in ("", "-wal", "-shm", "-journal"):
                    try:
                        os.remove(tmp + suf)
                    except OSError:
                        pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                left = n
                while left > 0:
                    left -= len(self.rfile.read(min(left, 1 << 20)))
                self.close_connection = True
                return self._send(413, dict(ok=False, msg="body too large"))
            raw = self.rfile.read(n)
            tok = (self.headers.get("Authorization") or "")[7:] if (self.headers.get("Authorization") or "").startswith("Bearer ") else ""
            if not hmac.compare_digest(tok.encode(), state.token.encode()):
                return self._send(401, dict(ok=False, msg="unauthorized"))
            state.requests += 1
            try:
                body = json.loads(raw or b"{}")
                self._send(200, self.route(body))
            except sqlite3.Error as e:
                state.errors += 1
                self._send(200, dict(ok=False, etype=type(e).__name__, msg=str(e)[:300]))
            except (KeyError, ValueError, TypeError) as e:
                state.errors += 1
                self._send(400, dict(ok=False, etype="ProgrammingError", msg="bad request: %s" % type(e).__name__))

        def route(self, b):
            p = self.path
            if p == "/v1/session":
                return dict(ok=True, sid=state.new_session())
            if p in ("/v1/commit", "/v1/rollback", "/v1/close"):
                s = state.get(b["sid"])
                with s.lock:
                    if p == "/v1/commit":
                        s.conn.commit()
                    elif p == "/v1/rollback":
                        s.conn.rollback()
                if p == "/v1/close":
                    state.drop(b["sid"])
                return dict(ok=True)
            if p == "/v1/q":
                if b.get("sid"):
                    s = state.get(b["sid"])
                    with s.lock:
                        return run_stmt(s.conn, b)
                c = state.connect(None)
                try:
                    return run_stmt(c, b)
                finally:
                    c.close()
            if p == "/v1/script":
                _check_sql(b["sql"])
                if b.get("sid"):
                    s = state.get(b["sid"])
                    with s.lock:
                        s.conn.executescript(b["sql"])
                    return dict(ok=True)
                c = state.connect(None)
                try:
                    c.executescript(b["sql"])
                finally:
                    c.close()
                return dict(ok=True)
            if p == "/v1/tx":
                c = state.connect(None)
                try:
                    c.execute("BEGIN IMMEDIATE")
                    try:
                        if b.get("key"):
                            try:
                                c.execute("INSERT INTO mgd_dbd_replay VALUES (?, ?)", (b["key"], time.time()))
                            except sqlite3.IntegrityError:
                                c.execute("ROLLBACK")
                                return dict(ok=True, duplicate=True)
                        res = [run_stmt(c, st) for st in b["statements"]]
                        c.execute("COMMIT")
                    except BaseException:
                        if c.in_transaction:
                            c.execute("ROLLBACK")
                        raise
                    return dict(ok=True, results=[dict(rowcount=r["rowcount"], lastrowid=r["lastrowid"]) for r in res])
                finally:
                    c.close()
            raise KeyError(p)
    return H


def serve(db, token, host="127.0.0.1", port=0, session_ttl=30.0):
    """Start in a daemon thread and return the server (server.shutdown(); server.server_close() to stop)."""
    state = State(db, token, session_ttl)
    srv = ThreadingHTTPServer((host, port), make_handler(state))
    srv.daemon_threads = True
    srv.state = state
    threading.Thread(target=state.reap, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _sd = srv.shutdown
    srv.shutdown = lambda: (state.stop.set(), _sd())
    return srv


def main():
    db = os.environ.get("MGD_DBD_DB", "/home/mg/.brain/agentzero/unified.db")
    tf = os.environ.get("MGD_DBD_TOKEN_FILE", "/home/mg/.secret/db.token")
    token = open(tf).read().strip()
    if len(token) < 32:
        sys.exit("token too short (>= 32 chars)")
    if os.stat(tf).st_mode & 0o077:
        sys.exit("token file must be mode 600")
    if not os.path.exists(db):
        sys.exit("db missing (the bridge never creates one): " + db)
    srv = serve(db, token, os.environ.get("MGD_DBD_BIND", "0.0.0.0"), int(os.environ.get("MGD_DBD_PORT", "8871")), float(os.environ.get("MGD_DBD_SESSION_TTL", "30")))
    print("mgd-dbd listening on %s:%d db=%s" % (srv.server_address[0], srv.server_address[1], os.path.basename(db)), flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
