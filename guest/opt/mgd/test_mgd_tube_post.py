#!/usr/bin/env python3
"""Tests for mgd_tube_post.py"""
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import pytest

import mgd_tube_store
import mgd_tube_post
import mgd_tube_vlc
import mgd_tube_sources
import mgd_tube_rec
import mgd_tube_nn


class FakeVlc:
    def __init__(self):
        self.play_called = False
        self.ctl_called = False
        self.last_url = None
        self.last_cmd = None

    def play(self, url: str, fullscreen: bool = False, extra_args=None):
        self.play_called = True
        self.last_url = url
        return {"pid": 12345, "port": 54321}

    def ctl(self, cmd: str):
        self.ctl_called = True
        self.last_cmd = cmd
        return "OK"

    def status(self):
        return {"playing": False, "pid": None, "url": None, "port": None}


class FakeSources:
    def __init__(self):
        self.sources = []
        self.enabled_map = {}

    def list_sources(self):
        return [dict(s) for s in self.sources]

    def add_source(self, type: str, name: str, url: str):
        src = {"type": type, "name": name, "url": url, "enabled": True}
        self.sources.append(src)
        self.enabled_map[name] = True
        return src

    def remove_source(self, name: str):
        for i, s in enumerate(self.sources):
            if s["name"] == name:
                self.sources.pop(i)
                self.enabled_map.pop(name, None)
                return True
        return False

    def set_enabled(self, name: str, enabled: bool):
        for s in self.sources:
            if s["name"] == name:
                s["enabled"] = enabled
                self.enabled_map[name] = enabled
                return True
        return False


class FakeRec:
    def __init__(self, dir):
        self.dir = dir

    def load_profile(self, dir):
        return mgd_tube_rec.load_profile(dir)

    def save_profile(self, dir, p):
        mgd_tube_rec.save_profile(dir, p)

    def record_event(self, p, event):
        mgd_tube_rec.record_event(p, event)

    def reset(self, p):
        mgd_tube_rec.reset(p)


class FakeRanker:
    def __init__(self, dir):
        self.learn_called = False
        self.reset_called = False
        self.train_called = False

    def learn(self, slate, rewards, replay=True):
        self.learn_called = True

    def reset(self):
        self.reset_called = True

    def train(self, epochs=1):
        self.train_called = True


class FakeApp:
    def __init__(self, tmpdir: Path):
        self.dir = tmpdir
        self.store = mgd_tube_store.Store(tmpdir)
        self.vlc = FakeVlc()
        self.sources = FakeSources()
        self.rec = FakeRec(tmpdir)
        self.ranker = FakeRanker(tmpdir)
        self._events_logged = []
        self._settings_data = {
            "langs": [],
            "ui_lang": "en",
            "onion_enabled": False,
            "learning": True,
        }

        def resolve_url(vid):
            return f"https://youtube.com/watch?v={vid}"

        def settings_fn():
            return self._settings_data

        def log_event(event):
            self._events_logged.append(event)

        self._post_handler = mgd_tube_post.PostHandler(
            self.store,
            self.vlc,
            self.sources,
            self.rec,
            self.ranker,
            resolve_url,
            settings_fn,
            log_event,
        )


def test_subscribe():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/subscribe", {"channel_id": "UC123", "name": "Test Channel"})
        assert status == 200
        assert resp["ok"] is True
        subs = app.store.subs()
        assert len(subs) == 1
        assert subs[0]["channel_id"] == "UC123"


def test_unsubscribe():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        app.store.subscribe("UC123", "Test")
        status, resp = app._post_handler.handle_post(app, "/tube/unsubscribe", {"channel_id": "UC123"})
        assert status == 200
        subs = app.store.subs()
        assert len(subs) == 0


def test_vlc_play():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/play", {"id": "abc123", "fullscreen": True})
        assert status == 200
        assert app.vlc.play_called
        assert app.vlc.last_url == "https://youtube.com/watch?v=abc123"
        assert resp["pid"] == 12345


def test_vlc_play_with_url():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/play", {"url": "https://example.com/video.mp4"})
        assert status == 200
        assert app.vlc.last_url == "https://example.com/video.mp4"


def test_vlc_play_missing():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/play", {})
        assert status == 400


def test_vlc_ctl():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/ctl", {"cmd": "pause"})
        assert status == 200
        assert app.vlc.ctl_called
        assert app.vlc.last_cmd == "pause"


