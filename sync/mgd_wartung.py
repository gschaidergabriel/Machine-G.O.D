#!/usr/bin/env python3
"""Maintenance bridge for the Desk page "Wartung / Maintenance" (host side, loopback only, stdlib).

Shows measured state (disk, big directories, caches, RAM/swap, load, temps, failed user units, journal, backups,
worktrees, VM snapshots) and runs a few SAFE actions, each as preview first (dry run is the default) and only
after a click with the preview's nonce:
  - clean = delete the CONTENTS of a fixed list of regenerable cache directories (pip, uv, npm, cargo, go, gradle,
    thumbnails, browser caches) and empty the trash; skipped while the tool that owns the cache is running
  - journal = journalctl --user --vacuum-time
  - trash = move a listed backup / old VM snapshot to the trash (never deletes), only after the items are confirmed
  - unit = restart one failed systemd --user unit; kill = SIGTERM one PID the user clicked (never MG, VMs, session)
Never: sudo, live VM images, databases, unified.db, the vault, model files, worktrees, repos. Those are listed with
their size and "Gabriel decides" plus the command he could run himself.
Every action is logged with freed bytes to $MGD_HOME/wartung/actions.jsonl.

  python3 sync/mgd_wartung.py serve [PORT]     default 8883, 127.0.0.1 only
  python3 sync/mgd_wartung.py state            measured state as JSON (no du of $HOME)
"""
import json, os, re, secrets, shutil, signal, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

H = Path(os.environ.get("MGD_WARTUNG_HOME_DIR", "~")).expanduser()           # the user's home (tests point it elsewhere)
MGD = Path(os.environ.get("MGD_HOME", str(H / "mgd"))).expanduser()
LOGDIR = Path(os.environ.get("MGD_WARTUNG_LOG", str(MGD / "wartung"))).expanduser()
PORT = int(os.environ.get("MGD_WARTUNG_PORT", "8883"))
ORIGINS = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost")
           for p in (os.environ.get("MGD_GUI_PORT", "8861"), os.environ.get("MGD_DESK_PORT", "8874"), "8874", "8875", "8867")}

# ---------- safety filter (pure; tests/test_mgd_wartung.py proves it) ----------
# Never selectable for ANY action, whatever the path looks like: live data, secrets, code, VM disks, models.
PROTECTED_DIRS = [".local/share/agentzero", ".claude", ".config/frank_vault", ".last-resort", ".ssh", ".gnupg",
                  ".password-store", ".mozilla", ".config/google-chrome", ".config/chromium", "repos", "mgd/secret",
                  "mgd/engines", "mgd/run", ".local/share/keyrings", "omegacv1-ship", "frankenstein-3.0", ".frankenstein3"]
PROTECTED_NAME = re.compile(r"(^unified\.db|\.db$|\.db-wal$|\.db-shm$|\.sqlite3?$|\.sqlite3?-\w+$|\.img$|\.qcow2$|\.vdi$|\.vmdk$"
                            r"|\.gguf$|\.safetensors$|\.onnx$|\.ckpt$|\.pt$|\.pth$|^keys\.env$|\.env$|\.pem$|\.key$|^id_[a-z0-9]+$)", re.I)
# Only these may be emptied (contents deleted). Regenerable by the tool that made them.
CACHES = [  # id, path relative to home, label, process names that must not run while cleaning
    ("pip", ".cache/pip", "pip cache", ("pip", "pip3")),
    ("uv", ".cache/uv", "uv cache", ("uv",)),
    ("npm", ".npm/_cacache", "npm cache", ("npm", "npx")),
    ("cargo", ".cargo/registry/cache", "cargo download cache", ("cargo", "rustc")),
    ("cargosrc", ".cargo/registry/src", "cargo unpacked sources", ("cargo", "rustc")),
    ("go", ".cache/go-build", "Go build cache", ("go",)),
    ("gradle", ".gradle/caches", "Gradle caches (Android builds download again)", ("java", "gradle", "GradleDaemon", "kotlin-daemon")),
    ("thumbs", ".cache/thumbnails", "thumbnails", ()),
    ("chrome", ".cache/google-chrome", "Chrome cache", ("chrome", "google-chrome")),
    ("chromium", ".cache/chromium", "Chromium cache", ("chromium", "chromium-browser")),
    ("firefox", ".cache/mozilla", "Firefox cache", ("firefox",)),
    ("trash", ".local/share/Trash", "Trash (deleted for good)", ()),
]
# Real data that may only be MOVED to the trash, after the listed items are confirmed one by one.
TRASH_ROOTS = ["backups", "mgd/backups"]
SNAP_RE = re.compile(r"^(brain|data)\.img\.[\w.-]+$")   # old VM snapshots next to the live disks (~/mgd/brain.img.before-x)


