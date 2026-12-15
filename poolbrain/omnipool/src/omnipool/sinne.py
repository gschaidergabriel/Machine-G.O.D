"""Pool Brain senses: feeling (hardware), seeing (Retina), hearing (mic via Okulus). Python stdlib only."""
import json
import math
import os
import shutil
import time
import subprocess
from pathlib import Path

from . import gwt

# ---- constants ----
OHR_SCHALTER = os.path.expanduser("~/.local/share/omnipool/OHR_AN")
OHR_PEGEL = os.path.expanduser("~/.local/share/omnipool/ohr/pegel.json")
VISION_DIR = os.path.expanduser("~/vision")

# ---- per-sense last state ----
_ST = {
    "fuehlen": {"_last_post": None, "spannung": 0.0},
    "sehen": {},
    "hoeren": {},
}


# ---- feeling: hardware ---------------------------------------------------------

def koerper_lesen():
    """Read hardware pressure/state. Missing sources give 0/None, never raise."""
    out = {
        "cpu_psi": 0.0,
        "mem_psi": 0.0,
        "io_psi": 0.0,
        "load1": 0.0,
        "ncpu": 1,
        "mem_avail_frac": 0.0,
        "temp_c": 0.0,
        "disk_frac": 0.0,
        "batt_frac": None,
        "batt_laedt": None,
        "selbst_cpu": 0.0,
    }

    # CPU pressure (avg10)
    try:
        with open("/proc/pressure/cpu") as f:
            for line in f:
                if line.startswith("some "):
                    parts = line.split()
                    for p in parts:
                        if p.startswith("avg10="):
                            out["cpu_psi"] = float(p.split("=")[1])
                            break
    except Exception:
        pass

    # Memory pressure (avg10)
    try:
        with open("/proc/pressure/memory") as f:
            for line in f:
                if line.startswith("some "):
                    parts = line.split()
                    for p in parts:
                        if p.startswith("avg10="):
                            out["mem_psi"] = float(p.split("=")[1])
                            break
    except Exception:
        pass

    # IO pressure (avg10)
    try:
        with open("/proc/pressure/io") as f:
            for line in f:
                if line.startswith("some "):
                    parts = line.split()
                    for p in parts:
                        if p.startswith("avg10="):
                            out["io_psi"] = float(p.split("=")[1])
                            break
    except Exception:
        pass

    # loadavg
    try:
        with open("/proc/loadavg") as f:
            out["load1"] = float(f.read().split()[0])
    except Exception:
        pass

    # ncpu
    try:
        out["ncpu"] = os.cpu_count() or 1
    except Exception:
        out["ncpu"] = 1

    # meminfo
    try:
        mem_avail = 0
        mem_total = 1
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    mem_avail = int(line.split()[1])
                elif line.startswith("MemTotal:"):
                    mem_total = int(line.split()[1])
        if mem_total > 0:
            out["mem_avail_frac"] = mem_avail / mem_total
    except Exception:
        pass

    # temperature (max over thermal zones and hwmon coretemp)
    temp_max = 0.0
    try:
        thermal_base = Path("/sys/class/thermal")
        for zone in thermal_base.glob("thermal_zone*"):
            t = zone / "temp"
            if t.exists():
                val = int(t.read_text().strip())
                temp_max = max(temp_max, val / 1000.0)
    except Exception:
        pass
    try:
        hwmon_base = Path("/sys/class/hwmon")
        for hw in hwmon_base.glob("hwmon*"):
            name = (hw / "name").read_text().strip() if (hw / "name").exists() else ""
            if "coretemp" in name:
                for f in hw.glob("temp*_input"):
                    val = int(f.read_text().strip())
                    temp_max = max(temp_max, val / 1000.0)
    except Exception:
        pass
    out["temp_c"] = temp_max

    # disk usage
    try:
        du = shutil.disk_usage("/")
        out["disk_frac"] = du.used / du.total if du.total > 0 else 0.0
    except Exception:
        pass

    # battery
    try:
        bat_base = Path("/sys/class/power_supply")
        for bat in bat_base.glob("BAT*"):
            cap = bat / "capacity"
            sta = bat / "status"
            if cap.exists():
                out["batt_frac"] = int(cap.read_text().strip()) / 100.0
            if sta.exists():
                out["batt_laedt"] = sta.read_text().strip().lower() in ("charging", "full")
            break
    except Exception:
        pass

    # selbst_cpu: this process CPU seconds delta over wall delta / ncpu
    try:
        cpu_now = time.process_time()
        wall_now = time.monotonic()
        if not hasattr(koerper_lesen, "_last_cpu"):
            koerper_lesen._last_cpu = cpu_now
            koerper_lesen._last_wall = wall_now
            out["selbst_cpu"] = 0.0
        else:
            dcpu = cpu_now - koerper_lesen._last_cpu
            dwall = wall_now - koerper_lesen._last_wall
            koerper_lesen._last_cpu = cpu_now
            koerper_lesen._last_wall = wall_now
            if dwall > 0:
                out["selbst_cpu"] = dcpu / dwall / max(1, out["ncpu"])
            else:
                out["selbst_cpu"] = 0.0
    except Exception:
        out["selbst_cpu"] = 0.0

    return out