def test_vlc_ctl_seek():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/ctl", {"cmd": "seek 30.5"})
        assert status == 200
        assert app.vlc.last_cmd == "seek 30.5"


def test_vlc_ctl_volume():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/ctl", {"cmd": "volume 200"})
        assert status == 200
        assert app.vlc.last_cmd == "volume 200"


def test_vlc_ctl_invalid():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/ctl", {"cmd": "invalid"})
        assert status == 400


def test_playlists_create():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/playlists", {"name": "My Playlist"})
        assert status == 200
        pl = resp["playlist"]
        assert pl["name"] == "My Playlist"
        pls = app.store.list_playlists()
        assert len(pls) == 3  # watch_later, liked, new one


def test_playlists_rename():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        pl = app.store.create_playlist("Old Name")
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/rename", {"pid": pl["id"], "name": "New Name"})
        assert status == 200
        pls = app.store.list_playlists()
        found = [p for p in pls if p["id"] == pl["id"]][0]
        assert found["name"] == "New Name"


def test_playlists_rename_builtin_fail():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/rename", {"pid": "watch_later", "name": "New"})
        assert status == 404


def test_playlists_add():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        pl = app.store.create_playlist("Test")
        video = {"id": "vid123", "title": "Title", "channel": "Ch", "duration": 100, "thumb": "t.jpg", "source": "youtube", "url": "u"}
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/add", {"pid": pl["id"], "video": video})
        assert status == 200
        pls = app.store.list_playlists()
        found = [p for p in pls if p["id"] == pl["id"]][0]
        assert len(found["items"]) == 1
        assert found["items"][0]["id"] == "vid123"


def test_playlists_remove():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        pl = app.store.create_playlist("Test")
        video = {"id": "vid123", "title": "Title", "channel": "Ch", "duration": 100, "thumb": "t.jpg", "source": "youtube", "url": "u"}
        app.store.add_to_playlist(pl["id"], video)
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/remove", {"pid": pl["id"], "id": "vid123"})
        assert status == 200
        pls = app.store.list_playlists()
        found = [p for p in pls if p["id"] == pl["id"]][0]
        assert len(found["items"]) == 0


def test_playlists_delete():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        pl = app.store.create_playlist("Test")
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/delete", {"pid": pl["id"]})
        assert status == 200
        pls = app.store.list_playlists()
        assert not any(p["id"] == pl["id"] for p in pls)


def test_playlists_delete_builtin_fail():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/playlists/delete", {"pid": "watch_later"})
        assert status == 404


def test_history_add():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        video = {"id": "hist001", "title": "Title", "channel": "Ch", "duration": 100, "thumb": "t.jpg", "source": "youtube", "url": "u"}
        status, resp = app._post_handler.handle_post(app, "/tube/history", {"video": video})
        assert status == 200
        hist = app.store.history()
        assert len(hist) == 1
        assert hist[0]["id"] == "hist001"


def test_history_dedupe():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        video = {"id": "hist001", "title": "Title", "channel": "Ch", "duration": 100, "thumb": "t.jpg", "source": "youtube", "url": "u"}
        app._post_handler.handle_post(app, "/tube/history", {"video": video})
        video2 = {**video, "title": "New Title"}
        app._post_handler.handle_post(app, "/tube/history", {"video": video2})
        hist = app.store.history()
        assert len(hist) == 1
        assert hist[0]["title"] == "New Title"


def test_history_clear():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        video = {"id": "h1", "title": "Title", "channel": "Ch", "duration": 100, "thumb": "t.jpg", "source": "youtube", "url": "u"}
        app._post_handler.handle_post(app, "/tube/history", {"video": video})
        status, resp = app._post_handler.handle_post(app, "/tube/history/clear", {})
        assert status == 200
        hist = app.store.history()
        assert len(hist) == 0


def test_event_recording():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/event", {
            "type": "finish",
            "id": "vid123",
            "title": "Test Video",
            "channel": "Test Channel",
            "source": "youtube",
        })
        assert status == 200
        assert len(app._events_logged) == 1
        assert app._events_logged[0]["type"] == "finish"


def test_like():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/like", {"id": "vid123"})
        assert status == 200
        assert len(app._events_logged) == 1
        assert app._events_logged[0]["type"] == "like"


