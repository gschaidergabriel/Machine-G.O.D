"""mgd_cookies: synthetic Chrome profile (no real cookies). Run: python3 -m pytest -q guest/opt/mgd/test_mgd_cookies.py"""
import json
import os
import sqlite3
import stat
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import mgd_cookies as mc  # noqa: E402

SCHEMA = "CREATE TABLE cookies (host_key TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, encrypted_value BLOB, UNIQUE (host_key, name, path))"
SECRET = b"v11SECRETVALUE"


def mkdb(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.execute(SCHEMA)
    c.executemany("INSERT INTO cookies VALUES (?,?,?,?)", rows)
    c.commit()
    c.close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    src, mgd = tmp_path / "chrome", tmp_path / "mgd"
    src.mkdir()
    (src / "Local State").write_text(json.dumps({"profile": {"info_cache": {"Profile 10": {"name": "Khalid"}}}}))
    mkdb(str(src / "Profile 10" / "Network" / "Cookies"),
         [(".chatgpt.com", "s", "/", SECRET), ("auth.chatgpt.com", "t", "/", SECRET), ("notchatgpt.com", "u", "/", SECRET), (".bank.example", "b", "/", SECRET)])
    monkeypatch.setattr(mc, "SRC_ROOT", str(src))
    monkeypatch.setattr(mc, "MGD_HOME", str(mgd))
    monkeypatch.setattr(mc, "DEST_PROFILE", str(mgd / "chrome-agent" / "Default"))
    return tmp_path


def dest_db(env):
    return str(env / "mgd" / "chrome-agent" / "Default" / "Network" / "Cookies")


def dest_rows(env):
    c = sqlite3.connect(dest_db(env))
    r = sorted(c.execute("SELECT host_key, name FROM cookies").fetchall())
    c.close()
    return r


def test_profiles_and_sites_never_return_values(env):
    assert mc.profiles() == [{"dir": "Profile 10", "name": "Khalid", "has_cookies": True}]
    s = mc.sites("Profile 10")
    assert {"domain": "chatgpt.com", "count": 2} in s
    assert "SECRET" not in json.dumps(s)


def test_refused_dialog_copies_nothing(env):
    code, r = mc.transfer("Profile 10", ["chatgpt.com"], confirm=lambda t: False, stop=lambda: True)
    assert code == 403 and not os.path.exists(dest_db(env))


def test_transfer_copies_only_ticked_domains_exactly_and_never_leaks_values(env):
    seen = []
    code, r = mc.transfer("Profile 10", ["chatgpt.com"], audit=lambda **k: seen.append(k), confirm=lambda t: True, stop=lambda: True)
    assert code == 200 and r["cookies"] == 2
    assert dest_rows(env) == [(".chatgpt.com", "s"), ("auth.chatgpt.com", "t")]       # not notchatgpt.com, not the bank
    assert "SECRET" not in json.dumps(r) + json.dumps(seen, default=str)
    assert stat.S_IMODE(os.stat(dest_db(env)).st_mode) == 0o600
    c = sqlite3.connect(dest_db(env))
    assert c.execute("SELECT encrypted_value FROM cookies LIMIT 1").fetchone()[0] == SECRET   # copied byte-exact, still encrypted
    c.close()


def test_merge_keeps_existing_and_backs_up(env):
    mkdb(dest_db(env), [(".keep.example", "k", "/", b"x")])
    code, r = mc.transfer("Profile 10", ["chatgpt.com"], confirm=lambda t: True, stop=lambda: True)
    assert code == 200 and r["backup"].startswith("Cookies.bak-")
    assert (".keep.example", "k") in dest_rows(env) and (".chatgpt.com", "s") in dest_rows(env)


def test_bad_profile_empty_domains_stop_failure_and_no_match(env):
    assert mc.transfer("Default", ["chatgpt.com"], confirm=lambda t: True)[0] == 400
    assert mc.transfer("Profile 10", [], confirm=lambda t: True)[0] == 400
    assert mc.transfer("Profile 10", ["x' OR 1=1 --"], confirm=lambda t: True)[0] == 400
    assert mc.transfer("Profile 10", ["nothing.example"], confirm=lambda t: True, stop=lambda: True)[0] == 404
    code, r = mc.transfer("Profile 10", ["chatgpt.com"], confirm=lambda t: True, stop=lambda: False)
    assert code == 500 and not os.path.exists(dest_db(env))


def test_different_column_sets_still_copy(env):
    c = sqlite3.connect(dest_db(env)) if os.path.exists(dest_db(env)) else None
    os.makedirs(os.path.dirname(dest_db(env)), exist_ok=True)
    c = sqlite3.connect(dest_db(env))
    c.execute("CREATE TABLE cookies (host_key TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, encrypted_value BLOB, extra INTEGER DEFAULT 7, UNIQUE (host_key, name, path))")
    c.commit()
    c.close()
    code, r = mc.transfer("Profile 10", ["chatgpt.com"], confirm=lambda t: True, stop=lambda: True)
    assert code == 200 and (".chatgpt.com", "s") in dest_rows(env)


def test_second_transfer_while_dialog_open_is_refused(env):
    inner = []
    code, _ = mc.transfer("Profile 10", ["chatgpt.com"], stop=lambda: True,
                          confirm=lambda t: inner.append(mc.transfer("Profile 10", ["chatgpt.com"], confirm=lambda t2: True)[0]) or False)
    assert inner == [409] and code == 403