def fuehlen(c, lesen=koerper_lesen, jetzt=None):
    """Compute body tension (spannung 0..1) and dominant reason (grund). Post to gwt if needed."""
    jetzt = jetzt or time.time()
    r = lesen()

    # compute terms
    rechenlast = r["cpu_psi"] / 60.0
    speicher = max(r["mem_psi"] / 15.0, max(0.0, (0.15 - r["mem_avail_frac"]) / 0.15))
    io = r["io_psi"] / 40.0
    last = r["load1"] / max(1, r["ncpu"]) / 1.5
    waerme = max(0.0, (r["temp_c"] - 65.0) / 25.0)
    platte = max(0.0, (r["disk_frac"] - 0.90) / 0.10)

    terms = {
        "rechenlast": rechenlast,
        "speicher": speicher,
        "io": io,
        "last": last,
        "waerme": waerme,
        "platte": platte,
    }
    spannung = max(0.0, min(1.0, max(terms.values())))
    grund = max(terms, key=terms.get)

    zustand = {**r, "spannung": spannung, "grund": grund, "status": "aktiv"}

    # deduplication logic
    last_post = _ST.get("fuehlen", {}).get("_last_post")
    last_spannung = _ST.get("fuehlen", {}).get("spannung")
    should_post = False
    if last_post is None:
        should_post = True
    elif abs(spannung - last_spannung) >= 0.15:
        should_post = True
    elif jetzt - last_post >= 300.0:
        should_post = True

    if "fuehlen" not in _ST:
        _ST["fuehlen"] = {"_last_post": None, "spannung": 0.0}
    _ST["fuehlen"].update(zustand)

    if should_post:
        gwt.melde(c, "Koerper", "koerper", zustand, max(0.15, spannung))
        _ST["fuehlen"]["_last_post"] = jetzt

    return zustand


# ---- seeing: Retina -> Okulus --------------------------------------------------

def retina_lesen():
    """Read Retina state.json. Returns None if SICHT_CLAUDE_OFF exists or paused. Never copies text fields."""
    try:
        if Path(VISION_DIR, "SICHT_CLAUDE_OFF").exists():
            return None
        state_path = Path(VISION_DIR, "state.json")
        if not state_path.exists():
            return None
        state = json.loads(state_path.read_text())
        if state.get("paused"):
            return None
        jetzt = time.time()
        quellen = []
        for key, q in state.get("quellen", {}).items():
            if key.startswith("schirm") or key.startswith("kamera"):
                if q.get("freigegeben") is False:
                    continue
                art = "schirm" if key.startswith("schirm") else "kamera"
                quell = {
                    "art": art,
                    "name": key,
                    "aktiv": q.get("aktiv", True),
                }
                for num_key in ("person", "faces", "lum", "ruhig_s"):
                    if isinstance(q.get(num_key), (int, float)) and not isinstance(q.get(num_key), bool):
                        quell[num_key] = q[num_key]               # numbers only: a text value in a numeric field never passes
                quellen.append(quell)
        alter_s = jetzt - state.get("ts_write", jetzt)
        return {"quellen": quellen, "alter_s": alter_s, "stale": alter_s > 30.0}
    except Exception:
        return None


