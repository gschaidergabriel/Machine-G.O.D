import http.client
import ipaddress
import json
import os
import re
import socket
import time
import threading
import urllib.parse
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


def _public_addresses(host: str, port: int | None) -> list[tuple]:
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, sockaddr in addresses:
        address = ipaddress.ip_address(sockaddr[0])
        if not address.is_global or address.is_multicast:
            raise PermissionError("thumbnail requires a public address")
    return addresses


def is_public_http_url(url: str | None) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        return bool(
            parsed.scheme in ("http", "https")
            and parsed.hostname
            and _public_addresses(parsed.hostname, parsed.port)
        )
    except (OSError, ValueError):
        return False


def _connect_public(address, timeout, source_address):
    # Connect to a checked address without resolving the hostname again.
    last_error = OSError("no public address for thumbnail host")
    for family, kind, protocol, _, sockaddr in _public_addresses(*address):
        try:
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                return sock
            except BaseException:
                sock.close()
                raise
        except OSError as error:
            last_error = error
    raise last_error


class PublicHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect_public


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect_public


class PublicHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(PublicHTTPConnection, req)


class PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(PublicHTTPSConnection, req, context=self._context)


class PublicHTTPRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_http_url(newurl):
            raise PermissionError("thumbnail redirect requires a public HTTP URL")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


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
    def __init__(self, resolve: Callable[[str], str | None], cache_dir: str):
        self._resolve = resolve
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_file = self._cache_dir / 'resolve_cache.json'
        self._lock = threading.Lock()
        self._cache = atomic_read_json(self._cache_file) or {}

    def resolve(self, id: str) -> str | None:
        now = time.time()
        with self._lock:
            entry = self._cache.get(id)
            if entry and entry['url'] and now - entry['ts'] < CACHE_TTL:
                return entry['url']
        url = self._resolve(id)
        if not url:
            return None
        with self._lock:
            self._cache[id] = {'url': url, 'ts': now}
            atomic_write_json(self._cache_file, self._cache)
        return url

    def serve(self, handler: BaseHTTPRequestHandler, id: str) -> None:
        try:
            url = self.resolve(id)
            if not url:
                raise RuntimeError("resolve failed")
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