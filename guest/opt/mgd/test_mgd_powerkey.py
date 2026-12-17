#!/usr/bin/env python3
"""mgd-powerkey: a KEY_POWER press is seen, other events are not, and the device is found by its sysfs name."""
import importlib.util, os, sys, tempfile

spec = importlib.util.spec_from_file_location("pk", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mgd-powerkey.py"))
pk = importlib.util.module_from_spec(spec); spec.loader.exec_module(pk)


def ev(typ, code, val):
    return pk.EV.pack(0, 0, typ, code, val)


def test_press_detected():
    assert pk.power_pressed(ev(0, 0, 0) + ev(1, 116, 1) + ev(0, 0, 0))


def test_release_and_other_keys_ignored():
    assert not pk.power_pressed(ev(1, 116, 0) + ev(1, 30, 1) + ev(0, 0, 0))


def test_find_device_by_name():
    d = tempfile.mkdtemp()
    for n, name in (("event0", "AT Translated Set 2 keyboard"), ("event2", "Power Button")):
        os.makedirs(os.path.join(d, n, "device"))
        open(os.path.join(d, n, "device", "name"), "w").write(name + "\n")
    assert pk.find_device(d) == "/dev/input/event2"


if __name__ == "__main__":
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f()
    print("POWERKEY_OK"); sys.exit(0)
