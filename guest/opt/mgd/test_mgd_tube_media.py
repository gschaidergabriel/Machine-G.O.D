import os
import json
import socket
import threading
import tempfile
import shutil
from io import BytesIO
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.request import urlopen
from urllib.error import HTTPError
from urllib.response import addinfourl
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import pytest

from mgd_tube_media import thumb_path, StreamProxy, sanitize_key, detect_magic, atomic_write_json, atomic_read_json, needs_transcode


class MockUpstreamHandler(BaseHTTPRequestHandler):
    TEST_CONTENT = b'x' * 100000

    def do_GET(self):
        range_header = self.headers.get('Range')
        if range_header:
            try:
                start, end = range_header.replace('bytes=', '').split('-')
                start = int(start)
                end = int(end) if end else len(self.TEST_CONTENT) - 1
            except ValueError:
                self.send_response(416)
                self.end_headers()
                return
            self.send_response(206)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(end - start + 1))
            self.send_header('Content-Range', f'bytes {start}-{end}/{len(self.TEST_CONTENT)}')
            self.send_header('Accept-Ranges', 'bytes')
            self.end_headers()
            self.wfile.write(self.TEST_CONTENT[start:end+1])
        else:
            self.send_response(200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(len(self.TEST_CONTENT)))
            self.send_header('Accept-Ranges', 'bytes')
            self.end_headers()
            self.wfile.write(self.TEST_CONTENT)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def upstream_server():
    server = HTTPServer(('127.0.0.1', 0), MockUpstreamHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{port}/video.mp4'
    server.shutdown()
    thread.join(timeout=1)


@pytest.fixture
def tmpdir():
    d = tempfile.mkdtemp()
    yield d
    shutil.rmtree(d, ignore_errors=True)


def test_sanitize_key():
    assert sanitize_key('normal-key') == 'normal-key'
    assert sanitize_key('key with spaces') == 'key_with_spaces'
    assert sanitize_key('key@#$%^&*()') == 'key_________'
    assert sanitize_key('path/to/file') == 'path_to_file'


def test_detect_magic():
    assert detect_magic(b'\xff\xd8\xff\xe0') == 'jpeg'
    assert detect_magic(b'\x89PNG\r\n\x1a\n') == 'png'
    assert detect_magic(b'RIFFxxxxWEBP') == 'webp'
    assert detect_magic(b'GIF87a') == 'gif'
    assert detect_magic(b'GIF89a') == 'gif'
    assert detect_magic(b'not magic') is None
    assert detect_magic(b'RIFFxxxxXXXX') is None


def test_atomic_json(tmpdir):
    path = os.path.join(tmpdir, 'test.json')
    atomic_write_json(path, {'a': 1})
    assert atomic_read_json(path) == {'a': 1}
    atomic_write_json(path, {'b': 2})
    assert atomic_read_json(path) == {'b': 2}
    os.remove(path)
    assert atomic_read_json(path) is None


def test_thumb_path_cache_hit(tmpdir):
    thumbs = os.path.join(tmpdir, 'thumbs')
    os.makedirs(thumbs)
    cache_file = os.path.join(thumbs, 'testkey.jpg')
    with open(cache_file, 'wb') as f:
        f.write(b'\xff\xd8\xff\xe0' + b'x' * 300)

    def get(url, timeout):
        raise AssertionError('should not be called')

    result = thumb_path(tmpdir, 'testkey', ['http://example.com/1.jpg'], get)
    assert result == cache_file


def test_thumb_path_cache_miss_then_fetch(tmpdir):
    calls = []

    def get(url, timeout):
        calls.append(url)
        if url == 'http://example.com/bad.jpg':
            return b'not an image'
        return b'\xff\xd8\xff\xe0' + b'x' * 300

    result = thumb_path(tmpdir, 'newkey', ['http://example.com/bad.jpg', 'http://example.com/good.jpg'], get)
    assert result is not None
    assert result.endswith('newkey.jpg')
    with open(result, 'rb') as f:
        assert f.read(4) == b'\xff\xd8\xff\xe0'
    assert calls == ['http://example.com/bad.jpg', 'http://example.com/good.jpg']


def test_thumb_path_all_fail(tmpdir):
    def get(url, timeout):
        return b'not an image'

    result = thumb_path(tmpdir, 'failkey', ['http://example.com/1.jpg', 'http://example.com/2.jpg'], get)
    assert result is None


def test_thumb_path_bad_magic_rejected(tmpdir):
    thumbs = os.path.join(tmpdir, 'thumbs')
    os.makedirs(thumbs)
    cache_file = os.path.join(thumbs, 'badkey.jpg')
    with open(cache_file, 'wb') as f:
        f.write(b'not an image at all')

    def get(url, timeout):
        return b'\xff\xd8\xff\xe0' + b'x' * 300

    result = thumb_path(tmpdir, 'badkey', ['http://example.com/good.jpg'], get)
    assert result == cache_file
    with open(result, 'rb') as f:
        assert f.read(4) == b'\xff\xd8\xff\xe0'


def test_stream_proxy_resolve_cache(tmpdir):
    resolve_count = 0

    def resolve(id):
        nonlocal resolve_count
        resolve_count += 1
        return f'http://example.com/{id}'

    proxy = StreamProxy(resolve, tmpdir)
    url1 = proxy.resolve('vid1')
    url2 = proxy.resolve('vid1')
    assert url1 == url2 == 'http://example.com/vid1'
    assert resolve_count == 1


def test_stream_proxy_respects_ttl(tmpdir):
    resolve_count = 0

    def resolve(id):
        nonlocal resolve_count
        resolve_count += 1
        return f'http://example.com/{id}'

    proxy = StreamProxy(resolve, tmpdir)
    proxy.resolve('vid1')
    cache_file = os.path.join(tmpdir, 'resolve_cache.json')
    with open(cache_file) as f:
        cache = json.load(f)
    cache['vid1']['ts'] = 0
    atomic_write_json(cache_file, cache)
    # Create new instance to reload cache from disk
    proxy2 = StreamProxy(resolve, tmpdir)
    proxy2.resolve('vid1')
    assert resolve_count == 2


def test_stream_proxy_serve_full(upstream_server, tmpdir):
    def resolve(id):
        return upstream_server

    proxy = StreamProxy(resolve, tmpdir)

    class MockHandler:
        def __init__(self):
            self.response = None
            self.headers_sent = {}
            self.body = b''
            self.headers = {}

        def send_response(self, code):
            self.response = code

        def send_header(self, k, v):
            self.headers_sent[k] = v

        def end_headers(self):
            pass

        def write(self, data):
            self.body += data

        @property
        def wfile(self):
            return self

    handler = MockHandler()
    proxy.serve(handler, 'test')
    assert handler.response == 200
    assert handler.headers_sent['Content-Type'] == 'video/mp4'
    assert len(handler.body) == 100000


def test_stream_proxy_serve_range(upstream_server, tmpdir):
    def resolve(id):
        return upstream_server

    proxy = StreamProxy(resolve, tmpdir)

    class MockHandler:
        def __init__(self):
            self.response = None
            self.headers_sent = {}
            self.body = b''
            self.headers = {'Range': 'bytes=0-999'}

        def send_response(self, code):
            self.response = code

        def send_header(self, k, v):
            self.headers_sent[k] = v

        def end_headers(self):
            pass

        def write(self, data):
            self.body += data

        @property
        def wfile(self):
            return self

    handler = MockHandler()
    proxy.serve(handler, 'test')
    assert handler.response == 206
    assert handler.headers_sent['Content-Range'] == 'bytes 0-999/100000'
    assert len(handler.body) == 1000


def test_stream_proxy_upstream_failure(tmpdir):
    def resolve(id):
        return 'http://127.0.0.1:9999/nonexistent'

    proxy = StreamProxy(resolve, tmpdir)

    class MockHandler:
        def __init__(self):
            self.response = None
            self.headers_sent = {}
            self.body = b''
            self.headers = {}

        def send_response(self, code):
            self.response = code

        def send_header(self, k, v):
            self.headers_sent[k] = v

        def end_headers(self):
            pass

        def write(self, data):
            self.body += data

        @property
        def wfile(self):
            return self

    handler = MockHandler()
    proxy.serve(handler, 'test')
    assert handler.response == 502
    assert handler.headers_sent['Content-Type'] == 'application/json'
    err = json.loads(handler.body)
    assert err['error'] == 'upstream_failed'


def test_stream_proxy_resolve_failure(tmpdir):
    def resolve(id):
        raise ValueError('bad id')

    proxy = StreamProxy(resolve, tmpdir)

    class MockHandler:
        def __init__(self):
            self.response = None
            self.headers_sent = {}
            self.body = b''
            self.headers = {}

        def send_response(self, code):
            self.response = code

        def send_header(self, k, v):
            self.headers_sent[k] = v

        def end_headers(self):
            pass

        def write(self, data):
            self.body += data

        @property
        def wfile(self):
            return self

    handler = MockHandler()
    proxy.serve(handler, 'test')
    assert handler.response == 502
    err = json.loads(handler.body)
    assert err['error'] == 'resolve_failed'


@pytest.mark.parametrize(('url', 'content_type', 'expected'), [
    ('https://example.com/list.M3U8?token=123', '', True),
    ('https://example.com/video.mpd', 'application/octet-stream', True),
    ('https://example.com/manifest', 'Application/Vnd.Apple.Mpegurl; charset=utf-8', True),
    ('https://example.com/manifest', 'application/dash+xml', True),
    ('https://example.com/video.mp4', 'video/mp4', False),
    ('https://example.com/video.webm', 'video/webm', False),
    ('https://example.com/media?name=list.m3u8', 'video/mp4', False),
])
def test_needs_transcode(url, content_type, expected):
    assert needs_transcode(url, content_type) is expected


@pytest.fixture
def fake_ffmpeg(tmp_path, monkeypatch):
    binary = tmp_path / 'fake ffmpeg'
    binary.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys, time\n"
        "args = sys.argv[1:]\n"
        "assert args[args.index('-protocol_whitelist') + 1] == 'http,https,tcp,tls,crypto'\n"
        "assert args[-3:] == ['-f', 'mp4', 'pipe:1']\n"
        "print(os.getpid(), flush=True)\n"
        "if args[args.index('-i') + 1].endswith('/stall.m3u8'):\n"
        "    time.sleep(60)\n"
    )
    binary.chmod(0o755)
    monkeypatch.setenv('MGD_TUBE_FFMPEG', str(binary))


