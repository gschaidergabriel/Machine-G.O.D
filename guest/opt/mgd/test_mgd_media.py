import os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import mgd_media as m

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32

def _iso(tmp):
    m.INBOX_DIR = tmp; m.INDEX_FILE = os.path.join(tmp, "index.jsonl"); m._WATCHED_CACHE_FILE = os.path.join(tmp, ".watched.json")

def test_add_list_delete():
    with tempfile.TemporaryDirectory() as t:
        _iso(t)
        e = m.add(PNG, name="a.png", title="A")
        assert any(x["id"] == e["id"] for x in m.list_media())
        assert m.delete_media(e["id"]) and not m.list_media()

def test_path_traversal_rejected():
    with tempfile.TemporaryDirectory() as t:
        _iso(t)
        st, _, _ = m.handle("GET", "/api/media/file?path=/etc/passwd", {}, lambda: b"")
        assert st in (403, 404)
        st, _, _ = m.handle("GET", "/api/media/..%2f..%2fetc%2fpasswd", {}, lambda: b"")
        assert st in (400, 404)


def test_mp4_accepted_only_with_ftyp(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "INBOX_DIR", str(tmp_path)); monkeypatch.setattr(m, "INDEX_FILE", str(tmp_path / "index.jsonl"))
    monkeypatch.setattr(m, "_WATCHED_CACHE_FILE", str(tmp_path / ".w.json"))
    e = m.add(b"\0\0\0\x18ftypisom" + b"\0" * 64, "v.mp4", "clip")
    assert e["mime"] == "video/mp4"
    import pytest
    with pytest.raises(ValueError):
        m.add(b"not a movie at all" * 5, "v.mp4")
