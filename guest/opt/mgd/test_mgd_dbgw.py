#!/usr/bin/env python3
"""Tests for mgd_dbgw.py (stdlib unittest, temp DB, server on port 0 in a thread)."""
import base64
import hmac
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_dbgw as GW

TEST_DB = None
TEST_KEY = b"test-secret-key-1234567890"
SERVER = None
SERVER_THREAD = None
BASE_URL = None


def setUpModule():
    global TEST_DB, SERVER, SERVER_THREAD, BASE_URL
    tmp = tempfile.mkdtemp(prefix="dbgw-test-")
    TEST_DB = os.path.join(tmp, "test.db")
    key_file = os.path.join(tmp, "dbgw.key")
    with open(key_file, "wb") as f:
        f.write(TEST_KEY)

    conn = sqlite3.connect(TEST_DB)
    conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY, name TEXT, data BLOB)")
    conn.execute("CREATE TABLE private_table (id INTEGER PRIMARY KEY, secret TEXT)")
    conn.execute("INSERT INTO test (name, data) VALUES ('a', 'hello'), ('b', 'world')")
    conn.commit()
    conn.close()

    os.environ["MGD_UNIFIED_DB"] = TEST_DB
    os.environ["MGD_DBGW_KEY_FILE"] = key_file
    os.environ["MGD_DBGW_PORT"] = "0"

    server = GW.ThreadingHTTPServer(("127.0.0.1", 0), GW.GatewayHandler)
    port = server.server_address[1]
    BASE_URL = f"http://127.0.0.1:{port}"

    def run_server():
        server.serve_forever()

    SERVER = server
    SERVER_THREAD = threading.Thread(target=run_server, daemon=True)
    SERVER_THREAD.start()
    time.sleep(0.2)


def tearDownModule():
    global TEST_DB
    if SERVER:
        SERVER.shutdown()
    if SERVER_THREAD:
        SERVER_THREAD.join(timeout=1)
    if TEST_DB:
        shutil.rmtree(os.path.dirname(TEST_DB), ignore_errors=True)
    for k in ["MGD_UNIFIED_DB", "MGD_DBGW_KEY_FILE", "MGD_DBGW_PORT"]:
        os.environ.pop(k, None)


def _request(method, path, data=None, token=None):
    url = urljoin(BASE_URL, path)
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data, separators=(",", ":")).encode() if data else None
    req = Request(url, data=body, method=method, headers=headers)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except HTTPError as e:
        return e.code, json.loads(e.read().decode())