class TranscodeHandler:
    def __init__(self, connection=None):
        self.connection = connection
        self.headers = {'Range': 'bytes=0-999'}
        self.wfile = self
        self.headers_sent = {}
        self.body = b''
        self.output_ready = threading.Event()

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.headers_sent[name] = value

    def end_headers(self):
        pass

    def write(self, data):
        self.body += data
        self.output_ready.set()


def test_stream_transcodes_manifest_content_type(tmpdir, fake_ffmpeg, monkeypatch):
    url = 'https://example.com/manifest'
    upstream = addinfourl(BytesIO(b'#EXTM3U'), {'Content-Type': 'application/vnd.apple.mpegurl'}, url, 200)
    monkeypatch.setattr('urllib.request.urlopen', lambda req, timeout: upstream)
    proxy = StreamProxy(lambda _: url, tmpdir)
    handler = TranscodeHandler()
    proxy.serve(handler, 'mime')
    assert handler.status == 200
    assert handler.headers_sent == {'Content-Type': 'video/mp4', 'Connection': 'close'}
    assert handler.close_connection
    assert int(handler.body) > 0


def test_stream_transcode_cap_and_disconnect(tmpdir, fake_ffmpeg):
    proxy = StreamProxy(lambda _: 'https://example.com/stall.m3u8', tmpdir)
    with ThreadPoolExecutor(max_workers=2) as workers, ExitStack() as sockets:
        active = []
        for index in range(2):
            connection, client = socket.socketpair()
            sockets.enter_context(connection)
            sockets.enter_context(client)
            handler = TranscodeHandler(connection)
            future = workers.submit(proxy.serve, handler, str(index))
            assert handler.output_ready.wait(5)
            assert handler.status == 200
            active.append((client, future, int(handler.body)))

        rejected = TranscodeHandler()
        proxy.serve(rejected, 'third')
        assert rejected.status == 503
        assert rejected.headers_sent['Content-Type'] == 'application/json'
        assert json.loads(rejected.body) == {'error': 'transcode_busy'}

        for client, future, pid in active:
            client.close()
            future.result(timeout=5)
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)

    proxy = StreamProxy(lambda _: 'https://example.com/finished.mpd', tmpdir)
    handler = TranscodeHandler()
    proxy.serve(handler, 'after-disconnect')
    assert handler.status == 200


def test_stream_transcode_rejects_non_http_input(tmpdir, fake_ffmpeg):
    proxy = StreamProxy(lambda _: 'file:///tmp/video.m3u8', tmpdir)
    handler = TranscodeHandler()
    proxy.serve(handler, 'file')
    assert handler.status == 502
    assert json.loads(handler.body) == {'error': 'invalid_transcode_url'}


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