def _rd(p, b=False):
    with open(p, "rb" if b else "r") as fh:
        return fh.read()


def _rel(p):
    try:
        return Path(os.path.realpath(p)).relative_to(os.path.realpath(H))
    except ValueError:
        return None


def protected(path):
    """(True, reason) if path may never be selected. Resolves symlinks first, so a link cannot smuggle a target."""
    p = str(path)
    if not p or "\x00" in p or ".." in Path(p).parts:
        return True, "bad path"
    if os.path.islink(p):
        return True, "symlink"
    rel = _rel(p)
    if rel is None:
        return True, "outside home"
    if str(rel) in (".", ""):
        return True, "home itself"
    r = rel.as_posix()
    for d in PROTECTED_DIRS:
        if r == d or r.startswith(d + "/"):
            return True, "protected: ~/" + d
    for part in rel.parts:
        if PROTECTED_NAME.search(part):
            return True, "protected name: " + part
    if rel.parts[0] == "mgd" and len(rel.parts) == 2 and rel.parts[1] in ("brain.img", "data.img"):
        return True, "live VM disk"
    return False, ""


def cache_target(cid):
    """Path of a whitelisted cache id or None. Nothing but these ids can ever be emptied."""
    for c in CACHES:
        if c[0] == cid:
            return H / c[1]
    return None


def trashable(path):
    """(True, '') only for a direct child of a TRASH_ROOT or an old VM snapshot file in ~/mgd, never protected, never open."""
    bad, why = protected(path)
    if bad:
        return False, why
    rel = _rel(path)
    parent = rel.parent.as_posix()
    ok = parent in TRASH_ROOTS or (parent == "mgd" and SNAP_RE.match(rel.name))
    if not ok:
        return False, "not a backup or snapshot"
    if not os.path.exists(path):
        return False, "gone"
    if os.path.isdir(path):
        n = 0
        for root, dirs, files in os.walk(path):
            for f in files + dirs:
                n += 1
                if n > 20000:
                    return False, "too many files to verify (Gabriel decides)"
                if PROTECTED_NAME.search(f):
                    return False, "contains " + f + " (Gabriel decides)"
    if is_open(path):
        return False, "in use by a running process"
    return True, ""


def is_open(path):
    """True if any process of ours has the path (or a file below it) open or mapped. Cheap enough for a handful of items."""
    rp = os.path.realpath(path)
    me = os.getpid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == me:
            continue
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                try:
                    t = os.readlink(f"/proc/{pid}/fd/{fd}")
                except OSError:
                    continue
                if t == rp or t.startswith(rp + "/"):
                    return True
            with open(f"/proc/{pid}/maps", "rb") as fh:
                if rp.encode() in fh.read():
                    return True
        except OSError:
            continue
    return False


# ---------- measuring ----------
def run(cmd, t=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=t)
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def du(path, t=180):
    """Bytes under path, low I/O priority. None if unreadable or too slow."""
    if not os.path.exists(path):
        return 0
    rc, out, _ = run(["nice", "-n19", "ionice", "-c3", "du", "-sxb", str(path)], t)
    try:
        return int(out.split()[0])
    except (ValueError, IndexError):
        return None


def disk():
    st = os.statvfs(str(H))
    tot, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    return {"path": str(H), "total": tot, "free": free, "used": tot - st.f_bfree * st.f_frsize, "pct": round(100 * (tot - free) / tot, 1) if tot else 0}


