import os
import re
import json
import time
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler
from typing import Callable, Optional, List, Tuple, Union
from pathlib import Path


MAGIC_BYTES = [
    (b'\xff\xd8\xff', 'jpeg'),
    (b'\x89PNG\r\n\x1a\n', 'png'),
    (b'RIFF', 'webp'),
    (b'GIF87a', 'gif'),
    (b'GIF89a', 'gif'),
]

CHUNK_SIZE = 64 * 1024
CACHE_TTL = 600
KEY_SANITIZE_RE = re.compile(r'[^A-Za-z0-9_.-]')


def sanitize_key(key: str) -> str:
    return KEY_SANITIZE_RE.sub('_', key)


def detect_magic(data: bytes) -> Optional[str]:
    for magic, fmt in MAGIC_BYTES:
        if data.startswith(magic):
            if fmt == 'webp':
                if len(data) >= 12 and data[8:12] == b'WEBP':
                    return 'webp'
            else:
                return fmt
    return None


def atomic_write_json(path: Union[str, Path], data: dict) -> None:
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(data, f)
    os.replace(tmp, path)


def atomic_read_json(path: Path) -> Optional[dict]:
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def thumb_path(
    dir: str,
    key: str,
    url_candidates: List[str],
    get: Callable[[str, float], bytes]
) -> Optional[str]:
    safe_key = sanitize_key(key)
    thumbs_dir = Path(dir) / 'thumbs'
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    cache_file = thumbs_dir / f'{safe_key}.jpg'

    if cache_file.exists() and cache_file.stat().st_size > 200:
        with open(cache_file, 'rb') as f:
            if detect_magic(f.read(16)):
                return str(cache_file)

    for url in url_candidates:
        try:
            data = get(url, timeout=10.0)
            if len(data) > 200 and detect_magic(data[:16]):
                with open(cache_file, 'wb') as f:
                    f.write(data)
                return str(cache_file)
        except Exception:
            continue
    return None


class StreamProxy:
    def __init__(self, resolve: Callable[[str], str], cache_dir: str):
        self._resolve = resolve
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_file = self._cache_dir / 'resolve_cache.json'
        self._lock = threading.Lock()
        self._cache = atomic_read_json(self._cache_file) or {}

    def resolve(self, id: str) -> str:
        now = time.time()
        with self._lock:
            entry = self._cache.get(id)
            if entry and now - entry['ts'] < CACHE_TTL:
                return entry['url']
        url = self._resolve(id)
        with self._lock:
            self._cache[id] = {'url': url, 'ts': now}
            atomic_write_json(self._cache_file, self._cache)
        return url

    def serve(self, handler: BaseHTTPRequestHandler, id: str) -> None:
        try:
            url = self.resolve(id)
        except Exception as e:
            handler.send_response(502)
            handler.send_header('Content-Type', 'application/json')
            handler.end_headers()
            handler.wfile.write(json.dumps({'error': 'resolve_failed', 'detail': str(e)}).encode())
            return

        req = urllib.request.Request(url)
        range_header = handler.headers.get('Range')
        if range_header:
            req.add_header('Range', range_header)

        try:
            with urllib.request.urlopen(req, timeout=30) as upstream:
                status = upstream.status
                handler.send_response(status)

                for h in ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges'):
                    val = upstream.headers.get(h)
                    if val:
                        handler.send_header(h, val)
                handler.end_headers()

                try:
                    while True:
                        chunk = upstream.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        handler.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

        except urllib.error.HTTPError as e:
            handler.send_response(e.code)
            handler.send_header('Content-Type', 'application/json')
            handler.end_headers()
            handler.wfile.write(json.dumps({'error': 'upstream_error', 'code': e.code}).encode())
        except Exception as e:
            handler.send_response(502)
            handler.send_header('Content-Type', 'application/json')
            handler.end_headers()
            handler.wfile.write(json.dumps({'error': 'upstream_failed', 'detail': str(e)}).encode())