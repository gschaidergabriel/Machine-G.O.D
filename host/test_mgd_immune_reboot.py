#!/usr/bin/env python3
"""Acceptance for the host_reboot playbook (Gabriel 2026-12-15 "yes": after a laptop reboot the entity brings Machine God back by itself).
Written before the code; never edited to pass. Measured case: reboot 11:39:38, last body_state before it had vm_running=1, after boot
the pidfile was gone (looks like a deliberate stop), journals dirty; the VM stayed down 23 min.
Rule: VM down + no pidfile + host booted after the last body_state that saw the VM running -> fsck both disks, vm_up. Once per boot.
A VM that was already stopped on purpose before the reboot stays down. journal_dirty must not run on top of it in the same tick."""
import json, os, sqlite3, sys, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_mgd_immune_host import FakeEnv, mk, rows  # noqa: E402

BOOT = time.time() - 60
AFTER = {"vm_running": False, "health": False, "stopped_on_purpose": True, "needs_recovery": ["data.img", "brain.img"], "host_boot": BOOT}


def seed(d, running_before):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    c.execute("INSERT INTO body_state (entity, worker, signs_json, created_at) VALUES ('mg-immune','host',?,?)", (json.dumps({"vm_running": running_before}), BOOT - 50))
    c.commit(); c.close()


def test_vm_running_before_reboot_is_brought_back():
    im, d = mk(armed=True); seed(d, True)
    env = FakeEnv(AFTER, after={"vm_running": True, "health": True, "host_boot": BOOT})
    im.tick(env)
    assert [a["kind"] for a in env.ran] == ["fsck", "fsck", "vm_up"], env.ran
    assert rows(d, "SELECT playbook, state FROM incidents") == [("host_reboot", "fixed")]


def test_vm_stopped_on_purpose_before_reboot_stays_down():
    im, d = mk(armed=True); seed(d, False)
    env = FakeEnv(AFTER)
    im.tick(env)
    assert {"kind": "vm_up"} not in env.ran, env.ran


def test_only_once_per_boot():
    im, d = mk(armed=True); seed(d, True)
    env = FakeEnv(AFTER, run_ok=False)
    im.tick(env); n = len(env.ran)
    im.tick(env)
    assert n == 3 and len(env.ran) == n, env.ran


def test_shadow_only_plans():
    im, d = mk(armed=False); seed(d, True)
    env = FakeEnv(AFTER)
    im.tick(env)
    assert env.ran == [] and ("host_reboot", "planned") in rows(d, "SELECT playbook, state FROM incidents")


def test_needs_its_own_arm_line():
    im, d = mk(armed=True); seed(d, True)
    open(os.path.join(d, "ARMED_ONLY"), "w").write("vm_down\njournal_dirty\n")
    env = FakeEnv(AFTER)
    im.tick(env)
    assert {"kind": "vm_up"} not in env.ran


def test_deliberate_down_after_the_vm_ran_this_boot_is_left_alone():
    """patch window: the VM came back after the boot, then a session ran `mgd down` -> never restart it under the patcher"""
    im, d = mk(armed=True); seed(d, True)
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    c.execute("INSERT INTO body_state (entity, worker, signs_json, created_at) VALUES ('mg-immune','host',?,?)", (json.dumps({"vm_running": True}), BOOT + 30))
    c.commit(); c.close()
    env = FakeEnv(AFTER)
    im.tick(env)
    assert {"kind": "vm_up"} not in env.ran, env.ran


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-400:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_REBOOT_OK" if rc == 0 else "IMMUNE_REBOOT_FAIL"); sys.exit(rc)
