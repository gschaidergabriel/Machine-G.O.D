#!/usr/bin/env python3
"""Machine God Chrome setup: cookie import from the other browsers on this machine, default-browser switch, first-run state.
Cookie values are credentials. The listing never decrypts anything (domains and counts only); an import needs a single-use nonce that only the listing
hands out (= the owner saw the list and confirmed once); values go from the copied database straight into Machine God's Chrome over DevTools and are never
logged or returned (counts only). Other browsers' profiles are never modified: each database is copied to a temp dir and read there."""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, secrets
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
DESKTOP_ID = "mgd-chrome.desktop"
# (label, profile root, keyring "application" name)
CHROMIUM = [("Google Chrome", HOME / ".config/google-chrome", "chrome"), ("Chromium", HOME / ".config/chromium", "chromium"),
            ("Chromium (snap)", HOME / "snap/chromium/common/chromium", "chromium"), ("Brave", HOME / ".config/BraveSoftware/Brave-Browser", "brave"),
            ("Microsoft Edge", HOME / ".config/microsoft-edge", "chromium"), ("Vivaldi", HOME / ".config/vivaldi", "chromium"), ("Opera", HOME / ".config/opera", "chromium")]
FIREFOX = [("Firefox", HOME / ".mozilla/firefox"), ("Firefox (snap)", HOME / "snap/firefox/common/.mozilla/firefox"), ("Firefox (flatpak)", HOME / ".var/app/org.mozilla.firefox/.mozilla/firefox")]
SAMESITE = {0: "None", 1: "Lax", 2: "Strict"}
import re
NEVER_COPY = re.compile(r"(^|\.)(google\.[a-z.]+|youtube\.com|googleusercontent\.com|gstatic\.com)$")


def find_profiles(chromium=CHROMIUM, firefox=FIREFOX):
    """[{id, browser, profile, family, db, app}] for every profile that has a cookie database (nothing is opened here)."""
    out = []
    for label, root, app in chromium:
        for db in sorted(list(root.glob("*/Network/Cookies")) + list(root.glob("*/Cookies"))):
            prof = db.parent.parent.name if db.parent.name == "Network" else db.parent.name
            out.append({"id": hashlib.sha1(str(db).encode()).hexdigest()[:10], "browser": label, "profile": prof, "family": "chromium", "db": db, "app": app, "root": root})
    for label, root in firefox:
        for db in sorted(root.glob("*/cookies.sqlite")):
            out.append({"id": hashlib.sha1(str(db).encode()).hexdigest()[:10], "browser": label, "profile": db.parent.name, "family": "firefox", "db": db, "app": None})
    return out


def _open(db):
    """read-only connection on a COPY (the browser may hold the original locked)."""
    tmp = Path(tempfile.mkdtemp(prefix="mgd-ck-"))
    dst = tmp / "c.sqlite"
    shutil.copy2(db, dst)
    for ext in ("-wal", "-shm"):
        if Path(str(db) + ext).exists():
            shutil.copy2(str(db) + ext, str(dst) + ext)
    return sqlite3.connect("file:%s?mode=ro" % dst, uri=True), tmp


def domains(p):
    """{domain: count}, no value is read."""
    con, tmp = _open(p["db"])
    try:
        q = "SELECT host_key, COUNT(*) FROM cookies GROUP BY host_key" if p["family"] == "chromium" else "SELECT host, COUNT(*) FROM moz_cookies GROUP BY host"
        d = {}
        for h, n in con.execute(q):
            k = (h or "").lstrip(".")
            d[k] = d.get(k, 0) + n
        return d
    finally:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)


def last_used(p):
    """Chrome's own 'last used profile' for this profile's browser (Local State), None when unknown."""
    try:
        return json.loads((Path(p["root"]) / "Local State").read_text())["profile"]["last_used"]
    except Exception:
        return None


def listing(profiles=None):
    res = []
    for p in profiles if profiles is not None else find_profiles():
        try:
            d, err = domains(p), None
        except Exception as e:                      # locked / unreadable: say so, do not hide the profile
            d, err = {}, type(e).__name__
        res.append({"id": p["id"], "browser": p["browser"], "profile": p["profile"], "cookies": sum(d.values()), "error": err,
                    "suggested": p["family"] == "chromium" and "root" in p and last_used(p) == p["profile"],
                    "domains": [{"d": k, "n": n} for k, n in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))]})
    return res


