"""Grok2API sidecar for API-OMNI-BRAIN (opt-in, loopback only).

grok2api (Go, MIT-style gateway) turns Grok accounts into an OpenAI-compatible API: chat, images, image edits, video, TTS/STT. OMNI manages it as a *tool*:
  - install   : copies a locally built `grok2api` binary into ~/.local/share/omnipool/bin (never downloads or builds by itself)
  - config    : generates secrets (mode 600), listens on 127.0.0.1 only, bootstrap admin password stays in grok2api/admin.pw (never printed, never sent to the UI)
  - provider  : creates ONE client key inside grok2api and registers the provider `grok2api` (profile + key slot) so the normal OMNI routing, key rotation, /x/ pass-through,
                learning and the catalogue run (chat via /v1/chat/completions, images/video via /x/grok2api/...)
  - accounts  : device-flow login (user approves in their own browser) or pasted SSO tokens; the tokens go straight to grok2api and are never stored or logged here
Nothing here talks to xAI itself; only grok2api does, and only after the user added an account. Update check of grok2api (GitHub releases, anonymous GET) is its own."""
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.request
import uuid

from . import anbieter as AN

HOME = os.path.expanduser("~")
DATA = os.environ.get("OMNIPOOL_HOME", os.path.join(HOME, ".local", "share", "omnipool"))
DIR = os.path.join(DATA, "grok2api")
BIN = os.path.join(DATA, "bin", "grok2api")
PID = os.path.join(DIR, "grok2api.pid")
LOG = os.path.join(DIR, "grok2api.log")
CONF = os.path.join(DIR, "config.yaml")
PWF = os.path.join(DIR, "admin.pw")
AUTO = os.path.join(DIR, "autostart")
PID_OF = "grok2api"
PORT = int(os.environ.get("OMNIPOOL_GROK_PORT", "8810"))
BASE = "http://127.0.0.1:%d" % PORT
ADMIN = BASE + "/api/admin/v1"
_TOK = {"t": "", "exp": 0.0}
_LAST = {"modelle": 0.0}

CAPABILITIES = ["chat", "bild", "video", "audio"]


class GrokError(Exception):
    pass


# ------------------------------------------------------------------ files
def _write(path, text, mode=0o600):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def installed():
    return os.path.isfile(BIN) and os.access(BIN, os.X_OK)


