import subprocess
import json
from typing import Dict, Any
from ._error import BridgeError

UNITS = ("pcbridge-remote.service", "pcbridge-gate.service")
RUN = subprocess.run


def _systemctl_show(unit: str) -> Dict[str, str]:
    try:
        result = RUN(
            ["systemctl", "--user", "show", "-p", "LoadState", "-p", "ActiveState", unit],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return {}
        out = {}
        for line in result.stdout.strip().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
        return out
    except (subprocess.SubprocessError, FileNotFoundError):
        return {}


def status() -> Dict[str, Any]:
    units_status = {}
    installed = True
    active = True
    for unit in UNITS:
        info = _systemctl_show(unit)
        load = info.get("LoadState", "")
        act = info.get("ActiveState", "")
        units_status[unit] = {"load": load, "active": act}
        if load != "loaded":
            installed = False
        if act != "active":
            active = False
    return {
        "installed": installed,
        "active": active,
        "units": units_status,
    }


def start() -> Dict[str, Any]:
    st = status()
    if not st["installed"]:
        raise BridgeError(2, "units not installed")
    for unit in ("pcbridge-gate.service", "pcbridge-remote.service"):
        try:
            RUN(["systemctl", "--user", "start", unit], timeout=30, check=False)
        except (subprocess.SubprocessError, FileNotFoundError):
            pass
    return status()


def stop() -> Dict[str, Any]:
    st = status()
    if not st["installed"]:
        raise BridgeError(2, "units not installed")
    for unit in ("pcbridge-remote.service", "pcbridge-gate.service"):
        try:
            RUN(["systemctl", "--user", "stop", unit], timeout=30, check=False)
        except (subprocess.SubprocessError, FileNotFoundError):
            pass
    return status()