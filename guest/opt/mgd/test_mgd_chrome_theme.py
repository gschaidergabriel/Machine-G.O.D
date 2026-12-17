"""Machine God's Chrome starts with a blue frame (profile prefs written by prepare_profile before launch); nothing else in the prefs is lost."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_chrome


def test_theme_is_blue_and_keeps_other_prefs(tmp_path):
    (tmp_path / "Default").mkdir()
    f = tmp_path / "Default" / "Preferences"
    f.write_text(json.dumps({"profile": {"name": "x"}, "extensions": {"theme": {"system_theme": 1, "id": "abc"}}}))
    assert mgd_chrome.prepare_profile(str(tmp_path))
    d = json.loads(f.read_text())
    argb = d["browser"]["theme"]["user_color2"] & 0xFFFFFFFF
    r, g, b = (argb >> 16) & 255, (argb >> 8) & 255, argb & 255
    assert b > 150 and b > r + 80 and b > g + 40          # clearly blue (the icon's #1c63b7)
    assert d["extensions"]["theme"]["system_theme"] == 0 and "id" not in d["extensions"]["theme"]
    assert d["profile"]["name"] == "x" and d["session"]["restore_on_startup"] == 1


def test_gradient_theme_home_button_and_new_tab(tmp_path):
    m = json.load(open(os.path.join(mgd_chrome.THEME_DIR, "manifest.json")))
    assert os.path.getsize(os.path.join(mgd_chrome.THEME_DIR, m["theme"]["images"]["theme_frame"])) > 0
    (tmp_path / "Default").mkdir()
    (tmp_path / "Default" / "Preferences").write_text("{}")
    assert mgd_chrome.prepare_profile(str(tmp_path))
    d = json.loads((tmp_path / "Default" / "Preferences").read_text())
    assert d["homepage"] == mgd_chrome.HOME_URL == "http://127.0.0.1:8873/" and d["browser"]["show_home_button"]
    assert json.load(open(os.path.join(mgd_chrome.EXT_DIR, "manifest.json")))["chrome_url_overrides"]["newtab"] == "newtab.html"