def test_settings_set_langs():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"langs": ["en", "de", "fr"]})
        assert status == 200
        assert app._settings_data["langs"] == ["en", "de", "fr"]


def test_settings_set_ui_lang():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"ui_lang": "de"})
        assert status == 200
        assert app._settings_data["ui_lang"] == "de"


def test_settings_set_onion():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"onion_enabled": True})
        assert status == 200
        assert app._settings_data["onion_enabled"] is True


def test_settings_set_learning():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"learning": False})
        assert status == 200
        assert app._settings_data["learning"] is False


def test_settings_invalid_lang():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"langs": "not_a_list"})
        assert status == 400


def test_settings_too_many_langs():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/settings", {"langs": [f"l{i}" for i in range(15)]})
        assert status == 400


def test_sources_add():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/sources/add", {"type": "m3u", "name": "My M3U", "url": "http://example.com/list.m3u"})
        assert status == 200
        srcs = app.sources.list_sources()
        assert len(srcs) == 1
        assert srcs[0]["name"] == "My M3U"


def test_sources_remove():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        app.sources.add_source("m3u", "Test", "http://x")
        status, resp = app._post_handler.handle_post(app, "/tube/sources/remove", {"name": "Test"})
        assert status == 200
        srcs = app.sources.list_sources()
        assert len(srcs) == 0


def test_sources_enable():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        app.sources.add_source("m3u", "Test", "http://x")
        status, resp = app._post_handler.handle_post(app, "/tube/sources/enable", {"name": "Test", "enabled": False})
        assert status == 200
        srcs = app.sources.list_sources()
        assert srcs[0]["enabled"] is False


def test_profile_reset():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        app._post_handler.handle_post(app, "/tube/event", {"type": "finish", "id": "v1", "title": "t", "channel": "c", "source": "youtube"})
        status, resp = app._post_handler.handle_post(app, "/tube/profile/reset", {})
        assert status == 200
        p = app.rec.load_profile(app.dir)
        assert p["events_count"] == 0


def test_profile_pause():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/profile/pause", {})
        assert status == 200
        assert app._settings_data["learning"] is False


def test_nn_reset():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/nn/reset", {})
        assert status == 200
        assert app.ranker.reset_called


def test_nn_train():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/nn/train", {"epochs": 3})
        assert status == 200
        assert app.ranker.train_called


def test_nn_train_invalid_epochs():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/nn/train", {"epochs": 20})
        assert status == 400


def test_invalid_video_id():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/vlc/play", {"id": "bad/id"})
        assert status == 400


def test_unknown_route():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = app._post_handler.handle_post(app, "/tube/unknown", {})
        assert status == 404


def test_handle_post_function():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        status, resp = mgd_tube_post.handle_post(app, "/tube/subscribe", {"channel_id": "UC123", "name": "Test"})
        assert status == 200
        assert resp["ok"]


def test_handle_post_no_handler():
    with tempfile.TemporaryDirectory() as td:
        app = FakeApp(Path(td))
        delattr(app, "_post_handler")
        status, resp = mgd_tube_post.handle_post(app, "/tube/subscribe", {})
        assert status == 500


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_multi_platform_posts_register_videos(tmp_path):
    from mgd_tube_items import ItemRegistry

    app = FakeApp(tmp_path)
    app._post_handler.items = ItemRegistry(tmp_path)
    playlist = app.store.create_playlist("Test")
    video = {
        "id": "dailymotion:x1", "title": "Title", "channel": "Channel", "duration": 100,
        "thumb": "", "source": "dailymotion", "url": "https://www.dailymotion.com/video/x1",
    }
    status, _ = app._post_handler.handle_post(
        app, "/tube/playlists/add", {"pid": playlist["id"], "video": video},
    )
    assert status == 200
    assert app._post_handler.items.get(video["id"]) == video
    updated = {**video, "title": "Updated"}
    status, _ = app._post_handler.handle_post(app, "/tube/history", {"video": updated})
    assert status == 200
    assert app._post_handler.items.get(video["id"]) == updated


def test_vlc_prefers_explicit_url_when_id_is_present(tmp_path):
    app = FakeApp(tmp_path)
    url = "https://example.com/video.mp4"
    status, _ = app._post_handler.handle_post(
        app, "/tube/vlc/play", {"id": "dailymotion:x1", "url": url},
    )
    assert status == 200
    assert app.vlc.last_url == url
