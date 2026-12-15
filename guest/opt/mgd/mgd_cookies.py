#!/usr/bin/env python3
"""MGD host side: let the OWNER move his own Chrome logins (cookies) into Machine God's Chrome (~/mgd/chrome-agent), then let Machine God set itself up.

Runs on the HOST inside the mgd_browser bridge, stdlib only. Rules, all enforced here and not in the GUI:
  * cookie VALUES are never read into this process, never returned, never logged: rows are copied by SQL inside SQLite (still encrypted by Chrome)
  * only the domains the owner ticked are copied; passwords, history and everything else in the profile are never touched
  * a native desktop dialog (zenity, host display) must be answered YES by a human before anything is copied; no dialog / no display / no answer = refused,
    so nothing running in the VM can trigger a transfer by itself
  * MGD's Chrome is stopped for the copy; its old Cookies file is saved next to it first (Cookies.bak-<time>); the transfer MERGES, it does not wipe
  * the audit line holds profile dir, domain names and counts only
"""
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time

HOME = os.path.expanduser("~")
SRC_ROOT = os.environ.get("MGD_SRC_CHROME", os.path.join(HOME, ".config", "google-chrome"))
MGD_HOME = os.environ.get("MGD_HOME", os.path.join(HOME, "mgd"))
DEST_PROFILE = os.path.join(MGD_HOME, "chrome-agent", "Default")
TWO_LEVEL = {"co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "co.nz", "com.br", "co.in", "com.cn", "com.tr"}
PRESETS = {"ChatGPT / OpenAI": ["chatgpt.com", "openai.com"], "Grok / X": ["grok.com", "x.com", "x.ai"]}


def _cookie_file(profile_dir):
    for rel in ("Network/Cookies", "Cookies"):
        p = os.path.join(profile_dir, rel)
        if os.path.isfile(p):
            return p
    return None


def profiles():
    """[{dir, name, has_cookies}] from Chrome's Local State (names only)."""
    try:
        with open(os.path.join(SRC_ROOT, "Local State")) as f:
            cache = json.load(f).get("profile", {}).get("info_cache", {})
    except (OSError, ValueError):
        cache = {}
    return [{"dir": d, "name": str(v.get("name") or d)[:60], "has_cookies": bool(_cookie_file(os.path.join(SRC_ROOT, d)))} for d, v in sorted(cache.items())]


def _profile_dir(profile):
    if profile not in {p["dir"] for p in profiles()}:
        raise ValueError("unknown Chrome profile")
    return os.path.join(SRC_ROOT, profile)


def _snapshot(path, td):
    """Copy a (possibly in-use) Cookies db with its journal/wal so SQLite sees a consistent state."""
    dst = os.path.join(td, "c.db")
    for suf in ("", "-journal", "-wal", "-shm"):
        if os.path.isfile(path + suf):
            shutil.copy2(path + suf, dst + suf)
    return dst


def base_domain(host):
    h = host.lstrip(".").lower()
    parts = h.split(".")
    if len(parts) <= 2 or re.fullmatch(r"[0-9.]+", h):
        return h
    return ".".join(parts[-3:]) if ".".join(parts[-2:]) in TWO_LEVEL else ".".join(parts[-2:])


def sites(profile):
    """[{domain, count}] biggest first. Domain names and counts only, never values."""
    src = _cookie_file(_profile_dir(profile))
    if not src:
        return []
    with tempfile.TemporaryDirectory() as td:
        db = sqlite3.connect(_snapshot(src, td))
        try:
            rows = db.execute("SELECT host_key, COUNT(*) FROM cookies GROUP BY host_key").fetchall()
        finally:
            db.close()
    agg = {}
    for h, n in rows:
        agg[base_domain(h)] = agg.get(base_domain(h), 0) + n
    return [{"domain": d, "count": n} for d, n in sorted(agg.items(), key=lambda kv: (-kv[1], kv[0]))][:500]


def _clean_domains(domains):
    out = []
    for d in domains or []:
        d = str(d).strip().lstrip(".").lower()
        if re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", d) and d not in out:
            out.append(d)
    return out[:300]


def zenity_confirm(text):
    """Native dialog on the host display. True only when a human clicks Yes; anything else (no display, no zenity, timeout, No) is False."""
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    try:
        r = subprocess.run(["zenity", "--question", "--title=Machine God: move logins", "--width=520", "--timeout=120", "--ok-label=Yes, copy them",
                            "--cancel-label=No", "--text=" + text], env=env, capture_output=True, timeout=130)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _agent_pids():
    pids = []
    for p in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(p, "rb") as f:
                c = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        if ("--user-data-dir=" + os.path.join(MGD_HOME, "chrome-agent")) in c.split("\0"):
            pids.append(int(p.split("/")[2]))
    return pids


def stop_agent_chrome():
    import signal
    for pid in _agent_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(30):
        if not _agent_pids():
            return True
        time.sleep(0.3)
    return not _agent_pids()


def _like(domains):
    cond = " OR ".join("(lower(ltrim(host_key,'.'))=? OR lower(host_key) LIKE ?)" for _ in domains)
    args = []
    for d in domains:
        args += [d, "%." + d]
    return cond, args


_BUSY = threading.Lock()


def transfer(profile, domains, audit=None, confirm=zenity_confirm, stop=stop_agent_chrome, start=None):
    """One transfer at a time (one dialog at a time). Returns (http_code, dict)."""
    if not _BUSY.acquire(blocking=False):
        return 409, {"error": "Another transfer is waiting for your answer on the desktop dialog."}
    try:
        return _transfer(profile, domains, audit, confirm, stop, start)
    except (sqlite3.Error, OSError) as e:
        if start:
            try:
                start()
            except Exception:
                pass
        return 500, {"error": "copy failed, Machine God's old cookies were kept: %s" % str(e)[:140]}
    finally:
        _BUSY.release()


def _transfer(profile, domains, audit, confirm, stop, start):
    """Copy the encrypted cookie rows of the ticked domains from the owner's Chrome profile into MGD's Chrome."""
    try:
        pdir = _profile_dir(profile)
    except ValueError as e:
        return 400, {"error": str(e)}
    domains = _clean_domains(domains)
    if not domains:
        return 400, {"error": "tick at least one site"}
    src = _cookie_file(pdir)
    if not src:
        return 400, {"error": "that Chrome profile has no cookie file"}
    shown = ", ".join(domains[:12]) + (" ... (+%d more)" % (len(domains) - 12) if len(domains) > 12 else "")
    if not confirm("Machine God asks to COPY your logins (cookies) for %d site(s) from Chrome profile '%s' into its own browser:\n\n%s\n\n"
                   "Passwords and history are not copied. Only click Yes if YOU started this in the Machine God window." % (len(domains), profile, shown)):
        if audit:
            audit(tool="cookies_transfer", outcome="refused", profile=profile, domains=domains[:50])
        return 403, {"error": "Not confirmed on the desktop dialog (no / closed / no display). Nothing was copied."}
    cond, args = _like(domains)
    with tempfile.TemporaryDirectory() as td:
        sdb = _snapshot(src, td)
        con = sqlite3.connect(sdb)
        try:
            n = con.execute("SELECT COUNT(*) FROM cookies WHERE " + cond, args).fetchone()[0]
        finally:
            con.close()
        if not n:
            return 404, {"error": "no cookies for those sites in that profile"}
        if not stop():
            return 500, {"error": "could not stop Machine God's Chrome; nothing was copied"}
        os.makedirs(os.path.join(DEST_PROFILE, "Network"), exist_ok=True)
        dest = os.path.join(DEST_PROFILE, "Network", "Cookies")
        backup = None
        work = os.path.join(td, "dest.db")
        if os.path.isfile(dest):
            backup = dest + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(dest, backup)
            os.chmod(backup, 0o600)
            shutil.copy2(dest, work)
        else:
            shutil.copy2(sdb, work)
            c0 = sqlite3.connect(work)
            c0.execute("DELETE FROM cookies")
            c0.commit()
            c0.close()
        con = sqlite3.connect(work)
        try:
            con.execute("ATTACH DATABASE ? AS src", (sdb,))
            # Chrome versions differ in column sets: copy only the columns both tables have (names come from PRAGMA, never from the request)
            cols = [r[1] for r in con.execute("PRAGMA main.table_info(cookies)")]
            cols = ", ".join('"%s"' % c for c in cols if c in {r[1] for r in con.execute("PRAGMA src.table_info(cookies)")})
            con.execute("INSERT OR REPLACE INTO main.cookies (%s) SELECT %s FROM src.cookies WHERE %s" % (cols, cols, cond.replace("host_key", "src.cookies.host_key")), args)
            con.commit()
            con.execute("DETACH DATABASE src")
        finally:
            con.close()
        for suf in ("-journal", "-wal", "-shm"):
            if os.path.isfile(dest + suf):
                os.unlink(dest + suf)
        shutil.copy2(work, dest)
        os.chmod(dest, 0o600)
    if audit:
        audit(tool="cookies_transfer", outcome="ok", profile=profile, domains=domains[:50], cookies=n, backup=bool(backup))
    if start:
        start()
    return 200, {"ok": True, "domains": len(domains), "cookies": n, "backup": os.path.basename(backup) if backup else None}


def setup(fetch_text=None):
    """After a transfer: start MGD's Chrome (loads the MGD extension), look at ChatGPT (page text only), report the Codex bridge pieces. Never clicks, never types."""
    import mgd_chrome
    out = {"chrome": False, "extension": None, "chatgpt": None, "codex": {}}
    try:
        mgd_chrome.ensure()
        out["chrome"] = True
        out["extension"] = mgd_chrome.EXT.get("id") or ("not loaded: " + str(mgd_chrome.EXT.get("error")))
        if fetch_text is None:
            def fetch_text():
                i = mgd_chrome.new_tab("https://chatgpt.com/")
                time.sleep(6)
                try:
                    return mgd_chrome.run("get_page_text", {"tabId": i, "max_chars": 4000})
                finally:
                    try:
                        mgd_chrome.http("/json/close/" + mgd_chrome.ids[str(i)])
                    except Exception:
                        pass
        text = fetch_text() or ""
        head = text[:1500].lower()
        out["chatgpt"] = "unknown" if len(head) < 40 else ("logged_out" if re.search(r"\blog in\b|\bsign up\b", head) else "logged_in")
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:160])
    out["codex"]["codex_cli"] = bool(shutil.which("codex"))
    out["codex"]["chatgpt_task"] = bool(shutil.which("chatgpt-task"))
    for u in ("pcbridge-gate", "pcbridge-remote"):
        try:
            r = subprocess.run(["systemctl", "--user", "is-active", u + ".service"], capture_output=True, text=True, timeout=5)
            out["codex"][u] = r.stdout.strip() or "unknown"
        except (OSError, subprocess.TimeoutExpired):
            out["codex"][u] = "unknown"
    return out