def meminfo():
    m = {}
    for ln in _rd("/proc/meminfo").splitlines():
        k, v = ln.split(":", 1)
        m[k] = int(v.split()[0]) * 1024
    la = _rd("/proc/loadavg").split()
    return {"ram_total": m["MemTotal"], "ram_avail": m["MemAvailable"], "swap_total": m["SwapTotal"], "swap_free": m["SwapFree"],
            "load": [float(x) for x in la[:3]], "cpus": os.cpu_count()}


def temps():
    out = []
    for hw in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            name = (hw / "name").read_text().strip()
        except OSError:
            continue
        for f in sorted(hw.glob("temp*_input")):
            try:
                v = int(f.read_text()) / 1000
            except (OSError, ValueError):
                continue
            lab = f.with_name(f.name.replace("_input", "_label"))
            out.append({"sensor": name + ("/" + lab.read_text().strip() if lab.exists() else ""), "c": v})
    return out[:16]


def smart():
    """SMART without sudo where possible; otherwise the command Gabriel can run."""
    devs = sorted(p.name for p in Path("/sys/class/nvme").glob("nvme*")) if Path("/sys/class/nvme").exists() else []
    res = []
    for d in devs:
        model = ""
        try:
            model = (Path("/sys/class/nvme") / d / "model").read_text().strip()
        except OSError:
            pass
        rc, out, err = run(["smartctl", "-H", "-j", "/dev/" + d], 15) if shutil.which("smartctl") else (127, "", "smartctl not installed")
        ok = None
        if rc in (0, 4) and out:
            try:
                ok = json.loads(out).get("smart_status", {}).get("passed")
            except ValueError:
                pass
        need = "sudo smartctl -a /dev/" + d if shutil.which("smartctl") else "sudo apt install smartmontools && sudo smartctl -a /dev/" + d
        res.append({"dev": d, "model": model, "passed": ok, "note": "" if ok is not None else "unknown without sudo (Gabriel): " + need})
    return res


def failed_units():
    rc, out, _ = run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], 10)
    return [ln.split()[0] for ln in out.splitlines() if ln.strip() and ln.split()[0].endswith((".service", ".timer", ".socket", ".mount"))]


def journal_usage():
    rc, out, err = run(["journalctl", "--user", "--disk-usage"], 15)
    m = re.search(r"take up ([\d.]+)([KMGT]?)B?", out + err)
    if not m:
        return {"bytes": None, "text": (out + err).strip()[:200]}
    mul = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}[m.group(2)]
    return {"bytes": int(float(m.group(1)) * mul), "text": out.strip()[:200]}


def procs_running(names):
    if not names:
        return []
    hit = set()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            comm = _rd(f"/proc/{pid}/comm").strip()
            cmd = _rd(f"/proc/{pid}/cmdline", True).replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        for n in names:
            argv0 = os.path.basename(cmd.split(" ")[0])
            if comm == n[:15] or argv0 == n or (n in ("GradleDaemon", "kotlin-daemon") and n in cmd):
                hit.add(n)
    return sorted(hit)


PROC_KEEP = re.compile(r"qemu|mgd|machine-g|entityos|systemd|gnome|Xwayland|Xorg|wayland|pipewire|wireplumber|pulse|dbus|ssh|"
                       r"tailscale|claude|Claude|frank|omega|retina|vision|cortex|agentzero|llama-server|ollama|gdm|polkit|keyring|ibus|mutter|sddm|kwin|plasma|login", re.I)


