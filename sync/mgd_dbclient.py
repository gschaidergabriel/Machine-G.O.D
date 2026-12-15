#!/usr/bin/env python3
"""mgd_dbclient: a sqlite3-shaped client for the guest DB bridge (guest/opt/mgd/mgd_dbd.py). stdlib only.

Use in an entry script that still says `import sqlite3; sqlite3.connect(<unified.db path>)` (one stanza at the top, before the first connect):

    import sys; sys.path.insert(0, "/home/andreas/entityos-mgd/sync")   # needed for `python3 -I` scripts: -I drops the script dir from sys.path
    import mgd_dbclient; mgd_dbclient.install()

install() is a no-op unless MGD_DB_BRIDGE_URL is set; with it, sqlite3.connect() of the unified.db paths (also file: URIs) returns a bridge
Connection and every other path keeps using the real sqlite3. Token: env MGD_DB_BRIDGE_TOKEN or the file MGD_DB_BRIDGE_TOKEN_FILE
(default ~/mgd/secret/db.token). Never printed.

Supported: connect, cursor, execute, executemany, executescript, fetchone/fetchmany/fetchall/iteration, description, rowcount, lastrowid,
commit/rollback/close, context manager, in_transaction, total_changes, row_factory (sqlite3.Row or a callable), isolation_level (None = autocommit),
sqlite3 exception classes. NOT supported (raises NotSupportedError): create_function, create_aggregate, backup, iterdump, set_authorizer, load extensions.
Results are fetched whole: a query larger than the server cap (MGD_DBD_MAX_ROWS, 500000) fails, scanners belong inside the VM.

Bridge unreachable: reads raise OperationalError after `timeout` seconds. With spool_dir (env MGD_DB_SPOOL_DIR) writes are kept on disk at commit()
and replayed by the next successful contact, in order and exactly once (server remembers the spool key). lastrowid/rowcount of a spooled write are unknown."""
import base64
import http.client
import json
import os
import re
import socket
import sqlite3
import sys
import threading
import time
import urllib.parse
import uuid

_installed = False
_real_connect = sqlite3.connect
DEFAULT_PATHS = ["~/.local/share/agentzero/unified.db", "/var/lib/entityos/data/unified.db", "/var/lib/entityos/unified.db"]
_QUERY_ONLY = re.compile(r"^\s*PRAGMA\s+query_only\s*=\s*\(?\s*(\w+)\s*\)?\s*;?\s*$", re.I)
_TX_KW = re.compile(r"^\s*(BEGIN|COMMIT|END|ROLLBACK)\b(?!\s+TO\b)(?:\s+(?:TRANSACTION|DEFERRED|IMMEDIATE|EXCLUSIVE))*\s*;?\s*$", re.I)
_WRITE_KW = re.compile(r"^\s*(?:--[^\n]*\n\s*|/\*.*?\*/\s*)*(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|REINDEX)\b", re.I | re.S)


def _enc(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"$b": base64.b64encode(bytes(v)).decode()}
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return {"$f": "nan" if v != v else ("inf" if v > 0 else "-inf")}
    return v


def _dec(v):
    if isinstance(v, dict):
        if "$b" in v:
            return base64.b64decode(v["$b"])
        if "$f" in v:
            return float(v["$f"])
    return v


def _params(p):
    if isinstance(p, dict):
        return {k: _enc(v) for k, v in p.items()}
    return [_enc(v) for v in p]


class Unreachable(Exception):
    pass


class Row(tuple):
    """sqlite3.Row look-alike: index, name, keys()."""
    def __new__(cls, cols, values):
        r = super().__new__(cls, values)
        r._cols = list(cols)
        return r

    def keys(self):
        return list(self._cols)

    def __getitem__(self, k):
        if isinstance(k, str):
            for i, c in enumerate(self._cols):
                if c.lower() == k.lower():
                    return tuple.__getitem__(self, i)
            raise IndexError("No item with that key")
        return tuple.__getitem__(self, k)


def _token():
    t = os.environ.get("MGD_DB_BRIDGE_TOKEN")
    if t:
        return t.strip()
    f = os.path.expanduser(os.environ.get("MGD_DB_BRIDGE_TOKEN_FILE", "~/mgd/secret/db.token"))
    try:
        return open(f).read().strip()
    except OSError:
        raise sqlite3.OperationalError("bridge token missing (MGD_DB_BRIDGE_TOKEN or %s)" % f)


