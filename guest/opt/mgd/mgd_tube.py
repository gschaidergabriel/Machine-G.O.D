#!/usr/bin/env python3
"""EntityTube host HTTP server (stdlib only)."""
import json
import os
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, parse_qs

from mgd_tube_store import Store
from mgd_tube_sources import Sources
import mgd_tube_rec as rec_module
from mgd_tube_nn import Ranker
from mgd_tube_items import VIDEO_ID_RE, ItemRegistry, youtube_id
from mgd_tube_media import StreamProxy
from mgd_tube_vlc import Vlc
from mgd_tube_get import GetHandler, handle_get
from mgd_tube_post import PostHandler, handle_post
import mgd_tube_host as host

MAX_BODY_SIZE = 1024 * 1024  # 1 MB
ALLOWED_ORIGIN_RE = re.compile(r"^http://(127\.0\.0\.1|localhost):\d+$")

NO_AUTH_PATHS = {"/tube/thumb", "/tube/stream"}
NO_AUTH_EXACT = {"/", "/index.html"}


class App:
    def __init__(self, data_dir: Path, ytdlp_bin: str, vlc_bin: str):
        self.data_dir = data_dir
        self.store = Store(data_dir)
        self.items = ItemRegistry(data_dir)
        self.sources = Sources(data_dir, ytdlp=ytdlp_bin)
        self.rec = rec_module
        self.ranker = Ranker(str(data_dir))
        self.media = StreamProxy(self._resolve_media, str(data_dir / "stream_cache"))
        self.vlc = Vlc(binary=vlc_bin, state_dir=data_dir / "vlc")
        self._post_handler = PostHandler(
            self.store,
            self.vlc,
            self.sources,
            None,  # rec module functions
            self.ranker,
            self._resolve_media,
            self._get_settings,
            self._log_event,
            items=self.items,
        )

    def _resolve_media(self, vid: str) -> str | None:
        if not VIDEO_ID_RE.fullmatch(vid):
            return None
        item = self.items.get(vid)
        source_url = item.get("url") if item else None
        if not source_url:
            yt_id = youtube_id(vid)
            if not yt_id:
                return None
            source_url = f"https://youtube.com/watch?v={yt_id}"
        try:
            if urlparse(source_url).scheme not in ("http", "https"):
                return None
            out = self.sources.run(
                [self.sources.ytdlp, "-g", "-f", "best[ext=mp4][height<=720]/best", source_url],
                timeout=30.0,
            )
            urls = out.strip().splitlines()
            if urls and urlparse(urls[0]).scheme in ("http", "https"):
                return urls[0]
        except Exception:
            pass
        return None

    def _get_settings(self) -> dict:
        return self.store.get_settings()

    def _log_event(self, event: dict) -> None:
        events_file = self.data_dir / "events.jsonl"
        events_file.parent.mkdir(parents=True, exist_ok=True)
        with open(events_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, separators=(",", ":")) + "\n")


class EntityTubeHandler(BaseHTTPRequestHandler):
    app: App = None

    def log_message(self, fmt: str, *args) -> None:
        pass

    def _cors_headers(self, origin: str) -> None:
        if ALLOWED_ORIGIN_RE.match(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _check_auth(self, path: str) -> bool:
        if self.command == "GET" and (path in NO_AUTH_EXACT or any(path.startswith(p) for p in NO_AUTH_PATHS)):
            return True
        return self.headers.get("X-MGD") == "1"

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(status)
        self._cors_headers(self.headers.get("Origin", ""))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, ctype: str, data: bytes) -> None:
        self.send_response(status)
        self._cors_headers(self.headers.get("Origin", ""))
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin", "")
        self.send_response(204)
        self._cors_headers(origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "X-MGD, Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def _parse_body(self) -> dict:
        cl = self.headers.get("Content-Length")
        if not cl:
            return {}
        length = int(cl)
        if length > MAX_BODY_SIZE:
            raise ValueError("body too large")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("invalid JSON")

    def _route(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parsed.query

        if not self._check_auth(path):
            self._send_json(403, {"error": "X-MGD header required"})
            return

        try:
            if self.command == "GET" and path in NO_AUTH_EXACT:
                self._send_bytes(200, "text/html; charset=utf-8", host.page())
                return
            if self.command == "POST" and path == "/tube/open-browser":
                import subprocess
                subprocess.Popen(["xdg-open", host.URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                self._send_json(200, {"opened": host.URL})
                return
            if self.command == "POST" and path == "/tube/startpage":
                (self.app.data_dir / "startpage.yes").write_text("1")
                self._send_json(200, host.apply(self.app.data_dir))
                return
            if self.command == "GET":
                status, ctype, body = handle_get(self.app, path, query)
                if path == "/tube/stream" and status == 200:
                    vid = parse_qs(query)["id"][0].strip()
                    self.app.media.serve(self, vid)
                    return
                if isinstance(body, (dict, list)):
                    self._send_json(status, body)
                else:
                    self._send_bytes(status, ctype, body)
            elif self.command in ("POST", "DELETE"):
                body = self._parse_body()
                status, resp = handle_post(self.app, path, body)
                self._send_json(status, resp)
            else:
                self._send_json(405, {"error": "method not allowed"})
        except ValueError as e:
            self._send_json(400, {"error": str(e)})
        except KeyError as e:
            self._send_json(404, {"error": str(e)})
        except PermissionError as e:
            self._send_json(403, {"error": str(e)})
        except RuntimeError as e:
            self._send_json(502, {"error": str(e)})
        except Exception:
            self._send_json(500, {"error": "internal error"})

    def do_GET(self) -> None:
        self._route()

    def do_POST(self) -> None:
        self._route()

    def do_DELETE(self) -> None:
        self._route()


def main() -> None:
    port = int(os.environ.get("MGD_TUBE_PORT", "8872"))
    data_dir = Path(os.environ.get("MGD_TUBE_DIR", Path.home() / ".mgd" / "tube")).expanduser()
    ytdlp_bin = os.environ.get("MGD_TUBE_YTDLP", "yt-dlp")
    vlc_bin = os.environ.get("MGD_TUBE_VLC", "cvlc")

    data_dir.mkdir(parents=True, exist_ok=True)

    app = App(data_dir, ytdlp_bin, vlc_bin)
    EntityTubeHandler.app = app

    host.start_watcher(data_dir)
    server = ThreadingHTTPServer(("127.0.0.1", port), EntityTubeHandler)
    print(f"EntityTube server listening on 127.0.0.1:{port}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()