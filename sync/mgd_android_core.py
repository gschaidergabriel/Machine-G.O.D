#!/usr/bin/env python3
"""Android workstation core (host side, stdlib only).

Lazy installer (nothing is downloaded before the user approves), sessions, the persistent virtual phone,
device + Developer-mode detection, project files/build for the in-VM agent, and the world-model sink.
Everything heavy lives under MGD_ANDROID_ROOT (default ~/Android): not in the repo, not in the VM image.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tarfile, threading, time, urllib.request, zipfile
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_android_profile as prof

HERE = Path(__file__).resolve().parent
PHONE_VENDORS = {"18d1": "Google", "04e8": "Samsung", "2717": "Xiaomi", "12d1": "Huawei", "2a70": "OnePlus",
                 "22b8": "Motorola", "0fce": "Sony", "1004": "LG", "0bb4": "HTC", "22d9": "Oppo/Realme",
                 "2970": "Nothing", "2ae5": "Fairphone", "05c6": "Qualcomm", "0e8d": "MediaTek"}
NOT_PHONE = re.compile(r"hub|camera|webcam|keyboard|mouse|bluetooth|receiver|storage|reader|audio", re.I)
DEVMODE_STEPS = ["Open Settings > About phone.", "Tap 'Build number' 7 times (enter your screen lock if asked).",
                 "Go back to Settings > System > Developer options and switch on 'USB debugging'.",
                 "Unplug and replug the cable, set USB mode to 'File transfer', and tap Allow on the phone."]
GEO_RE = re.compile(r"Location\[(\w+)\s+(-?\d+\.\d+),(-?\d+\.\d+)(?:\s+hAcc=([\d.]+))?")


def now():
    return time.time()


class Welt:
    """World-model sink: an append-only ledger (always) plus curated rows in the Machine God unified.db (best effort)."""

    def __init__(self, state, sink=None):
        self.ledger = Path(state) / "welt.jsonl"
        self.sink = sink                      # callable(memory_id, kind, subject, value) or None
        self.lock = threading.Lock()
        self.devices, self.geo, self.actions = {}, {}, deque(maxlen=20)
        self.sink_error = None
        self.ledger.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, kind, **data):
        ev = {"t": round(now(), 1), "kind": kind, **data}
        with self.lock:
            with open(self.ledger, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
            s = data.get("serial")
            if kind in ("device_connected", "device_state"):
                self.devices[s] = {**self.devices.get(s, {}), **data, "seen": ev["t"], "connected": True}
            elif kind == "device_disconnected" and s in self.devices:
                self.devices[s].update(connected=False, seen=ev["t"])
            elif kind == "geo":
                self.geo[s] = {k: data.get(k) for k in ("lat", "lon", "acc", "provider", "source")} | {"t": ev["t"]}
            elif kind not in ("devmode_prompt",):
                self.actions.append({"t": ev["t"], "kind": kind, **{k: v for k, v in data.items() if k != "text"}})
        self.push()
        return ev

    def summary(self):
        with self.lock:
            return {"devices": self.devices, "geo": self.geo, "recent_actions": list(self.actions), "ts": round(now(), 1)}

    def push(self):
        if not self.sink:
            return
        try:
            self.sink("f1-android-welt", "system", "Android workstation: devices, actions, geo",
                      json.dumps({"inhalt": self.summary()}, ensure_ascii=False))
            self.sink_error = None
        except Exception as e:                # never break the workstation because the world model is away
            self.sink_error = f"{type(e).__name__}: {e}"[:200]


def default_sink():
    """Machine God unified.db through the DB gateway client (spools writes when the VM is down)."""
    sys_path = str(HERE)
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    import mgd_dbclient
    conn = mgd_dbclient.connect() if hasattr(mgd_dbclient, "connect") else mgd_dbclient.Conn()

    def sink(mid, kind, subject, value):
        conn.execute("DELETE FROM durable_memory WHERE memory_id=?", (mid,), write=True)
        conn.execute("INSERT INTO durable_memory (memory_id, kind, subject, value) VALUES (?,?,?,?)",
                     (mid, kind, subject, value), write=True)
    return sink


class Workstation:
    def __init__(self, root=None, state=None, links=None, apps=None, adb=None, sink=None, home=None):
        self.root = Path(root or os.environ.get("MGD_ANDROID_ROOT", "~/Android")).expanduser()
        self.state = Path(state or os.environ.get("MGD_ANDROID_STATE", "~/.mgd/android")).expanduser()
        self.links_file = Path(links or os.environ.get("MGD_ANDROID_LINKS", HERE.parent / "host/android/links.json"))
        self.apps_file = Path(apps or os.environ.get("MGD_ANDROID_APPS", HERE.parent / "host/android/apps.json"))
        self.avd_home = Path(home or os.environ.get("ANDROID_AVD_HOME", "~/.android/avd")).expanduser()
        self._adb = adb or os.environ.get("MGD_ADB")
        self.state.mkdir(parents=True, exist_ok=True)
        self.welt = Welt(self.state, sink)
        self.events, self.ev_lock = [], threading.Lock()
        self.installing, self.jobs = False, {}
        self.dismissed, self.prompts_cache = set(), []
        self.meter = prof.Meter()
        self.last_scan = {"devices": [], "usb_phones": [], "prompts": []}
        self.known = self._load("devices.json", {"vidpid": []})
        self.stop = threading.Event()

    # ---------- small helpers ----------
    def _load(self, name, default):
        try:
            return json.loads((self.state / name).read_text())
        except Exception:
            return default

    def _save(self, name, obj):
        tmp = self.state / (name + ".tmp")
        tmp.write_text(json.dumps(obj, indent=1))
        os.replace(tmp, self.state / name)

    def links(self):
        return json.loads(self.links_file.read_text())

    def say(self, kind, text, **kw):
        with self.ev_lock:
            self.events.append({"i": len(self.events), "t": round(now(), 1), "kind": kind, "text": text, **kw})
        cb = getattr(self, "on_progress", None)   # "Setup everything" shows the newest line on the running step
        if cb and kind == "progress":
            cb(text)

    def events_after(self, after):
        with self.ev_lock:
            return [e for e in self.events if e["i"] > after], len(self.events) - 1

    def sdk(self):
        return self.root / "Sdk"

    def avd_name(self):
        """The virtual phone to use: the configured one, else an EXISTING AVD built on the same system image (reuse, never a second 5 GB copy)."""
        a = self.links()["avd"]
        if (self.avd_home / (a["name"] + ".ini")).exists():
            return a["name"]
        want = a["image"].replace(";", "/") + "/"
        for ini in sorted(self.avd_home.glob("*.ini")):
            try:
                if f"image.sysdir.1={want}" in (self.avd_home / (ini.stem + ".avd") / "config.ini").read_text():
                    return ini.stem
            except OSError:
                pass
        return a["name"]

    def env(self):
        e = dict(os.environ)
        e.update(JAVA_HOME=str(self.root / "jdk"), ANDROID_HOME=str(self.sdk()), ANDROID_SDK_ROOT=str(self.sdk()),
                 ANDROID_AVD_HOME=str(self.avd_home))
        e["PATH"] = os.pathsep.join([str(self.root / "jdk/bin"), str(self.sdk() / "cmdline-tools/latest/bin"),
                                     str(self.sdk() / "platform-tools"), str(self.sdk() / "emulator"),
                                     str(self.root / "gradle/bin"), e.get("PATH", "")])
        return e

    def adb_bin(self):
        if self._adb:
            return self._adb
        p = self.sdk() / "platform-tools/adb"
        return str(p) if p.exists() else (shutil.which("adb") or "adb")

    def adb(self, *args, serial=None, timeout=15, binary=False):
        cmd = [self.adb_bin()] + (["-s", serial] if serial else []) + list(args)
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout, env=self.env())
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, b"" if binary else f"{type(e).__name__}: {e}"
        out = r.stdout if binary else r.stdout.decode("utf-8", "replace")
        return r.returncode, out

    # ---------- components + status ----------
    def components(self):
        L = self.links()
        sdk = self.sdk()
        comps = [
            ("jdk", "JDK " + str(L["jdk"].get("version", "")), (self.root / "jdk/bin/java").exists(), L["jdk"].get("mb", 0)),
            ("cmdline", "Android command-line tools", (sdk / "cmdline-tools/latest/bin/sdkmanager").exists(), L["cmdline_tools"].get("mb", 0)),
        ]
        for pkg in L["sdk_packages"]:
            comps.append(("sdk:" + pkg, pkg, (sdk / pkg.replace(";", "/")).exists(), L.get("sdk_mb", {}).get(pkg, 0)))
        a = L["avd"]
        comps.append(("avd", "Virtual phone " + self.avd_name(), (self.avd_home / (self.avd_name() + ".ini")).exists(), 0))
        comps.append(("gradle", "Gradle " + str(L["gradle"].get("version", "")), (self.root / "gradle/bin/gradle").exists(), L["gradle"].get("mb", 0)))
        return [{"id": i, "label": lab, "present": p, "mb": mb} for i, lab, p, mb in comps]

    def status(self):
        comps = self.components()
        need = sum(c["mb"] for c in comps if not c["present"]) * 1024 * 1024
        free = shutil.disk_usage(self.root if self.root.exists() else self.root.parent).free
        return {"installed": all(c["present"] for c in comps), "installing": self.installing, "components": comps,
                "need_bytes": need, "free_bytes": free, "approved": bool(self._load("install.json", {}).get("approved_at")),
                "licenses": "https://developer.android.com/studio/terms", "links_updated": self.links().get("updated")}

    # ---------- lazy install (only after the user's click) ----------
    def approve(self):
        st = self.status()
        if st["installed"]:
            return {**st, "note": "already installed"}
        if self.installing:
            return {**st, "note": "install already running"}
        if st["need_bytes"] * 1.5 > st["free_bytes"]:
            return {**st, "error": "not enough free disk space for the download plus unpacking"}
        self._save("install.json", {"approved_at": round(now(), 1)})
        self.installing = True
        self.welt.emit("install_approved", need_mb=st["need_bytes"] // 1048576)
        threading.Thread(target=self._install, daemon=True).start()
        return {**self.status(), "note": "approved, installing"}

    def _download(self, label, url, dest, sha=None, algo="sha256"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        h, done, last = hashlib.new(algo), 0, 0.0
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if now() - last > 2:
                    last = now()
                    self.say("progress", f"{label}: {done >> 20} of {total >> 20 or '?'} MB", label=label, done=done, total=total)
        if sha and h.hexdigest().lower() != sha.lower():
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{label}: checksum mismatch (expected {sha[:12]}, got {h.hexdigest()[:12]})")
        os.replace(part, dest)
        return h.hexdigest()

    @staticmethod
    def _unzip(zpath, dest):
        with zipfile.ZipFile(zpath) as z:
            for info in z.infolist():
                z.extract(info, dest)
                mode = info.external_attr >> 16
                if mode:
                    os.chmod(Path(dest) / info.filename, mode & 0o7777 | 0o200)

    def _step_archive(self, key, label, url_key="url"):
        L = self.links()[key]
        dl = self.root / "dl"
        url = L[url_key]
        ext = ".tar.gz" if "tar" in url or key == "jdk" else ".zip"
        arc = dl / (key + ext)
        sha, algo = (L["sha256"], "sha256") if L.get("sha256") else (L.get("sha1"), "sha1")
        self.say("say", f"Downloading {label} ...")
        self._download(label, url, arc, sha, algo)
        tmp = self.root / ("tmp-" + key)
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        self.say("say", f"Unpacking {label} ...")
        if ext == ".zip":
            self._unzip(arc, tmp)
        else:
            with tarfile.open(arc) as t:
                t.extractall(tmp, filter="data")
        top = [p for p in tmp.iterdir()]
        return tmp, (top[0] if len(top) == 1 and top[0].is_dir() else tmp)

    def _run_logged(self, cmd, cwd=None, stdin=None, expect=None, idle_kill=90):
        p = subprocess.Popen(cmd, cwd=cwd, env=self.env(), stdin=subprocess.PIPE if stdin else None,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        if stdin:
            threading.Thread(target=lambda: (p.stdin.write(stdin), p.stdin.close()), daemon=True).start()
        last_out, last_say = now(), 0.0

        def watch():
            while p.poll() is None:                    # sdkmanager sometimes lingers after it has installed everything
                time.sleep(5)
                if expect and expect() and now() - last_out > idle_kill:
                    p.terminate()
        threading.Thread(target=watch, daemon=True).start()
        for line in p.stdout:
            last_out = now()
            line = line.strip().replace("\r", "")
            if line and now() - last_say > 3:
                last_say = now()
                self.say("progress", line[:160])
        return p.wait()

    # one fixer per part: used by the approve flow (_install) and by "Setup everything" (mgd_android_kit.Setup)
    def fix_jdk(self):
        L = self.links()
        tmp, src = self._step_archive("jdk", "JDK " + str(L["jdk"].get("version", "")))
        shutil.rmtree(self.root / "jdk", ignore_errors=True)
        shutil.move(str(src), self.root / "jdk")

    def fix_cmdline(self):
        sdk = self.sdk()
        tmp, src = self._step_archive("cmdline_tools", "Android command-line tools")
        (sdk / "cmdline-tools").mkdir(parents=True, exist_ok=True)
        shutil.rmtree(sdk / "cmdline-tools/latest", ignore_errors=True)
        shutil.move(str(src / "cmdline-tools") if (src / "cmdline-tools").exists() else str(src), sdk / "cmdline-tools/latest")

    def fix_licenses(self):
        self._run_logged([str(self.sdk() / "cmdline-tools/latest/bin/sdkmanager"), "--licenses"], stdin="y\n" * 60)

    def fix_sdk(self, pkgs):
        sdk = self.sdk()
        missing = [p for p in pkgs if not (sdk / p.replace(";", "/")).exists()]
        if not missing:
            return
        if not (sdk / "licenses/android-sdk-license").exists():
            self.fix_licenses()
        self.say("say", "Installing: " + ", ".join(missing))
        rc = self._run_logged([str(sdk / "cmdline-tools/latest/bin/sdkmanager"), "--install"] + missing,
                              expect=lambda: all((sdk / p.replace(";", "/")).exists() for p in missing))
        if not all((sdk / p.replace(";", "/")).exists() for p in missing):
            raise RuntimeError(f"sdkmanager exit {rc}, packages still missing")

    def fix_avd(self):
        a = dict(self.links()["avd"], name=self.avd_name())
        if (self.avd_home / (a["name"] + ".ini")).exists():
            return
        self.say("say", f"Creating the virtual phone {a['name']} (it keeps its apps and data like a real phone).")
        self._run_logged([str(self.sdk() / "cmdline-tools/latest/bin/avdmanager"), "create", "avd", "-n", a["name"],
                          "-k", a["image"], "-d", a["device"]], stdin="no\n")
        cfg = self.avd_home / (a["name"] + ".avd") / "config.ini"
        if cfg.exists():
            txt = cfg.read_text()
            for k, v in a.get("config", {}).items():
                txt = re.sub(rf"(?m)^{re.escape(k)}\s*=.*\n?", "", txt) + f"{k}={v}\n"
            cfg.write_text(txt)

    def fix_gradle(self):
        L = self.links()
        tmp, src = self._step_archive("gradle", "Gradle " + str(L["gradle"].get("version", "")))
        shutil.rmtree(self.root / "gradle", ignore_errors=True)
        shutil.move(str(src), self.root / "gradle")

    def _install(self):
        L, sdk = self.links(), self.sdk()
        try:
            self.say("say", "Approved. I am building the Android workstation now. Everything goes into "
                            f"{self.root}, nothing into Machine God itself.")
            if not (self.root / "jdk/bin/java").exists():
                self.fix_jdk()
            if not (sdk / "cmdline-tools/latest/bin/sdkmanager").exists():
                self.fix_cmdline()
            missing = [p for p in L["sdk_packages"] if not (sdk / p.replace(";", "/")).exists()]
            if missing:
                self.say("say", "Accepting the Android SDK licenses you approved.")
                self.fix_licenses()
                self.fix_sdk(missing)
            self.fix_avd()
            if not (self.root / "gradle/bin/gradle").exists():
                self.fix_gradle()
            for t in self.root.glob("tmp-*"):
                shutil.rmtree(t, ignore_errors=True)
            self._save("install.json", {"approved_at": self._load("install.json", {}).get("approved_at"), "installed_at": round(now(), 1)})
            self.say("done", "The workstation is ready. Starting your phone is one click, or just tell me what app to build.")
            self.welt.emit("install_done")
        except Exception as e:
            self.say("error", f"Install stopped: {type(e).__name__}: {str(e)[:300]}. Approve again to resume, finished parts are kept.")
            self.welt.emit("install_failed", error=str(e)[:200])
        finally:
            self.installing = False

    # ---------- sessions (a session = chat + projects + a phone; data stays) ----------
    def sessions(self):
        d = self._load("sessions.json", None)
        if not d:
            d = {"current": "main", "sessions": {"main": {"name": "Main phone", "avd": self.avd_name(), "created": round(now(), 1)}}}
            self._save("sessions.json", d)
        main, now_avd = d["sessions"].get("main"), self.avd_name()
        if main and main["avd"] != now_avd and not (self.avd_home / (main["avd"] + ".ini")).exists() and (self.avd_home / (now_avd + ".ini")).exists():
            main["avd"] = now_avd      # stored phone is gone, an existing one is used instead
            self._save("sessions.json", d)
        return d

    def session_new(self, name, own_phone=False):
        d = self.sessions()
        sid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "s"
        while sid in d["sessions"]:
            sid += "x"
        avd = self.avd_name()
        if own_phone:
            avd = "mgd_" + sid.replace("-", "_")
            self._clone_avd(avd)
        d["sessions"][sid] = {"name": name[:60], "avd": avd, "created": round(now(), 1)}
        d["current"] = sid
        self._save("sessions.json", d)
        (self.root / "projects" / sid).mkdir(parents=True, exist_ok=True)
        self.welt.emit("session_new", session=sid, name=name[:60], avd=avd)
        return d

    def _clone_avd(self, avd):
        base = self.avd_name()
        src, dst = self.avd_home / (base + ".avd"), self.avd_home / (avd + ".avd")
        if src.exists() and not dst.exists():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.lock", "snapshots", "multiinstance.lock"))
            ini = (self.avd_home / (base + ".ini")).read_text().replace(base, avd)
            (self.avd_home / (avd + ".ini")).write_text(ini)

    def session_use(self, sid):
        d = self.sessions()
        if sid not in d["sessions"]:
            return {"error": "no such session"}
        d["current"] = sid
        self._save("sessions.json", d)
        self.welt.emit("session_use", session=sid)
        return d

    # ---------- phone class (weak / Redmi-12 class / flagship with AI) and the load estimate ----------
    def profile_get(self, sid=None):
        d = self.sessions(); sid = sid or d["current"]; s = d["sessions"].get(sid, {})
        pid = s.get("profile") if s.get("profile") in prof.PROFILES else prof.DEFAULT
        return {"current": pid, "classes": prof.listing(), "session": sid}

    def profile_set(self, pid, sid=None):
        d = self.sessions(); sid = sid or d["current"]
        if pid not in prof.PROFILES or sid not in d["sessions"]:
            return {"error": "unknown phone class or session"}
        if self.phone_state(sid).get("running"):
            return {"error": "stop the phone first: RAM, cores and screen can only change while it is off"}
        d["sessions"][sid]["profile"] = pid
        self._save("sessions.json", d)
        self.welt.emit("phone_class", session=sid, profile=pid)
        return self.profile_get(sid)

    def metrics(self, sid=None, ai_load=0.0):
        d = self.sessions(); s = d["sessions"].get(sid or d["current"])
        if not s:
            return {"error": "no such session"}
        r = self.meter.read(s["avd"])
        if r is None:
            return {"running": False, "profile": self.profile_get(sid)["current"]}
        return {"running": True, "host_cores": round(r[0], 2), "rss_mb": round(r[1]), **prof.estimate(self.profile_get(sid)["current"], r[0], r[1], ai_load)}

    def project_dir(self, sid=None):
        sid = sid or self.sessions()["current"]
        p = self.root / "projects" / sid
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ---------- the persistent virtual phone ----------
    def emulators(self):
        rc, out = self.adb("devices")
        res = {}
        for ser in re.findall(r"^(emulator-\d+)\s+device", out, re.M):
            rc, name = self.adb("emu", "avd", "name", serial=ser)
            res[name.strip().splitlines()[0] if name.strip() else ser] = ser
        return res

    def phone_state(self, sid=None):
        d = self.sessions()
        s = d["sessions"].get(sid or d["current"])
        if not s:
            return {"error": "no such session"}
        ser = self.emulators().get(s["avd"])
        booted = False
        if ser:
            booted = self.adb("shell", "getprop", "sys.boot_completed", serial=ser)[1].strip() == "1"
        return {"avd": s["avd"], "running": bool(ser), "serial": ser, "booted": booted}

    def resources_ok(self):
        try:
            mem = dict(re.findall(r"(\w+):\s+(\d+)", Path("/proc/meminfo").read_text()))
            avail, st, sf = int(mem["MemAvailable"]), int(mem["SwapTotal"]), int(mem["SwapFree"])
        except Exception:
            return True, ""
        if avail < 3_000_000:
            return False, f"only {avail >> 10} MB RAM available (the phone needs about 3 GB)"
        if st and (st - sf) / st > 0.8:
            return False, "swap is almost full, starting the phone now could freeze the machine"
        return True, ""

    def phone_start(self, sid=None, force=False):
        if not self.status()["installed"]:
            return {"error": "workstation not installed yet"}
        ps = self.phone_state(sid)
        if ps.get("running"):
            return {**ps, "note": "already running"}
        ok, why = self.resources_ok()
        if not ok and not force:
            return {"error": why, "can_force": True}
        avd = ps["avd"]
        pid = self.profile_get(sid)["current"]
        cfg = self.avd_home / (avd + ".avd") / "config.ini"
        cold = []
        if cfg.exists():
            old = cfg.read_text(); new = prof.apply_to_config(old, pid)
            if new != old:
                cfg.write_text(new); cold = ["-no-snapshot-load"]      # a different screen/RAM cannot resume the old quickboot snapshot
        log = open(self.state / f"emulator-{avd}.log", "ab")
        # no -wipe-data and no -no-snapshot-save: userdata and the quickboot snapshot persist like a real phone
        subprocess.Popen([str(self.sdk() / "emulator/emulator"), "-avd", avd, "-no-window", "-no-boot-anim", "-gpu", "swiftshader_indirect",
                          "-netdelay", "none", "-netspeed", "full"] + cold, stdout=log, stderr=log, env=self.env(), start_new_session=True)
        self.welt.emit("phone_start", avd=avd)
        return {**ps, "note": "starting"}

    def phone_stop(self, sid=None):
        ps = self.phone_state(sid)
        if not ps.get("running"):
            return {**ps, "note": "not running"}
        self.adb("emu", "kill", serial=ps["serial"], timeout=30)        # the emulator saves its snapshot on exit
        self.welt.emit("phone_stop", avd=ps["avd"])
        return {**ps, "note": "stopping, state is saved"}

    def screen(self, serial):
        rc, png = self.adb("exec-out", "screencap", "-p", serial=serial, binary=True, timeout=20)
        return png if rc == 0 and png[:4] == b"\x89PNG" else b""

    KEY_RE = re.compile(r"^KEYCODE_[A-Z0-9_]{1,40}$")

    @staticmethod
    def _g(v):
        return max(-39.0, min(39.0, float(v)))

    def tap(self, serial, kind, **a):
        """Input for the virtual phone. Besides tap/swipe/text/key (key: KEYCODE_* only, `long` = long press): rotate (rot 0..3), accel (x,y,z in m/s2), shake."""
        if kind == "key":
            if not self.KEY_RE.match(str(a.get("key", ""))):
                return {"ok": False, "out": "key must look like KEYCODE_HOME"}
            args = ["input", "keyevent"] + (["--longpress"] if a.get("long") else []) + [str(a["key"])]
        elif kind == "rotate":
            rot = str(int(a.get("rot", 0)) % 4)
            self.adb("shell", "settings", "put", "system", "accelerometer_rotation", "0", serial=serial)
            rc, out = self.adb("shell", "settings", "put", "system", "user_rotation", rot, serial=serial)
            return {"ok": rc == 0, "out": out[:200], "rot": int(rot)}
        elif kind in ("accel", "shake"):
            seq = [(18, 9.8, 6), (-18, 9.8, -6)] * 3 if kind == "shake" else []
            seq = seq + [(0, 9.81, 0)] if kind == "shake" else [(self._g(a["x"]), self._g(a["y"]), self._g(a["z"]))]
            rc, out = 0, ""
            for i, (x, y, z) in enumerate(seq):
                rc, out = self.adb("emu", "sensor", "set", "acceleration", "%.2f:%.2f:%.2f" % (self._g(x), self._g(y), self._g(z)), serial=serial)
                if kind == "shake" and i < len(seq) - 1:
                    time.sleep(0.09)
            return {"ok": rc == 0, "out": out[:200]}
        else:
            args = {"tap": lambda: ["input", "tap", str(int(a["x"])), str(int(a["y"]))],
                    "swipe": lambda: ["input", "swipe"] + [str(int(a[k])) for k in ("x1", "y1", "x2", "y2")] + [str(int(a.get("ms", 200)))],
                    "text": lambda: ["input", "text", re.sub(r"[^A-Za-z0-9@._%-]", "", str(a["text"]).replace(" ", "%s"))[:200]]}[kind]()
        rc, out = self.adb("shell", *args, serial=serial)
        return {"ok": rc == 0, "out": out[:200]}

    # ---------- devices, Developer-mode prompt, geo ----------
    def lsusb_phones(self):
        try:
            out = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5).stdout
        except Exception:
            return []
        res = []
        for m in re.finditer(r"ID ([0-9a-f]{4}):([0-9a-f]{4})\s*(.*)", out):
            vid, pid, desc = m.groups()
            if vid in PHONE_VENDORS and not NOT_PHONE.search(desc):
                res.append({"vidpid": f"{vid}:{pid}", "vendor": PHONE_VENDORS[vid], "desc": desc.strip()})
        return res

    def adb_devices(self):
        rc, out = self.adb("devices", "-l")
        devs = []
        for m in re.finditer(r"^(\S+)\s+(device|unauthorized|offline|no permissions|recovery|authorizing)\b(.*)$", out, re.M):
            ser, st, rest = m.groups()
            model = re.search(r"model:(\S+)", rest)
            devs.append({"serial": ser, "state": st, "model": model.group(1) if model else "",
                         "virtual": ser.startswith("emulator-")})
        return devs

    def scan(self):
        """One watcher tick: returns the current devices + prompts and emits world events on changes."""
        adb_devs = self.adb_devices()
        phys = [d for d in adb_devs if not d["virtual"]]
        prompts = []
        for d in adb_devs:
            prev = self.welt.devices.get(d["serial"], {})
            if not prev.get("connected") or prev.get("state") != d["state"]:
                extra = {}
                if d["state"] == "device" and not d["virtual"]:
                    rc, v = self.adb("shell", "settings", "get", "global", "development_settings_enabled", serial=d["serial"])
                    extra["dev_mode"] = v.strip() == "1"
                    rc, v = self.adb("shell", "getprop", "ro.build.version.release", serial=d["serial"])
                    extra["android"] = v.strip()
                self.welt.emit("device_connected" if not prev.get("connected") else "device_state", **d, **extra)
                if d["state"] in ("device", "unauthorized") and not d["virtual"]:
                    self._remember_usb(len(phys))
            if d["state"] == "unauthorized":
                prompts.append({"id": "authorize:" + d["serial"], "type": "authorize", "title": "Allow this computer on your phone",
                                "text": "USB debugging is on. Look at the phone and tap 'Allow' on the USB debugging dialog."})
            elif d["state"] == "no permissions":
                prompts.append({"id": "udev:" + d["serial"], "type": "udev", "title": "The computer may not talk to this phone yet",
                                "text": "adb reports 'no permissions'. A one-time udev rule is needed (needs sudo, so only you can do it)."})
            elif d["state"] == "device" and not d["virtual"] and not prev.get("connected"):
                prompts.append({"id": "connected:" + d["serial"], "type": "connected", "title": "Phone connected",
                                "text": f"{d['model'] or d['serial']} is ready. Say 'bring the Frankenstein app to my phone' in the chat, or click Install."
                                , "serial": d["serial"]})
        for s, prev in list(self.welt.devices.items()):
            if prev.get("connected") and s not in {d["serial"] for d in adb_devs}:
                self.welt.emit("device_disconnected", serial=s)
                self.dismissed = {x for x in self.dismissed if not x.endswith(s)}
        usb = self.lsusb_phones()
        extra_usb = usb[len([d for d in phys]):] if len(usb) > len(phys) else []
        for u in extra_usb:
            if u["vidpid"] in self.known["vidpid"]:
                prompts.append({"id": "mode:" + u["vidpid"], "type": "usbmode", "title": f"{u['vendor']} phone connected, adb cannot see it",
                                "text": "Developer mode was on before. Check the cable, set USB mode to 'File transfer' and that USB debugging is still on."})
            else:
                prompts.append({"id": "devmode:" + u["vidpid"], "type": "devmode", "title": f"{u['vendor']} phone detected: enable Developer mode?",
                                "text": "I can only talk to your phone once Developer mode and USB debugging are on. Follow these steps; I notice it as soon as it works.",
                                "steps": DEVMODE_STEPS, "vidpid": u["vidpid"]})
        self.prompts_cache = [p for p in prompts if p["id"] not in self.dismissed]
        self.last_scan = {"devices": adb_devs, "usb_phones": usb, "prompts": self.prompts_cache}
        return self.last_scan

    def _remember_usb(self, nphys):
        usb = self.lsusb_phones()
        for u in usb[:max(1, nphys)]:
            if u["vidpid"] not in self.known["vidpid"]:
                self.known["vidpid"].append(u["vidpid"])
        self._save("devices.json", self.known)

    def dismiss(self, pid):
        self.dismissed.add(pid)
        if pid.startswith("devmode:"):
            self.welt.emit("devmode_prompt", vidpid=pid[8:], answer="dismissed")
        self.prompts_cache = [p for p in self.prompts_cache if p["id"] != pid]
        return {"ok": True}

    def geo(self, serial):
        rc, out = self.adb("shell", "dumpsys", "location", serial=serial, timeout=20)
        best = None
        for prov, lat, lon, acc in GEO_RE.findall(out):
            rank = {"gps": 0, "fused": 1, "network": 2}.get(prov, 3)
            if best is None or rank < best[0]:
                best = (rank, prov, float(lat), float(lon), float(acc) if acc else None)
        if not best:
            return {"error": "no location known to the device (location off or no fix yet)"}
        self.welt.emit("geo", serial=serial, lat=best[2], lon=best[3], acc=best[4], provider=best[1], source="device")
        return {"lat": best[2], "lon": best[3], "acc": best[4], "provider": best[1]}

    def set_geo(self, serial, lat, lon):
        """Emulator only: place the virtual phone somewhere (adb emu geo fix takes lon lat)."""
        rc, out = self.adb("emu", "geo", "fix", str(float(lon)), str(float(lat)), serial=serial)
        self.welt.emit("geo", serial=serial, lat=float(lat), lon=float(lon), acc=None, provider="set", source="workstation")
        return {"ok": rc == 0}

    # ---------- apps ----------
    def app_apk(self, app):
        reg = json.loads(self.apps_file.read_text())
        a = reg.get(app)
        if not a:
            return None, {"error": f"unknown app '{app}', known: {', '.join(reg)}"}
        for c in a.get("apk_candidates", []):
            p = Path(c).expanduser()
            if p.exists():
                return (a, p), None
        return None, {"error": f"no APK found for '{app}'; build it first", "looked": a.get("apk_candidates", [])}

    def install_app(self, app, serial=None):
        found, err = self.app_apk(app)
        if err:
            return err
        a, apk = found
        phys = [d for d in self.adb_devices() if d["state"] == "device"]
        if not serial:
            ph = [d for d in phys if not d["virtual"]]
            pick = ph or phys
            if len(pick) != 1:
                return {"error": "name the device: " + ", ".join(d["serial"] for d in phys) if phys else "no device connected"}
            serial = pick[0]["serial"]
        rc, out = self.adb("install", "-r", str(apk), serial=serial, timeout=300)    # -r keeps the app's data like an update
        ok = rc == 0 and "Success" in out
        self.welt.emit("install_app", serial=serial, app=app, package=a.get("package"), apk=str(apk), ok=ok)
        return {"ok": ok, "serial": serial, "apk": str(apk), "package": a.get("package"), "assumed": a.get("assumed", False),
                "out": out[-300:]}

    def run_app(self, package, serial):
        for attempt in range(2):
            rc, out = self.adb("shell", "monkey", "-p", re.sub(r"[^\w.]", "", package), "-c", "android.intent.category.LAUNCHER", "1", serial=serial, timeout=60)
            if rc == 0:
                break
            time.sleep(5)
        self.welt.emit("run_app", serial=serial, package=package, ok=rc == 0)
        return {"ok": rc == 0, "out": out[-200:]}

    # ---------- project files + builds for the in-VM agent (confined to the session's project dir) ----------
    def safe(self, rel, sid=None):
        base = self.project_dir(sid).resolve()
        p = (base / rel).resolve()
        if p != base and base not in p.parents:
            raise ValueError("path leaves the project directory")
        return p

    def file_list(self, rel="", sid=None):
        p = self.safe(rel, sid)
        return [{"name": c.name, "dir": c.is_dir(), "size": c.stat().st_size} for c in sorted(p.iterdir())
                if c.name not in ("build", ".gradle")] if p.is_dir() else []

    def file_read(self, rel, sid=None):
        return self.safe(rel, sid).read_text(errors="replace")[:400_000]

    def file_write(self, rel, text, sid=None):
        if len(text) > 2_000_000:
            raise ValueError("file too large")
        p = self.safe(rel, sid)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.welt.emit("file_write", session=sid or self.sessions()["current"], path=rel)
        return {"ok": True, "bytes": len(text)}

    def build(self, sub="", task="assembleDebug", sid=None):
        d = self.safe(sub, sid)
        if not re.fullmatch(r"[A-Za-z0-9:_.-]{1,60}", task):
            raise ValueError("bad task name")
        gw = d / "gradlew"
        cmd = [str(gw) if gw.exists() else str(self.root / "gradle/bin/gradle"), "--console=plain", "-q", task]
        jid = f"b{len(self.jobs) + 1}"
        job = self.jobs[jid] = {"id": jid, "status": "running", "log": deque(maxlen=200), "apks": []}

        def run():
            p = subprocess.Popen(cmd, cwd=d, env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                job["log"].append(line.rstrip()[:300])
            rc = p.wait()
            job["apks"] = [str(a.relative_to(self.project_dir(sid).resolve())) for a in d.glob("**/build/outputs/apk/**/*.apk")]
            job["status"] = "ok" if rc == 0 else f"failed ({rc})"
            self.welt.emit("build", task=task, project=sub or ".", status=job["status"], apks=job["apks"][:3])
        threading.Thread(target=run, daemon=True).start()
        return {"job": jid}

    def job(self, jid):
        j = self.jobs.get(jid)
        return {**j, "log": list(j["log"])[-60:]} if j else {"error": "no such job"}

    def install_apk(self, rel, serial=None, sid=None):
        apk = self.safe(rel, sid)
        if not serial:
            e = self.emulators().get(self.sessions()["sessions"][sid or self.sessions()["current"]]["avd"])
            serial = e
        if not serial:
            return {"error": "the phone is not running"}
        for attempt in range(3):   # right after boot the package manager may not be ready yet
            rc, out = self.adb("install", "-r", str(apk), serial=serial, timeout=300)
            ok = rc == 0 and "Success" in out
            if ok or attempt == 2:
                break
            time.sleep(8)
        self.welt.emit("install_apk", serial=serial, apk=rel, ok=ok)
        return {"ok": ok, "serial": serial, "out": out[-300:]}

    # ---------- background watchers ----------
    def start_background(self, scan_s=3, geo_s=300):
        def loop(fn, every):
            while not self.stop.wait(every):
                try:
                    fn()
                except Exception:
                    pass
        threading.Thread(target=loop, args=(self.scan, scan_s), daemon=True).start()

        def geo_tick():
            for d in self.adb_devices():
                if d["state"] == "device" and not d["virtual"]:
                    self.geo(d["serial"])
        threading.Thread(target=loop, args=(geo_tick, geo_s), daemon=True).start()

        def links_tick():   # weekly, only while idle; the updater is fail-safe (writes nothing if any source fails)
            upd = self.links().get("updated", "")
            age = time.time() - time.mktime(time.strptime(upd, "%Y-%m-%dT%H:%M:%SZ")) if upd else 1e9
            if age > 7 * 86400 and not self.installing:
                r = subprocess.run([sys.executable, str(HERE.parent / "tools/update_android_links.py"), "--in", str(self.links_file)],
                                   capture_output=True, text=True, timeout=120)
                self.welt.emit("links_update", ok=r.returncode == 0, auto=True)
        threading.Thread(target=loop, args=(links_tick, 6 * 3600), daemon=True).start()