class _Http:
    def __init__(self, url, token, timeout):
        u = urllib.parse.urlsplit(url)
        self.host, self.port, self.token, self.timeout = u.hostname, u.port or 80, token, timeout
        self.c = None
        self.lock = threading.Lock()

    def post(self, path, body, retry_read=False):
        data = json.dumps(body, allow_nan=False).encode()
        hdr = {"Content-Type": "application/json", "Authorization": "Bearer " + self.token}
        with self.lock:
            for attempt in (0, 1):
                fresh = self.c is None
                if fresh:
                    try:
                        self.c = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
                        self.c.connect()
                        self.c.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    except OSError as e:                  # nothing was sent: the bridge is simply not there
                        self.close()
                        raise Unreachable(type(e).__name__)
                try:
                    self.c.request("POST", path, data, hdr)
                    r = self.c.getresponse()
                    out = r.read()
                except (OSError, http.client.HTTPException) as e:
                    self.close()
                    if not fresh and attempt == 0 and retry_read:
                        continue                          # a kept-alive socket the server closed: a read may be repeated
                    raise sqlite3.OperationalError("bridge connection lost, result unknown: %s" % type(e).__name__)
                if r.status == 401:
                    raise sqlite3.OperationalError("bridge refused the token")
                return json.loads(out)

    def close(self):
        if self.c is not None:
            try:
                self.c.close()
            finally:
                self.c = None


def _raise(r):
    cls = getattr(sqlite3, r.get("etype", "OperationalError"), sqlite3.OperationalError)
    if not (isinstance(cls, type) and issubclass(cls, sqlite3.Error)):
        cls = sqlite3.OperationalError
    raise cls(r.get("msg", "bridge error"))


class Cursor:
    arraysize = 1

    def __init__(self, con):
        self.connection = con
        self.description = None
        self.rowcount = -1
        self.lastrowid = None
        self._rows = []
        self._pos = 0
        self.row_factory = None

    def _load(self, r):
        self.rowcount, self.lastrowid = r.get("rowcount", -1), r.get("lastrowid")
        cols = r.get("cols")
        self.description = [(c, None, None, None, None, None, None) for c in cols] if cols else None
        self._cols = cols or []
        self._rows = [tuple(_dec(v) for v in row) for row in r.get("rows", [])]
        self._pos = 0

    def execute(self, sql, params=()):
        self.connection._run(self, {"sql": sql, "params": _params(params)}, sql)
        return self

    def executemany(self, sql, seq):
        self.connection._run(self, {"sql": sql, "many": [_params(p) for p in seq]}, sql)
        return self

    def executescript(self, sql):
        self.connection._script(self, sql)
        return self

    def _mk(self, row):
        f = self.row_factory or self.connection.row_factory
        if f is None:
            return row
        if f is sqlite3.Row:
            return Row(self._cols, row)
        return f(self, row)

    def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        r = self._rows[self._pos]
        self._pos += 1
        return self._mk(r)

    def fetchmany(self, size=None):
        size = size or self.arraysize
        out = [self._mk(r) for r in self._rows[self._pos:self._pos + size]]
        self._pos += len(out)
        return out

    def fetchall(self):
        out = [self._mk(r) for r in self._rows[self._pos:]]
        self._pos = len(self._rows)
        return out

    def __iter__(self):
        return self

    def __next__(self):
        r = self.fetchone()
        if r is None:
            raise StopIteration
        return r

    def close(self):
        self._rows = []

    def setinputsizes(self, *a):
        pass

    def setoutputsize(self, *a):
        pass


