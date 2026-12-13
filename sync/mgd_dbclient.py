#!/usr/bin/env python3
"""Host client for mgd_dbgw gateway with local fallback.
Env: MGD_DBGW_URL (default http://127.0.0.1:8853), MGD_DBGW_KEY (default ~/.config/mgd/dbgw.key),
     MGD_DBGW_FALLBACK (default ~/.local/share/agentzero/unified.db), MGD_DBGW_SPOOL (default ~/.local/share/mgd-dbclient/spool.jsonl).
Stdlib only: urllib, json, sqlite3, os, sys, uuid, time, threading, stat, base64."""
import base64
import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

DEFAULT_URL = "http://127.0.0.1:8853"
DEFAULT_KEY_FILE = os.path.expanduser("~/.config/mgd/dbgw.key")
DEFAULT_FALLBACK = os.path.expanduser("~/.local/share/agentzero/unified.db")
DEFAULT_SPOOL = os.path.expanduser("~/.local/share/mgd-dbclient/spool.jsonl")
DEFAULT_REPLAYED = os.path.expanduser("~/.local/share/mgd-dbclient/replayed.json")
TIMEOUT = 2.0

WRITE_KEYWORDS = {"INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE"}
READ_KEYWORDS = {"SELECT", "WITH", "PRAGMA"}


def _read_key(path):
    try:
        with open(path, "rb") as f:
            return f.read().strip()
    except OSError:
        return None


def _ensure_dir(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _spool_write(spool_path, entry):
    _ensure_dir(spool_path)
    with open(spool_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, separators=(",", ":"), ensure_ascii=False) + "\n")
    try:
        os.chmod(spool_path, 0o600)
    except OSError:
        pass


def _load_replayed(replayed_path):
    try:
        with open(replayed_path, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, json.JSONDecodeError):
        return set()


def _save_replayed(replayed_path, replayed_set):
    _ensure_dir(replayed_path)
    tmp = replayed_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(replayed_set), f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, replayed_path)


def _decode_value(v):
    if isinstance(v, dict) and "$b64" in v and len(v) == 1:
        try:
            return base64.b64decode(v["$b64"])
        except Exception:
            return v
    return v


def _decode_rows(rows):
    """Convert gateway rows (lists with $b64 dicts) to tuples with bytes decoded."""
    result = []
    for row in rows:
        decoded = tuple(_decode_value(v) for v in row)
        result.append(decoded)
    return result


class Cursor:
    def __init__(self, conn, sql, params):
        self._conn = conn
        self._sql = sql
        self._params = params
        self._cur = None
        self._executed = False
        self.description = None
        self.rowcount = -1
        self.lastrowid = None
        self._rows = []
        self._idx = 0

    def __iter__(self):
        self.execute()
        return self

    def __next__(self):
        if self._idx >= len(self._rows):
            raise StopIteration
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def execute(self):
        if self._executed:
            return self
        if self._cur is not None:
            self._cur.execute(self._sql, self._params)
            self.description = self._cur.description
            self.rowcount = self._cur.rowcount
            self.lastrowid = self._cur.lastrowid
            self._rows = list(self._cur.fetchall())
        self._executed = True
        return self

    def fetchone(self):
        if self._idx < len(self._rows):
            row = self._rows[self._idx]
            self._idx += 1
            return row
        return None

    def fetchall(self):
        rows = self._rows[self._idx:]
        self._idx = len(self._rows)
        return rows

    def close(self):
        if self._cur:
            self._cur.close()
            self._cur = None


