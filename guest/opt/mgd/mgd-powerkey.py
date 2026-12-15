#!/usr/bin/env python3
"""mgd-powerkey: clean shutdown on QMP system_powerdown via ACPI power key."""
import os
import struct
import subprocess
import sys
import time

EV = struct.Struct("llHHi")


def power_pressed(buf: bytes) -> bool:
    """Return True if buf contains a KEY_POWER press (type=1, code=116, value=1)."""
    for i in range(0, len(buf), EV.size):
        chunk = buf[i : i + EV.size]
        if len(chunk) < EV.size:
            break
        _, _, typ, code, val = EV.unpack(chunk)
        if typ == 1 and code == 116 and val == 1:
            return True
    return False


def find_device(root: str = "/sys/class/input") -> str | None:
    """Return '/dev/input/eventN' for first device with 'Power Button' in name."""
    try:
        for name in sorted(os.listdir(root)):
            if not name.startswith("event"):
                continue
            dev_name_path = os.path.join(root, name, "device", "name")
            if os.path.exists(dev_name_path):
                with open(dev_name_path) as f:
                    if "Power Button" in f.read():
                        return f"/dev/input/{name}"
    except OSError:
        pass
    return None


def main() -> int:
    for mod in ("button", "evdev"):
        subprocess.run(["modprobe", mod], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    while True:
        dev = find_device()
        if dev:
            break
        time.sleep(5)

    with open(dev, "rb", buffering=0) as f:
        while True:
            data = f.read(EV.size * 16)
            if power_pressed(data):
                print("Power key pressed, shutting down")
                subprocess.run(["systemctl", "poweroff"])
                return 0


if __name__ == "__main__":
    sys.exit(main())