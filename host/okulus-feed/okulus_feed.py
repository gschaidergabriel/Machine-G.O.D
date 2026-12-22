#!/usr/bin/env python3
"""okulus_feed: the HOST side of Okulus' senses (Machine God, unit VORSTUFEN). Pushes TEXT and NUMBERS (never an image, never sound) of this machine's Retina into the VM's Okulus.
Format and transport: docs/umzug/vorstufen.md, section "Feed-Format". Nothing new is opened: it uses the VM's Retina push devices (register -> approve in the GUI -> push), so Andreas' approval stays the gate.
Sources, each with the gate the host already has:
  Sehen/Kameras: retina_sicht.hook_sicht() = exactly what Andreas has released for the 'claude' stage (switch, emergency stop, pause, lock screen, blacked-out areas); nothing else is read.
  Lernzahlen:    ~/vision/kamerad/foto_lage.txt, profil_wacht.txt (numbers only, fresh <= 3 h).
  Hoeren:        ~/vision/kamerad/hoersinn_zustand.json (numbers/labels the sound analysis already computes), ONLY when the opt-in file HOEREN_AN exists in the config dir (Gabriel's
                 2026-11-30 rule: no hearing for Okulus on this machine unless Andreas/Gabriel say so), AUDIO_AN is present and HOERSINN_AUS is not.
  Kanaele:       mail monitor, WhatsApp watch and adb phone state as `Z|kanal-<mail|wa|phone>|z=..;neu=..` (docs/umzug/kanaele.md): connected?, counters in buckets, age class; NEVER content
                 (the mail log is only stat()ed, the WhatsApp watch log is read for its numeric fields only, the phone gives the adb state word). Switch: file KANAELE_AUS in the config dir.
  Lage:          ~/mgd/mind/lage.json (host/lage/lage.py, timer mgd-lage: the whole place from every camera Andreas released, as two lines
                 `Z|lage-einfahrt|...` and `Z|lage-hof|...`, only while the file is <= 3 min old; switch: file LAGE_AUS in the config dir).
Usage: mgd-okulus-feed register | status | once [--zeige] | daemon.   Never prints a token. `--zeige` prints the lines (Andreas only); without it only channel, key and length."""
import hashlib, json, os, re, subprocess, sys, time, urllib.error, urllib.request

HOME = os.path.expanduser("~")
CONF = os.environ.get("MGD_FEED_CONF", os.path.join(HOME, ".config", "mgd", "okulus-feed"))
VISION = os.environ.get("MGD_FEED_VISION", os.path.join(HOME, "vision"))
KAMERAD = os.path.join(VISION, "kamerad")
BASE = "http://127.0.0.1:%s" % os.environ.get("MGD_GUI_PORT", "8851")
HEARTBEAT_S, TAKT_S, PUSH_MAX, LINE_MAX, ZAHLEN_ALTER_S, HOER_ALTER_S, EV_MAX = 120.0, 15.0, 1900, 240, 3 * 3600, 90.0, 20
GEHEIM = re.compile(r"(nvapi-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|gsk_[A-Za-z0-9]{16,}|\b[0-9a-fA-F]{32,}\b|Bearer\s+\S+|(?i:password|passwort|token|secret|api[_-]?key)\s*[=:]\s*\S+)")
GERAETE = {"sehen": ("host-sehen", "video"), "hoeren": ("host-hoeren", "audio")}


def scrub(t):
    return GEHEIM.sub("[hidden: secret]", re.sub(r"[\x00-\x1f\x7f|]+", " ", str(t or ""))).strip()