# ---- decryption (Chromium on Linux: v10 = key from "peanuts", v11 = key from the keyring; AES-128-CBC, PBKDF2-SHA1, 1 iteration) ----
def _kdf(password):
    return hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1, 16)


def keyring_password(app):
    try:
        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        sch = Secret.Schema.new("chrome_libsecret_os_crypt_password_v2", Secret.SchemaFlags.DONT_MATCH_NAME, {"application": Secret.SchemaAttributeType.STRING})
        v = Secret.password_lookup_sync(sch, {"application": app}, None)
        return v.encode() if v else None
    except Exception:
        return None


def decrypt(blob, keys, strip_hash):
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    tag, body = bytes(blob[:3]), bytes(blob[3:])
    key = keys.get(tag)
    if key is None:
        return None
    dec = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).decryptor()
    un = padding.PKCS7(128).unpadder()
    pt = un.update(dec.update(body) + dec.finalize()) + un.finalize()
    return (pt[32:] if strip_hash else pt).decode("utf-8", "replace")


def read_selected(p, exclude):
    """CDP cookie dicts for one profile minus the excluded domains; decrypts only what is imported. -> (cookies, skipped_undecryptable)"""
    con, tmp = _open(p["db"])
    out, skipped = [], 0
    try:
        if p["family"] == "firefox":
            for h, name, val, path, exp, sec, ho, ss in con.execute("SELECT host,name,value,path,expiry,isSecure,isHttpOnly,sameSite FROM moz_cookies"):
                if h.lstrip(".") in exclude:
                    continue
                c = {"name": name, "value": val, "domain": h, "path": path or "/", "secure": bool(sec), "httpOnly": bool(ho)}
                if exp and exp > 0:
                    c["expires"] = float(exp / 1000 if exp > 1e11 else exp)
                    if c["expires"] < time.time():
                        continue
                if ss in SAMESITE and not (ss == 0 and not sec):
                    c["sameSite"] = SAMESITE[ss]
                out.append(c)
            return out, 0
        ver = 0
        try:
            ver = int(con.execute("SELECT value FROM meta WHERE key='version'").fetchone()[0])
        except Exception:
            pass
        keys = {b"v10": _kdf(b"peanuts")}
        pw = keyring_password(p["app"])
        if pw:
            keys[b"v11"] = _kdf(pw)
        for h, name, val, enc, path, exp, sec, ho, ss in con.execute("SELECT host_key,name,value,encrypted_value,path,expires_utc,is_secure,is_httponly,samesite FROM cookies"):
            if h.lstrip(".") in exclude or (exp and exp / 1e6 - 11644473600 < time.time()):
                continue
            try:
                v = val if val else (decrypt(enc, keys, ver >= 24) if enc else "")
            except Exception:
                v = None
            if v is None:
                skipped += 1
                continue
            c = {"name": name, "value": v, "domain": h, "path": path or "/", "secure": bool(sec), "httpOnly": bool(ho)}
            if exp:
                c["expires"] = exp / 1e6 - 11644473600
            if ss in (1, 2) or (ss == 0 and sec):
                c["sameSite"] = SAMESITE[ss]
            out.append(c)
        return out, skipped
    finally:
        con.close()
        shutil.rmtree(tmp, ignore_errors=True)


def cdp_sink(cookies):
    """default sink: Machine God's own Chrome (started if needed), 400 cookies per Storage.setCookies call."""
    sys.path.insert(0, str(HERE.parent / "guest/opt/mgd"))
    import mgd_chrome
    mgd_chrome.ensure()
    ws = mgd_chrome.WS(mgd_chrome.http("/json/version")["webSocketDebuggerUrl"], timeout=60)
    try:
        for i in range(0, len(cookies), 400):
            ws.call("Storage.setCookies", {"cookies": cookies[i:i + 400]})
        have = {(c["domain"], c["name"], c["path"], c["value"]) for c in ws.call("Storage.getCookies", {}).get("cookies", [])}
        return sum(1 for c in cookies if (c["domain"], c["name"], c["path"], c["value"]) in have)   # what Chrome kept, counted, never returned
    except Exception:
        return False
    finally:
        try:
            ws.s.close()
        except Exception:
            pass