def install(src):
    """copy a locally built binary; refuses anything that is not an ELF executable"""
    src = os.path.abspath(os.path.expanduser(src))
    if not os.path.isfile(src):
        raise GrokError("binary not found")
    if os.stat(src).st_uid != os.getuid() or os.stat(src).st_mode & 0o002:
        raise GrokError("binary must be owned by you and not world-writable")
    with open(src, "rb") as f:
        if f.read(4) != b"\x7fELF":
            raise GrokError("not an ELF executable")
    os.makedirs(os.path.dirname(BIN), mode=0o700, exist_ok=True)
    if os.path.exists(BIN):
        shutil.copy2(BIN, BIN + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    tmp = BIN + ".new"
    shutil.copyfile(src, tmp)
    os.chmod(tmp, 0o700)
    os.replace(tmp, BIN)
    return {"sha256": _sha(BIN)[:16], "bytes": os.path.getsize(BIN)}


def ensure_config():
    """idempotent: writes config.yaml + admin.pw once; secrets never change afterwards (grok2api cannot decrypt its stored credentials with a new key)"""
    if os.path.exists(CONF) and os.path.exists(PWF):
        return False
    import base64
    pw = secrets.token_urlsafe(24)
    conf = ('server:\n  listen: "127.0.0.1:%d"\n  maxBodyBytes: 33554432\n  trustedProxies: []\n  readTimeout: 15m\n  requestTimeout: 2h\n  swaggerEnabled: false\n'
            'auth:\n  accessTokenTTL: 15m\n  refreshTokenTTL: 720h\n  secureCookies: false\n'
            'secrets:\n  jwtSecret: "%s"\n  credentialEncryptionKey: "%s"\n'
            'bootstrapAdmin:\n  username: "admin"\n  password: "%s"\n'
            'database:\n  driver: sqlite\n  sqlite:\n    path: "./data/backend.db"\n'
            % (PORT, secrets.token_hex(32), base64.b64encode(secrets.token_bytes(32)).decode(), pw))
    os.makedirs(os.path.join(DIR, "data"), mode=0o700, exist_ok=True)
    _write(PWF, pw)
    _write(CONF, conf)
    return True


# ------------------------------------------------------------------ process
def _pid():
    try:
        pid = int(open(PID).read().strip())
        cmd = open("/proc/%d/cmdline" % pid, "rb").read().split(b"\0")[0]
        return pid if os.path.basename(cmd.decode("utf-8", "replace")) == PID_OF else None
    except (OSError, ValueError):
        return None


def laeuft():
    return _pid() is not None


def start():
    if not installed():
        raise GrokError("grok2api binary is not installed")
    if laeuft():
        return {"pid": _pid(), "neu": False}
    ensure_config()
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    log = open(os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "ab")      # the gateway log may echo account details: owner-only
    os.chmod(LOG, 0o600)
    p = subprocess.Popen([BIN, "--config", CONF], cwd=DIR, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True,
                         env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": HOME, "TZ": "UTC"})
    _write(PID, str(p.pid))
    for _ in range(40):
        time.sleep(0.25)
        if p.poll() is not None:
            raise GrokError("grok2api exited at start (see %s)" % LOG)
        if health():
            return {"pid": p.pid, "neu": True}
    raise GrokError("grok2api did not become healthy within 10 s")


def stop():
    pid = _pid()
    if not pid:
        return {"gestoppt": False}
    os.kill(pid, signal.SIGTERM)
    for _ in range(40):
        time.sleep(0.25)
        if not _pid():
            break
    else:
        os.kill(pid, signal.SIGKILL)
    _TOK.update(t="", exp=0.0)
    return {"gestoppt": True}


def autostart(an=None):
    if an is None:
        return os.path.exists(AUTO)
    if an:
        _write(AUTO, "1\n")
    elif os.path.exists(AUTO):
        os.remove(AUTO)
    return an


def wache():
    """called by the OMNI planner: keeps the sidecar up when the user switched autostart on"""
    if autostart() and installed() and not laeuft():
        try:
            start()
            provision()
        except (GrokError, OSError):
            pass
    if laeuft() and time.time() - _LAST["modelle"] > 1800:                                   # accounts come and go: keep the model list fresh
        _LAST["modelle"] = time.time()
        try:
            modelle_auffrischen()
        except (GrokError, OSError):
            pass


# ------------------------------------------------------------------ http to grok2api
def _http(method, url, headers=None, body=None, timeout=20):
    rq = urllib.request.Request(url, body, headers or {}, method=method)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return r.status, r.read(4 << 20)
    except urllib.error.HTTPError as e:
        return e.code, e.read(65536)
    except (urllib.error.URLError, OSError):
        return 0, b""


def health():
    st, body = _http("GET", BASE + "/healthz", timeout=2)
    return st == 200 and b"true" in body.lower()


def _login():
    if _TOK["t"] and _TOK["exp"] > time.time() + 30:
        return _TOK["t"]
    try:
        pw = open(PWF).read().strip()
    except OSError:
        raise GrokError("no admin credentials; start the sidecar first")
    st, body = _http("POST", ADMIN + "/auth/login", {"Content-Type": "application/json"}, json.dumps({"username": "admin", "password": pw}).encode())
    if st != 200:
        raise GrokError("admin login failed (HTTP %d)" % st)
    t = json.loads(body)["data"]["tokens"]["accessToken"]
    _TOK.update(t=t, exp=time.time() + 600)          # access token lives 15 min
    return t


def _admin(method, path, body=None, raw=None, ctype="application/json", timeout=30):
    for versuch in range(2):
        hdr = {"Authorization": "Bearer " + _login(), "Content-Type": ctype}
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        st, out = _http(method, ADMIN + path, hdr, data, timeout)
        if st == 401 and versuch == 0:
            _TOK.update(t="", exp=0.0)
            continue
        return st, out
    return st, out


def _data(out):
    try:
        return json.loads(out).get("data")
    except (ValueError, AttributeError):
        return None


# ------------------------------------------------------------------ provider registration
def profile(modelle=None):
    return {"id": "grok2api", "label": "Grok2API (local gateway)", "base": BASE + "/v1", "auth": {"header": "Authorization", "prefix": "Bearer "}, "liveness": "/models",
            "faehigkeiten": CAPABILITIES, "modelle": sorted(modelle or []), "chat_path": "/chat/completions", "hinweis": "managed by OMNI (grok.py)", "angelegt": time.time()}


def provision():
    """-> {key, provider}: one client key inside grok2api, stored as slot GROK2API_KEY1, provider profile written. Safe to call repeatedly."""
    if not health():
        raise GrokError("grok2api is not running")
    have = AN.tokens("grok2api")
    if have:
        st, body = _http("GET", BASE + "/v1/models", {"Authorization": "Bearer " + have[0][1]})
        if st == 200:
            ids = AN._ids(body)
            AN.speichere(profile(ids))
            return {"key": "vorhanden", "modelle": len(ids)}
    st, out = _admin("POST", "/client-keys", {"name": "omnipool-" + uuid.uuid4().hex[:6]})
    d = _data(out) if st in (200, 201) else None
    if not d or not d.get("secret"):
        raise GrokError("client key could not be created (HTTP %d)" % st)
    for slot, val in AN.tokens("grok2api"):                                                 # the old slot is dead (grok2api database was reset): replace it
        AN.key_remove(slot, hashlib.sha256(val.encode()).hexdigest()[:8])
    AN.key_save("grok2api", d["secret"])
    AN.speichere(profile([]))
    return {"key": "neu", "modelle": 0}


def modelle_auffrischen():
    """re-read the model list the accounts can serve and keep the provider profile current; -> number of models"""
    have = AN.tokens("grok2api")
    if not have or not health():
        return 0
    st, body = _http("GET", BASE + "/v1/models", {"Authorization": "Bearer " + have[0][1]})
    if st != 200:
        return 0
    ids = AN._ids(body)
    AN.speichere(profile(ids))
    return len(ids)


# ------------------------------------------------------------------ accounts
def konten():
    """account counts per provider; no credentials"""
    st, out = _admin("GET", "/accounts/summary")
    d = _data(out) if st == 200 else None
    if not d:
        return {"gesamt": 0, "frei": 0, "anbieter": {}}
    prov = {k: {"frei": v.get("available", 0), "gesamt": v.get("total", 0)} for k, v in (d.get("providers") or {}).items()}
    return {"gesamt": sum(v["gesamt"] for v in prov.values()), "frei": d.get("available", 0), "anbieter": prov, "achtung": d.get("attention", 0)}


def geraet_start():
    """Grok Build OAuth device flow: the user opens the URL in their own browser and approves; OMNI only relays the code"""
    st, out = _admin("POST", "/accounts/device/start", {})
    d = _data(out) if st in (200, 201) else None
    if not d:
        raise GrokError("device login could not be started (HTTP %d)" % st)
    return {k: d.get(k) for k in ("sessionId", "userCode", "verificationUri", "verificationUriComplete", "intervalSeconds", "expiresAt")}


def geraet_poll(session):
    """-> {status: pending | succeeded | syncFailed | expired | error}; grok2api answers 202 while the user has not approved yet, 429 when polled too fast, 410 when expired/denied"""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,80}", session or ""):
        raise GrokError("session id invalid")
    st, out = _admin("POST", "/accounts/device/%s/poll" % session, {})
    if st in (202, 429):
        return {"status": "pending"}
    if st == 410:
        return {"status": "expired"}
    d = _data(out)
    if st != 200 or not d:
        return {"status": "error", "http": st}
    res = {"status": d.get("status") or "unknown", "konto": bool(d.get("account"))}
    if res["status"] in ("succeeded", "syncFailed"):
        res["modelle"] = modelle_auffrischen()
    return res


def sso_import(text, art="web"):
    """pasted SSO tokens (one per line) or an exported JSON file -> straight into grok2api; the text is never stored here"""
    if art not in ("web", "console", "build"):
        raise GrokError("unknown account type")
    text = (text or "").strip()
    if not text or len(text) > 2_000_000:
        raise GrokError("nothing to import (or more than 2 MB)")
    b = "----omni" + uuid.uuid4().hex
    body = io.BytesIO()
    body.write(('--%s\r\nContent-Disposition: form-data; name="file"; filename="accounts.txt"\r\nContent-Type: text/plain\r\n\r\n' % b).encode())
    body.write(text.encode("utf-8"))
    body.write(("\r\n--%s--\r\n" % b).encode())
    path = {"web": "/accounts/web/import", "console": "/accounts/console/import", "build": "/accounts/import"}[art]
    st, out = _admin("POST", path, raw=body.getvalue(), ctype="multipart/form-data; boundary=" + b, timeout=180)
    res = {"http": st}
    for ln in out.decode("utf-8", "replace").splitlines():                  # server-sent events: keep only the counters of the final event
        if ln.startswith("data:") and '"created"' in ln:
            try:
                d = json.loads(ln[5:])
                res.update({k: d.get(k) for k in ("created", "updated", "skipped", "failed", "synced")})
            except ValueError:
                pass
    if st >= 400:
        res["fehler"] = "import refused"
    else:
        res["modelle"] = modelle_auffrischen()
    return res


# ------------------------------------------------------------------ status
def status():
    s = {"installiert": installed(), "laeuft": laeuft(), "gesund": False, "port": PORT, "autostart": autostart(), "provider": "grok2api" in AN.liste(),
         "schluessel": len(AN.tokens("grok2api")), "konten": None, "modelle": 0}
    if installed():
        s["sha"] = _sha(BIN)[:12]
    if s["laeuft"]:
        s["gesund"] = health()
        if s["gesund"]:
            try:
                s["konten"] = konten()
            except GrokError as e:
                s["fehler"] = str(e)
            p = AN.liste().get("grok2api")
            s["modelle"] = len((p or {}).get("modelle") or [])
    return s
