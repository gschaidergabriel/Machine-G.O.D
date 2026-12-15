"""Phone classes for the Android workbench: three virtual phones of different strength and an honest ESTIMATE of how hard a workload would hit such a phone.
Stdlib only. The emulator runs on the host; what is MEASURED is the host emulator process (CPU time, RSS). Utilisation, power and battery runtime of the
simulated phone are a MODEL on top of that measurement (documented constants below), never a measurement of a real phone."""
import re
import time
from pathlib import Path

HOST_CORE_FACTOR = 3.0   # one busy host core ~ this many "class-2 core equivalents" of work (desktop core vs. a budget-phone core); a model constant, not measured
SOC_V = 3.85             # nominal Li-ion battery voltage

PROFILES = {
    "k1": {"id": "k1", "name": "Klasse 1 – Einsteiger (schwach)", "like": "Einsteigerhandy um 100 €, 2 GB RAM, 4 schwache Kerne",
           "ram_mb": 2048, "emu_cores": 2, "lcd": (720, 1600, 280), "battery_mah": 3000, "cap": 1.4, "idle_mw": 450, "max_mw": 4200, "screen_mw": 650, "npu_mw": 0, "ai": False},
    "k2": {"id": "k2", "name": "Klasse 2 – Mittelklasse (wie Redmi 12)", "like": "Redmi 12: Helio G88, 4–8 GB RAM, 6,79\" 90 Hz, 5000 mAh",
           "ram_mb": 4096, "emu_cores": 4, "lcd": (1080, 2400, 400), "battery_mah": 5000, "cap": 4.0, "idle_mw": 380, "max_mw": 6500, "screen_mw": 900, "npu_mw": 0, "ai": False},
    "k3": {"id": "k3", "name": "Klasse 3 – Flaggschiff (Samsung-Klasse, KI)", "like": "Neues Samsung-Flaggschiff: 8 starke Kerne, 12 GB RAM, NPU für KI-Funktionen, 120 Hz",
           "ram_mb": 8192, "emu_cores": 6, "lcd": (1440, 3120, 500), "battery_mah": 5000, "cap": 12.0, "idle_mw": 300, "max_mw": 12000, "screen_mw": 1300, "npu_mw": 3000, "ai": True},
}
DEFAULT = "k2"


def listing():
    return [{k: v for k, v in p.items() if k in ("id", "name", "like", "ram_mb", "battery_mah", "ai")} | {"screen": "%dx%d" % p["lcd"][:2]} for p in PROFILES.values()]


def apply_to_config(txt, pid):
    """AVD config.ini text with the class's RAM, cores and screen written in (existing keys replaced)."""
    p = PROFILES[pid]
    kv = {"hw.ramSize": p["ram_mb"], "hw.cpu.ncore": p["emu_cores"], "hw.lcd.width": p["lcd"][0], "hw.lcd.height": p["lcd"][1], "hw.lcd.density": p["lcd"][2]}
    for k, v in kv.items():
        txt = re.sub(r"(?m)^%s\s*=.*\n?" % re.escape(k), "", txt)
        txt = txt + ("" if txt.endswith("\n") or not txt else "\n") + "%s=%s\n" % (k, v)
    return txt


def estimate(pid, host_cores_used, rss_mb, ai_load=0.0):
    """Model: work (class-2 core equivalents) = host cores busy x HOST_CORE_FACTOR; utilisation = work / class capacity.
    Power = idle + (max-idle) x util^1.3 + screen (60 % brightness) + NPU share when the class has one. Runtime = battery energy / power."""
    p = PROFILES[pid]
    util = max(0.0, min(1.0, host_cores_used * HOST_CORE_FACTOR / p["cap"]))
    ai = max(0.0, min(1.0, ai_load)) if p["ai"] else 0.0
    mw = p["idle_mw"] + (p["max_mw"] - p["idle_mw"]) * util ** 1.3 + p["screen_mw"] * 0.6 + p["npu_mw"] * ai
    wh = p["battery_mah"] * SOC_V / 1000.0
    return {"profile": pid, "estimate": True, "util_pct": round(util * 100, 1), "ram_pct": round(min(100.0, rss_mb / p["ram_mb"] * 100), 1),
            "power_mw": round(mw), "runtime_h": round(wh * 1000.0 / mw, 1), "throttled": util > 0.9,
            "basis": "Messung: Emulator-Prozess auf dem Host; Auslastung, Strom und Akku-Laufzeit sind ein Modell der gewählten Klasse (Schätzung, kein echtes Gerät)."}


class Meter:
    """Reads CPU time and RSS of the emulator process of one AVD from /proc (the qemu child has the AVD name in its command line)."""
    def __init__(self):
        self.prev = {}

    @staticmethod
    def find(avd, proc="/proc"):
        for d in Path(proc).iterdir():
            if not d.name.isdigit():
                continue
            try:
                cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except OSError:
                continue
            if "qemu-system" in cmd and re.search(r"-avd\s+%s(\s|$)" % re.escape(avd), cmd):
                return int(d.name)
        return None

    def read(self, avd, proc="/proc", clk=100):
        pid = self.find(avd, proc)
        if pid is None:
            self.prev.pop(avd, None)
            return None
        st = (Path(proc) / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
        ticks = int(st[11]) + int(st[12])
        rss = 0.0
        for ln in (Path(proc) / str(pid) / "status").read_text().splitlines():
            if ln.startswith("VmRSS:"):
                rss = int(ln.split()[1]) / 1024.0
        now, (t0, k0) = time.monotonic(), self.prev.get(avd, (None, None))
        self.prev[avd] = (now, ticks)
        cores = 0.0 if t0 is None or now <= t0 else max(0.0, (ticks - k0) / clk / (now - t0))
        return cores, rss
