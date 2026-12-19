#!/usr/bin/env python3
"""Tests for mgd_tube_get.py with fake app objects."""
import json
import tempfile
import time
from pathlib import Path

import pytest

from mgd_tube_get import handle_get
from mgd_tube_store import Store
from mgd_tube_sources import Sources
from mgd_tube_rec import load_profile, save_profile, _empty_profile
from mgd_tube_nn import Ranker
from mgd_tube_media import StreamProxy, atomic_write_json


class FakeVLC:
    def __init__(self):
        self.play_called = False
        self.ctl_called = False

    def play(self, url, fullscreen=False):
        self.play_called = True
        return {"pid": 12345, "url": url, "fullscreen": fullscreen}

    def ctl(self, cmd):
        self.ctl_called = True
        return {"ok": True, "cmd": cmd}

    def status(self):
        return {"playing": self.play_called}


class FakeSources:
    def __init__(self, dir_path):
        self.dir = Path(dir_path)
        self._health = {}
        self._user_sources = []

    def search_all(self, q, langs=(), timeout=4.0, only=None):
        return [
            {
                "id": f"youtube:abc123",
                "source": "youtube",
                "title": f"Result for {q}",
                "channel": "TestChannel",
                "duration": 300,
                "thumb": f"https://i.ytimg.com/vi/abc123/mqdefault.jpg",
                "lang": "en",
                "tags": [],
                "kind": "video",
                "url": "https://youtube.com/watch?v=abc123",
            }
        ]

    def home_seed(self, langs=()):
        return [
            {
                "id": f"youtube:home{i}",
                "source": "youtube",
                "title": f"Home Video {i}",
                "channel": "HomeChannel",
                "duration": 600,
                "thumb": f"https://i.ytimg.com/vi/home{i}/mqdefault.jpg",
                "lang": "en",
                "tags": [],
                "kind": "video",
                "url": f"https://youtube.com/watch?v=home{i}",
            }
            for i in range(5)
        ]

    def item_for_url(self, url):
        vid = "abc123"
        if "abc123" in url or "test" in url:
            return {
                "id": f"youtube:{vid}",
                "source": "youtube",
                "title": "Test Video",
                "channel": "TestChannel",
                "duration": 300,
                "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                "lang": "en",
                "tags": [],
                "kind": "video",
                "url": url,
            }
        return None

    def list_sources(self):
        return [dict(s) for s in self._user_sources]

    def add_source(self, type, name, url):
        src = {"type": type, "name": name, "url": url, "enabled": True}
        self._user_sources.append(src)
        return src

    def http_get(self, url, timeout=10.0, proxy=None):
        if "mqdefault.jpg" in url or "hqdefault.jpg" in url:
            return b"\xff\xd8\xff" + b"x" * 500
        return b"{}"

    def run(self, args, timeout=30.0):
        return '{"entries": [{"id": "abc123", "title": "Test", "uploader": "TestCh", "duration": 300}]}'


class FakeMedia:
    def __init__(self):
        self._resolve_called = False

    def resolve(self, vid):
        self._resolve_called = True
        return f"https://example.com/video/{vid}.mp4"


class FakeRanker:
    def __init__(self):
        self.samples = 42

    def status(self):
        return {"samples": self.samples, "ndcg": 0.75, "baseline_ndcg": 0.65, "blend": 0.5, "version": 1}

    def score(self, query, items, ctx):
        return [0.8, 0.6, 0.4][:len(items)]


class FakeRec:
    @staticmethod
    def load_profile(dir_path):
        path = Path(dir_path) / "profile.json"
        if path.exists():
            with open(path) as f:
                return json.load(f)
        return _empty_profile()

    @staticmethod
    def recommend(p, candidates, n=24, langs=(), now=None, explore=0.15, nn=None):
        results = []
        for i, c in enumerate(candidates[:n]):
            results.append({"id": c["id"], "score": 0.9 - i * 0.1, "why": "test reason"})
        return results


class FakeApp:
    def __init__(self, tmpdir):
        self.store = Store(tmpdir)
        self.sources = FakeSources(tmpdir)
        self.rec = FakeRec()
        self.ranker = FakeRanker()
        self.media = FakeMedia()
        self.vlc = FakeVLC()


@pytest.fixture
def app():
    with tempfile.TemporaryDirectory() as td:
        yield FakeApp(td)


def test_health(app):
    status, ctype, body = handle_get(app, "/tube/health", "")
    assert status == 200
    assert ctype == "application/json"
    assert body["ok"] is True
    assert "vlc" in body
    assert "ytdlp" in body


def test_search(app):
    status, ctype, body = handle_get(app, "/tube/search", "q=test")
    assert status == 200
    assert "items" in body
    assert len(body["items"]) > 0


def test_search_missing_q(app):
    status, ctype, body = handle_get(app, "/tube/search", "")
    assert status == 400
    assert body["error"] == "q required"


def test_home(app):
    status, ctype, body = handle_get(app, "/tube/home", "")
    assert status == 200
    assert "items" in body
    assert len(body["items"]) > 0


def test_video(app):
    status, ctype, body = handle_get(app, "/tube/video", "id=abc123")
    assert status == 200
    assert "video" in body
    assert "related" in body
    assert body["video"]["id"] == "youtube:abc123"


def test_video_missing_id(app):
    status, ctype, body = handle_get(app, "/tube/video", "")
    assert status == 400
    assert body["error"] == "id required"


def test_video_invalid_id(app):
    status, ctype, body = handle_get(app, "/tube/video", "id=!")
    assert status == 400


def test_video_not_found(app):
    status, ctype, body = handle_get(app, "/tube/video", "id=notfound")
    assert status == 404


