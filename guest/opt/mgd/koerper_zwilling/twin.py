"""koerper_zwilling/twin.py -- build the twin (component graph) from a promoted inventory, classify self vs other,
cross-check against public specs.  Nothing here names a machine: every component comes from the inventory."""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

# Public kernel-driver names (general knowledge, not machine identity) -> which component a hwmon belongs to.
HWMON_KIND = {"coretemp": "cpu", "k10temp": "cpu", "zenpower": "cpu", "cpu_thermal": "cpu", "nvme": "storage",
              "drivetemp": "storage", "amdgpu": "gpu", "i915": "gpu", "nouveau": "gpu", "radeon": "gpu",
              "acpitz": "board", "pch_cannonlake": "board", "BAT0": "power", "BAT1": "power", "ADP0": "power",
              "ADP1": "power"}


def hwmon_kind(name):
    if name in HWMON_KIND:
        return HWMON_KIND[name]
    if name and name.startswith(("iwlwifi", "ath", "mt76", "rtw", "brcm")):
        return "network"
    if name and name.startswith("ucsi"):
        return "power"
    return "other"


def build(inv):
    """Component graph. Edges: containment + sensor attachment. Pure function of the inventory."""
    comps = {}

    def add(cid, kind, parent=None, **props):
        comps[cid] = {"id": cid, "kind": kind, "parent": parent, "props": props, "sensors": []}
    idn, cpu = inv["identity"], inv["cpu"]
    add("machine", "machine", None, **{k: idn.get(k) for k in ("device_class", "sys_vendor", "product_name", "product_version",
                                                               "os", "kernel", "arch", "virtualized")})
    add("firmware", "firmware", "machine", **{k: idn.get(k) for k in ("bios_vendor", "bios_version", "bios_date", "board_name")})
    cores = {}
    for c in cpu["cpus"]:
        cores.setdefault((c["package"], c["core_id"]), []).append(c)
    hy = cpu.get("hybrid") or {}
    add("cpu", "cpu", "machine", model=cpu["model"], logical=cpu["logical"], physical_cores=len(cores),
        packages=len({c["package"] for c in cpu["cpus"]}), hybrid=hy, driver=cpu.get("driver"),
        governor=cpu.get("governor"), fmax_khz=max([c["fmax_khz"] or 0 for c in cpu["cpus"]] or [0]),
        fmin_khz=min([c["fmin_khz"] or 0 for c in cpu["cpus"]] or [0]), isa=cpu.get("flags_has"),
        vulnerabilities_open=cpu.get("vulnerabilities_open"))
    for (pk, cid), th in sorted(cores.items(), key=lambda x: (x[0][0] or 0, x[0][1] or 0)):
        add("cpu.core%s" % cid, "core", "cpu", threads=[t["cpu"] for t in th], fmax_khz=th[0]["fmax_khz"])
    for lvl, c in cpu.get("caches", {}).items():
        add("cpu.cache." + lvl, "cache", "cpu", **c)
    add("memory", "memory", "machine", **inv.get("memory_static", {}))
    for d in inv["storage"]["disks"]:
        add("disk." + d["name"], "storage", "machine", model=d["model"], bytes=(d["sectors"] or 0) * 512,
            rotational=d["rotational"], scheduler=d["scheduler"], partitions=len(d["partitions"]))
    for g in inv["gpu"]:
        add("gpu." + g["card"], "gpu", "machine", vendor=g["vendor"], device=g["device"], driver=g["driver"],
            connectors=[c["name"] for c in g["connectors"]], gt_max_mhz=g["gt_max_mhz"])
    for n in inv["net"]:
        if n["name"] != "lo":
            add("net." + n["name"], "network", "machine", driver=n["driver"], wireless=n["wireless"], mtu=n["mtu"])
    for u in inv["usb"]:
        if not (u["product"] or "").lower().endswith("hub") and "root hub" not in (u["product"] or "").lower():
            add("usb." + u["path"], "usb", "machine", id=u["id"], product=u["product"], manufacturer=u["manufacturer"])
    for p in inv["pci"]:
        add("pci." + p["slot"], "pci", "machine", id=p["id"], cls=p["class"], driver=p["driver"], name=p["name"])
    h = inv.get("head")
    if h:
        add("head", "head", "machine", ptz=h["ptz"], ip_camera_service=h["ip_camera_service"], eyes=len(h["eyes"]),
            gaze_control=("ptz" if (h["ptz"].get("status") == "ja") else ("external_intent_service" if h.get("steering", {}).get("present")
                          else ("avatar_only" if h["avatar"].get("present") else "none"))),
            steering=h.get("steering", {}).get("service", "none"))
        for e in h["eyes"]:
            add("head.eye." + e["node"], "camera", "head", name=e["name"])
        add("head.avatar", "avatar", "head", **h["avatar"])
    for s in inv["power"]["supplies"]:
        add("power." + s["name"], "power", "machine", **{k: v for k, v in s.items() if k != "name"})
    # sensor attachment by driver name
    kind_target = {"cpu": "cpu", "storage": next((c for c in comps if c.startswith("disk.")), "machine"),
                   "gpu": next((c for c in comps if c.startswith("gpu.")), "machine"), "board": "machine",
                   "power": "machine", "network": next((c for c in comps if c.startswith("net.") and comps[c]["props"].get("wireless")), "machine"),
                   "other": "machine"}
    for h in inv["sensor_layout"]["hwmon"]:
        comps[kind_target[hwmon_kind(h["name"])]]["sensors"].append({"hwmon": h["name"], "channels": h["channels"]})
    kinds = {}
    for c in comps.values():
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    return {"components": comps, "kinds": kinds, "n_components": len(comps),
            "sensed_channels": sum(len(s["channels"]) for c in comps.values() for s in c["sensors"]),
            "blind_spots": ["memory DIMM type/speed (needs root dmidecode)",
                            "RAPL package power" + (" (readable)" if (inv["sensor_layout"].get("rapl") or {}).get("readable") else " (not readable without privileges)"),
                            "fan speeds" if not any(h for h in []) else ""]}