class Connection:
    def __init__(self, database, url=None, token=None, timeout=5.0, isolation_level="", spool_dir=None, readonly=False, row_factory=None, mirror=None):
        url = url or os.environ.get("MGD_DB_BRIDGE_URL")
        if not url:
            raise sqlite3.OperationalError("MGD_DB_BRIDGE_URL not set")
        self.database = database
        self.isolation_level = isolation_level
        self.row_factory = row_factory
        self.text_factory = str
        self.total_changes = 0
        self._http = _Http(url, token or _token(), timeout)
        self._sid = None
        self._spool = os.path.expanduser(spool_dir or os.environ.get("MGD_DB_SPOOL_DIR", "")) or None
        self._pending = None            # list of statements while the bridge is unreachable (spool mode)
        self._readonly = readonly
        self._flushed = False
        self._mirror_path = os.path.expanduser(mirror or os.environ.get("MGD_DB_MIRROR", "")) or None
        self._mirror = None

    # -- transport
    def _post(self, path, body, retry_read=False):
        if self._spool and not self._flushed:
            self._flushed = True
            self._flush_spool()
        r = self._http.post(path, body, retry_read)
        if not r.get("ok"):
            _raise(r)
        return r

    def _flush_spool(self):
        try:
            import fcntl
        except ImportError:
            return
        if not os.path.isdir(self._spool) or not [f for f in os.listdir(self._spool) if f.endswith(".json")]:
            return
        dfd = os.open(self._spool, os.O_RDONLY)            # the directory itself is the lock: no stray file in the spool
        try:
            fcntl.flock(dfd, fcntl.LOCK_EX)
            for f in sorted(x for x in os.listdir(self._spool) if x.endswith(".json")):
                p = os.path.join(self._spool, f)
                try:
                    batch = json.load(open(p))
                    r = self._http.post("/v1/tx", dict(key=batch["key"], statements=batch["stmts"]))
                except Unreachable:
                    return
                except (ValueError, KeyError):
                    os.replace(p, p + ".bad")
                    continue
                if r.get("ok"):
                    os.remove(p)
                else:
                    os.replace(p, p + ".failed")      # kept for a human, never retried blindly
        finally:
            os.close(dfd)                             # releases the flock

    # -- statements
    def _is_write(self, sql):
        return bool(_WRITE_KW.match(sql))

    def _run(self, cur, body, sql):
        cur.row_factory = None
        qo = _QUERY_ONLY.match(sql)
        if qo:                                              # PRAGMA query_only is enforced HERE (the bridge authorizer denies it: 878 'not authorized' hook errors 11.-12.12. broke every read-only zero_raum connection)
            self._readonly = qo.group(1).lower() in ("1", "on", "true", "yes")
            cur._load({"rowcount": -1, "cols": None, "rows": []})
            return
        write = self._is_write(sql)
        if write and self._readonly:
            raise sqlite3.OperationalError("attempt to write a readonly database")
        tx = _TX_KW.match(sql)
        if tx:                                              # explicit SQL transaction control (autocommit-mode scripts send BEGIN/COMMIT/ROLLBACK as text)
            kw = tx.group(1).upper()
            if kw == "BEGIN":
                if self._sid is None and self._pending is None:
                    try:
                        self._sid = self._post("/v1/session", {})["sid"]
                    except Unreachable:
                        self._pending = []                  # same fallback as a first write: spool until the bridge is back
            elif kw in ("COMMIT", "END"):
                self.commit()
            else:
                self.rollback()                             # ROLLBACK with nothing open is a no-op
            cur._load(dict(rowcount=-1, lastrowid=None))
            return
        if self._pending is not None:                      # spool mode
            if not write:
                raise sqlite3.OperationalError("mgd bridge unreachable (writes are being spooled, reads need the VM)")
            self._pending.append(dict(body))
            cur._load(dict(rowcount=-1, lastrowid=None))
            return
        try:
            if self.isolation_level is None and self._sid is not None:
                r = self._post("/v1/q", dict(body, sid=self._sid), retry_read=False)     # inside an explicit BEGIN of an autocommit-mode script
            elif self.isolation_level is None:
                r = self._post("/v1/q", body, retry_read=not write)
            else:
                if write and self._sid is None:
                    self._sid = self._post("/v1/session", {})["sid"]
                if self._sid:
                    body = dict(body, sid=self._sid)
                r = self._post("/v1/q", body, retry_read=not write and self._sid is None)
        except Unreachable as e:
            if write and self._spool and self._sid is None:
                self._pending = [dict(body)]
                cur._load(dict(rowcount=-1, lastrowid=None))
                return
            if not write and self._mirror_path and self._sid is None and "many" not in body:
                self._read_mirror(cur, body)                    # stale but consistent; the truth is only in the VM
                return
            raise sqlite3.OperationalError("mgd bridge unreachable: %s" % e)
        cur._load(r)
        if r.get("rowcount", -1) > 0 and write:
            self.total_changes += r["rowcount"]

    def _read_mirror(self, cur, body):
        if self._mirror is None:
            self._mirror = _real_connect("file:%s?mode=ro" % self._mirror_path, uri=True)
        p = body.get("params", [])
        p = {k: _dec(v) for k, v in p.items()} if isinstance(p, dict) else [_dec(v) for v in p]
        c = self._mirror.execute(body["sql"], p)
        r = dict(rowcount=-1, lastrowid=None)
        if c.description:
            r["cols"] = [d[0] for d in c.description]
            r["rows"] = [[_enc(v) for v in row] for row in c.fetchall()]
        cur._load(r)

    def snapshot(self, out, timeout=900):
        """Download a consistent snapshot of the VM DB (never overwrites, 0600, sha256 + integrity verified). Returns dict(sha256, integrity, bytes)."""
        import hashlib
        if os.path.exists(out):
            raise FileExistsError(out)
        os.makedirs(os.path.dirname(os.path.abspath(out)), mode=0o700, exist_ok=True)
        h = http.client.HTTPConnection(self._http.host, self._http.port, timeout=timeout)
        h.request("GET", "/v1/snapshot", headers={"Authorization": "Bearer " + self._http.token})
        r = h.getresponse()
        if r.status != 200 or r.getheader("X-Sha256") is None:
            raise sqlite3.OperationalError("snapshot refused: HTTP %d" % r.status)
        tmp = out + ".part"
        old = os.umask(0o077)
        try:
            sh, n = hashlib.sha256(), 0
            with open(tmp, "wb") as f:
                for blk in iter(lambda: r.read(1 << 20), b""):
                    f.write(blk)
                    sh.update(blk)
                    n += len(blk)
        finally:
            os.umask(old)
            h.close()
        if sh.hexdigest() != r.getheader("X-Sha256") or r.getheader("X-Integrity") != "ok":
            os.remove(tmp)
            raise sqlite3.DatabaseError("snapshot failed verification (sha or integrity)")
        os.replace(tmp, out)
        return dict(sha256=sh.hexdigest(), integrity="ok", bytes=n)

    def _script(self, cur, sql):
        self.commit()
        if self._pending is not None:
            self._pending.append({"sql": sql, "script": True})
            return
        try:
            self._post("/v1/script", {"sql": sql})
        except Unreachable as e:
            raise sqlite3.OperationalError("mgd bridge unreachable: %s" % e)

    # -- sqlite3 API
    @property
    def in_transaction(self):
        return self._sid is not None or bool(self._pending)

    def cursor(self):
        return Cursor(self)

    def execute(self, sql, params=()):
        return self.cursor().execute(sql, params)

    def executemany(self, sql, seq):
        return self.cursor().executemany(sql, seq)

    def executescript(self, sql):
        return self.cursor().executescript(sql)

    def commit(self):
        if self._pending is not None:
            stmts, self._pending = self._pending, None
            if stmts:
                self._write_spool(stmts)
            return
        if self._sid:
            sid, self._sid = self._sid, None
            try:
                self._post("/v1/commit", {"sid": sid})
            finally:
                try:
                    self._http.post("/v1/close", {"sid": sid})
                except Exception:   # noqa
                    pass

    def rollback(self):
        if self._pending is not None:
            self._pending = None
            return
        if self._sid:
            sid, self._sid = self._sid, None
            try:
                self._post("/v1/rollback", {"sid": sid})
            except sqlite3.Error:
                pass
            try:
                self._http.post("/v1/close", {"sid": sid})
            except Exception:   # noqa
                pass

    def close(self):
        try:
            self.rollback()
        finally:
            self._http.close()

    def _write_spool(self, stmts):
        os.makedirs(self._spool, mode=0o700, exist_ok=True)
        key = "%d-%d-%s" % (time.time_ns(), os.getpid(), uuid.uuid4().hex[:8])
        flat = [s for s in stmts if not s.get("script")]
        tmp = os.path.join(self._spool, "." + key + ".tmp")
        with open(tmp, "w") as f:
            json.dump(dict(key=key, stmts=flat), f)
        os.replace(tmp, os.path.join(self._spool, key + ".json"))

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            self.commit()
        else:
            self.rollback()
        return False

    def _nope(self, *a, **k):
        raise sqlite3.NotSupportedError("not available through the mgd DB bridge: run it inside the VM")
    create_function = create_aggregate = create_collation = backup = iterdump = serialize = deserialize = set_authorizer = enable_load_extension = load_extension = _nope

    def set_progress_handler(self, handler, n):
        """sqlite3 compat (13.12.: frank3_status.py uses it as a query time budget -> AttributeError broke 9 checks): the bridge call is bounded by the client's own HTTP timeout, so the handler never fires; accepted and ignored"""
        self._progress = (handler, n)

    def set_trace_callback(self, callback):
        self._trace = callback

    def interrupt(self):
        """nothing running locally to interrupt (every statement is one bounded HTTP request)"""
        return None

    def enable_shared_cache(self, *a):
        return None


