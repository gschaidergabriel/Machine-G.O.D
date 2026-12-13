#!/usr/bin/env python3
"""Tests for mgd_dbclient.py (stdlib unittest, temp DB, mock gateway)."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_dbclient as CLIENT

TEST_KEY = b"client-test-key"
MOCK_SERVER = None
MOCK_THREAD = None
MOCK_URL = None
MOCK_DB = None
TMP_DIR = None


def setUpModule():
    global MOCK_SERVER, MOCK_THREAD, MOCK_URL, MOCK_DB, TMP_DIR
    TMP_DIR = tempfile.mkdtemp(prefix="dbclient-test-")
    MOCK_DB = os.path.join(TMP_DIR, "mock.db")
    key_file = os.path.join(TMP_DIR, "key")
    with open(key_file, "wb") as f:
        f.write(TEST_KEY)

    conn = sqlite3.connect(MOCK_DB)
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, value INT)")
    conn.execute("INSERT INTO items (name, value) VALUES ('a', 1), ('b', 2)")
    conn.commit()
    conn.close()

    class MockHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            if self.path == "/health":
                auth = self.headers.get("Authorization", "")
                if auth == f"Bearer {TEST_KEY.decode()}":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"ok":true,"tables":1,"wal":true}')
                else:
                    self.send_response(401)
                    self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {TEST_KEY.decode()}":
                self.send_response(401)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            req = json.loads(body.decode())
            if self.path == "/q":
                sql = req.get("sql", "")
                params = req.get("params", [])
                write = req.get("write", False)
                try:
                    conn = sqlite3.connect(MOCK_DB)
                    conn.execute("PRAGMA journal_mode=WAL")
                    cur = conn.cursor()
                    cur.execute(sql, params)
                    if write:
                        conn.commit()
                        resp = {"ok": True, "cols": [], "rows": [], "n": 0, "rowcount": cur.rowcount, "last_id": cur.lastrowid}
                    else:
                        cols = [d[0] for d in cur.description] if cur.description else []
                        rows = [list(r) for r in cur.fetchall()]
                        resp = {"ok": True, "cols": cols, "rows": rows, "n": len(rows), "rowcount": cur.rowcount, "last_id": cur.lastrowid}
                    conn.close()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps(resp, separators=(",", ":")).encode())
                except Exception as e:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, separators=(",", ":")).encode())
            elif self.path == "/batch":
                stmts = req.get("stmts", [])
                try:
                    conn = sqlite3.connect(MOCK_DB)
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("BEGIN IMMEDIATE")
                    results = []
                    for stmt in stmts:
                        cur = conn.cursor()
                        cur.execute(stmt["sql"], stmt["params"])
                        if stmt.get("write"):
                            results.append({"cols": [], "rows": [], "n": 0, "rowcount": cur.rowcount, "last_id": cur.lastrowid})
                        else:
                            cols = [d[0] for d in cur.description] if cur.description else []
                            rows = [list(r) for r in cur.fetchall()]
                            results.append({"cols": cols, "rows": rows, "n": len(rows), "rowcount": cur.rowcount, "last_id": cur.lastrowid})
                    conn.execute("COMMIT")
                    conn.close()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": True, "results": results}, separators=(",", ":")).encode())
                except Exception as e:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, separators=(",", ":")).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    port = server.server_address[1]
    MOCK_URL = f"http://127.0.0.1:{port}"

    def run_server():
        server.serve_forever()

    MOCK_SERVER = server
    MOCK_THREAD = threading.Thread(target=run_server, daemon=True)
    MOCK_THREAD.start()
    time.sleep(0.2)


def tearDownModule():
    if MOCK_SERVER:
        MOCK_SERVER.shutdown()
    if MOCK_THREAD:
        MOCK_THREAD.join(timeout=1)
    if TMP_DIR:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


class TestClient(unittest.TestCase):
    def setUp(self):
        # Reset mock DB to initial state for test isolation
        conn = sqlite3.connect(MOCK_DB)
        conn.execute("DELETE FROM items")
        conn.execute("INSERT INTO items (name, value) VALUES ('a', 1), ('b', 2)")
        conn.commit()
        conn.close()

        self.fallback_db = os.path.join(TMP_DIR, "fallback.db")
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(self.fallback_db + suf):
                os.remove(self.fallback_db + suf)
        conn = sqlite3.connect(self.fallback_db)
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, value INT)")
        conn.execute("INSERT INTO items (name, value) VALUES ('fallback_a', 10)")
        conn.commit()
        conn.close()

        self.spool_file = os.path.join(TMP_DIR, "spool.jsonl")
        self.replayed_file = os.path.join(TMP_DIR, "replayed.json")
        for f in (self.spool_file, self.replayed_file):
            if os.path.exists(f):
                os.remove(f)

    def _make_conn(self, url=None, key_file=None):
        return CLIENT.Conn(
            url=url or MOCK_URL,
            key_file=key_file or os.path.join(TMP_DIR, "key"),
            fallback_db=self.fallback_db,
            spool_file=self.spool_file,
            replayed_file=self.replayed_file,
        )

    def _make_down_conn(self, key_file=None):
        return CLIENT.Conn(
            url="http://127.0.0.1:9999",
            key_file=key_file or os.path.join(TMP_DIR, "key"),
            fallback_db=self.fallback_db,
            spool_file=self.spool_file,
            replayed_file=self.replayed_file,
        )

    def test_fallback_read_when_gateway_down(self):
        c = CLIENT.Conn(
            url="http://127.0.0.1:9999",
            key_file=os.path.join(TMP_DIR, "key"),
            fallback_db=self.fallback_db,
            spool_file=self.spool_file,
            replayed_file=self.replayed_file,
        )
        cur = c.execute("SELECT name FROM items")
        rows = cur.fetchall()
        self.assertTrue(c.degraded)
        self.assertEqual(rows, [("fallback_a",)])

    def test_write_spooled_when_down(self):
        c = CLIENT.Conn(
            url="http://127.0.0.1:9999",
            key_file=os.path.join(TMP_DIR, "key"),
            fallback_db=self.fallback_db,
            spool_file=self.spool_file,
            replayed_file=self.replayed_file,
        )
        cur = c.execute("INSERT INTO items (name, value) VALUES (?, ?)", ("spooled", 42), write=True)
        self.assertTrue(c.degraded)
        self.assertTrue(os.path.exists(self.spool_file))
        with open(self.spool_file) as f:
            line = f.readline().strip()
        entry = json.loads(line)
        self.assertIn("id", entry)
        self.assertEqual(entry["sql"], "INSERT INTO items (name, value) VALUES (?, ?)")
        self.assertEqual(entry["params"], [["spooled", 42]])

    def test_replay_when_up(self):
        c = self._make_down_conn()
        cur = c.execute("INSERT INTO items (name, value) VALUES (?, ?)", ("spooled", 42))
        self.assertTrue(c.degraded)

        c2 = self._make_conn()
        n = c2.replay()
        self.assertEqual(n, 1)
        self.assertFalse(c2.degraded)

        cur = c2.execute("SELECT name, value FROM items WHERE name=?", ("spooled",))
        rows = cur.fetchall()
        self.assertEqual(rows, [("spooled", 42)])

    def test_replay_not_duplicated(self):
        c = self._make_down_conn()
        c.execute("INSERT INTO items (name, value) VALUES (?, ?)", ("spooled", 42))

        c2 = self._make_conn()
        n1 = c2.replay()
        self.assertEqual(n1, 1)

        n2 = c2.replay()
        self.assertEqual(n2, 0)  # spec: replayed once; a second replay applies nothing

        cur = c2.execute("SELECT COUNT(*) FROM items WHERE name=?", ("spooled",))
        count = cur.fetchone()[0]
        self.assertEqual(count, 1)

    def test_spool_file_mode_600(self):
        c = CLIENT.Conn(
            url="http://127.0.0.1:9999",
            key_file=os.path.join(TMP_DIR, "key"),
            fallback_db=self.fallback_db,
            spool_file=self.spool_file,
            replayed_file=self.replayed_file,
        )
        c.execute("INSERT INTO items (name, value) VALUES (?, ?)", ("spooled", 42))
        stat = os.stat(self.spool_file)
        self.assertEqual(stat.st_mode & 0o777, 0o600)

    def test_query_via_gateway(self):
        c = self._make_conn()
        cur = c.execute("SELECT name, value FROM items ORDER BY name")
        rows = cur.fetchall()
        self.assertFalse(c.degraded)
        self.assertEqual(rows, [("a", 1), ("b", 2)])

    def test_executemany_via_gateway(self):
        c = self._make_conn()
        c.executemany("INSERT INTO items (name, value) VALUES (?, ?)", [("c", 3), ("d", 4)])
        self.assertFalse(c.degraded)
        cur = c.execute("SELECT name FROM items WHERE name IN ('c','d') ORDER BY name")
        rows = cur.fetchall()
        self.assertEqual(rows, [("c",), ("d",)])

    def test_commit_noop(self):
        c = self._make_conn()
        c.commit()

    def test_status(self):
        c = self._make_conn()
        st = c.status()
        self.assertEqual(st["url"], MOCK_URL)
        self.assertFalse(st["degraded"])
        self.assertEqual(st["fallback_db"], self.fallback_db)


if __name__ == "__main__":
    unittest.main()