def test_thumb(app):
    status, ctype, body = handle_get(app, "/tube/thumb", "id=dQw4w9WgXcQ")
    assert status == 200
    assert ctype == "image/jpeg"
    assert isinstance(body, bytes)
    assert len(body) > 0


def test_thumb_missing_id(app):
    status, ctype, body = handle_get(app, "/tube/thumb", "")
    assert status == 400


def test_stream(app):
    status, ctype, body = handle_get(app, "/tube/stream", "id=abc123")
    assert status == 200
    assert "url" in body
    assert "example.com" in body["url"]


def test_stream_missing_id(app):
    status, ctype, body = handle_get(app, "/tube/stream", "")
    assert status == 400


def test_channel_by_id(app):
    status, ctype, body = handle_get(app, "/tube/channel", "id=UC123")
    assert status == 200
    assert "items" in body


def test_channel_by_query(app):
    status, ctype, body = handle_get(app, "/tube/channel", "q=tech")
    assert status == 200
    assert "items" in body


def test_channel_missing(app):
    status, ctype, body = handle_get(app, "/tube/channel", "")
    assert status == 400


def test_channels(app):
    app.store.subscribe("UC123", "Test Channel")
    status, ctype, body = handle_get(app, "/tube/channels", "")
    assert status == 200
    assert "channels" in body
    assert any(c["channel_id"] == "UC123" for c in body["channels"])


def test_playlists(app):
    app.store.create_playlist("Test Playlist")
    status, ctype, body = handle_get(app, "/tube/playlists", "")
    assert status == 200
    assert "playlists" in body
    assert any(p["name"] == "Test Playlist" for p in body["playlists"])


def test_history(app):
    app.store.add_history({
        "id": "youtube:abc123",
        "title": "Hist Video",
        "channel": "HistChannel",
        "duration": 300,
        "thumb": "thumb.jpg",
        "source": "youtube",
        "url": "https://youtube.com/watch?v=abc123",
    })
    status, ctype, body = handle_get(app, "/tube/history", "")
    assert status == 200
    assert "items" in body
    assert len(body["items"]) == 1


def test_subs(app):
    app.store.subscribe("UC123", "Sub Channel")
    status, ctype, body = handle_get(app, "/tube/subs", "")
    assert status == 200
    assert "subscriptions" in body
    assert len(body["subscriptions"]) == 1


def test_settings(app):
    status, ctype, body = handle_get(app, "/tube/settings", "")
    assert status == 200
    assert "langs" in body
    assert "ui_lang" in body


def test_langs(app):
    status, ctype, body = handle_get(app, "/tube/langs", "")
    assert status == 200
    assert "languages" in body
    assert len(body["languages"]) > 10
    assert any(l["code"] == "en" for l in body["languages"])
    assert any(l["code"] == "de" for l in body["languages"])


def test_sources(app):
    app.sources.add_source("template", "TestSrc", "https://example.com/search?q={q}")
    status, ctype, body = handle_get(app, "/tube/sources", "")
    assert status == 200
    assert "sources" in body
    assert len(body["sources"]) == 1
    assert "health" in body["sources"][0]


def test_recs(app):
    status, ctype, body = handle_get(app, "/tube/recs", "n=5")
    assert status == 200
    assert "items" in body
    assert len(body["items"]) <= 5


def test_taste_status(app):
    status, ctype, body = handle_get(app, "/tube/taste/status", "")
    assert status == 200
    assert "top_interests" in body
    assert "preferred_langs" in body
    assert "learning" in body


def test_nn_status(app):
    status, ctype, body = handle_get(app, "/tube/nn/status", "")
    assert status == 200
    assert "samples" in body
    assert "blend" in body


def test_404(app):
    status, ctype, body = handle_get(app, "/tube/unknown", "")
    assert status == 404
    assert body["error"] == "not found"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

def test_search_registers_video_for_details_and_related(app, monkeypatch):
    from mgd_tube_items import ItemRegistry

    app.items = ItemRegistry(app.store.dir)
    video = {"id": "dailymotion:x1", "title": "Test", "url": "https://www.dailymotion.com/video/x1"}
    related = {"id": "bilibili:219190097", "title": "Related"}
    monkeypatch.setattr(app.sources, "search_all", lambda query, **kwargs: [video, related])
    assert handle_get(app, "/tube/search", "q=test")[0] == 200
    assert app.items.get(video["id"]) == video

    urls = []
    monkeypatch.setattr(app.sources, "item_for_url", lambda url: urls.append(url))
    status, _, body = handle_get(app, "/tube/video", "id=dailymotion:x1")
    assert status == 200
    assert urls == [video["url"]]
    assert body == {"video": video, "related": [related]}


@pytest.mark.parametrize("address, expected_status", [("93.184.216.34", 200), ("127.0.0.1", 404), ("192.168.1.1", 404), ("169.254.169.254", 404)])
def test_registry_thumb(app, monkeypatch, address, expected_status):
    from mgd_tube_items import ItemRegistry

    app.items = ItemRegistry(app.store.dir)
    thumb = f"http://{address}/thumbnail.jpg"
    app.items.put_many([{"id": "dailymotion:x1", "thumb": thumb}])
    fetched = []
    image = b"\xff\xd8\xff" + b"x" * 500

    def http_get(url, timeout):
        fetched.append(url)
        return image

    monkeypatch.setattr(app.sources, "http_get", http_get)
    status, _, body = handle_get(app, "/tube/thumb", "id=dailymotion:x1")
    assert status == expected_status
    if status == 200:
        assert fetched == [thumb]
        assert body == image
        assert (Path(app.store.dir) / "thumbs" / "dailymotion_x1.jpg").read_bytes() == image
    else:
        assert fetched == []
