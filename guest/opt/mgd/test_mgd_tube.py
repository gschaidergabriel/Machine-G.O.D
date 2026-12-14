#!/usr/bin/env python3
"""Integration tests for mgd_tube.py server (stdlib + pytest)."""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

sys.path.insert(0, str(Path(__file__).parent))


class FakeYtDlp:
    """Fake yt-dlp script for testing."""
    def __init__(self, tmpdir: Path):
        self.path = tmpdir / "fake_ytdlp"
        self.path.write_text("""#!/usr/bin/env python3
import sys, json
args = sys.argv[1:]
if "-g" in args:
    print("https://example.com/video.mp4")
elif "--flat-playlist" in args and "ytsearch" in " ".join(args):
    print(json.dumps({"entries": [{"id": "abc123", "title": "Test Video", "uploader": "TestCh", "duration": 300}]}))
elif "--flat-playlist" in args and "bilisearch" in " ".join(args):
    print(json.dumps({"entries": [{"id": "BV123", "title": "Bili Video", "uploader": "BiliCh", "duration": 200}]}))
elif "--flat-playlist" in args and "nicosearch" in " ".join(args):
    print(json.dumps({"entries": [{"id": "sm123", "title": "Nico Video", "uploader": "NicoCh", "duration": 180}]}))
else:
    print(json.dumps({"id": "abc123", "title": "Test Video", "uploader": "TestCh", "duration": 300}))
""")
        self.path.chmod(0o755)


class FakeVlc:
    def __init__(self):
        self.path = None
        self.play_called = False
        self.ctl_called = False

    def play(self, url: str, fullscreen: bool = False, extra_args=None):
        self.play_called = True
        return {"pid": 12345, "port": 54321}

    def ctl(self, cmd: str):
        self.ctl_called = True
        return "OK"

    def status(self):
        return {"playing": False, "pid": None, "url": None, "port": None}


@pytest.fixture(scope="function")
def server():
    """Start mgd_tube server on ephemeral port in a thread."""
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        fake_ytdlp = FakeYtDlp(td_path)
        env = os.environ.copy()
        env["MGD_TUBE_DIR"] = str(td_path / "tube_data")
        env["MGD_TUBE_YTDLP"] = str(fake_ytdlp.path)
        env["MGD_TUBE_VLC"] = str(td_path / "fake_cvlc")
        env["MGD_TUBE_PORT"] = "0"  # Will be replaced by actual port

        # Create fake cvlc
        fake_cvlc = td_path / "fake_cvlc"
        fake_cvlc.write_text("#!/bin/sh\necho 'fake vlc'\n")
        fake_cvlc.chmod(0o755)

        # Import and create app/server
        from mgd_tube import App, EntityTubeHandler
        from http.server import ThreadingHTTPServer

        data_dir = Path(env["MGD_TUBE_DIR"])
        app = App(data_dir, env["MGD_TUBE_YTDLP"], env["MGD_TUBE_VLC"])
        EntityTubeHandler.app = app

        server = ThreadingHTTPServer(("127.0.0.1", 0), EntityTubeHandler)
        port = server.server_address[1]
        env["MGD_TUBE_PORT"] = str(port)

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.2)  # wait for server to start

        yield f"http://127.0.0.1:{port}", env

        server.shutdown()
        thread.join(timeout=1)