class TestGateway(unittest.TestCase):
    def test_no_token_401(self):
        code, data = _request("GET", "/health")
        self.assertEqual(code, 401)
        self.assertFalse(data.get("ok"))

    def test_wrong_token_401(self):
        code, data = _request("GET", "/health", token="wrong")
        self.assertEqual(code, 401)
        self.assertFalse(data.get("ok"))

    def test_no_key_file_503(self):
        os.environ["MGD_DBGW_KEY_FILE"] = "/nonexistent/key"
        try:
            GW._key_cache = None
            GW._key_cache_mtime = 0
            code, data = _request("GET", "/health", token="anything")
            self.assertEqual(code, 503)
            self.assertFalse(data.get("ok"))
        finally:
            os.environ["MGD_DBGW_KEY_FILE"] = os.path.join(os.path.dirname(TEST_DB), "dbgw.key")
            GW._key_cache = None
            GW._key_cache_mtime = 0

    def test_health_ok(self):
        code, data = _request("GET", "/health", token=TEST_KEY.decode())
        self.assertEqual(code, 200)
        self.assertTrue(data.get("ok"))
        self.assertIn("tables", data)
        self.assertIn("wal", data)
        self.assertTrue(data["wal"])

    def test_select_roundtrip(self):
        code, data = _request("POST", "/q", {"sql": "SELECT name FROM test WHERE name IN ('a','b') ORDER BY name", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 200)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["cols"], ["name"])
        self.assertEqual(data["rows"], [["a"], ["b"]])
        self.assertEqual(data["n"], 2)

    def test_write_roundtrip_with_flag(self):
        code, data = _request("POST", "/q", {"sql": "INSERT INTO test (name) VALUES (?)", "params": ["c"], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 200)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["rowcount"], 1)
        self.assertIsNotNone(data["last_id"])

        code2, data2 = _request("POST", "/q", {"sql": "SELECT name FROM test WHERE name=?", "params": ["c"]}, token=TEST_KEY.decode())
        self.assertEqual(data2["rows"], [["c"]])

    def test_write_without_flag_403(self):
        code, data = _request("POST", "/q", {"sql": "INSERT INTO test (name) VALUES ('x')", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_drop_rejected(self):
        code, data = _request("POST", "/q", {"sql": "DROP TABLE test", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_alter_rejected(self):
        code, data = _request("POST", "/q", {"sql": "ALTER TABLE test ADD COLUMN x INT", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_attach_rejected(self):
        code, data = _request("POST", "/q", {"sql": "ATTACH DATABASE 'other.db' AS o", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_vacuum_rejected(self):
        code, data = _request("POST", "/q", {"sql": "VACUUM", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_two_statements_rejected(self):
        code, data = _request("POST", "/q", {"sql": "SELECT 1; SELECT 2", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 400)
        self.assertFalse(data.get("ok"))

    def test_private_table_read_rejected(self):
        code, data = _request("POST", "/q", {"sql": "SELECT * FROM private_table", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_private_table_subselect_rejected(self):
        code, data = _request("POST", "/q", {"sql": "SELECT * FROM test WHERE id IN (SELECT id FROM private_table)", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_private_table_cte_rejected(self):
        code, data = _request("POST", "/q", {"sql": "WITH p AS (SELECT * FROM private_table) SELECT * FROM p", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_load_extension_rejected(self):
        code, data = _request("POST", "/q", {"sql": "SELECT load_extension('foo')", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_pragma_writable_rejected(self):
        code, data = _request("POST", "/q", {"sql": "PRAGMA writable_schema=ON", "params": [], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

    def test_row_cap_truncated(self):
        code, data = _request("POST", "/q", {"sql": "SELECT * FROM test", "params": []}, token=TEST_KEY.decode())
        self.assertFalse(data.get("truncated", False))

    def test_oversized_body_413(self):
        large = {"sql": "SELECT 1", "params": ["x"] * 1000000}
        url = urljoin(BASE_URL, "/q")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {TEST_KEY.decode()}"}
        body = json.dumps(large, separators=(",", ":")).encode()
        req = Request(url, data=body, method="POST", headers=headers)
        try:
            with urlopen(req, timeout=5) as resp:
                self.fail("expected 413")
        except HTTPError as e:
            self.assertEqual(e.code, 413)
            data = json.loads(e.read().decode())
            self.assertFalse(data.get("ok"))

    def test_batch_rollback_on_error(self):
        stmts = [
            {"sql": "INSERT INTO test (name) VALUES (?)", "params": ["batch1"], "write": True},
            {"sql": "INSERT INTO private_table (secret) VALUES (?)", "params": ["leak"], "write": True},
        ]
        code, data = _request("POST", "/batch", {"stmts": stmts}, token=TEST_KEY.decode())
        self.assertEqual(code, 403)
        self.assertFalse(data.get("ok"))

        code2, data2 = _request("POST", "/q", {"sql": "SELECT name FROM test WHERE name='batch1'", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(data2["n"], 0)

    def test_error_no_traceback(self):
        code, data = _request("POST", "/q", {"sql": "SELECT * FROM nonexistent", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 400)
        self.assertFalse(data.get("ok"))
        err = data.get("error", "")
        self.assertNotIn("traceback", err.lower())
        self.assertNotIn("File ", err)

    def test_blob_base64(self):
        blob = b"\x00\xff\xde\xad\xbe\xef"
        code, data = _request("POST", "/q", {"sql": "INSERT INTO test (name, data) VALUES (?, ?)", "params": ["blob", {"$b64": base64.b64encode(blob).decode()}], "write": True}, token=TEST_KEY.decode())
        self.assertEqual(code, 200)
        code2, data2 = _request("POST", "/q", {"sql": "SELECT data FROM test WHERE name=?", "params": ["blob"]}, token=TEST_KEY.decode())
        self.assertEqual(code2, 200)
        returned = data2["rows"][0][0]
        self.assertIsInstance(returned, dict)
        self.assertIn("$b64", returned)
        self.assertEqual(base64.b64decode(returned["$b64"]), blob)

    def test_prama_read_allowed(self):
        code, data = _request("POST", "/q", {"sql": "PRAGMA table_info(test)", "params": []}, token=TEST_KEY.decode())
        self.assertEqual(code, 200)
        self.assertTrue(data.get("ok"))
        self.assertGreater(data["n"], 0)


if __name__ == "__main__":
    unittest.main()