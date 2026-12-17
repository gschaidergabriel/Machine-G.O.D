"""Contract tests for mgd_video (stdlib only)."""
import os
import tempfile
import time

import mgd_video as V


def test_add_requires_http():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        try:
            V.add("ftp://example.com/video")
            assert False, "should raise"
        except ValueError:
            pass
        try:
            V.add("file:///tmp/x")
            assert False, "should raise"
        except ValueError:
            pass
        V.add("http://example.com/v1")
        V.add("https://example.com/v2")


def test_add_returns_entry_with_id_ts_url_title_vid():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        e = V.add("https://youtube.com/watch?v=abc123def45", "Test Title")
        import hashlib; assert e["id"] == hashlib.sha1(e["url"].encode()).hexdigest()[:10]  # sha1[:10] of the URL
        assert isinstance(e["ts"], float)
        assert e["url"] == "https://youtube.com/watch?v=abc123def45"
        assert e["title"] == "Test Title"
        assert e["vid"] == "abc123def45"


def test_add_dedupe_by_url_refreshes_ts():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        e1 = V.add("https://example.com/v1", "First")
        time.sleep(0.01)
        e2 = V.add("https://example.com/v1", "Second")
        assert e1["id"] == e2["id"]
        assert e2["ts"] > e1["ts"]
        assert e2["title"] == "Second"
        assert len(V.list_video()) == 1


def test_add_caps_at_200():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        for i in range(210):
            V.add(f"https://example.com/v{i}")
        entries = V.list_video()
        assert len(entries) == 200
        assert entries[0]["url"] == "https://example.com/v10"


def test_list_video_newest_last():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        V.add("https://example.com/v1")
        time.sleep(0.01)
        V.add("https://example.com/v2")
        time.sleep(0.01)
        V.add("https://example.com/v3")
        entries = V.list_video()
        assert [e["url"] for e in entries] == [
            "https://example.com/v1",
            "https://example.com/v2",
            "https://example.com/v3",
        ]


def test_list_video_after_ts_filters():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        V.add("https://example.com/v1")
        time.sleep(0.01)
        ts = time.time()
        time.sleep(0.01)
        V.add("https://example.com/v2")
        entries = V.list_video(after_ts=ts)
        assert len(entries) == 1
        assert entries[0]["url"] == "https://example.com/v2"


def test_clear_returns_count_and_empties():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        V.add("https://example.com/v1")
        V.add("https://example.com/v2")
        n = V.clear()
        assert n == 2
        assert V.list_video() == []


def test_handle_get_videos():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        V.add("https://example.com/v1", "Title 1")
        status, obj = V.handle("GET", "/api/video", {}, lambda: b"")
        assert status == 200
        assert len(obj["videos"]) == 1
        assert obj["videos"][0]["title"] == "Title 1"


def test_handle_post_add():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        body = b'{"url": "https://example.com/new", "title": "New"}'
        status, obj = V.handle("POST", "/api/video/add", {}, lambda: body)
        assert status == 200
        assert obj["url"] == "https://example.com/new"
        assert obj["title"] == "New"
        assert len(V.list_video()) == 1


def test_handle_post_add_missing_url():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        body = b'{"title": "No URL"}'
        status, obj = V.handle("POST", "/api/video/add", {}, lambda: body)
        assert status == 400
        assert "error" in obj


def test_handle_post_add_invalid_url():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        body = b'{"url": "ftp://bad.com"}'
        status, obj = V.handle("POST", "/api/video/add", {}, lambda: body)
        assert status == 400
        assert "error" in obj


def test_handle_post_clear():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        V.add("https://example.com/v1")
        V.add("https://example.com/v2")
        status, obj = V.handle("POST", "/api/video/clear", {}, lambda: b"")
        assert status == 200
        assert obj["cleared"] == 2
        assert V.list_video() == []


def test_handle_returns_none_for_other_paths():
    with tempfile.TemporaryDirectory() as d:
        os.environ["MGD_VIDEO_DIR"] = d
        assert V.handle("GET", "/api/other", {}, lambda: b"") is None
        assert V.handle("GET", "/api/other", {}, lambda: b"") is None
