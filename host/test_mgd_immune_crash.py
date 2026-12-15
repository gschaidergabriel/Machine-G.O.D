#!/usr/bin/env python3
"""Acceptance from the live crash drill 2026-12-15 08:51 (qemu killed, both journals dirty). Written before the fix; never edited to pass.
A crash (vm down, not on purpose) with dirty journals is ONE repair: vm_down already runs fsck on both disks before vm_up.
journal_dirty must not also run in the same tick (its fsck is refused once the VM is up again, and that wrongly scored it as failed)."""
import json, os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_mgd_immune_host import FakeEnv, mk, rows  # noqa: E402

CRASH = {"vm_running": False, "health": False, "stopped_on_purpose": False, "needs_recovery": ["data.img", "brain.img"]}


def test_crash_with_dirty_journals_is_one_vm_down_repair():
    im, d = mk(armed=True)
    env = FakeEnv(CRASH, after={"vm_running": True, "health": True})
    im.tick(env)
    assert [a["kind"] for a in env.ran] == ["fsck", "fsck", "vm_up"], env.ran
    assert rows(d, "SELECT playbook, state FROM incidents") == [("vm_down", "fixed")]
    assert rows(d, "SELECT tries FROM playbooks WHERE id='journal_dirty'") in ([], [(0,)])


def test_deliberate_down_with_dirty_journal_still_gets_its_fsck():
    im, d = mk(armed=True)
    env = FakeEnv(dict(CRASH, stopped_on_purpose=True, needs_recovery=["brain.img"]), after={"vm_running": False, "health": False, "stopped_on_purpose": True})
    im.tick(env)
    assert env.ran == [{"kind": "fsck", "image": "brain.img"}]


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-500:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_CRASH_OK" if rc == 0 else "IMMUNE_CRASH_FAIL"); sys.exit(rc)