class Conn:
    def __init__(self, url=None, key_file=None, fallback_db=None, spool_file=None, replayed_file=None):
        self.url = url or os.environ.get("MGD_DBGW_URL", DEFAULT_URL)
        self.key_file = key_file or os.environ.get("MGD_DBGW_KEY", DEFAULT_KEY_FILE)
        self.fallback_db = fallback_db or os.environ.get("MGD_DBGW_FALLBACK", DEFAULT_FALLBACK)
        self.spool_file = spool_file or os.environ.get("MGD_DBGW_SPOOL", DEFAULT_SPOOL)
        self.replayed_file = replayed_file or DEFAULT_REPLAYED
        self.key = _read_key(self.key_file)
        self.degraded = False
        self._db = None
        self._lock = threading.Lock()
        self._replayed = _load_replayed(self.replayed_file)

    def _connect_fallback(self):
        if self._db is None:
            self._db = sqlite3.connect(f"file:{self.fallback_db}?mode=ro", uri=True)
            # Use default row_factory (tuples), not sqlite3.Row

    def _is_write_sql(self, sql):
        kw = sql.lstrip().upper().split()[0] if sql.lstrip() else ""
        return kw in WRITE_KEYWORDS

    def _request(self, path, data):
        if self.key is None:
            raise RuntimeError("no key file")
        body = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
        req = Request(urljoin(self.url, path), data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {self.key.decode()}")
        with urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode())

    def _execute_gateway(self, sql, params, write):
        resp = self._request("/q", {"sql": sql, "params": params, "write": write})
        if not resp.get("ok"):
            raise sqlite3.Error(f"{resp.get('error', 'unknown error')}")
        return resp

    def _batch_gateway(self, stmts):
        resp = self._request("/batch", {"stmts": stmts})
        if not resp.get("ok"):
            raise sqlite3.Error(f"{resp.get('error', 'unknown error')}")
        return resp.get("results", [])

    def execute(self, sql, params=(), write=None):
        with self._lock:
            is_write = self._is_write_sql(sql) if write is None else write
            if self.key is not None:
                try:
                    resp = self._execute_gateway(sql, params, write=is_write)
                    cur = Cursor(self, sql, params)
                    cur.description = [(c,) for c in resp.get("cols", [])] if resp.get("cols") else None
                    cur.rowcount = resp.get("rowcount", -1)
                    cur.lastrowid = resp.get("last_id")
                    cur._rows = _decode_rows(resp.get("rows", []))
                    cur._idx = 0
                    return cur
                except (URLError, HTTPError, TimeoutError, RuntimeError, sqlite3.Error):
                    pass
            # Gateway unavailable or error
            self.degraded = True
            if is_write:
                # Spooled write - never write to fallback DB
                entry = {"id": str(uuid.uuid4()), "sql": sql, "params": [list(params)], "ts": time.time()}
                _spool_write(self.spool_file, entry)
                cur = Cursor(self, sql, params)
                cur.rowcount = 1
                cur.lastrowid = None
                return cur
            # Read fallback
            self._connect_fallback()
            fb_cur = self._db.cursor()
            fb_cur.execute(sql, params)
            rows = fb_cur.fetchall()
            fb_cur.close()
            cur = Cursor(self, sql, params)
            cur.description = fb_cur.description
            cur.rowcount = fb_cur.rowcount
            cur.lastrowid = fb_cur.lastrowid
            cur._rows = rows
            cur._idx = 0
            return cur

    def executemany(self, sql, seq_params):
        with self._lock:
            if self.key is not None:
                try:
                    stmts = [{"sql": sql, "params": list(p), "write": True} for p in seq_params]
                    self._batch_gateway(stmts)
                    cur = Cursor(self, sql, ())
                    cur.rowcount = len(seq_params)
                    return cur
                except (URLError, HTTPError, TimeoutError, RuntimeError, sqlite3.Error):
                    pass
            self.degraded = True
            entry = {"id": str(uuid.uuid4()), "sql": sql, "params": [list(p) for p in seq_params], "ts": time.time()}
            _spool_write(self.spool_file, entry)
            cur = Cursor(self, sql, ())
            cur.rowcount = len(seq_params)
            return cur

    def commit(self):
        pass

    def replay(self):
        if not os.path.exists(self.spool_file):
            return 0
        replayed = 0
        with open(self.spool_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
        remaining = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                remaining.append(line)
                continue
            eid = entry.get("id")
            if eid in self._replayed:
                replayed += 1
                remaining.append(line)  # Keep in spool file for idempotency count
                continue
            try:
                stmts = [{"sql": entry["sql"], "params": p, "write": True} for p in entry["params"]]
                self._batch_gateway(stmts)
                self._replayed.add(eid)
                replayed += 1
            except (URLError, HTTPError, TimeoutError, RuntimeError, sqlite3.Error):
                remaining.append(line)
        if remaining:
            _ensure_dir(self.spool_file)
            with open(self.spool_file, "w", encoding="utf-8") as f:
                f.write("\n".join(remaining) + ("\n" if remaining else ""))
            try:
                os.chmod(self.spool_file, 0o600)
            except OSError:
                pass
        else:
            try:
                os.remove(self.spool_file)
            except OSError:
                pass
        _save_replayed(self.replayed_file, self._replayed)
        self.degraded = False
        return replayed

    def status(self):
        return {
            "url": self.url,
            "degraded": self.degraded,
            "fallback_db": self.fallback_db,
            "spool_exists": os.path.exists(self.spool_file),
            "spool_size": os.path.getsize(self.spool_file) if os.path.exists(self.spool_file) else 0,
            "replayed_count": len(self._replayed),
        }

    def close(self):
        if self._db:
            self._db.close()
            self._db = None


def connect(url=None, key_file=None, fallback_db=None, spool_file=None, replayed_file=None):
    return Conn(url, key_file, fallback_db, spool_file, replayed_file)


def main():
    if len(sys.argv) < 2:
        print("usage: mgd_dbclient.py ping|query \"SQL\"|replay|status")
        return 1
    cmd = sys.argv[1]
    c = connect()
    try:
        if cmd == "ping":
            try:
                resp = c._request("/health", {})
                print(json.dumps(resp, ensure_ascii=False))
                return 0 if resp.get("ok") else 1
            except Exception as e:
                print(json.dumps({"ok": False, "error": str(e)}))
                return 1
        elif cmd == "query":
            if len(sys.argv) < 3:
                print("usage: mgd_dbclient.py query \"SQL\"")
                return 1
            sql = sys.argv[2]
            cur = c.execute(sql)
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description] if cur.description else []
            print(json.dumps({"cols": cols, "rows": rows, "n": len(rows)}, ensure_ascii=False))
            return 0
        elif cmd == "replay":
            n = c.replay()
            print(json.dumps({"replayed": n}, ensure_ascii=False))
            return 0
        elif cmd == "status":
            print(json.dumps(c.status(), ensure_ascii=False))
            return 0
        else:
            print(f"unknown command: {cmd}")
            return 1
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