def connect(database=None, timeout=5.0, isolation_level="", url=None, token=None, spool_dir=None, readonly=False, mirror=None, **_ignored):
    return Connection(database, url=url, token=token, timeout=timeout, isolation_level=isolation_level, spool_dir=spool_dir, readonly=readonly, mirror=mirror)


def _unified_paths(paths):
    out = set()
    for p in paths:
        p = os.path.expanduser(p)
        out.add(os.path.abspath(p))
        out.add(os.path.realpath(p))
    return out


def install(paths=None):
    """Redirect sqlite3.connect() for the unified.db paths to the bridge. No-op without MGD_DB_BRIDGE_URL."""
    global _installed
    if _installed or not os.environ.get("MGD_DB_BRIDGE_URL"):
        return False
    mine = _unified_paths(paths or DEFAULT_PATHS)

    def patched(database, *a, **kw):
        path, ro = database, False
        if isinstance(database, (bytes, os.PathLike)):
            path = os.fsdecode(database)
        if kw.get("uri") and isinstance(path, str) and path.startswith("file:"):
            sp = urllib.parse.urlsplit(path)
            q = urllib.parse.parse_qs(sp.query)
            ro = "ro" in q.get("mode", [])
            path = urllib.parse.unquote(sp.path)
        if isinstance(path, str) and (os.path.abspath(os.path.expanduser(path)) in mine or os.path.realpath(os.path.expanduser(path)) in mine):
            return Connection(path, timeout=min(float(kw.get("timeout", a[0] if a else 5.0)), 10.0), isolation_level=kw.get("isolation_level", ""),
                              readonly=ro, row_factory=None)
        return _real_connect(database, *a, **kw)
    sqlite3.connect = patched
    _installed = True
    return True


