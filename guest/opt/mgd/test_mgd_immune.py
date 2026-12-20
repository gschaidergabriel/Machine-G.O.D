#!/usr/bin/env python3
"""Acceptance checks for mgd-immune.py boot behaviour. Written BEFORE the fix. Measured cause (immune.log of a real boot): the daemon logged
"started" and 72 ms later "[mgd-gui.service] restart attempt": the first tick found the GUI active-per-systemd but not yet answering /health, and a CLOSED breaker
allows a restart on the very FIRST failure. A unit that is still starting must get a grace period; a unit that is really down must still be restarted at once.
Standalone (prints {check: [PASS|FAIL, detail]}), uses a fake systemctl; no VM needed."""
import importlib.util, json, os, stat, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="immune-test-")
FAKE = os.path.join(TMP, "systemctl")
open(FAKE, "w").write('''#!/bin/sh
# fake systemctl: state in $T/state_<unit>, start time as seconds before now in $T/age_<unit>, calls logged to $T/calls
T=%s
u=""; for a in "$@"; do u="$a"; done
echo "$@" >> $T/calls
case "$1" in
  is-active) cat $T/state_$u 2>/dev/null || echo active ;;
  show) python3 -c "import time;print(int((time.monotonic()-float(open('$T/age_$u').read() if __import__('os').path.exists('$T/age_$u') else '1000'))*1e6))" ;;
  restart) exit 0 ;;
esac
''' % TMP)
os.chmod(FAKE, 0o755)
os.environ.update(MGD_IMMUNE_DIR=os.path.join(TMP, "state"), MGD_IMMUNE_SYSTEMCTL=FAKE)
spec = importlib.util.spec_from_file_location("mgd_immune_under_test", os.path.join(HERE, "mgd-immune.py"))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def setup(state, age, probe_ok):
    for f in os.listdir(TMP):
        if f.startswith(("state_", "age_")) or f == "calls":
            os.remove(os.path.join(TMP, f))
    for u in M.SERVICE_REGISTRY:
        open(os.path.join(TMP, "state_" + u), "w").write(state)
        open(os.path.join(TMP, "age_" + u), "w").write(str(age))
    M.probe_ok = lambda spec: probe_ok
    for f in ("immune.db", "immune.db-wal", "immune.db-shm"):
        try:
            os.remove(os.path.join(M.STATE, f))
        except OSError:
            pass
    return M.Supervisor()


def restarts():
    try:
        return [l.split()[-1] for l in open(os.path.join(TMP, "calls")) if l.startswith("restart")]
    except OSError:
        return []


def test_a_unit_that_is_active_but_not_answering_yet_gets_a_start_grace_and_is_not_restarted():
    s = setup("active", 5, False)                      # started 5 s ago, /health not answering yet (boot)
    z = s.tick()
    assert restarts() == [], restarts()
    assert z["mgd-gui.service"] == "gruen", z


def test_a_unit_that_is_still_activating_is_not_restarted():
    s = setup("activating", 5, False)
    s.tick()
    assert restarts() == [], restarts()


def test_the_same_unit_after_the_grace_is_restarted():
    s = setup("active", M.START_GRACE_S + 30, False)   # up for a long time and still not answering = really sick
    s.tick()
    assert "mgd-gui.service" in restarts() and "mgd-relay.service" in restarts(), restarts()


def test_a_stopped_or_failed_unit_is_restarted_at_once_even_when_young():
    for st in ("inactive", "failed"):
        s = setup(st, 5, False)
        s.tick()
        assert "mgd-gui.service" in restarts(), (st, restarts())


def test_healthy_units_are_never_touched():
    s = setup("active", 1000, True)
    z = s.tick()
    assert restarts() == [] and set(z.values()) == {"gruen"}, (restarts(), z)


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-500:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
