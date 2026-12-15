import json
import mgd_tube_host as h


def test_bookmark_and_start(tmp_path):
    b = tmp_path / "Bookmarks"
    b.write_text(json.dumps({"checksum": "x", "roots": {"bookmark_bar": {"children": []}}}))
    assert h._ensure_bookmark(b) is True
    assert h._ensure_bookmark(b) is False  # idempotent
    d = json.loads(b.read_text())
    assert d["roots"]["bookmark_bar"]["children"][0]["url"] == h.URL and "checksum" not in d
    p = tmp_path / "Preferences"
    p.write_text(json.dumps({"protection": {"macs": 1}}))
    assert h._set_start(p) is True and h._set_start(p) is False
    assert json.loads(p.read_text())["session"]["startup_urls"] == [h.URL]


def test_page_has_app_and_banner():
    html = h.page().decode()
    assert "EntityTube.init" in html and "start page" in html