def sehen(c, quelle=None, jetzt=None):
    """Fuse Retina numbers only, post via okulus.einspeisen. Returns feature dict."""
    jetzt = jetzt or time.time()
    if quelle is None:
        quelle = retina_lesen

    try:
        data = quelle()
    except Exception:
        data = None

    if not data:
        _ST["sehen"] = {"status": "aus"}
        return _ST["sehen"]

    quellen = data.get("quellen", [])
    alter_s = data.get("alter_s", 0.0)
    stale = data.get("stale", False)

    schirme = sum(1 for q in quellen if q.get("art") == "schirm" and q.get("aktiv") is not False)
    kameras = sum(1 for q in quellen if q.get("art") == "kamera" and q.get("aktiv") is not False)
    personen = sum(1 for q in quellen if q.get("art") == "kamera" and q.get("aktiv") is not False and (q.get("person", 0) >= 0.5 or q.get("faces", 0) >= 1))
    ruhig_vals = [q.get("ruhig_s") for q in quellen if q.get("aktiv") is not False and q.get("ruhig_s") is not None]
    ruhig = min(ruhig_vals) if ruhig_vals else None

    features = {
        "status": "aktiv",
        "schirme": schirme,
        "kameras": kameras,
        "personen": personen,
        "ruhig": ruhig,
        "alter_s": alter_s,
        "stale": stale,
    }

    from . import okulus
    okulus.einspeisen(c, "sehen", features, jetzt)

    _ST["sehen"] = features
    return features


# ---- hearing: mic level -> Okulus ----------------------------------------------

def pegel_lesen():
    """Read pegel.json if OHR_SCHALTER exists. Returns None otherwise."""
    if not Path(OHR_SCHALTER).exists():
        return None
    try:
        pegel_path = Path(OHR_PEGEL)
        if not pegel_path.exists():
            return None
        data = json.loads(pegel_path.read_text())
        ts = data.get("ts", 0)
        return {"dbfs": data.get("dbfs"), "alter_s": time.time() - ts, "sprache": data.get("sprache", False)}
    except Exception:
        return None


def hoeren(c, pegel=pegel_lesen, jetzt=None):
    """Hearing features -> Okulus. Returns feature dict with status, dbfs, sprache, kann_hoeren."""
    jetzt = jetzt or time.time()

    # count audio-capable models
    kann_hoeren = 0
    try:
        rows = c.execute("SELECT COUNT(*) FROM modell WHERE faehigkeit='audio' AND status='ok' AND gone<3").fetchall()
        if rows:
            kann_hoeren = rows[0][0]
    except Exception:
        pass

    data = pegel()
    if data is None:
        features = {"status": "nicht angebunden", "kann_hoeren": kann_hoeren}
        from . import okulus
        okulus.einspeisen(c, "hoeren", features, jetzt)
        _ST["hoeren"] = features
        return features

    alter_s = data.get("alter_s", 0)
    if alter_s > 120:
        status = "veraltet"
    else:
        status = "aktiv"

    features = {"status": status, "dbfs": data.get("dbfs"), "sprache": data.get("sprache", False), "kann_hoeren": kann_hoeren}

    from . import okulus
    okulus.einspeisen(c, "hoeren", features, jetzt)

    _ST["hoeren"] = features
    return features


# ---- takt: run all senses ------------------------------------------------------

def takt(c, jetzt=None):
    """Call fuehlen, sehen, hoeren each in own try/except."""
    jetzt = jetzt or time.time()
    try:
        fuehlen(c, jetzt=jetzt)
    except Exception:
        pass
    try:
        sehen(c, jetzt=jetzt)
    except Exception:
        pass
    try:
        hoeren(c, jetzt=jetzt)
    except Exception:
        pass


def zustand():
    """Snapshot of all senses from _ST."""
    return {
        "fuehlen": dict(_ST.get("fuehlen", {})),
        "sehen": dict(_ST.get("sehen", {})),
        "hoeren": dict(_ST.get("hoeren", {})),
    }


def entlasten():
    """True iff last fuehlen spannung >= 0.85."""
    return _ST.get("fuehlen", {}).get("spannung", 0) >= 0.85