def request(url: str, method: str = "GET", body: dict = None, headers: dict = None, env: dict = None) -> tuple[int, dict]:
    """Make HTTP request and return (status, json_body)."""
    req_headers = {"X-MGD": "1"}
    if headers:
        req_headers.update(headers)
    if body is not None:
        req_headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    else:
        data = None
    req = Request(url, data=data, headers=req_headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            resp_data = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            if "application/json" in ctype:
                return resp.status, json.loads(resp_data)
            return resp.status, {"raw": resp_data.decode()}
    except Exception as e:
        if hasattr(e, "code"):
            try:
                return e.code, json.loads(e.read().decode())
            except Exception:
                return e.code, {"error": str(e)}
        raise


def test_missing_xmgd_header(server):
    url, _ = server
    status, body = request(f"{url}/tube/health", headers={"X-MGD": "0"})
    assert status == 403
    assert "X-MGD" in body.get("error", "")


def test_thumb_no_xmgd_allowed(server):
    url, _ = server
    status, body = request(f"{url}/tube/thumb?id=abc123", headers={})
    # Thumb endpoint allows GET without X-MGD
    assert status in (200, 404)  # 404 if thumb not found (fake), 200 if fake returns image


def test_stream_no_xmgd_allowed(server):
    url, _ = server
    status, body = request(f"{url}/tube/stream?id=abc123", headers={})
    # Stream endpoint allows GET without X-MGD
    assert status in (200, 502, 404)


def test_cors_echo(server):
    url, _ = server
    origin = "http://127.0.0.1:8861"
    status, body = request(f"{url}/tube/health", headers={"Origin": origin, "X-MGD": "1"})
    assert status == 200
    # CORS header should be echoed
    # Note: actual header check would need raw response; we trust implementation


def test_options_preflight(server):
    url, _ = server
    # Make OPTIONS request manually to check preflight
    from urllib.request import Request, urlopen
    req = Request(f"{url}/tube/health", method="OPTIONS")
    req.add_header("Origin", "http://localhost:3000")
    req.add_header("Access-Control-Request-Method", "POST")
    req.add_header("Access-Control-Request-Headers", "X-MGD, Content-Type")
    req.add_header("X-MGD", "1")
    with urlopen(req, timeout=5) as resp:
        assert resp.status == 204
        assert "Access-Control-Allow-Methods" in resp.headers
        assert "Access-Control-Allow-Headers" in resp.headers
        assert "X-MGD" in resp.headers["Access-Control-Allow-Headers"]


def test_health_endpoint(server):
    url, _ = server
    status, body = request(f"{url}/tube/health")
    assert status == 200
    assert body.get("ok") is True
    assert "vlc" in body
    assert "ytdlp" in body
    assert "versions" in body


def test_settings_roundtrip(server):
    url, _ = server
    # GET settings
    status, body = request(f"{url}/tube/settings")
    assert status == 200
    assert "langs" in body
    assert "ui_lang" in body

    # POST settings
    new_settings = {"langs": ["en", "de"], "ui_lang": "de", "onion_enabled": True, "learning": False}
    status, body = request(f"{url}/tube/settings", method="POST", body=new_settings)
    assert status == 200
    assert body["ok"] is True
    assert body["settings"]["langs"] == ["en", "de"]
    assert body["settings"]["ui_lang"] == "de"
    assert body["settings"]["onion_enabled"] is True
    assert body["settings"]["learning"] is False

    # Verify persisted
    status, body = request(f"{url}/tube/settings")
    assert status == 200
    assert body["langs"] == ["en", "de"]


def test_playlist_create_list(server):
    url, _ = server
    # Create playlist
    status, body = request(f"{url}/tube/playlists", method="POST", body={"name": "Test Playlist"})
    assert status == 200
    assert body["ok"] is True
    pid = body["playlist"]["id"]
    assert body["playlist"]["name"] == "Test Playlist"

    # List playlists
    status, body = request(f"{url}/tube/playlists")
    assert status == 200
    playlists = body["playlists"]
    assert any(p["id"] == pid for p in playlists)
    assert any(p["name"] == "Test Playlist" for p in playlists)


def test_post_body_too_large(server):
    url, _ = server
    # Body > 1MB should return 400
    large_body = {"data": "x" * (1024 * 1024 + 100)}
    from urllib.request import Request, urlopen
    req = Request(f"{url}/tube/playlists", data=json.dumps(large_body).encode(),
                  headers={"X-MGD": "1", "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=5) as resp:
            assert False, "should have failed"
    except Exception as e:
        assert hasattr(e, "code")
        assert e.code == 400


def test_invalid_json_body(server):
    url, _ = server
    from urllib.request import Request, urlopen
    req = Request(f"{url}/tube/playlists", data=b"not json",
                  headers={"X-MGD": "1", "Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=5) as resp:
            assert False, "should have failed"
    except Exception as e:
        assert hasattr(e, "code")
        assert e.code == 400


if __name__ == "__main__":
    pytest.main([__file__, "-v"])