class Setup:
    def __init__(self, sink=cdp_sink, state=None, profiles=find_profiles):
        self.sink, self.profiles, self.nonces = sink, profiles, {}
        self.state_file = Path(state or HOME / "mgd/chrome-setup.json")

    def state(self):
        try:
            return json.loads(self.state_file.read_text())
        except Exception:
            return {"first_run_done": False}

    def save(self, **kw):
        s = {**self.state(), **kw}
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(s))
        return s

    def status(self):
        now = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=10).stdout.strip()
        return {**self.state(), "default_is_mgd": now == DESKTOP_ID, "default_now": now, "launcher": (HOME / ".local/share/applications" / DESKTOP_ID).exists()}

    def browsers(self):
        self.nonces = {k: v for k, v in self.nonces.items() if v > time.time()}
        n = secrets.token_hex(16)
        self.nonces[n] = time.time() + 600
        return {"nonce": n, "browsers": listing(self.profiles())}

    def do_import(self, nonce, sel):
        if self.nonces.pop(str(nonce), 0) < time.time():
            return {"error": "confirmation expired: open the list again and confirm once more"}
        by_id = {p["id"]: p for p in self.profiles()}
        cookies, skipped, used, taken, dropped = [], 0, 0, set(), set()
        for s in sel if isinstance(sel, list) else []:
            p = by_id.get(str(s.get("id")))
            if p:
                c, k = read_selected(p, {str(x) for x in s.get("exclude", [])})
                guarded = [x for x in c if NEVER_COPY.search(x["domain"])]   # Google logs the owner out everywhere when its session shows up in a second browser (seen 2026-12-16)
                c, k = [x for x in c if not NEVER_COPY.search(x["domain"])], k + len(guarded)
                mine = {x["domain"].lstrip(".") for x in c}
                dropped |= mine & taken                      # one profile per site: two accounts' cookies on one site break both logins
                cookies += [x for x in c if x["domain"].lstrip(".") not in taken]
                taken |= mine
                skipped += k
                used += 1
        if not cookies:
            return {"imported": 0, "sent": 0, "skipped": skipped, "profiles": used, "conflicts": len(dropped)}
        kept = self.sink(cookies)
        kept = len(cookies) if kept is True else int(kept or 0)
        if kept:
            self.save(imported=kept)
        return {"imported": kept, "sent": len(cookies), "skipped": skipped, "profiles": used, "conflicts": len(dropped),
                "error": None if kept else "Machine God's Chrome did not accept the cookies"}

    def make_default(self):
        r = subprocess.run(["xdg-settings", "set", "default-web-browser", DESKTOP_ID], capture_output=True, text=True, timeout=15)
        now = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=10).stdout.strip()
        return {"default": now == DESKTOP_ID, "now": now, "error": None if now == DESKTOP_ID else (r.stderr.strip()[:200] or "not accepted (is %s installed?)" % DESKTOP_ID)}


def install_launcher(root=HERE.parent, home=HOME):
    """Desktop icon + application-menu entry for Machine God's Chrome (also what makes it selectable as the default browser)."""
    icon = "machine-god-chrome"      # theme icon name: ~/.local/share/icons/hicolor/<n>x<n>/apps/machine-god-chrome.png + scalable/apps/machine-god-chrome.svg (source: guest/opt/mgd/ext/icons/)
    txt = ("[Desktop Entry]\nVersion=1.0\nType=Application\nName=Machine God Chrome\nGenericName=Web Browser\nComment=Machine God's own Chrome\n"
           "Exec=%s %%U\nIcon=%s\nTerminal=false\nStartupWMClass=MGD-Chrome\nCategories=Network;WebBrowser;\n"
           "MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;\n" % (root / "bin/mgd-chrome", icon))
    out = []
    desk = desktop_dir(home)
    for d in (home / ".local/share/applications", desk):
        if d.name == "applications" or d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
            f = d / DESKTOP_ID
            f.write_text(txt)
            f.chmod(0o755)
            out.append(str(f))
    subprocess.run(["gio", "set", str(desk / DESKTOP_ID), "metadata::trusted", "true"], capture_output=True)
    return out


def desktop_dir(home=HOME):
    """The desktop folder the desktop actually shows (German systems: ~/Schreibtisch, not ~/Desktop)."""
    try:
        d = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5, env=dict(os.environ, HOME=str(home))).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        d = ""
    return Path(d) if d and Path(d) != Path(home) else Path(home) / "Desktop"
