#!/usr/bin/env python3
"""Willhaben bridge for the Desk page "Willhaben" (host side, loopback only, stdlib only).
The page shows everything that was built around Willhaben (Wache, lists, pickup window, old-chat loader, combine, origin, wishlist,
interests, profile feed, appointments) and offers a few safe switches. This bridge never re-implements any Willhaben logic: it only
calls the existing commands (willhaben-wache, wh-altchats, wh-kombinieren, wh-herkunft, willhaben-termin.py, willhaben-deaktivieren.py)
from a FIXED whitelist and reads/edits the small config lists. It never sends a message, never runs `willhaben-wache` without
--status/--modus/--dry-run/--testfaelle, never runs `willhaben-deaktivieren.py --ja`, never touches timers or the browser profile.

  python3 sync/mgd_willhaben.py serve [PORT]     default 8880, 127.0.0.1 only

GET  /willhaben/status                one JSON with all cards (cached 4 s)
GET  /willhaben/log?name=wache|altchats|kombinieren   last 40 lines
GET  /willhaben/termine               upcoming Willhaben appointments (7 days, read only, cached 5 min)
GET  /willhaben/job?name=trockenlauf|testfaelle|kombtrocken       state + output of the background job
POST /willhaben/modus      {"modus": "aus|nur-melden|erstanfragen|voll"}
POST /willhaben/liste      {"liste": "sperr|manuell", "aktion": "add|del", "eintrag": "..."}        (.bak before every write)
POST /willhaben/abholfenster/aus   {}                                                              (.bak, sets "aus": true)
POST /willhaben/schalter   {"was": "altchats|kombinieren", "an": true|false}
POST /willhaben/job        {"name": "trockenlauf|testfaelle|kombtrocken"}   (dry run / offline test cases / combine preview, nothing is sent or changed)
POST /willhaben/deaktivieren-probe {"id": "123456789"}   (willhaben-deaktivieren.py <id> WITHOUT --ja: changes nothing)
POST needs: Origin of the Desk, header X-MGD: 1, loopback Host.
Environment (for tests): MGD_WH_PORT, MGD_WH_CONF, MGD_WH_STATE, MGD_WH_PS_STATE, MGD_WH_RUN, MGD_WH_CMD_{WACHE,ALTCHATS,KOMB,HERKUNFT,TERMIN,DEAKT},
MGD_WH_SYSTEMCTL.
"""
import datetime
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

H = Path.home()
E = os.environ.get
CONF = Path(E("MGD_WH_CONF", str(H / ".config/willhaben-wache"))).expanduser()
STATE = Path(E("MGD_WH_STATE", str(H / ".local/state/willhaben-wache"))).expanduser()
PS = Path(E("MGD_WH_PS_STATE", str(H / ".local/state/produktsuche"))).expanduser()
RUN = Path(E("MGD_WH_RUN", str(Path(E("MGD_HOME", str(H / "mgd"))).expanduser() / "eos/run"))).expanduser()
PORT = int(E("MGD_WH_PORT", "8880"))
SYSTEMCTL = shlex.split(E("MGD_WH_SYSTEMCTL", "systemctl"))


def _cmd(var, default):
    return shlex.split(E(var, default))


CMD = {
    "wache": _cmd("MGD_WH_CMD_WACHE", str(H / ".local/bin/willhaben-wache")),
    "altchats": _cmd("MGD_WH_CMD_ALTCHATS", str(H / ".local/bin/wh-altchats")),
    "komb": _cmd("MGD_WH_CMD_KOMB", str(H / ".local/bin/wh-kombinieren")),
    "herkunft": _cmd("MGD_WH_CMD_HERKUNFT", str(H / ".local/bin/wh-herkunft")),
    "termin": _cmd("MGD_WH_CMD_TERMIN", "python3 " + str(H / "bin/willhaben-termin.py")),
    "deakt": _cmd("MGD_WH_CMD_DEAKT", "python3 " + str(H / "bin/willhaben-deaktivieren.py")),
}
ORIGINS = {"http://%s:%s" % (h, p) for h in ("127.0.0.1", "localhost")
           for p in (E("MGD_GUI_PORT", "8861"), E("MGD_DESK_PORT", "8867"), "8861", "8867", "8874", "8875")}