# ------------------------------------------------------------------ self vs other
def _ancestors(pid, by_pid):
    chain = []
    while pid in by_pid and pid > 1:
        chain.append(pid)
        pid = by_pid[pid]["ppid"]
    return chain


def own_service_units():
    """User-defined units = unit files the user put under ~/.config/systemd/user (the household of this entity)."""
    d = os.path.expanduser("~/.config/systemd/user")
    try:
        return {f for f in os.listdir(d) if f.endswith(".service")}
    except Exception:
        return set()


def classify(procs, my_pid=None, my_uid=None, units=None):
    """Assign every process to exactly one class. Order matters and is the documented precedence."""
    my_pid = my_pid or os.getpid()
    my_uid = os.getuid() if my_uid is None else my_uid
    units = own_service_units() if units is None else units
    by_pid = {p["pid"]: p for p in procs}
    anc = set(_ancestors(my_pid, by_pid))
    kids = {my_pid}
    changed = True
    while changed:
        changed = False
        for p in procs:
            if p["ppid"] in kids and p["pid"] not in kids:
                kids.add(p["pid"])
                changed = True
    my_unit = (by_pid.get(my_pid) or {}).get("unit")
    out = {}
    for p in procs:
        pid = p["pid"]
        if pid == my_pid or pid in kids:
            c = "self_process_tree"
        elif pid in anc or (my_unit and p["unit"] == my_unit):
            c = "self_session"
        elif p["kthread"]:
            c = "kernel"
        elif p["uid"] == my_uid and p["unit"] in units:
            c = "own_services"
        elif p["uid"] == my_uid:
            c = "user_other"
        elif p["uid"] == 0:
            c = "system_root"
        else:
            c = "other_users"
        out[pid] = c
    return out


