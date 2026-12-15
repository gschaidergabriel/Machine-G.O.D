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
    for i in range(0, len(buf) - EV.size + 1, EV.size):
        _, _, typ, code, val = EV.unpack(buf[i : i + EV.size])
        if typ == 1 and code == 116 and val == 1:
            return True
    return False


def find_device(root: str = "/sys/class/input") -> str | None:
    """Return '/dev/input/eventN' for first device with 'Power Button' in name (case-insensitive)."""
    try:
        names = sorted(
            (n for n in os.listdir(root) if n.startswith("event")),
            key=lambda s: int(s[5:]) if s[5:].isdigit() else 0,
        )
        for name in names:
            dev_name_path = os.path.join(root, name, "device", "name")
            if os.path.exists(dev_name_path):
                with open(dev_name_path) as f:
                    if "power button" in f.read().lower():
                        return f"/dev/input/{name}"
    except OSError:
        pass
    return None


def main() -> int:
    for mod in ("button", "evdev"):
        subprocess.run(["modprobe", mod], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dev = None
    for _ in range(60):  # 5 minutes timeout
        dev = find_device()
        if dev:
            break
        time.sleep(5)
    if not dev:
        return 1
    try:
        with open(dev, "rb", buffering=0) as f:
            while True:
                data = f.read(EV.size * 16)
                if not data:
                    break
                if power_pressed(data):
                    print("Power key pressed, shutting down")
                    return subprocess.run(["systemctl", "poweroff"]).returncode
    except OSError:
        pass
    return 1


if __name__ == "__main__":
    sys.exit(main())