MODI = ("aus", "nur-melden", "erstanfragen", "voll")
LISTEN = {"sperr": "sperrliste.txt", "manuell": "manuell_inserate.txt"}
TIMER = {"wache": "willhaben-wache", "wunschliste": "produktsuche-wunschliste", "interessen": "produktsuche-interessen", "profil": "profile-sammler-willhaben"}
LOGS = {"wache": "wache.log", "altchats": "altchats.log", "kombinieren": "kombinieren.log"}
JOBS = {"trockenlauf": ("wache", ["--dry-run"], 900, True), "testfaelle": ("wache", ["--testfaelle"], 900, False), "kombtrocken": ("komb", ["trocken"], 180, False)}   # last flag: needs the Wache to be idle (shares its browser)
ID_RE = re.compile(r"[0-9]{6,12}")
BAD_CHARS = {"\x7f", "\x85", "\u2028", "\u2029"}
NOW = time.time


def run(cmd, timeout=25):
    """-> (returncode, output). Never raises; timeouts/missing commands come back as rc 124/127."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "") + (("\n" + r.stderr) if (r.stderr or "").strip() else "")
    except subprocess.TimeoutExpired:
        return 124, "Zeitlimit (%d s) erreicht" % timeout
    except OSError as e:
        return 127, "nicht startbar: %s" % type(e).__name__


def tail_lines(path, n=40, width=400):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 64 * 1024))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    return [l[:width] for l in data.splitlines()[-n:]]


def rjson(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------- lists (sperrliste.txt / manuell_inserate.txt): "Eintrag   # Kommentar", comments and blank lines are kept ----------
def parse_list(text):
    out = []
    for line in text.splitlines():
        body, _, com = line.partition("#")
        body = body.strip()
        if body:
            out.append({"eintrag": body, "kommentar": com.strip()})
    return out


def read_list(which):
    try:
        return parse_list((CONF / LISTEN[which]).read_text(encoding="utf-8"))
    except OSError:
        return []


def check_entry(s):
    s = s.strip() if isinstance(s, str) else ""
    if not s or len(s) > 80:
        return None, "Der Eintrag muss 1 bis 80 Zeichen lang sein."
    if any(ord(c) < 32 or c in BAD_CHARS for c in s):
        return None, "Der Eintrag darf keinen Zeilenumbruch enthalten."
    if "#" in s:
        return None, "Das Zeichen # ist nicht erlaubt."
    return s, ""


def backup(path):
    """Timestamped copy next to the file; returns its name. Raises OSError when it cannot be made (then nothing is written)."""
    p = Path(path)
    if not p.exists():
        return ""
    name = "%s.bak-%s" % (p.name, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    n, i = p.with_name(name), 1
    while n.exists():
        n = p.with_name("%s-%d" % (name, i))
        i += 1
    shutil.copy2(p, n)
    return n.name


def write_atomic(path, text):
    p = Path(path)
    tmp = p.with_name(p.name + ".tmp-willhaben")
    tmp.write_text(text, encoding="utf-8")
    try:
        os.chmod(tmp, p.stat().st_mode & 0o777)
    except OSError:
        pass
    os.replace(tmp, p)


def change_list(which, aktion, eintrag):
    if which not in LISTEN:
        return {"error": "Unbekannte Liste."}
    if aktion not in ("add", "del"):
        return {"error": "Unbekannte Aktion."}
    e, err = check_entry(eintrag)
    if err:
        return {"error": err}
    p = CONF / LISTEN[which]
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    except OSError:
        return {"error": "Liste nicht lesbar."}
    have = [x["eintrag"] for x in parse_list(text)]
    if aktion == "add":
        if e.lower() in [x.lower() for x in have]:
            return {"error": "Steht schon in der Liste.", "liste": parse_list(text)}
        new = text + ("" if (not text or text.endswith("\n")) else "\n") + "%s  # Desk %s\n" % (e, datetime.date.today().isoformat())
    else:
        keep, gone = [], 0
        for line in text.splitlines(True):
            if line.partition("#")[0].strip() == e:
                gone += 1
            else:
                keep.append(line)
        if not gone:
            return {"error": "Steht nicht in der Liste.", "liste": parse_list(text)}
        new = "".join(keep)
    try:
        CONF.mkdir(parents=True, exist_ok=True)
        bak = backup(p)
        write_atomic(p, new)
    except OSError:
        return {"error": "Konnte nicht speichern (nichts geändert)."}
    return {"ok": True, "backup": bak, "liste": parse_list(new)}


# ---------- mode + switches (always through the existing commands) ----------
def set_mode(modus):
    if modus not in MODI:
        return {"error": "Unbekannter Modus."}
    rc, out = run(CMD["wache"] + ["--modus", modus], timeout=20)
    return {"ok": rc == 0, "out": out.strip()[-300:], **({} if rc == 0 else {"error": "Modus nicht gesetzt."})}


def set_switch(was, an):
    if was not in ("altchats", "kombinieren") or not isinstance(an, bool):
        return {"error": "Unbekannter Schalter."}
    rc, out = run(CMD["altchats" if was == "altchats" else "komb"] + ["an" if an else "aus"], timeout=20)
    return {"ok": rc == 0, "out": out.strip()[-300:], **({} if rc == 0 else {"error": "Schalter nicht gesetzt."})}


# ---------- pickup window ----------
def read_fenster():
    cfg = rjson(CONF / "abholfenster.json")
    if not isinstance(cfg, dict):
        return {"vorhanden": False, "aktiv": False, "fenster": [], "ort": "", "notiz": "", "aus": False}
    today = datetime.date.today().isoformat()
    fen = []
    for f in cfg.get("fenster") or []:
        if isinstance(f, dict):
            fen.append({"tag": str(f.get("tag", ""))[:10], "von": f.get("von"), "bis": f.get("bis"), "vorbei": str(f.get("tag", "")) < today})
    aus = bool(cfg.get("aus"))
    return {"vorhanden": True, "aus": aus, "aktiv": (not aus) and any(not f["vorbei"] for f in fen) and bool(cfg.get("ort")),
            "ort": str(cfg.get("ort") or "")[:120], "notiz": str(cfg.get("notiz") or "")[:600], "fenster": fen}


def fenster_aus():
    p = CONF / "abholfenster.json"
    cfg = rjson(p)
    if not isinstance(cfg, dict):
        return {"error": "Kein Abholfenster vorhanden."}
    if cfg.get("aus"):
        return {"ok": True, "schon": True, "fenster": read_fenster()}
    cfg["aus"] = True
    try:
        bak = backup(p)
        write_atomic(p, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
    except OSError:
        return {"error": "Konnte nicht speichern (nichts geändert)."}
    return {"ok": True, "backup": bak, "fenster": read_fenster()}


# ---------- timers (read only) ----------
def timer_info(key):
    u = TIMER[key]
    out = {}
    for unit, props in ((u + ".timer", ("ActiveState", "UnitFileState", "LastTriggerUSec", "NextElapseUSecRealtime")),
                        (u + ".service", ("ActiveState", "Result", "ExecMainStatus", "ExecMainExitTimestamp"))):
        rc, txt = run(SYSTEMCTL + ["--user", "show", unit] + ["-p" + x for x in props], timeout=8)
        for line in txt.splitlines():
            k, _, v = line.partition("=")
            if k in props:
                out[("t_" if unit.endswith(".timer") else "s_") + k] = v.strip()
    return out


# ---------- hits (read only) ----------
def read_treffer():
    out = {"wunschliste": [], "interessen": []}
    w = rjson(PS / "wunschliste-gemeldet.json")
    if isinstance(w, dict):
        rows = []
        for k, v in w.items():
            if not isinstance(v, dict):
                continue
            parts = str(k).split("|", 2)
            full = len(parts) > 2
            rows.append({"quelle": parts[0] if full else "", "titel": (parts[1] if full else str(k))[:140],
                         "ort": (parts[2] if full else "")[:80], "preis": v.get("g"), "t": v.get("t") or 0})
        rows.sort(key=lambda r: r["t"], reverse=True)
        out["wunschliste"] = rows[:12]
        out["wunschliste_gesamt"] = len(w)
    d = rjson(PS / "interessen.json")
    if isinstance(d, dict):
        rows = []
        for k, v in d.items():
            if isinstance(v, dict):
                link = str(v.get("link", ""))
                rows.append({"id": str(k), "titel": str(v.get("titel", ""))[:140], "preis": str(v.get("preis", ""))[:30], "status": str(v.get("status", ""))[:20],
                             "link": link if link.startswith("https://www.willhaben.at/") else "",
                             "chat_zeit": str(v.get("chat_zeit", ""))[:16], "letzte_ich": bool(v.get("letzte_ich"))})
        rows.sort(key=lambda r: r["chat_zeit"], reverse=True)
        out["interessen"] = rows[:12]
        out["interessen_gesamt"] = len(d)
    return out


def profil_feed():
    p = STATE / "profil-feed.jsonl"
    try:
        st = p.stat()
        with open(p, "rb") as f:
            n = sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b""))
        return {"zeilen": n, "bytes": st.st_size, "geaendert": int(st.st_mtime)}
    except OSError:
        return {"zeilen": 0, "bytes": 0, "geaendert": 0}


def lauf_laeuft():
    """True when the Wache holds lauf.lock (a run is going on). Opening for append never truncates the file."""
    p = STATE / "lauf.lock"
    if not p.exists():
        return False
    try:
        with open(p, "a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        return False
    return False


_cache = {}


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and NOW() - hit[0] < ttl:
        return hit[1]
    v = fn()
    _cache[key] = (NOW(), v)
    return v


def cmd_text(key, args, timeout=25):
    rc, out = run(CMD[key] + args, timeout=timeout)
    return {"rc": rc, "ok": rc == 0, "text": out.strip()[-6000:]}


def herkunft():
    r = cmd_text("herkunft", ["--datei"])
    r["zeilen"] = [l[:300] for l in r.pop("text").splitlines()[-12:]]
    return r


def status():
    with ThreadPoolExecutor(max_workers=6) as ex:
        f = {"wache": ex.submit(cmd_text, "wache", ["--status"]), "altchats": ex.submit(cmd_text, "altchats", ["status"]),
             "kombinieren": ex.submit(cmd_text, "komb", ["status"]), "herkunft": ex.submit(herkunft),
             "timer": {k: ex.submit(timer_info, k) for k in TIMER}}
        d = {"zeit": datetime.datetime.now().isoformat(timespec="seconds"), "jetzt": int(NOW()),
             "wache": f["wache"].result(), "altchats": f["altchats"].result(), "kombinieren": f["kombinieren"].result(),
             "herkunft": f["herkunft"].result(), "timer": {k: v.result() for k, v in f["timer"].items()}}
    d["lauf_laeuft"] = lauf_laeuft()
    d["listen"] = {k: read_list(k) for k in LISTEN}
    d["abholfenster"] = read_fenster()
    d["treffer"] = read_treffer()
    d["profilfeed"] = profil_feed()
    d["jobs"] = {k: job_state(k) for k in JOBS}
    return d


def read_log(name):
    if name not in LOGS:
        return {"error": "Unbekanntes Protokoll."}
    lines = tail_lines(STATE / LOGS[name], 40)
    return {"name": name, "zeilen": lines if lines is not None else [], "vorhanden": lines is not None}


# ---------- upcoming appointments (willhaben-termin.py tag, read only) ----------
def termine(tage=7):
    out, fehler = [], ""
    base = datetime.date.today()
    for i in range(tage):
        day = (base + datetime.timedelta(days=i)).isoformat()
        try:
            r = subprocess.run(CMD["termin"] + ["tag"], input=json.dumps({"datum": day}), capture_output=True, text=True, timeout=25)
            d = json.loads((r.stdout or "").strip().splitlines()[-1])
        except (subprocess.TimeoutExpired, OSError, ValueError, IndexError):
            fehler = "Kalender nicht lesbar."
            continue
        if isinstance(d, dict) and d.get("fehler"):
            fehler = str(d["fehler"])[:120]
        for t in (d.get("termine") if isinstance(d, dict) else None) or []:
            out.append({"datum": t.get("datum") or day, "zeit": t.get("zeit", ""), "titel": str(t.get("titel", ""))[:140], "codes": [str(c)[:12] for c in (t.get("codes") or [])][:4]})
    return {"termine": out, "fehler": fehler, "tage": tage}


# ---------- background jobs (dry run, test cases): one at a time, output in a file, hard time limit ----------
_jobs = {}
_jlock = threading.Lock()


def job_state(name):
    j = _jobs.get(name) or {}
    text = ""
    if j:
        try:
            text = (RUN / ("willhaben-job-%s.out" % name)).read_text(encoding="utf-8", errors="replace")[-8000:]
        except OSError:
            pass
    return {"name": name, "laeuft": bool(j) and j.get("rc") is None, "start": j.get("start"), "ende": j.get("ende"), "rc": j.get("rc"), "ausgabe": text}


def start_job(name):
    if name not in JOBS:
        return {"error": "Unbekannte Aufgabe."}
    key, args, limit, braucht_ruhe = JOBS[name]
    with _jlock:
        if any(j.get("rc") is None for j in _jobs.values()):
            return {"error": "Es läuft schon eine Aufgabe. Bitte warten.", **job_state(name)}
        if braucht_ruhe and lauf_laeuft():
            return {"error": "Die Wache läuft gerade. Bitte in ein paar Minuten nochmal.", **job_state(name)}
        try:
            RUN.mkdir(parents=True, exist_ok=True)
            out = open(RUN / ("willhaben-job-%s.out" % name), "wb")
            proc = subprocess.Popen(CMD[key] + args, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return {"error": "Konnte nicht gestartet werden."}
        j = _jobs[name] = {"start": int(NOW()), "ende": None, "rc": None}

        def watch():
            try:
                rc = proc.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                rc = 124
            out.close()
            j["rc"], j["ende"] = rc, int(NOW())
        threading.Thread(target=watch, daemon=True).start()
    return {"ok": True, **job_state(name)}


def deakt_probe(sid):
    s = str(sid).strip() if isinstance(sid, (str, int)) and not isinstance(sid, bool) else ""
    if not ID_RE.fullmatch(s):
        return {"error": "Die Anzeigen-ID besteht nur aus Ziffern (6 bis 12)."}
    if lauf_laeuft():
        return {"error": "Die Wache läuft gerade (gleicher Browser). Bitte in ein paar Minuten nochmal."}
    rc, out = run(CMD["deakt"] + [s], timeout=240)       # no --ja: this is the harmless probe, never the real thing
    return {"ok": rc == 0, "rc": rc, "ausgabe": out.strip()[-3000:]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        org = self.headers.get("Origin", "")
        if org in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", org)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_OPTIONS(self):
        self._send(204, {})

    def do_GET(self):
        u = urlparse(self.path)
        org = self.headers.get("Origin", "")
        if not self._host_ok() or (org and org not in ORIGINS):
            return self._send(403, {"error": "forbidden"})
        q = parse_qs(u.query)
        p = u.path
        try:
            if p == "/willhaben/status":
                return self._send(200, cached("status", 4, status))
            if p == "/willhaben/log":
                return self._send(200, read_log((q.get("name") or [""])[0]))
            if p == "/willhaben/termine":
                return self._send(200, cached("termine", 300, termine))
            if p == "/willhaben/job":
                n = (q.get("name") or [""])[0]
                return self._send(200, job_state(n) if n in JOBS else {"error": "Unbekannte Aufgabe."})
        except Exception as e:                       # never leak paths or texts
            return self._send(500, {"error": "Fehler: %s" % type(e).__name__})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        org = self.headers.get("Origin", "")
        if not self._host_ok() or org not in ORIGINS or self.headers.get("X-MGD") != "1":
            return self._send(403, {"error": "forbidden"})
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)) or b"{}")
            if not isinstance(b, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "bad json"})
        p = self.path.split("?")[0]
        try:
            if p == "/willhaben/modus":
                r = set_mode(b.get("modus"))
            elif p == "/willhaben/liste":
                r = change_list(b.get("liste"), b.get("aktion"), b.get("eintrag"))
            elif p == "/willhaben/abholfenster/aus":
                r = fenster_aus()
            elif p == "/willhaben/schalter":
                r = set_switch(b.get("was"), b.get("an"))
            elif p == "/willhaben/job":
                r = start_job(b.get("name"))
            elif p == "/willhaben/deaktivieren-probe":
                r = deakt_probe(b.get("id"))
            else:
                return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": "Fehler: %s" % type(e).__name__})
        _cache.pop("status", None)
        self._send(200, r)


def serve(port=PORT):
    print("mgd_willhaben on 127.0.0.1:%d" % port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else PORT)
    else:
        print(__doc__)
