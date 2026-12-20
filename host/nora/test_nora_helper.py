#!/usr/bin/env python3
"""Tests for nora_helper.py (stdlib only, no audio, no real piper, no network beyond loopback)."""
import os
import sys
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from http.server import HTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pathlib import Path

# Ensure we import from the local module
sys.path.insert(0, str(Path(__file__).parent))
import nora_helper as nh


class TestPureFunctions(unittest.TestCase):
    def test_rms_visemes_silence_returns_all_rest(self):
        # silence: all zeros
        samples = [0] * 1600  # 100ms at 16kHz
        result = nh.rms_visemes(samples, 16000)
        assert len(result) == 2  # 2 windows of 50ms
        for t_ms, name in result:
            assert name == "rest", f"expected rest, got {name}"
            assert isinstance(t_ms, float)

    def test_rms_visemes_loud_contains_non_rest(self):
        # loud signal: max amplitude
        samples = [32767, -32768] * 800  # 100ms at 16kHz
        result = nh.rms_visemes(samples, 16000)
        assert len(result) == 2
        names = [name for _, name in result]
        assert any(n != "rest" for n in names), "loud signal should produce non-rest visemes"
        # all names must be valid
        valid = {"rest", "closed", "open", "wide", "round"}
        for _, name in result:
            assert name in valid

    def test_rms_visemes_returns_pairs_with_valid_names(self):
        samples = [1000] * 800 + [-1000] * 800  # moderate signal
        result = nh.rms_visemes(samples, 16000)
        assert len(result) == 2
        for t_ms, name in result:
            assert isinstance(t_ms, float)
            assert name in {"rest", "closed", "open", "wide", "round"}

    def test_rms_visemes_empty_input_returns_empty(self):
        assert nh.rms_visemes([], 16000) == []
        assert nh.rms_visemes([1, 2, 3], 0) == []

    def test_gaze_from_status_nested_pan_tilt(self):
        data = {"head": {"pan": 70.0, "tilt": -40.0}}
        gaze = nh.gaze_from_status(data)
        assert gaze is not None
        assert abs(gaze["x"] - 0.5) < 1e-6  # 70/140
        assert abs(gaze["y"] - (-0.5)) < 1e-6  # -40/80

    def test_gaze_from_status_clamping(self):
        # pan > 140 -> clamped to 1.0, tilt > 80 -> clamped to 1.0
        data = {"pan": 200.0, "tilt": 100.0}
        gaze = nh.gaze_from_status(data)
        assert gaze["x"] == 1.0
        assert gaze["y"] == 1.0
        # negative clamping
        data = {"pan": -200.0, "tilt": -100.0}
        gaze = nh.gaze_from_status(data)
        assert gaze["x"] == -1.0
        assert gaze["y"] == -1.0

    def test_gaze_from_status_missing_returns_none(self):
        assert nh.gaze_from_status({}) is None
        assert nh.gaze_from_status({"pan": 10}) is None  # missing tilt
        assert nh.gaze_from_status({"tilt": 10}) is None  # missing pan
        assert nh.gaze_from_status(None) is None

    def test_gaze_from_status_non_numeric_returns_none(self):
        data = {"pan": "70", "tilt": 10}
        assert nh.gaze_from_status(data) is None
        data = {"pan": 70, "tilt": "10"}
        assert nh.gaze_from_status(data) is None
        data = {"pan": None, "tilt": 10}
        assert nh.gaze_from_status(data) is None

    def test_expression_from_state_tired_conditions(self):
        # T1 >= 88
        assert nh.expression_from_state({"T1": 88}) == "tired"
        assert nh.expression_from_state({"T1": 100}) == "tired"
        # util >= 0.85 and f_ratio < 0.5
        assert nh.expression_from_state({"util": 0.9, "f_ratio": 0.4}) == "tired"
        assert nh.expression_from_state({"util": 0.85, "f_ratio": 0.49}) == "tired"

    def test_expression_from_state_alert_condition(self):
        # util >= 0.6 (and not tired)
        assert nh.expression_from_state({"util": 0.6}) == "alert"
        assert nh.expression_from_state({"util": 0.8, "f_ratio": 0.6}) == "alert"

    def test_expression_from_state_neutral_default(self):
        assert nh.expression_from_state({}) == "neutral"
        assert nh.expression_from_state({"util": 0.5}) == "neutral"
        assert nh.expression_from_state(None) == "neutral"
        # util=0.84 >= 0.6 triggers "alert" even if f_ratio < 0.5 (tired needs util >= 0.85)
        assert nh.expression_from_state({"util": 0.84, "f_ratio": 0.4}) == "alert"


