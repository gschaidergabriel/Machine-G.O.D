"""Machine God's Chrome starts with a blue frame (profile prefs written before launch), the owner's Chrome is never touched."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_chrome


def test_theme_is_blue_and_keeps_other_prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(mgd_chrome, "PROFILE", str(tmp_path))
    (tmp_path / "Default").mkdir()
    f = tmp_path / "Default" / "Preferences"
    f.write_text(json.dumps({"profile": {"name": "x"}, "extensions": {"theme": {"system_theme": 1, "id": "abc"}}}))
    mgd_chrome.apply_theme()
    d = json.loads(f.read_text())
    argb = d["browser"]["theme"]["user_color2"] & 0xFFFFFFFF
    r, g, b = (argb >> 16) & 255, (argb >> 8) & 255, argb & 255
    assert b > 150 and b > r + 80 and b > g + 40          # clearly blue (the icon's #1c63b7)
    assert d["extensions"]["theme"]["system_theme"] == 0 and "id" not in d["extensions"]["theme"]   # GTK/theme ext would hide the colour
    assert d["profile"]["name"] == "x"                     # nothing else lost


def test_theme_on_a_fresh_profile_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(mgd_chrome, "PROFILE", str(tmp_path / "new"))
    mgd_chrome.apply_theme()
    assert json.load(open(tmp_path / "new" / "Default" / "Preferences"))["browser"]["theme"]["color_scheme2"] == 1          # light, like the light-blue icon
    monkeypatch.setattr(mgd_chrome, "PROFILE", "/proc/no-such/dir")
    mgd_chrome.apply_theme()                               # unwritable: silently skipped


def test_profile_is_machine_gods_own_never_the_owners():
    assert mgd_chrome.PROFILE.endswith("chrome-agent") and "google-chrome" not in mgd_chrome.PROFILE


def test_gradient_theme_like_the_icon_is_shipped_and_loaded_on_every_start(monkeypatch):
    m = json.load(open(os.path.join(mgd_chrome.THEME_DIR, "manifest.json")))
    imgs = m["theme"]["images"]
    for k in ("theme_frame", "theme_toolbar"):
        assert os.path.getsize(os.path.join(mgd_chrome.THEME_DIR, imgs[k])) > 0
    fr, tb = m["theme"]["colors"]["frame"], m["theme"]["colors"]["toolbar"]
    assert fr[2] > fr[0] + 80 and tb[2] > 240 and tb[0] > 200          # blue frame, light-blue toolbar
    paths = []

    class FakeWS:
        def __init__(self, *a, **k):
            self.s = type("S", (), {"close": lambda self: None})()
        def call(self, m, p):
            paths.append(p["path"])
            return {"id": "x"}
    monkeypatch.setattr(mgd_chrome, "WS", FakeWS)
    monkeypatch.setattr(mgd_chrome, "http", lambda *a, **k: {"webSocketDebuggerUrl": "ws://x"})
    r = mgd_chrome.load_extension()
    assert mgd_chrome.THEME_DIR in paths and mgd_chrome.EXT_DIR in paths and r["theme"] == "x"


def test_start_page_home_button_and_new_tab_are_omnisearchy(tmp_path, monkeypatch):
    monkeypatch.setattr(mgd_chrome, "PROFILE", str(tmp_path))
    mgd_chrome.apply_theme()
    d = json.load(open(tmp_path / "Default" / "Preferences"))
    assert d["homepage"] == mgd_chrome.HOME_URL == "http://127.0.0.1:8873/" and d["homepage_is_newtabpage"] is False and d["browser"]["show_home_button"]
    ext = os.path.join(os.path.dirname(mgd_chrome.__file__), "ext")
    assert json.load(open(os.path.join(ext, "manifest.json")))["chrome_url_overrides"]["newtab"] == "newtab.html"
    assert mgd_chrome.HOME_URL in open(os.path.join(ext, "newtab.js")).read()
