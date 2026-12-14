"""Real App wiring (no fakes): handlers must receive the modules/classes they call."""
import tempfile
from pathlib import Path

import mgd_tube as T
import mgd_tube_get as G


def test_real_app_recs_and_rec_module():
    with tempfile.TemporaryDirectory() as d:
        app = T.App(Path(d), "/bin/false", "/bin/false")
        assert hasattr(app.rec, "recommend") and hasattr(app.rec, "load_profile")
        h = G.GetHandler(app.store, app.sources, app.rec, app.ranker, app.media, app.vlc)
        status, _, body = h._recs({"n": ["3"]})
        assert status == 200 and "items" in body


def test_registry_media_resolves_for_stream_and_vlc(tmp_path, monkeypatch):
    app = T.App(tmp_path, "/configured/yt-dlp", "/bin/false")
    vid = "dailymotion:x1"
    source_url = "https://www.dailymotion.com/video/x1"
    direct_url = "https://cdn.example.com/video.mp4"
    app.items.put_many([{"id": vid, "url": source_url}])
    calls = []

    def run(args, timeout):
        calls.append(args)
        return direct_url + "\n"

    monkeypatch.setattr(app.sources, "run", run)
    handler = object.__new__(T.EntityTubeHandler)
    handler.app = app
    handler.path = "/tube/stream?id=dailymotion%3Ax1"
    handler.command = "GET"
    handler.headers = {}
    streamed = []
    monkeypatch.setattr(app.media, "serve", lambda request, id: streamed.append((request, id)))
    handler._route()
    assert streamed == [(handler, vid)]
    assert app.media.resolve(vid) == direct_url
    monkeypatch.setattr(app.vlc, "play", lambda url, fullscreen: {"url": url})
    assert T.handle_post(app, "/tube/vlc/play", {"id": vid}) == (
        200, {"ok": True, "url": direct_url},
    )
    assert calls == [
        ["/configured/yt-dlp", "-g", "-f", "best[ext=mp4][height<=720]/best", source_url],
    ] * 2


def test_resolve_media_retries_after_failure(tmp_path, monkeypatch):
    app = T.App(tmp_path, "/configured/yt-dlp", "/bin/false")
    responses = iter(["", "https://cdn.example.com/video.mp4\n"])
    monkeypatch.setattr(app.sources, "run", lambda args, timeout: next(responses))
    assert app.media.resolve("youtube:dQw4w9WgXcQ") is None
    assert app.media.resolve("youtube:dQw4w9WgXcQ") == "https://cdn.example.com/video.mp4"