class TestCORS(unittest.TestCase):
    def _make_request(self, origin, path="/state"):
        req = Request(f"http://127.0.0.1:{self.port}{path}")
        req.add_header("Origin", origin)
        return urlopen(req, timeout=2)

    def setUp(self):
        # Create a temporary OUT_DIR and ZWILLING_DB that don't exist
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old_out = nh.OUT_DIR
        self.old_db = nh.ZWILLING_DB
        self.old_pixy = nh.PIXY_KOPF
        nh.OUT_DIR = Path(self.tmpdir.name) / "out"
        nh.OUT_DIR.mkdir(parents=True, exist_ok=True)
        nh.ZWILLING_DB = Path(self.tmpdir.name) / "zwilling.db"
        # Point pixy-kopf to a non-existent path so subprocess fails gracefully
        nh.PIXY_KOPF = Path(self.tmpdir.name) / "pixy-kopf"

        self.server = HTTPServer(("127.0.0.1", 0), nh.NoraHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        time.sleep(0.1)  # wait for server to start

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        nh.OUT_DIR = self.old_out
        nh.ZWILLING_DB = self.old_db
        nh.PIXY_KOPF = self.old_pixy
        self.tmpdir.cleanup()

    def test_cors_allowed_origins(self):
        # http://127.0.0.1:5000
        resp = self._make_request("http://127.0.0.1:5000")
        assert resp.headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:5000"
        # http://localhost
        resp = self._make_request("http://localhost")
        assert resp.headers.get("Access-Control-Allow-Origin") == "http://localhost"
        # http://localhost:5000
        resp = self._make_request("http://localhost:5000")
        assert resp.headers.get("Access-Control-Allow-Origin") == "http://localhost:5000"

    def test_cors_disallowed_origins(self):
        # http://127.0.0.1.evil.example
        resp = self._make_request("http://127.0.0.1.evil.example")
        acao = resp.headers.get("Access-Control-Allow-Origin")
        assert acao is None or acao != "http://127.0.0.1.evil.example"
        # http://localhost.evil.example
        resp = self._make_request("http://localhost.evil.example")
        acao = resp.headers.get("Access-Control-Allow-Origin")
        assert acao is None or acao != "http://localhost.evil.example"
        # https://x.example
        resp = self._make_request("https://x.example")
        acao = resp.headers.get("Access-Control-Allow-Origin")
        assert acao is None or acao != "https://x.example"
        # http://127.0.0.1:500000 (6 digits port - regex allows 1-5)
        resp = self._make_request("http://127.0.0.1:500000")
        acao = resp.headers.get("Access-Control-Allow-Origin")
        assert acao is None or acao != "http://127.0.0.1:500000"


class TestStateEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old_out = nh.OUT_DIR
        self.old_db = nh.ZWILLING_DB
        self.old_pixy = nh.PIXY_KOPF
        nh.OUT_DIR = Path(self.tmpdir.name) / "out"
        nh.OUT_DIR.mkdir(parents=True, exist_ok=True)
        nh.ZWILLING_DB = Path(self.tmpdir.name) / "zwilling.db"
        nh.PIXY_KOPF = Path(self.tmpdir.name) / "pixy-kopf"

        self.server = HTTPServer(("127.0.0.1", 0), nh.NoraHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        time.sleep(0.1)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        nh.OUT_DIR = self.old_out
        nh.ZWILLING_DB = self.old_db
        nh.PIXY_KOPF = self.old_pixy
        self.tmpdir.cleanup()

    def test_get_state_returns_gaze_null_sources_not_available(self):
        req = Request(f"http://127.0.0.1:{self.port}/state")
        req.add_header("Origin", "http://localhost")
        resp = urlopen(req, timeout=2)
        data = json.loads(resp.read().decode())
        assert data["gaze"] is None
        assert data["expression"] == "neutral"
        assert data["speaking"] is False
        assert data["viseme"] == "rest"
        assert data["sources"]["gaze"] == "not available"
        assert data["sources"]["expression"] == "not available"


class TestWavEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old_out = nh.OUT_DIR
        self.old_db = nh.ZWILLING_DB
        self.old_pixy = nh.PIXY_KOPF
        nh.OUT_DIR = Path(self.tmpdir.name) / "out"
        nh.OUT_DIR.mkdir(parents=True, exist_ok=True)
        nh.ZWILLING_DB = Path(self.tmpdir.name) / "zwilling.db"
        nh.PIXY_KOPF = Path(self.tmpdir.name) / "pixy-kopf"

        self.server = HTTPServer(("127.0.0.1", 0), nh.NoraHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        time.sleep(0.1)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        nh.OUT_DIR = self.old_out
        nh.ZWILLING_DB = self.old_db
        nh.PIXY_KOPF = self.old_pixy
        self.tmpdir.cleanup()

    def _get_wav(self, uid):
        req = Request(f"http://127.0.0.1:{self.port}/wav/{uid}.wav")
        req.add_header("Origin", "http://localhost")
        try:
            return urlopen(req, timeout=2)
        except HTTPError as e:
            return e

    def test_wav_bad_id_path_traversal_returns_404(self):
        resp = self._get_wav("../etc/passwd")
        assert resp.code == 404

    def test_wav_bad_id_short_returns_404(self):
        resp = self._get_wav("abc")  # too short
        assert resp.code == 404

    def test_wav_bad_id_uppercase_returns_404(self):
        resp = self._get_wav("ABCDEF123456")  # uppercase hex
        assert resp.code == 404

    def test_wav_bad_id_wrong_length_returns_404(self):
        resp = self._get_wav("abcdef12345")  # 11 chars
        assert resp.code == 404
        resp = self._get_wav("abcdef1234567")  # 13 chars
        assert resp.code == 404

    def test_wav_bad_id_non_hex_returns_404(self):
        resp = self._get_wav("gggggggggggg")  # not hex
        assert resp.code == 404


class TestSayEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old_out = nh.OUT_DIR
        self.old_db = nh.ZWILLING_DB
        self.old_pixy = nh.PIXY_KOPF
        nh.OUT_DIR = Path(self.tmpdir.name) / "out"
        nh.OUT_DIR.mkdir(parents=True, exist_ok=True)
        nh.ZWILLING_DB = Path(self.tmpdir.name) / "zwilling.db"
        nh.PIXY_KOPF = Path(self.tmpdir.name) / "pixy-kopf"

        self.server = HTTPServer(("127.0.0.1", 0), nh.NoraHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        time.sleep(0.1)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        nh.OUT_DIR = self.old_out
        nh.ZWILLING_DB = self.old_db
        nh.PIXY_KOPF = self.old_pixy
        self.tmpdir.cleanup()

    def _post_say(self, text):
        data = json.dumps({"text": text}).encode()
        req = Request(f"http://127.0.0.1:{self.port}/say", data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Origin", "http://localhost")
        try:
            return urlopen(req, timeout=2)
        except HTTPError as e:
            return e

    def test_post_say_401_chars_returns_400(self):
        resp = self._post_say("x" * 401)
        assert resp.code == 400

    def test_post_say_empty_text_returns_400(self):
        resp = self._post_say("")
        assert resp.code == 400




if __name__ == "__main__":
    import unittest
    unittest.main()