def main(argv=None):
    """python3 mgd_dbclient.py ping | replay | sql SELECT-STATEMENT | exec WRITE-STATEMENT | snapshot OUT.db\n    ping: bridge health; replay: flush the spool now; sql: read-only helper for shell tools (tab separated); exec: one write statement, committed (replaces `sqlite3 DB "UPDATE ..."` in shell scripts); snapshot: consistent copy of the VM DB"""
    argv = argv or sys.argv[1:]
    url = os.environ.get("MGD_DB_BRIDGE_URL", "http://127.0.0.1:8871")
    if argv[:1] == ["ping"]:
        h = http.client.HTTPConnection(urllib.parse.urlsplit(url).hostname, urllib.parse.urlsplit(url).port or 80, timeout=3)
        h.request("GET", "/v1/health")
        print(h.getresponse().read().decode())
        return 0
    if argv[:1] == ["replay"]:
        c = Connection(None, url=url, spool_dir=os.environ.get("MGD_DB_SPOOL_DIR", "~/.local/state/mgd-dbspool"))
        c._post("/v1/q", {"sql": "SELECT 1"})
        left = [f for f in os.listdir(c._spool) if f.endswith((".json", ".failed", ".bad"))] if os.path.isdir(c._spool) else []
        print("spool files left: %d" % len(left))
        return 0 if not left else 1
    if argv[:1] == ["sql"] and len(argv) == 2:
        c = Connection(None, url=url)
        for row in c.execute(argv[1]).fetchall():
            print("\t".join("" if v is None else str(v) for v in row))
        return 0
    if argv[:1] == ["exec"] and len(argv) == 2:
        c = Connection(None, url=url, spool_dir=os.environ.get("MGD_DB_SPOOL_DIR", "~/.local/state/mgd-dbspool"))
        cur = c.execute(argv[1])
        c.commit()
        print("rowcount=%d" % cur.rowcount)
        return 0
    if argv[:1] == ["snapshot"] and len(argv) == 2:
        print(json.dumps(Connection(None, url=url).snapshot(argv[1])))
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