def top_procs(n=12):
    me, uid = os.getpid(), os.getuid()
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) in (me, 1):
            continue
        try:
            st = os.stat(f"/proc/{pid}")
            if st.st_uid != uid:
                continue
            rss = 0
            for ln in _rd(f"/proc/{pid}/status").splitlines():
                if ln.startswith("VmRSS:"):
                    rss = int(ln.split()[1]) * 1024
            cmd = _rd(f"/proc/{pid}/cmdline", True).replace(b"\0", b" ").decode(errors="replace").strip()
            comm = _rd(f"/proc/{pid}/comm").strip()
        except OSError:
            continue
        if not cmd:
            continue
        try:
            cg = _rd(f"/proc/{pid}/cgroup").strip().rsplit("/", 1)[-1]
        except OSError:
            cg = ""
        svc = cg.endswith(".service")   # a systemd service (FranKenstein organs, MG bridges, daemons): never killed from here
        out.append({"pid": int(pid), "rss": rss, "comm": comm, "cmd": cmd[:160], "unit": cg,
                    "protected": svc or bool(PROC_KEEP.search(comm + " " + cmd))})
    return sorted(out, key=lambda x: -x["rss"])[:n]


def git_worktrees():
    res = []
    for repo in sorted(H.glob("repos/github_all/*/.git")):
        rc, out, _ = run(["git", "-C", str(repo.parent), "worktree", "list", "--porcelain"], 10)
        for blk in out.split("\n\n"):
            m = re.search(r"^worktree (.+)$", blk, re.M)
            if m and m.group(1) != str(repo.parent):
                b = re.search(r"^branch refs/heads/(.+)$", blk, re.M)
                p = Path(m.group(1))
                res.append({"path": str(p), "repo": repo.parent.name, "branch": b.group(1) if b else "(detached)",
                            "mtime": p.stat().st_mtime if p.exists() else 0, "cmd": "git -C %s worktree remove %s" % (repo.parent, p)})
    return res


def listing(root, pat=None):
    out = []
    if not root.is_dir():
        return out
    for p in sorted(root.iterdir()):
        if pat and not pat.match(p.name):
            continue
        try:
            st = p.lstat()
        except OSError:
            continue
        out.append({"path": str(p), "name": p.name, "mtime": st.st_mtime, "bytes": None, "trash_ok": None, "why": "measuring"})
    return out


# ---------- cached slow measurements (du), done in a background thread at idle I/O priority ----------
SLOW = {"home": None, "cache": None, "items": {}, "at": 0, "busy": False}
LOCK = threading.Lock()


def measure_slow(force=False):
    with LOCK:
        if SLOW["busy"] or (not force and time.time() - SLOW["at"] < 1800 and SLOW["home"] is not None):
            return
        SLOW["busy"] = True

    def work():
        try:
            items = {}
            for c in CACHES:
                items["cache:" + c[0]] = du(H / c[1])
            for e in [e for r in TRASH_ROOTS for e in listing(H / r)] + listing(MGD, SNAP_RE):
                items[e["path"]] = du(e["path"], 300)
                items["ok:" + e["path"]] = trashable(e["path"])   # walks the dir and /proc: slow, so cached here
            for w in git_worktrees():
                items[w["path"]] = du(w["path"])
            SLOW["items"] = items
            cache = []
            if (H / ".cache").is_dir():
                for p in (H / ".cache").iterdir():
                    if p.is_dir() and not p.is_symlink():
                        cache.append([p.name, du(p)])
            SLOW["cache"] = sorted([c for c in cache if c[1]], key=lambda x: -x[1])[:15]
            rc, out, _ = run(["nice", "-n19", "ionice", "-c3", "du", "-xb", "-d1", str(H)], 900)
            home = []
            for ln in out.splitlines():
                b, _, p = ln.partition("\t")
                if p and p != str(H) and b.isdigit():
                    home.append([os.path.basename(p), int(b)])
            SLOW["home"] = sorted(home, key=lambda x: -x[1])[:20]
            SLOW["at"] = time.time()
        finally:
            SLOW["busy"] = False

    threading.Thread(target=work, daemon=True).start()


