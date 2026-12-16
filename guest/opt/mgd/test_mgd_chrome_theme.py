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
    assert b > 200 and b > r + 80 and b > g + 60          # clearly blue
    assert d["extensions"]["theme"]["system_theme"] == 0 and "id" not in d["extensions"]["theme"]   # GTK/theme ext would hide the colour
    assert d["profile"]["name"] == "x"                     # nothing else lost


def test_theme_on_a_fresh_profile_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(mgd_chrome, "PROFILE", str(tmp_path / "new"))
    mgd_chrome.apply_theme()
    assert json.load(open(tmp_path / "new" / "Default" / "Preferences"))["browser"]["theme"]["color_scheme2"] == 2
    monkeypatch.setattr(mgd_chrome, "PROFILE", "/proc/no-such/dir")
    mgd_chrome.apply_theme()                               # unwritable: silently skipped


def test_profile_is_machine_gods_own_never_the_owners():
    assert mgd_chrome.PROFILE.endswith("chrome-agent") and "google-chrome" not in mgd_chrome.PROFILE
