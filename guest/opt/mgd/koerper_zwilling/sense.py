"""koerper_zwilling/sense.py -- read-only sensing of the machine this code runs on.

Only /proc, /sys, statvfs and a few fixed read-only commands. No sudo, no writes, no network.
Nothing about the identity of the machine is written here: it is read from DMI / devicetree / sysfs.
Unreadable things are reported as {"unbekannt": reason}, never invented.
"""
import glob
import os
import re
import subprocess
import time

SYS = "/sys"
PROC = "/proc"


def rd(path, default=None):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read().strip()
    except Exception:
        return default


def rdi(path):
    v = rd(path)
    try:
        return int(v)
    except Exception:
        return None


def run(cmd, timeout=10):
    if cmd and cmd[0] == "sudo":
        raise ValueError("sudo forbidden")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.stdout if p.returncode == 0 else ""
    except Exception:
        return ""


def unknown(reason):
    return {"unbekannt": reason}


# ---------------------------------------------------------------- identity
def identity():
    dmi = SYS + "/class/dmi/id/"
    d = {k: rd(dmi + k) for k in ("sys_vendor", "product_name", "product_version", "product_family",
                                  "bios_vendor", "bios_version", "bios_date", "board_vendor",
                                  "board_name", "chassis_type")}
    d = {k: v for k, v in d.items() if v}
    dt = rd("/sys/firmware/devicetree/base/model")  # phones/SBC/arm
    if dt:
        d["devicetree_model"] = dt.strip("\x00")
    osr = {}
    for line in (rd("/etc/os-release", "") or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            osr[k] = v.strip('"')
    u = os.uname()
    d["os"] = osr.get("PRETTY_NAME")
    d["kernel"] = u.release
    d["arch"] = u.machine
    d["hostname_hash"] = __import__("hashlib").sha256(u.nodename.encode()).hexdigest()[:8]
    has_bat = bool(glob.glob(SYS + "/class/power_supply/BAT*"))
    ct = d.get("chassis_type")
    if os.path.exists("/system/build.prop") or os.environ.get("ANDROID_ROOT"):
        cls = "smartphone"
    elif ct in ("8", "9", "10", "14", "30", "31", "32") or (has_bat and ct is None):
        cls = "laptop"
    elif ct in ("3", "4", "5", "6", "7", "13", "15", "16", "23", "17", "28"):
        cls = "desktop_or_server"
    elif dt:
        cls = "embedded_or_phone_devicetree"
    else:
        cls = "unknown"
    d["device_class"] = cls
    d["class_basis"] = "chassis_type=%s battery=%s devicetree=%s" % (ct, has_bat, bool(dt))
    virt = ((rd(SYS + "/class/dmi/id/product_name", "") or "") + " " + (rd(SYS + "/class/dmi/id/sys_vendor", "") or "")).lower()
    hv = bool(re.search(r"^flags\s*:.*\bhypervisor\b", rd(PROC + "/cpuinfo", "") or "", re.M))
    d["virtualized"] = hv or any(x in virt for x in ("virtual", "vmware", "kvm", "qemu", "box"))
    if d["virtualized"] and cls in ("unknown", "desktop_or_server"):
        d["device_class"] = "virtual_machine"
        d["class_basis"] += " hypervisor_flag=%s" % hv
    return d


# ---------------------------------------------------------------- cpu
def cpu_static():
    info = rd(PROC + "/cpuinfo", "") or ""
    model = None
    flags = set()
    n_proc = 0
    for line in info.splitlines():
        if line.startswith("model name") and model is None:
            model = line.split(":", 1)[1].strip()
        if line.startswith("flags") and not flags:
            flags = set(line.split(":", 1)[1].split())
        if line.startswith("processor"):
            n_proc += 1
    if model is None:  # arm: Hardware / CPU part
        m = re.search(r"^(Hardware|Model)\s*:\s*(.+)$", info, re.M)
        model = m.group(2) if m else None
    cpus = []
    for p in sorted(glob.glob(SYS + "/devices/system/cpu/cpu[0-9]*"), key=lambda x: int(x.rsplit("cpu", 1)[1])):
        n = int(p.rsplit("cpu", 1)[1])
        c = {"cpu": n, "online": rdi(p + "/online") if os.path.exists(p + "/online") else 1,
             "core_id": rdi(p + "/topology/core_id"), "package": rdi(p + "/topology/physical_package_id"),
             "siblings": rd(p + "/topology/thread_siblings_list"),
             "fmax_khz": rdi(p + "/cpufreq/cpuinfo_max_freq"), "fmin_khz": rdi(p + "/cpufreq/cpuinfo_min_freq")}
        cpus.append(c)
    hybrid = {}
    for kind in ("cpu_core", "cpu_atom"):
        v = rd(SYS + "/devices/%s/cpus" % kind)
        if v:
            hybrid[kind] = v
    caches = {}
    for ix in glob.glob(SYS + "/devices/system/cpu/cpu0/cache/index*"):
        lvl, typ, size = rd(ix + "/level"), rd(ix + "/type"), rd(ix + "/size")
        caches["L%s%s" % (lvl, {"Data": "d", "Instruction": "i", "Unified": ""}.get(typ, ""))] = {
            "size": size, "shared_cpu_list": rd(ix + "/shared_cpu_list"),
            "line": rdi(ix + "/coherency_line_size"), "ways": rdi(ix + "/ways_of_associativity")}
    vul = {os.path.basename(v): rd(v) for v in glob.glob(SYS + "/devices/system/cpu/vulnerabilities/*")}
    return {"model": model, "logical": n_proc, "cpus": cpus, "hybrid": hybrid, "caches": caches,
            "flags_n": len(flags), "flags_has": sorted(f for f in ("avx2", "avx512f", "aes", "vmx", "sha_ni", "avx_vnni") if f in flags),
            "driver": rd(SYS + "/devices/system/cpu/cpu0/cpufreq/scaling_driver"),
            "governor": rd(SYS + "/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
            "vulnerabilities_open": sorted(k for k, v in vul.items() if v and not v.startswith(("Not affected",))),
            "vulnerabilities_n": len(vul)}


def cpu_dynamic():
    freqs = []
    for p in glob.glob(SYS + "/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        v = rdi(p)
        if v:
            freqs.append(v)
    st = (rd(PROC + "/stat", "") or "").splitlines()
    tot = None
    if st:
        a = [int(x) for x in st[0].split()[1:9]]
        tot = {"busy": sum(a) - a[3] - a[4], "all": sum(a)}
    la = (rd(PROC + "/loadavg", "0 0 0") or "0 0 0").split()
    psi = {}
    for k in ("cpu", "memory", "io"):
        m = re.search(r"some avg10=([\d.]+)", rd(PROC + "/pressure/" + k, "") or "")
        psi[k] = float(m.group(1)) if m else None
    return {"freq_khz": freqs, "stat": tot, "load1": float(la[0]), "load5": float(la[1]), "psi": psi,
            "no_turbo": rdi(SYS + "/devices/system/cpu/intel_pstate/no_turbo")}


# ---------------------------------------------------------------- memory
def mem():
    mi = {}
    for line in (rd(PROC + "/meminfo", "") or "").splitlines():
        k, _, v = line.partition(":")
        mi[k] = int(v.split()[0]) if v.split() and v.split()[0].isdigit() else None
    swaps = (rd(PROC + "/swaps", "") or "").splitlines()[1:]
    return {"kb": mi, "swaps": [s.split()[0] + ":" + s.split()[2] for s in swaps if s.split()],
            "block_bytes": int(rd(SYS + "/devices/system/memory/block_size_bytes", "0") or "0", 16) or None,
            "dimm_detail": unknown("DMI memory table needs root (dmidecode); type/speed not sensed")}


# ---------------------------------------------------------------- storage
def disks():
    out = []
    for b in sorted(glob.glob(SYS + "/block/*")):
        n = os.path.basename(b)
        if n.startswith(("loop", "ram", "zram", "dm-")):
            continue
        parts = []
        for p in sorted(glob.glob(b + "/" + n + "*")):
            if os.path.exists(p + "/size"):
                parts.append({"name": os.path.basename(p), "sectors": rdi(p + "/size")})
        out.append({"name": n, "sectors": rdi(b + "/size"), "model": rd(b + "/device/model"),
                    "rotational": rdi(b + "/queue/rotational"), "scheduler": rd(b + "/queue/scheduler"),
                    "removable": rdi(b + "/removable"), "partitions": parts})
    mounts = []
    for line in (rd(PROC + "/mounts", "") or "").splitlines():
        f = line.split()
        if len(f) > 2 and f[0].startswith("/dev/") and not f[0].startswith("/dev/loop"):
            try:
                s = os.statvfs(f[1])
                mounts.append({"dev": f[0], "mp": f[1], "fs": f[2], "total_b": s.f_blocks * s.f_frsize,
                               "avail_b": s.f_bavail * s.f_frsize})
            except Exception:
                pass
    return {"disks": out, "mounts": mounts}


# ---------------------------------------------------------------- gpu / drm
def gpu():
    out = []
    for c in sorted(glob.glob(SYS + "/class/drm/card[0-9]")):
        dev = c + "/device"
        drv = os.path.basename(os.path.realpath(dev + "/driver")) if os.path.exists(dev + "/driver") else None
        conns = []
        for k in sorted(glob.glob(c + "/" + os.path.basename(c) + "-*")):
            conns.append({"name": os.path.basename(k).split("-", 1)[1], "status": rd(k + "/status"),
                          "enabled": rd(k + "/enabled")})
        out.append({"card": os.path.basename(c), "vendor": rd(dev + "/vendor"), "device": rd(dev + "/device"),
                    "driver": drv, "connectors": conns,
                    "gt_cur_mhz": rdi(c + "/gt_cur_freq_mhz"), "gt_max_mhz": rdi(c + "/gt_max_freq_mhz"),
                    "render_node": bool(glob.glob(SYS + "/class/drm/renderD*"))})
    return out


# ---------------------------------------------------------------- sensors
def sensors():
    hw = []
    for h in sorted(glob.glob(SYS + "/class/hwmon/hwmon*")):
        chans = {}
        for t in sorted(glob.glob(h + "/temp*_input")):
            base = t[:-6]
            v = rdi(t)
            if v is not None:
                chans[(rd(base + "_label") or os.path.basename(base))] = v / 1000.0
        fans = {os.path.basename(f)[:-6]: rdi(f) for f in glob.glob(h + "/fan*_input")}
        hw.append({"hwmon": os.path.basename(h), "name": rd(h + "/name"), "temps_c": chans, "fans_rpm": fans})
    zones = []
    for z in sorted(glob.glob(SYS + "/class/thermal/thermal_zone*")):
        v = rdi(z + "/temp")
        zones.append({"zone": os.path.basename(z), "type": rd(z + "/type"), "temp_c": None if v is None else v / 1000.0})
    rapl = glob.glob(SYS + "/class/powercap/intel-rapl:[0-9]")
    rapl_ok = any(rdi(r + "/energy_uj") is not None for r in rapl)
    return {"hwmon": hw, "zones": zones, "n_cooling": len(glob.glob(SYS + "/class/thermal/cooling_device*")),
            "rapl": {"domains": len(rapl), "readable": rapl_ok} if rapl else unknown("no powercap")}


# ---------------------------------------------------------------- net / usb / pci
def net():
    out = []
    for n in sorted(glob.glob(SYS + "/class/net/*")):
        nm = os.path.basename(n)
        drv = os.path.basename(os.path.realpath(n + "/device/driver")) if os.path.exists(n + "/device/driver") else None
        out.append({"name": nm, "operstate": rd(n + "/operstate"), "mtu": rdi(n + "/mtu"), "driver": drv,
                    "speed_mbps": rdi(n + "/speed"), "wireless": os.path.exists(n + "/wireless"),
                    "rx_b": rdi(n + "/statistics/rx_bytes"), "tx_b": rdi(n + "/statistics/tx_bytes")})
    return out


def usb():
    out = []
    for d in sorted(glob.glob(SYS + "/bus/usb/devices/[0-9]*")):
        vid = rd(d + "/idVendor")
        if vid is None:
            continue
        out.append({"id": "%s:%s" % (vid, rd(d + "/idProduct")), "product": rd(d + "/product"),
                    "manufacturer": rd(d + "/manufacturer"), "path": os.path.basename(d),
                    "speed": rd(d + "/speed")})
    return out


def pci():
    names = {}
    for line in run(["lspci", "-mm", "-nn"]).splitlines():
        m = re.match(r'(\S+) "([^"]*)" "([^"]*)" "([^"]*)"', line)
        if m:
            names[m.group(1)] = (m.group(3) + " " + m.group(4)).strip()
    out = []
    for d in sorted(glob.glob(SYS + "/bus/pci/devices/*")):
        slot = os.path.basename(d)
        drv = os.path.basename(os.path.realpath(d + "/driver")) if os.path.exists(d + "/driver") else None
        out.append({"slot": slot, "id": "%s:%s" % ((rd(d + "/vendor") or "")[2:], (rd(d + "/device") or "")[2:]),
                    "class": rd(d + "/class"), "driver": drv, "name": names.get(slot[5:] if len(slot) > 7 else slot)})
    return out


# ---------------------------------------------------------------- power
def power():
    out = []
    for p in sorted(glob.glob(SYS + "/class/power_supply/*")):
        d = {"name": os.path.basename(p), "type": rd(p + "/type")}
        for k in ("status", "capacity", "energy_full_design", "energy_full", "energy_now", "voltage_now",
                  "power_now", "cycle_count", "online", "technology"):
            v = rd(p + "/" + k)
            if v is not None:
                d[k] = int(v) if v.lstrip("-").isdigit() else v
        out.append(d)
    return {"supplies": out, "platform_profile": rd(SYS + "/firmware/acpi/platform_profile")}


# ---------------------------------------------------------------- services
def services():
    def units(args):
        res = []
        for line in run(["systemctl"] + args + ["list-units", "--type=service", "--no-legend", "--plain", "--no-pager"]).splitlines():
            f = line.split(None, 4)
            if len(f) >= 4:
                res.append({"unit": f[0], "active": f[2], "sub": f[3]})
        return res
    sysu, usru = units([]), units(["--user"])
    return {"system_running": sorted(u["unit"] for u in sysu if u["sub"] == "running"),
            "system_failed": sorted(u["unit"] for u in sysu if u["active"] == "failed"),
            "user_running": sorted(u["unit"] for u in usru if u["sub"] == "running"),
            "user_failed": sorted(u["unit"] for u in usru if u["active"] == "failed")}


# ---------------------------------------------------------------- processes
def procs():
    """One row per process: pid, ppid, uid, comm, ticks, rss/anon kB, threads, cgroup unit, starttime."""
    out = []
    for d in os.listdir(PROC):
        if not d.isdigit():
            continue
        try:
            st = rd("%s/%s/stat" % (PROC, d))
            if not st:
                continue
            comm = st[st.index("(") + 1: st.rindex(")")]
            f = st[st.rindex(")") + 2:].split()
            status = rd("%s/%s/status" % (PROC, d), "") or ""
            kv = {}
            for line in status.splitlines():
                k, _, v = line.partition(":")
                kv[k] = v.strip()
            cg = rd("%s/%s/cgroup" % (PROC, d), "") or ""
            ms = re.findall(r"([^/]+\.(?:service|scope))", cg)
            m = ms[-1] if ms else None   # innermost unit, not user@UID.service
            cmd = (rd("%s/%s/cmdline" % (PROC, d), "") or "").replace("\x00", " ").strip()
            out.append({"pid": int(d), "ppid": int(f[1]), "uid": int(kv.get("Uid", "0").split()[0]), "comm": comm,
                        "state": f[0], "ticks": int(f[11]) + int(f[12]), "start": int(f[19]),
                        "kthread": kv.get("Kthread") == "1" or (int(f[1]) == 2 or int(d) == 2),
                        "rss_kb": int(kv.get("VmRSS", "0 kB").split()[0]), "anon_kb": int(kv.get("RssAnon", "0 kB").split()[0]),
                        "threads": int(kv.get("Threads", "1")), "unit": m,
                        "cmd": cmd[:160]})
        except Exception:
            continue
    return out


# ---------------------------------------------------------------- bundles
def head():
    """The 'head' of the machine, from this machine's own sysfs/files only: camera eyes (V4L2 nodes), whether pan/tilt is known,
    the IP-camera service and the avatar face assets. A camera is never opened here: PTZ is 'unbekannt' until the owner consents."""
    eyes = []
    base = "/sys/class/video4linux"
    for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        nm, ix = rd("%s/%s/name" % (base, n)), rd("%s/%s/index" % (base, n))
        if nm is not None and ix == "0":      # index 0 = the capture node of a device (the others are metadata nodes)
            eyes.append({"node": n, "name": nm})
    kam = os.path.isfile("/opt/mgd/mgd_kamera.py")
    face = os.path.isfile("/opt/mgd/assets/face.js") and os.path.isfile("/opt/mgd/assets/face.css")
    unit = os.path.expanduser("~/.config/systemd/user/pixy-kopf.service")   # existing host head service, found by file only
    steer = {"present": True, "service": "pixy-kopf", "interface": "intents in words (absicht.py), no angles; the service owns pan/tilt and its own lock"} \
        if os.path.isfile(unit) else {"present": False}
    return {"eyes": eyes, "steering": steer,
            "ptz": {"status": "unbekannt", "reason": "pan/tilt controls are visible only by opening the device (V4L2 query), which needs the owner's consent; this inventory never opens a camera"},
            "ip_camera_service": {"present": kam, "ptz_via": "ONVIF ContinuousMove, flag-file gated, off by default"} if kam else {"present": False},
            "avatar": {"present": True, "gaze": "lookAt(x,y), eased", "expression": "mouth visemes (8) + blink"} if face
                      else {"present": False, "reason": "no face assets on this machine (the avatar lives in the Machine God VM)"}}


def static_inventory():
    """Everything that defines WHAT the machine is (changes only when hardware/firmware/OS changes)."""
    return {"identity": identity(), "cpu": cpu_static(), "memory_static": {"block_bytes": mem()["block_bytes"],
            "dimm_detail": mem()["dimm_detail"]}, "storage": {"disks": disks()["disks"]}, "gpu": gpu(),
            "net": [{k: v for k, v in n.items() if k not in ("rx_b", "tx_b", "operstate")} for n in net()],
            "usb": usb(), "pci": pci(), "head": head(),
            "power": {"supplies": [{k: v for k, v in s.items() if k in ("name", "type", "energy_full_design", "technology")}
                                   for s in power()["supplies"]]},
            "sensor_layout": {"hwmon": [{"name": h["name"], "channels": sorted(h["temps_c"])} for h in sensors()["hwmon"]],
                              "zones": sorted(z["type"] or "" for z in sensors()["zones"]),
                              "rapl": sensors()["rapl"]},
            "services_system_running": services()["system_running"]}


def fast_sample():
    """Cheap dynamic channels (a few ms)."""
    t0 = time.time()
    sn = sensors()
    temps = {}
    for h in sn["hwmon"]:
        for lbl, v in h["temps_c"].items():
            temps["%s/%s" % (h["name"], lbl)] = v
    for z in sn["zones"]:
        if z["temp_c"] is not None:
            temps["zone/%s" % z["type"]] = z["temp_c"]
    cd = cpu_dynamic()
    mm = mem()["kb"]
    dv = [m for m in disks()["mounts"] if m["mp"] == "/"]
    pw = power()
    return {"ts": t0, "temps": temps, "cpu": cd, "mem": {k: mm.get(k) for k in (
        "MemTotal", "MemFree", "MemAvailable", "Buffers", "Cached", "AnonPages", "Slab", "SReclaimable", "SUnreclaim",
        "PageTables", "KernelStack", "Percpu", "Shmem", "SwapTotal", "SwapFree", "Mapped")},
        "root_used_b": (dv[0]["total_b"] - dv[0]["avail_b"]) if dv else None,
        "bat": [{k: s.get(k) for k in ("name", "status", "capacity", "power_now", "energy_now")} for s in pw["supplies"]],
        "net": {n["name"]: [n["rx_b"], n["tx_b"]] for n in net()}}