def state(slow=True):
    if slow:
        measure_slow()
    it = SLOW["items"]
    caches = []
    for cid, rel, label, procs in CACHES:
        p = H / rel
        caches.append({"id": cid, "path": str(p), "label": label, "exists": p.exists(), "bytes": it.get("cache:" + cid), "busy": procs_running(procs)})
    backups = [e for r in TRASH_ROOTS for e in listing(H / r)]
    snaps = listing(MGD, SNAP_RE)
    for e in backups + snaps:
        e["bytes"] = it.get(e["path"])
        if "ok:" + e["path"] in it:
            e["trash_ok"], e["why"] = it["ok:" + e["path"]]
    live_imgs = [{"path": str(p), "bytes": p.stat().st_size, "why": "live VM disk (never touched)"} for p in sorted(MGD.glob("*.img"))]
    wts = git_worktrees()
    for w in wts:
        w["bytes"] = it.get(w["path"])
    apt = Path("/var/cache/apt/archives")
    apt_b = sum(f.stat().st_size for f in apt.glob("*.deb")) if apt.is_dir() else 0
    containers = []
    for tool in ("docker", "podman"):
        if shutil.which(tool):
            rc, out, err = run([tool, "system", "df"], 20)
            containers.append({"tool": tool, "text": (out or err).strip()[:600], "cmd": tool + " image prune"})
    return {"disk": disk(), "mem": meminfo(), "temps": temps(), "units": failed_units(), "journal": journal_usage(),
            "caches": caches, "backups": backups, "snapshots": snaps, "live_images": live_imgs, "worktrees": wts,
            "apt": {"bytes": apt_b, "cmd": "sudo apt-get clean"}, "containers": containers, "procs": top_procs(),
            "home_dirs": SLOW["home"], "cache_dirs": SLOW["cache"], "measured_at": SLOW["at"], "measuring": SLOW["busy"],
            "log": str(LOGDIR / "actions.jsonl")}


# ---------- actions: preview -> nonce -> run ----------
PREVIEWS = {}   # nonce -> {kind, items, at}