def slug(t, n=24):
    return re.sub(r"[^a-z0-9]+", "-", str(t).lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")).strip("-")[:n] or "x"


def normal(t):
    """a change of the scene, not of the beat: no clock times, ages, confidences"""
    t = re.sub(r"\d\d:\d\d:\d\d", "", str(t or ""))
    t = re.sub(r"\(\d\.\d+\)|\bruhig \d+s|\b\d+(\.\d+)?\s?s\b|Aehnlichkeit \d\.\d+|Konfidenz \d\.\d+|\d{4}-\d\d-\d\dT\S+", "", t)
    return re.sub(r"\s+", " ", t).strip()


# ---- sources -> records (channel, key, text)
def sehen_records(h, kameras=True):
    """retina_sicht.hook_sicht() result -> [('S'|'K', key, text)]. Only an 'ok'/'veraltet' state delivers; 'aus'/'pause'/'keine_daten' = nothing leaves."""
    if not h or h.get("zustand") not in ("ok", "veraltet"):
        return []
    out = []
    for z in h.get("zeilen") or []:
        m = re.match(r"^(Schirm\s*\d+)\s*:\s*(.*)$", str(z))
        out.append(("S", slug(m.group(1)) if m else "schirm", scrub(m.group(2) if m else z)[:LINE_MAX]))
    if h.get("live"):
        out.append(("S", "live", scrub("; ".join(h["live"]))[:LINE_MAX]))
    for i, b in enumerate((h.get("bild") or [])[:4]):
        out.append(("S", "bild%d" % (i + 1), scrub(b)[:LINE_MAX]))
    for i, k in enumerate((h.get("kameras") or []) if kameras else []):
        m = re.match(r"^Kamera\s+([^:,;()]{1,30})", str(k))
        out.append(("K", slug(m.group(1)) if m else "kamera%d" % (i + 1), scrub(k)[:LINE_MAX]))
    return [r for r in out if r[2]]


def zahlen_records(kam=None, jetzt=None):
    kam, jetzt, out = kam or KAMERAD, jetzt or time.time(), []
    for key, n in (("foto-lerner", "foto_lage.txt"), ("profil-waechter", "profil_wacht.txt")):
        p = os.path.join(kam, n)
        try:
            if jetzt - os.stat(p).st_mtime > ZAHLEN_ALTER_S:
                continue
            t = open(p, encoding="utf-8").read().strip()
        except OSError:
            continue
        if t:
            out.append(("Z", key, scrub(t)[:LINE_MAX]))
    return out


def hoeren_records(kam=None, jetzt=None, conf=None):
    """hoersinn_zustand.json -> one H record per listening microphone (numbers and labels only). Needs the opt-in HOEREN_AN, AUDIO_AN and no HOERSINN_AUS; stale (> 90 s) = nothing."""
    kam, jetzt, conf = kam or KAMERAD, jetzt or time.time(), conf or CONF
    if not os.path.exists(os.path.join(conf, "HOEREN_AN")) or not os.path.exists(os.path.join(kam, "AUDIO_AN")) or os.path.exists(os.path.join(kam, "HOERSINN_AUS")):
        return []
    try:
        z = json.load(open(os.path.join(kam, "hoersinn_zustand.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if jetzt - float(z.get("ts") or 0) > HOER_ALTER_S:
        return []
    out = []
    for ref, q in sorted((z.get("quellen") or {}).items()):
        if q.get("status") != "hoert zu" or jetzt - float(q.get("ts") or 0) > HOER_ALTER_S:
            continue
        ev = [e for e in (z.get("letzte_ereignisse") or []) if e.get("quelle") == ref and 0 <= jetzt - float(e.get("ts") or 0) <= 1800][-EV_MAX:]
        kv = ["abw=%.2f" % float(q.get("abw") or 0.0)]
        if q.get("db") is not None:
            kv.append("db=%.1f" % float(q["db"]))
        kv += ["n30=%d" % len(ev), "aktiv=" + ",".join(slug(a, 20) for a in sorted(q.get("aktuell") or [])), "lernt=%d" % (1 if q.get("lernt") else 0), "tz=" + slug(q.get("tz") or "?", 12)]
        if ev:
            kv.append("ev=" + ",".join("%s@%d" % (slug(e.get("art"), 20), float(e["ts"])) for e in ev))
        out.append(("H", slug(ref), ";".join(kv)))
    return out


BRIDGE = "http://127.0.0.1:%s" % os.environ.get("MGD_BROWSER_PORT", "8865")
CONSENT = os.environ.get("MGD_BROWSER_CONSENT", os.path.join(HOME, "mgd", "browser_consent.json"))
SEE_EVERY_S = 60.0


def _see_fetch():
    r = urllib.request.Request(BRIDGE + "/call", data=json.dumps({"tool": "see", "args": {}}).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.loads(resp.read().decode())


def see_records(fetch=None, consent=None):
    """the 'see' tool of the browser bridge (mgd_see.view: titles and addresses of the tabs the user consented to, the page text and the OCR of the active consented tab) as Okulus input:
    ONE short S line for the tabs, ONE for what the active tab shows. Without any consented host the bridge shows nothing and nothing is asked."""
    try:
        if not json.load(open(consent or CONSENT, encoding="utf-8")).get("hosts"):
            return []
        d = (fetch or _see_fetch)()
    except Exception:                                   # noqa: BLE001
        return []
    lines = [x for x in str(d.get("text") or "").splitlines() if x.strip()]
    tabs = [x for x in lines if x.startswith("Tab ") and re.search(r"Tab \S+( \[ACTIVE\])?: \S", x)]
    body = [x for x in lines if not x.startswith("Tab ") and not x.startswith("[OCR]")][:1]
    ocr = [x for x in lines if x.startswith("[OCR]")][:1]
    out = []
    if tabs:
        out.append(("S", "chrome", scrub("; ".join(re.sub(r"^Tab \S+ ?", "", t) for t in tabs[:4]))[:LINE_MAX]))
    if body or ocr:
        out.append(("S", "chrome-aktiv", scrub(" ".join(body + ocr))[:LINE_MAX]))
    return [r for r in out if r[2]]


def throttled(fn, every_s, clock=time.time):
    """a source that costs something (OCR in the bridge) is asked at most every `every_s`; in between it answers with its last result"""
    st = {"t": -1e18, "r": []}

    def run():
        if clock() - st["t"] >= every_s:
            st["t"], st["r"] = clock(), fn()
        return st["r"]
    return run


# ---- channels: mail, WhatsApp, phone as states and counters (never content)
STATE = os.environ.get("MGD_FEED_STATE", os.path.join(HOME, ".local", "state"))
MGDHOME = os.environ.get("MGD_FEED_MGDHOME", os.path.join(HOME, "mgd"))
ADB = os.environ.get("MGD_FEED_ADB", os.path.join(HOME, "powercontext-pilot", "airbnb", "werkzeug", "platform-tools", "adb"))
GUEST_OPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "guest", "opt", "mgd")
LAGE = os.environ.get("MGD_FEED_LAGE", os.path.join(MGDHOME, "mind", "lage.json"))   # host/lage/lage.py (timer mgd-lage): the overview of the place
LAGE_ALTER_S = 180.0
KANAL_FENSTER_S, KANAL_BURST_S, KANAL_BURST_N, KANAL_LAUF_S, LOG_TAIL = 1800.0, 300.0, 5, 1800.0, 65536


def _kanaele():
    """the guest's channel grammar (one source of truth: classes and line format); None when the module is not there"""
    try:
        if GUEST_OPT not in sys.path:
            sys.path.insert(0, GUEST_OPT)
        import mgd_kanaele
        return mgd_kanaele
    except Exception:                                   # noqa: BLE001
        return None


def _mtime(path):
    try:
        return os.stat(path).st_mtime                   # stat only: the content of a log is never opened
    except OSError:
        return None


def _int_file(path):
    try:
        m = re.fullmatch(r"\s*(\d{1,12})\s*", open(path, encoding="utf-8").read(40))
        return int(m.group(1)) if m else None
    except OSError:
        return None


def _sh(argv):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=5)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def _adb_status(run=None):
    """adb state word via the running adb-server service (never starts a server) and mgd_phone's own parser; serial and model are dropped later by phone_zaehler"""
    run = run or _sh
    if run(["systemctl", "--user", "is-active", "adb-server.service"])[1].strip() != "active" or not os.path.exists(ADB):
        return {"adb": False, "geraete": [], "schritt": "adb_fehlt"}
    if GUEST_OPT not in sys.path:
        sys.path.insert(0, GUEST_OPT)
    import mgd_phone
    return mgd_phone.status(run=lambda argv: run([ADB, "-L", "tcp:localhost:5037"] + argv[1:]), which=lambda n: ADB)


def lage_records(path=None, jetzt=None, conf=None):
    """~/mgd/mind/lage.json -> [('Z', 'lage-einfahrt', text), ('Z', 'lage-hof', text)] while the file is fresh (<= LAGE_ALTER_S); nothing when it is
    missing, stale, broken or switched off (LAGE_AUS). The lines carry no clock, so they are pushed only when the scene or the events change."""
    if os.path.exists(os.path.join(conf or CONF, "LAGE_AUS")):
        return []
    try:
        with open(path or LAGE, encoding="utf-8") as fh:
            d = json.load(fh)
        if (jetzt or time.time()) - float(d.get("ts") or 0) > LAGE_ALTER_S:
            return []
        z = d.get("zeilen_okulus") or {}
        return [("Z", "lage-" + k, scrub(z[k])[:LINE_MAX]) for k in ("einfahrt", "hof") if isinstance(z.get(k), str) and z[k].strip()]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


class KanalQuelle:
    """one source for the feeder: [('Z', 'kanal-mail', 'z=ok;neu=0;...'), ...] from numbers and states only. A channel whose reading fails sends nothing (the guest then sees silence)."""

    def __init__(self, state=None, mgd=None, conf=None, clock=time.time, run=None, adb_status=None):
        self.state, self.mgd, self.conf, self.clock = state or STATE, mgd or MGDHOME, conf or CONF, clock
        self.run, self.adb_status = run or _sh, adb_status or (lambda: _adb_status(self.run))
        self.prev_uid, self.hist = None, []

    def _count(self, events, now):
        neu = sum(n for t, n in events if 0 <= now - t <= KANAL_FENSTER_S)
        return neu, sum(n for t, n in events if 0 <= now - t <= KANAL_BURST_S) >= KANAL_BURST_N

    def _mail(self, now, K):
        uidf = os.path.join(self.state, "mail-monitor-buchung-letzte-uid.txt")
        uid, ran = _int_file(uidf), _mtime(uidf)
        if uid is None or ran is None:
            return {"verbunden": None}
        delta, self.prev_uid = (0 if self.prev_uid is None else max(0, uid - self.prev_uid)), uid
        self.hist = [h for h in self.hist + ([(now, delta)] if delta else []) if now - h[0] <= KANAL_FENSTER_S]
        neu, burst = self._count(self.hist, now)
        return {"verbunden": now - ran < KANAL_LAUF_S, "fehler": _int_file(os.path.join(self.state, "mail-monitor-buchung-fehlerlaeufe.txt")) or 0, "neu": neu,
                "letzte_ts": _mtime(os.path.join(self.state, "mail-monitor-buchung.log")), "burst": burst}

    def _wa(self, now, K):
        if os.path.exists(os.path.join(self.state, "wa-web", "AUS")):
            return {"verbunden": "aus"}
        events = []
        try:
            with open(os.path.join(self.state, "wa-web", "log.jsonl"), "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - LOG_TAIL))
                for ln in f.read().decode("utf-8", "replace").splitlines():
                    try:
                        r = json.loads(ln)
                        ts, n = r.get("ts"), r.get("neu")           # numbers only: the watch's log has no content, and nothing else is looked at
                        if isinstance(ts, (int, float)) and isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
                            events.append((float(ts), min(float(n), 1000.0)))
                    except (ValueError, AttributeError):
                        pass
        except OSError:
            pass
        neu, burst = self._count(events, now)
        ok, fehler = self.run(["systemctl", "--user", "is-active", "wa-web.service"])[1].strip() == "active", 0
        try:
            hb = K.wa_zaehler(json.load(open(os.path.join(self.mgd, "wachat", "heartbeat.json"), encoding="utf-8")), now)
            ok, fehler = ok and hb["verbunden"] is True, hb["fehler"]
        except (OSError, ValueError):
            pass
        return {"verbunden": ok, "fehler": fehler, "neu": neu, "letzte_ts": max([t for t, _n in events] or [None], key=lambda x: x or 0), "burst": burst}

    def __call__(self):
        K = _kanaele()
        if K is None or os.path.exists(os.path.join(self.conf, "KANAELE_AUS")):
            return []
        now, out = self.clock(), []
        for kanal, fn in (("mail", lambda: self._mail(now, K)), ("wa", lambda: self._wa(now, K)), ("phone", lambda: K.phone_zaehler(self.adb_status()))):
            try:
                out.append(("Z", "kanal-" + kanal, K.zeile(kanal, K.klassen(fn(), now)).split("|", 2)[2]))
            except Exception:                           # noqa: BLE001  one unreadable channel never stops the others
                pass
        return out


def lines_for(records):
    """records -> {'sehen': [lines], 'hoeren': [lines]} in the feed grammar"""
    d = {"sehen": [], "hoeren": []}
    for ch, key, text in records:
        d["hoeren" if ch == "H" else "sehen"].append("%s|%s|%s" % (ch, key, text))
    return d


def chunks(lines, limit=PUSH_MAX):
    cur, n = [], 0
    for ln in lines:
        if cur and n + len(ln) + 1 > limit:
            yield "\n".join(cur)
            cur, n = [], 0
        cur.append(ln[:500])
        n += len(ln) + 1
    if cur:
        yield "\n".join(cur)


# ---- transport
def _req(path, body, timeout=5.0, base=None):
    r = urllib.request.Request((base or BASE) + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def load_devices(conf=None):
    try:
        return json.load(open(os.path.join(conf or CONF, "devices.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_devices(d, conf=None):
    conf = conf or CONF
    os.makedirs(conf, mode=0o700, exist_ok=True)
    p = os.path.join(conf, "devices.json")
    fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(d, fh)
    os.replace(p + ".tmp", p)


def register(req=_req, conf=None):
    """create the push devices once; the token goes to the 0600 file and nowhere else. They stay NOT approved: Andreas approves them in the GUI (Retina devices). -> {kind: id}"""
    dev = load_devices(conf)
    for kind, (name, modality) in GERAETE.items():
        if kind not in dev:
            r = req("/api/retina/register", {"name": name, "modality": modality})
            dev[kind] = {"id": r["id"], "token": r["token"]}
            save_devices(dev, conf)
    return {k: v["id"] for k, v in dev.items()}


class Feeder:
    """one beat: read the sources, push what changed (and everything every HEARTBEAT_S). The sources and the transport are injected (tests)."""

    def __init__(self, sources, push, clock=time.time):
        self.sources, self.push, self.clock = sources, push, clock
        self.last, self.sent_at, self.denied = {}, {}, {}

    def beat(self):
        """-> {'sehen': n_lines, 'hoeren': n_lines, 'denied': [...]}; never raises"""
        res = {"sehen": 0, "hoeren": 0, "denied": []}
        try:
            recs = []
            for src in self.sources:
                try:
                    recs += src()
                except Exception:                       # noqa: BLE001  one broken source never stops the others
                    pass
            per = lines_for(recs)
            now = self.clock()
            for kind, lines in per.items():
                fresh = [ln for ln in lines if hashlib.sha1(normal(ln).encode()).hexdigest() != self.last.get(ln.split("|", 2)[0] + "|" + ln.split("|", 2)[1])]
                if not fresh and not (lines and now - self.sent_at.get(kind, 0) >= HEARTBEAT_S):
                    continue
                batch = lines if (now - self.sent_at.get(kind, 0) >= HEARTBEAT_S) else fresh
                try:
                    for c in chunks(batch):
                        self.push(kind, c)
                except PermissionError:
                    res["denied"].append(kind)           # 403: not approved yet (or revoked): Andreas' gate, never worked around
                    continue
                except Exception:                       # noqa: BLE001  VM down / GUI not up: try again next beat
                    continue
                for ln in batch:
                    self.last[ln.split("|", 2)[0] + "|" + ln.split("|", 2)[1]] = hashlib.sha1(normal(ln).encode()).hexdigest()
                self.sent_at[kind] = now
                res[kind] = len(batch)
        except Exception:                               # noqa: BLE001
            pass
        return res


def real_sources():
    srcs = []
    try:
        if VISION not in sys.path:
            sys.path.insert(0, VISION)
        import retina_sicht as rs
        srcs.append(lambda: sehen_records(rs.hook_sicht(), kameras=not os.path.exists(os.path.join(CONF, "KAMERAS_AUS"))))   # KAMERAS_AUS: the VM reads the cameras itself (unit kameras), no second copy from here
    except Exception:                                   # noqa: BLE001
        pass
    srcs += [throttled(see_records, SEE_EVERY_S), zahlen_records, hoeren_records, KanalQuelle(), lage_records]
    return srcs


def real_push(conf=None, req=_req):
    def push(kind, text):
        d = load_devices(conf).get(kind)
        if not d:
            raise RuntimeError("not registered")
        try:
            req("/api/retina/push", {"id": d["id"], "token": d["token"], "text": text})
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise PermissionError("not approved") from e
            raise
    return push


def status(req=None, conf=None):
    dev = load_devices(conf)
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + "/api/retina/devices"), timeout=3) as r:
            vm = {d["id"]: d for d in json.loads(r.read().decode()).get("devices", [])}
    except Exception:                                   # noqa: BLE001
        vm = None
    return {"vm_erreichbar": vm is not None, "geraete": {k: {"id": v["id"], "freigegeben": (vm or {}).get(v["id"], {}).get("approved") if vm is not None else None} for k, v in dev.items()},
            "hoeren_opt_in": os.path.exists(os.path.join(conf or CONF, "HOEREN_AN"))}


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "register":
        print(json.dumps({"registriert": register(), "hinweis": "Andreas muss die Geraete in der GUI (Retina-Geraete) freigeben; ohne Freigabe kommt nichts an."}))
    elif cmd == "status":
        print(json.dumps(status()))
    elif cmd in ("once", "daemon"):
        zeige = "--zeige" in argv
        shown = []

        def push(kind, text):
            if zeige:
                print("[%s]\n%s" % (kind, text))
            else:
                shown.append((kind, len(text)))
            return real_push()(kind, text)
        f = Feeder(real_sources(), push)
        while True:
            r = f.beat()
            if cmd == "once":
                print(json.dumps(dict(r, laengen=shown) if not zeige else r))
                return 0
            time.sleep(TAKT_S)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
