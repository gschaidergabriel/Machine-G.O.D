#!/usr/bin/env python3
"""Acceptance for RealEnv + loop in host/mgd_immune_host.py (P1, the real body probe). Written before the code; never edited to pass.
Never touches the real VM: a fake MGD_HOME, a stub dumpe2fs on PATH, a local HTTP server standing in for the GUI."""
import http.server, json, os, sys, tempfile, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402


def gui(brain):
    class Hd(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(brain).encode() if self.path == "/api/brain" else b"ok"
            self.send_response(200 if self.path in ("/health", "/api/brain") else 404); self.end_headers(); self.wfile.write(body)

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_port


def home(pid=None, dirty=()):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "eos", "run"))
    if pid is not None:
        open(os.path.join(d, "eos", "run", "qemu.pid"), "w").write(str(pid))
    for img in ("data.img", "brain.img"):
        open(os.path.join(d, img), "w").write("dirty" if img in dirty else "clean")
    b = os.path.join(d, "stubbin"); os.makedirs(b)
    open(os.path.join(b, "dumpe2fs"), "w").write('#!/bin/sh\nfor a; do f="$a"; done\ngrep -q dirty "$f" && echo "Filesystem features: has_journal needs_recovery" || echo "Filesystem features: has_journal"\n')
    os.chmod(os.path.join(b, "dumpe2fs"), 0o755)
    os.environ["PATH"] = b + os.pathsep + os.environ["PATH"]
    return d


def test_running_vm_with_healthy_gui():
    url = gui({"rows": {"fehler": 4, "artikel_suchtext": 8, "durable_memory": 9}})
    s = H.RealEnv(home(pid=os.getpid()), url).probe()
    assert s["vm_running"] is True and s["health"] is True and s["stopped_on_purpose"] is False, s
    assert s["brain_rows"]["durable_memory"] == 9, s


def test_pidfile_with_dead_pid_is_a_crash_not_a_stop():
    s = H.RealEnv(home(pid=2 ** 22 + 7), "http://127.0.0.1:9").probe()
    assert s["vm_running"] is False and s["stopped_on_purpose"] is False and s["health"] is False, s


def test_no_pidfile_means_stopped_on_purpose():
    s = H.RealEnv(home(pid=None), "http://127.0.0.1:9").probe()
    assert s["vm_running"] is False and s["stopped_on_purpose"] is True, s


def test_needs_recovery_lists_dirty_images_by_name():
    s = H.RealEnv(home(pid=None, dirty=("brain.img",)), "http://127.0.0.1:9").probe()
    assert s["needs_recovery"] == ["brain.img"], s


def test_probe_has_every_sign_the_playbooks_read():
    s = H.RealEnv(home(pid=None), "http://127.0.0.1:9").probe()
    assert {"vm_running", "health", "stopped_on_purpose", "needs_recovery", "brain_rows", "selftest_error", "bridge_failures"} <= set(s), s
    json.dumps(s)


def test_run_maps_actions_to_commands_without_executing_in_dry_mode():
    e = H.RealEnv(home(pid=None), "http://127.0.0.1:9", dry=True)
    for a in ({"kind": "fsck", "image": "brain.img"}, {"kind": "vm_up"}, {"kind": "vm_restart"}):
        assert e.run(a) is True
    cmds = [" ".join(c) for c in e.planned]
    assert any("e2fsck" in c and c.endswith("brain.img") for c in cmds), cmds
    assert any(c.endswith("mgd up") for c in cmds) and any(c.endswith("mgd down") for c in cmds), cmds


def test_unknown_action_and_brain_rebuild_are_refused_by_realenv():
    e = H.RealEnv(home(pid=None), "http://127.0.0.1:9", dry=True)
    assert e.run({"kind": "rm_rf"}) is False
    assert e.run({"kind": "brain_rebuild", "keep": [], "backup": True}) is False   # P1: rebuild stays a manual, ordered step


def test_loop_once_in_shadow_writes_body_state_and_runs_nothing():
    d = tempfile.mkdtemp()
    e = H.RealEnv(home(pid=2 ** 22 + 7), "http://127.0.0.1:9", dry=True)
    H.loop(H.Immune(d), e, ticks=2, interval=0)
    import sqlite3
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    assert c.execute("SELECT count(*) FROM body_state").fetchone()[0] == 2
    assert c.execute("SELECT playbook, state FROM incidents").fetchall() == [("vm_down", "planned")]
    assert e.planned == []


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_ENV_OK" if rc == 0 else "IMMUNE_ENV_FAIL"); sys.exit(rc)