def log(entry):
    LOGDIR.mkdir(parents=True, exist_ok=True)
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(LOGDIR / "actions.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def _plan_clean(cid):
    p = cache_target(cid)
    if p is None:
        return {"error": "unknown cache id"}
    bad, why = protected(p)
    if bad:
        return {"error": why}
    busy = procs_running(next(c[3] for c in CACHES if c[0] == cid))
    if busy:
        return {"error": "skipped: %s is running, try again when it is closed" % ", ".join(busy)}
    if not p.is_dir():
        return {"error": "not present"}
    n, b, skipped = 0, 0, 0
    for root, dirs, fs in os.walk(p):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in fs:
            fp = os.path.join(root, f)
            if PROTECTED_NAME.search(f):
                skipped += 1
                continue
            try:
                b += os.lstat(fp).st_blocks * 512
            except OSError:
                continue
            n += 1
    return {"kind": "clean", "id": cid, "path": str(p), "files": n, "bytes": b, "skipped_protected": skipped}


def preview(kind, b):
    if kind == "clean":
        r = _plan_clean(str(b.get("id", "")))
    elif kind == "journal":
        days = max(3, min(365, int(b.get("days", 14))))
        ju = journal_usage()
        r = {"kind": "journal", "days": days, "bytes_now": ju["bytes"], "cmd": "journalctl --user --vacuum-time=%dd" % days,
             "note": "only user journal files older than %d days are removed; the exact amount is measured after the run" % days}
    elif kind == "trash":
        items, refused = [], []
        for path in (b.get("paths") or [])[:50]:
            ok, why = trashable(str(path))
            (items if ok else refused).append({"path": str(path), "why": why})
        for i in items:
            i["bytes"] = du(i["path"], 300)
        r = {"kind": "trash", "items": items, "refused": refused, "bytes": sum(i["bytes"] or 0 for i in items),
             "note": "moved to the trash only, nothing is deleted; space comes back when Gabriel empties the trash"}
        if not items:
            r["error"] = "nothing trashable selected"
    elif kind == "unit":
        u = str(b.get("unit", ""))
        r = {"kind": "unit", "unit": u, "cmd": "systemctl --user restart " + u} if u in failed_units() else {"error": "not a failed user unit"}
    elif kind == "kill":
        pid = int(b.get("pid", 0))
        pr = [x for x in top_procs(40) if x["pid"] == pid]
        if not pr:
            r = {"error": "pid not in the list"}
        elif pr[0]["protected"]:
            r = {"error": "protected process (MG, VM, session): never killed here"}
        else:
            r = {"kind": "kill", "pid": pid, "comm": pr[0]["comm"], "cmd": pr[0]["cmd"], "rss": pr[0]["rss"], "start": _pstart(pid)}
    else:
        r = {"error": "unknown action"}
    if "error" in r:
        return r
    nonce = secrets.token_hex(12)
    PREVIEWS[nonce] = {"r": r, "at": time.time()}
    for k in [k for k, v in PREVIEWS.items() if time.time() - v["at"] > 600]:
        PREVIEWS.pop(k, None)
    r["nonce"] = nonce
    r["dry_run"] = True
    return r


def _pstart(pid):
    try:
        return _rd(f"/proc/{pid}/stat").rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def _empty_dir(p):
    """Delete everything below p (not p itself), never following symlinks, skipping protected names. Returns errors."""
    errs = 0
    rp = os.path.realpath(p)
    for root, dirs, fs in os.walk(p, topdown=False):
        rr = os.path.realpath(root)
        if rr != rp and not rr.startswith(rp + os.sep):
            continue
        for f in fs:
            if PROTECTED_NAME.search(f):
                continue
            try:
                os.unlink(os.path.join(root, f))
            except OSError:
                errs += 1
        for d in dirs:
            dp = os.path.join(root, d)
            try:
                os.unlink(dp) if os.path.islink(dp) else os.rmdir(dp)
            except OSError:
                pass   # not empty (protected file kept) or busy
    return errs


def _to_trash(path):
    """freedesktop trash move (same filesystem rename), with a .trashinfo so it can be restored from the file manager."""
    tr = H / ".local/share/Trash"
    (tr / "files").mkdir(parents=True, exist_ok=True)
    (tr / "info").mkdir(parents=True, exist_ok=True)
    name, i = os.path.basename(path), 1
    while (tr / "files" / name).exists() or (tr / "info" / (name + ".trashinfo")).exists():
        i += 1
        name = "%s.%d" % (os.path.basename(path), i)
    from urllib.parse import quote
    (tr / "info" / (name + ".trashinfo")).write_text("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (quote(os.path.abspath(path)), time.strftime("%Y-%m-%dT%H:%M:%S")))
    os.rename(path, tr / "files" / name)
    return str(tr / "files" / name)


def execute(nonce):
    pv = PREVIEWS.pop(str(nonce or ""), None)
    if not pv or time.time() - pv["at"] > 600:
        return {"error": "preview expired, make a new preview"}
    r = pv["r"]
    kind = r["kind"]
    free0 = disk()["free"]
    res = {"kind": kind}
    if kind == "clean":
        again = _plan_clean(r["id"])          # re-check: the filter and the running-process check apply at run time too
        if "error" in again:
            return again
        errs = _empty_dir(again["path"])
        after = du(again["path"]) or 0
        res.update(id=r["id"], path=again["path"], bytes_before=again["bytes"], bytes_after=after, errors=errs)
    elif kind == "journal":
        rc, out, err = run(["journalctl", "--user", "--vacuum-time=%dd" % r["days"]], 120)
        after = journal_usage()["bytes"]
        res.update(rc=rc, text=(out + err).strip()[-400:], bytes_before=r["bytes_now"], bytes_after=after)
    elif kind == "trash":
        moved, refused = [], []
        for i in r["items"]:
            ok, why = trashable(i["path"])
            if not ok:
                refused.append({"path": i["path"], "why": why}); continue
            try:
                moved.append({"path": i["path"], "to": _to_trash(i["path"]), "bytes": i["bytes"]})
            except OSError as e:
                refused.append({"path": i["path"], "why": str(e)})
        res.update(moved=moved, refused=refused, note="in the trash, restorable; space is freed when the trash is emptied")
    elif kind == "unit":
        if r["unit"] not in failed_units():
            return {"error": "unit is no longer failed"}
        rc, out, err = run(["systemctl", "--user", "restart", r["unit"]], 60)
        time.sleep(1)
        rc2, st, _ = run(["systemctl", "--user", "is-active", r["unit"]], 10)
        res.update(unit=r["unit"], rc=rc, err=err.strip()[-300:], active=st.strip())
    elif kind == "kill":
        if _pstart(r["pid"]) != r["start"]:
            return {"error": "process changed or ended (pid reused?)"}
        try:
            os.kill(r["pid"], signal.SIGTERM)
            res.update(pid=r["pid"], comm=r["comm"], signal="TERM")
        except OSError as e:
            return {"error": str(e)}
    time.sleep(0.3)
    res["freed_bytes"] = max(0, disk()["free"] - free0)
    res["dry_run"] = False
    log(dict(res))
    return res


def health():
    d, m = disk(), meminfo()
    t = temps()
    checks = [
        {"name": "disk", "ok": d["pct"] < 90, "warn": d["pct"] >= 90, "text": "%.1f%% used, %.1f GB free" % (d["pct"], d["free"] / 1e9)},
        {"name": "ram", "ok": m["ram_avail"] / m["ram_total"] > 0.15, "text": "%.1f of %.1f GB available" % (m["ram_avail"] / 1e9, m["ram_total"] / 1e9)},
        {"name": "swap", "ok": not m["swap_total"] or m["swap_free"] / m["swap_total"] > 0.2, "text": "%.1f of %.1f GB free" % (m["swap_free"] / 1e9, m["swap_total"] / 1e9)},
        {"name": "load", "ok": m["load"][1] < m["cpus"], "text": "%.1f / %.1f / %.1f on %d CPUs" % (*m["load"], m["cpus"])},
        {"name": "temps", "ok": all(x["c"] < 90 for x in t), "text": ", ".join("%s %.0f°C" % (x["sensor"], x["c"]) for x in sorted(t, key=lambda x: -x["c"])[:4]) or "no sensors readable"},
        {"name": "units", "ok": not failed_units(), "text": ", ".join(failed_units()) or "none failed"},
    ]
    sm = smart()
    checks.append({"name": "smart", "ok": bool(sm) and all(s["passed"] is True for s in sm),
                   "text": "; ".join("%s %s: %s" % (s["dev"], s["model"], "passed" if s["passed"] else s["note"]) for s in sm) or "no NVMe found"})
    return {"checks": checks, "at": time.time()}


class Hd(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        org = self.headers.get("Origin", "")
        if org in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", org)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _ok(self):
        org = self.headers.get("Origin", "")
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost") and (org in ORIGINS or not org) and self.headers.get("X-MGD") == "1"

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/health":
            return self._send(200, {"ok": True})
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        if p == "/wartung/state":
            return self._send(200, state())
        if p == "/wartung/health":
            return self._send(200, health())
        if p == "/wartung/log":
            f = LOGDIR / "actions.jsonl"
            lines = f.read_text().splitlines()[-30:] if f.exists() else []
            return self._send(200, {"entries": [json.loads(x) for x in lines if x.strip()]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._ok() or not self.headers.get("Origin"):
            return self._send(403, {"error": "forbidden"})
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 65536)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        p = self.path
        try:
            if p == "/wartung/preview":
                return self._send(200, preview(str(b.get("kind", "")), b))
            if p == "/wartung/run":
                if b.get("dry_run", True) is not False:
                    return self._send(400, {"error": "dry_run is the default; send dry_run:false with the preview nonce"})
                return self._send(200, execute(b.get("nonce")))
            if p == "/wartung/measure":
                measure_slow(force=True)
                return self._send(200, {"measuring": True})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "not found"})


def serve(port=PORT):
    print("mgd_wartung on 127.0.0.1:%d" % port, flush=True)
    measure_slow()
    ThreadingHTTPServer(("127.0.0.1", port), Hd).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else PORT)
    elif sys.argv[1:2] == ["state"]:
        print(json.dumps(state(slow=False), indent=1))
    else:
        print(__doc__)
