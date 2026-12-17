"""Tests for the user-site DB-bridge switch (sync/mgd_db_pth.py + mgd_db.pth + mgd-pth-install). Run: python3 -m pytest -q -p no:cacheprovider sync/test_mgd_pth.py
Installs into a throw-away PYTHONUSERBASE: never touches the real user site."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = "/usr/bin/python3"
PROBE = "import sys;print('sqlite3' in sys.modules);import sqlite3;print(sqlite3.connect.__name__);print(sys.executable)"


def run(base, args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MGD_") and k not in ("PYTHONPATH", "PYTHONUSERBASE")}
    env.update(PYTHONUSERBASE=base, HOME=base, **(env_extra or {}))
    return subprocess.run([PY] + args, env=env, capture_output=True, text=True, timeout=30)


def install(tmp):
    e = dict(os.environ, PYTHONUSERBASE=str(tmp), HOME=str(tmp))
    r = subprocess.run([os.path.join(HERE, "mgd-pth-install")], env=e, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.startswith("PTH_INSTALLED"), r
    return r.stdout.split()[1]


def test_active_only_with_the_bridge_variable_and_lazily(tmp_path):
    site = install(tmp_path)
    assert os.path.isfile(os.path.join(site, "mgd_db.pth")) and os.path.isfile(os.path.join(site, "mgd_db_pth.py"))
    on = {"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1", "MGD_REPO": os.path.dirname(HERE)}
    r = run(str(tmp_path), ["-c", PROBE], on)
    out = r.stdout.split()
    assert out[0] == "False" and out[1] == "patched", r        # sqlite3 not imported at start (lazy), patched the moment it is imported
    assert out[2].endswith("/sync/pyshim/python3"), out         # -I children started via sys.executable reach the bridge too
    off = run(str(tmp_path), ["-c", PROBE])
    assert off.stdout.split()[:2] == ["False", "connect"] and off.stderr == "", off


def test_isolated_mode_is_not_touched_and_status_and_remove(tmp_path):
    install(tmp_path)
    on = {"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1", "MGD_REPO": os.path.dirname(HERE)}
    r = run(str(tmp_path), ["-I", "-c", PROBE], on)
    assert r.stdout.split()[1] == "connect", r                  # `-I` skips the user site: those go through pyshim/python3 (covered by test_mgd_cutover)
    e = dict(os.environ, PYTHONUSERBASE=str(tmp_path), HOME=str(tmp_path))
    assert subprocess.run([os.path.join(HERE, "mgd-pth-install"), "--status"], env=e, capture_output=True, text=True).stdout.startswith("PTH_OK")
    assert subprocess.run([os.path.join(HERE, "mgd-pth-install"), "--remove"], env=e, capture_output=True, text=True).returncode == 0
    assert subprocess.run([os.path.join(HERE, "mgd-pth-install"), "--status"], env=e, capture_output=True, text=True).stdout.startswith("PTH_MISSING")
    assert run(str(tmp_path), ["-c", PROBE], on).stdout.split()[1] == "connect"


def test_sqlite3_imported_before_start_and_missing_repo_never_break(tmp_path):
    install(tmp_path)
    r = run(str(tmp_path), ["-c", PROBE], {"MGD_DB_BRIDGE_URL": "http://127.0.0.1:1", "MGD_REPO": str(tmp_path / "nowhere")})
    assert r.returncode == 0 and r.stdout.split()[1] == "connect" and r.stderr == "", r