def selfother_report(procs, prev_ticks=None, dt=None, hz=None):
    """Per-class counts, RSS, and CPU share (needs prev tick map + dt). -> dict"""
    hz = hz or os.sysconf("SC_CLK_TCK")
    cls = classify(procs)
    rep = {}
    for p in procs:
        r = rep.setdefault(cls[p["pid"]], {"procs": 0, "rss_mb": 0.0, "anon_mb": 0.0, "cpu_cores": None})
        r["procs"] += 1
        r["rss_mb"] += p["rss_kb"] / 1024.0
        r["anon_mb"] += p["anon_kb"] / 1024.0
        if prev_ticks is not None and dt:
            d = p["ticks"] - prev_ticks.get(p["pid"], p["ticks"])
            r["cpu_cores"] = (r["cpu_cores"] or 0.0) + max(0, d) / hz / dt
    top = {}
    for p in sorted(procs, key=lambda x: -x["rss_kb"]):
        c = cls[p["pid"]]
        top.setdefault(c, [])
        if len(top[c]) < 3:
            top[c].append({"pid": p["pid"], "comm": p["comm"], "rss_mb": round(p["rss_kb"] / 1024.0, 1), "unit": p["unit"]})
    for c, r in rep.items():
        r["rss_mb"], r["anon_mb"] = round(r["rss_mb"], 1), round(r["anon_mb"], 1)
        if r["cpu_cores"] is not None:
            r["cpu_cores"] = round(r["cpu_cores"], 3)
        r["top_rss"] = top.get(c, [])
    return {"classes": rep, "n": len(procs), "unclassified": sum(1 for p in procs if p["pid"] not in cls)}


# ------------------------------------------------------------------ public specs cross-check
def _mhz_or_khz(v):
    return v


def crosscheck_specs(model, specs):
    """Compare researched public values with what the machine reports about itself. -> list of rows."""
    comps = model["derived"]["components"]
    inv = model["inventory"]
    rows = []

    def val(comp, field):
        x = (specs.get(comp) or {}).get(field)
        return x

    def row(name, sensed, spec, tol, unit, src):
        ok = None
        if sensed is not None and spec is not None:
            ok = abs(float(sensed) - float(spec)) <= tol * max(1.0, abs(float(spec)))
        rows.append({"item": name, "sensed": sensed, "public_spec": spec, "unit": unit, "match": ok, "source": src})
    cpu = comps["cpu"]["props"]
    for comp, fields in specs.items():
        if comp.startswith("_"):
            continue
    cs = specs.get("cpu") or {}

    def sv(d, k):
        v = d.get(k)
        return None if v is None else (v.get("value") if isinstance(v, dict) else v), (v.get("source_url") if isinstance(v, dict) else None)
    for k, sensed, unit, tol, scale in (
            ("max_turbo_ghz", cpu["fmax_khz"] / 1e6, "GHz", 0.05, 1),
            ("cores", cpu["physical_cores"], "count", 0.0, 1),
            ("threads", cpu["logical"], "count", 0.0, 1)):
        v, src = sv(cs, k)
        if v is not None:
            row("cpu." + k, sensed, v, tol, unit, src)
    cache = inv["cpu"]["caches"]
    for k, key, unit in (("l3_cache_mb", "L3", "MiB"),):
        v, src = sv(cs, k)
        if v is not None and key in cache:
            row("cpu." + k, (_kib(cache[key]["size"]) or 0) / 1024.0, v, 0.01, unit, src)
    bs = specs.get("battery") or {}
    v, src = sv(bs, "capacity_wh")
    bat = next((p for p in comps if p.startswith("power.BAT")), None)
    if v is not None and bat and comps[bat]["props"].get("energy_full_design"):
        row("battery.design_wh", comps[bat]["props"]["energy_full_design"] / 1e6, v, 0.05, "Wh", src)
    ds = specs.get("storage") or {}
    v, src = sv(ds, "capacity_gb")
    dk = next((c for c in comps if c.startswith("disk.nvme") or c.startswith("disk.sd")), None)
    if v is not None and dk:
        row("storage.capacity_gb", comps[dk]["props"]["bytes"] / 1e9, v, 0.08, "GB", src)
    for comp, key in (("cpu", "tdp_w"), ("cpu", "max_turbo_power_w"), ("cpu", "tjmax_c")):
        v, src = sv(specs.get(comp) or {}, key)
        if v is not None:
            rows.append({"item": "%s.%s" % (comp, key), "sensed": None, "public_spec": v, "unit": "W/C",
                         "match": None, "source": src, "note": "model prior only (not directly sensed)"})
    return rows


def _kib(s):
    m = re.match(r"(\d+)\s*([KMG]?)", s or "")
    return int(m.group(1)) * {"": 1, "K": 1, "M": 1024, "G": 1024 * 1024}[m.group(2)] if m else None


def load_specs():
    p = os.path.join(HERE, "public_specs.json")
    try:
        return json.load(open(p))
    except Exception:
        return None
