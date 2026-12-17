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
Devices (2026-12-15): EVERY real device is its own Retina device with its own switch (Bildschirm N, Kamera X, Mikrofon X, Browser, Kanal Mail/WhatsApp/Handy, Lernzahlen; the content track
  adds Inhalt Mail/WhatsApp/Handy in okulus_inhalt.py). A line is pushed ONLY through the device it belongs to (okulus_geraete.geraet_fuer); a blocked device (403) silences exactly its own lines. A device that shows
  up for the first time is registered and starts BLOCKED. Andreas' choice per device name is kept by bin/mgd-retina-ensure.
Usage: mgd-okulus-feed register | status | migrate | once [--zeige] | daemon.   Never prints a token. `--zeige` prints the lines (Andreas only); without it only channel, key and length."""
import hashlib, json, os, re, subprocess, sys, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import okulus_geraete as G

HOME = os.path.expanduser("~")
CONF = os.environ.get("MGD_FEED_CONF", os.path.join(HOME, ".config", "mgd", "okulus-feed"))
VISION = os.environ.get("MGD_FEED_VISION", os.path.join(HOME, "vision"))
KAMERAD = os.path.join(VISION, "kamerad")
BASE = "http://127.0.0.1:%s" % os.environ.get("MGD_GUI_PORT", "8851")
HEARTBEAT_S, TAKT_S, PUSH_MAX, LINE_MAX, ZAHLEN_ALTER_S, HOER_ALTER_S, EV_MAX = 120.0, 15.0, 1900, 240, 3 * 3600, 90.0, 20
GEHEIM = re.compile(r"(nvapi-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|gsk_[A-Za-z0-9]{16,}|\b[0-9a-fA-F]{32,}\b|Bearer\s+\S+|(?i:password|passwort|token|secret|api[_-]?key)\s*[=:]\s*\S+)")
BACKOFF_S = 30.0                                       # a blocked device (403) is asked again only after this long: no hammering of Andreas' gate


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
def _schirm_nr(text):
    m = re.match(r"^Schirm\s*(\d+)", str(text or ""))
    return int(m.group(1)) if m else None


def sehen_records(h, kameras=True):
    """retina_sicht.hook_sicht() result -> [('S'|'K', key, text)]. Only an 'ok'/'veraltet' state delivers; 'aus'/'pause'/'keine_daten' = nothing leaves.
    Screens: schirm-N, live-N and bild-N all carry the screen number N (the line itself starts with 'Schirm N'), so each belongs to exactly one screen device."""
    if not h or h.get("zustand") not in ("ok", "veraltet"):
        return []
    out = []
    for z in h.get("zeilen") or []:
        m = re.match(r"^(Schirm\s*\d+)\s*:\s*(.*)$", str(z))
        out.append(("S", slug(m.group(1)) if m else "schirm", scrub(m.group(2) if m else z)[:LINE_MAX]))
    for i, b in enumerate(h.get("live") or []):
        n = _schirm_nr(b)
        out.append(("S", "live-%d" % n if n else "live", scrub(b)[:LINE_MAX]))
    for i, b in enumerate((h.get("bild") or [])[:4]):
        n = _schirm_nr(b)
        out.append(("S", "bild-%d" % n if n else "bild%d" % (i + 1), scrub(b)[:LINE_MAX]))
    for i, k in enumerate((h.get("kameras") or []) if kameras else []):
        m = re.match(r"^Kamera\s+([^:,;()]{1,30})", str(k))
        key = slug(m.group(1)) if m else "kamera%d" % (i + 1)
        if m:
            G.merke_name("K", key, m.group(1))
        out.append(("K", key, scrub(k)[:LINE_MAX]))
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


def mikro_ort(ref, kam):
    """microphone ref (kamera-<IP ending>) -> the place slug of ITS camera, proven from the camera configuration: <vision>/kameras.json (name, ref) + <kamerad>/orte.json (name -> place). '' when it cannot be proven (never guessed).
    Sent as the extra field `ort=` of the H line; the device key (and with it Andreas' release) stays untouched, the guest ties the ear to its eye by this field."""
    try:
        cams = json.load(open(os.path.join(os.path.dirname(os.path.abspath(kam)), "kameras.json"), encoding="utf-8"))
        cams = cams if isinstance(cams, list) else cams.get("kameras", [])
        cam = next(c for c in cams if isinstance(c, dict) and c.get("ref") == ref)
        orte = {str(k).strip().lower(): (v.get("ort") if isinstance(v, dict) else v) for k, v in json.load(open(os.path.join(kam, "orte.json"), encoding="utf-8")).items()}
        return slug(orte.get(str(cam.get("name")).strip().lower()) or orte.get(str(ref).lower()) or cam.get("ort") or cam.get("name") or "", 40) if cam.get("name") or cam.get("ort") else ""
    except Exception:                                   # noqa: BLE001  StopIteration (not in the configuration) included
        return ""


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
        ort = mikro_ort(ref, kam)
        if ort:
            kv.append("ort=" + ort)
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
    """records -> {Geraet: [lines]} in the feed grammar: every line under the one device it belongs to"""
    d = {}
    for ch, key, text in records:
        d.setdefault(G.geraet_fuer(ch, key), []).append("%s|%s|%s" % (ch, key, text))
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


def vm_geraete():
    """GET /api/retina/devices -> [device dicts], or None when the VM or its Retina does not answer (then nothing is concluded from it)"""
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + "/api/retina/devices", headers={"X-MGD": "1"}), timeout=4) as r:
            d = json.loads(r.read().decode())
    except Exception:                                   # noqa: BLE001
        return None
    return None if d.get("error") or not isinstance(d.get("devices"), list) else d["devices"]


def vm_ids():
    devs = vm_geraete()
    return None if devs is None else {x.get("id") for x in devs}


class Feeder:
    """one beat: read the sources, push what changed (and everything every HEARTBEAT_S) - each line through ITS OWN device. The sources and the transport are injected (tests).
    push(device, text): PermissionError = this device is blocked (403); `static` devices are registered (blocked) even before they have a line, so they show up in the Desk."""

    def __init__(self, sources, push, clock=time.time, static=()):
        self.sources, self.push, self.clock, self.static = sources, push, clock, tuple(static)
        self.last, self.sent_at, self.denied, self.sperre_bis = {}, {}, {}, {}

    def beat(self):
        """-> {'geraete': {device key: n_lines}, 'zeilen': total, 'denied': [device keys]}; never raises"""
        res = {"geraete": {}, "zeilen": 0, "denied": []}
        try:
            ens = getattr(self.push, "ensure", None)
            for dev in self.static if ens else ():
                try:
                    ens(dev)
                except Exception:                       # noqa: BLE001  VM down: the next beat tries again
                    break
            recs = []
            for src in self.sources:
                try:
                    recs += src()
                except Exception:                       # noqa: BLE001  one broken source never stops the others
                    pass
            per = lines_for(recs)
            now = self.clock()
            for dev, lines in per.items():
                kind = dev.key
                if now < self.sperre_bis.get(kind, 0):
                    res["denied"].append(kind)           # blocked a moment ago: not asked again before the backoff is over
                    continue
                fresh = [ln for ln in lines if hashlib.sha1(normal(ln).encode()).hexdigest() != self.last.get(ln.split("|", 2)[0] + "|" + ln.split("|", 2)[1])]
                if not fresh and not (lines and now - self.sent_at.get(kind, 0) >= HEARTBEAT_S):
                    continue
                batch = lines if (now - self.sent_at.get(kind, 0) >= HEARTBEAT_S) else fresh
                try:
                    for c in chunks(batch):
                        self.push(dev, c)
                except PermissionError:
                    res["denied"].append(kind)           # 403: not approved yet (or blocked by Andreas): HIS gate, never worked around
                    self.sperre_bis[kind] = now + BACKOFF_S
                    continue
                except Exception:                       # noqa: BLE001  VM down / GUI not up: try again next beat
                    continue
                self.sperre_bis.pop(kind, None)
                for ln in batch:
                    self.last[ln.split("|", 2)[0] + "|" + ln.split("|", 2)[1]] = hashlib.sha1(normal(ln).encode()).hexdigest()
                self.sent_at[kind] = now
                res["geraete"][kind] = len(batch)
                res["zeilen"] += len(batch)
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
    srcs += [throttled(see_records, SEE_EVERY_S), zahlen_records, hoeren_records, KanalQuelle()]
    return srcs


def real_push(conf=None, req=None, owner="feed", vm=None):
    """the feeder's transport: push(device, text); `.ensure(device)` registers a device (blocked) without pushing. Tokens live in <conf>/geraete-<owner>.json (0600)."""
    return G.Transport(owner, req or _req, conf or CONF, vm_ids=vm_ids if vm is None else vm)


def register(req=None, conf=None):
    """register the always-present feed devices (Kanal x3, Lernzahlen, Browser) once; they stay NOT approved. -> {device name: id}"""
    t = real_push(conf, req, vm=False)
    return {d.name: t.ensure(d)["id"] for d in G.STATIC_FEED}


def status(conf=None):
    conf = conf or CONF
    vm = vm_geraete()
    byid = {d.get("id"): d for d in (vm or [])}
    reg = G.registry_laden(conf, "feed")
    return {"vm_erreichbar": vm is not None, "geraete": {v.get("name") or k: {"gruppe": G.gruppe_von(v.get("name"), v.get("modality")), "freigegeben": (byid.get(v["id"]) or {}).get("approved") if vm is not None else None}
                                                        for k, v in sorted(reg.items())},
            "hoeren_opt_in": os.path.exists(os.path.join(conf, "HOEREN_AN"))}


def migrate(conf=None, srcs=None, vm=None, jetzt=None):
    """ONE-TIME migration (2026-12-15): devices that flow through an APPROVED collective device today (host-sehen / host-hoeren / host-inhalt, approved by Andreas 2026-12-10) inherit 'approved' in wahl.json,
    where mgd-retina-ensure picks it up when the new device registers. Everything else (not flowing, e.g. Browser without consent) is simply recorded as blocked when it appears.
    Never overwrites an existing entry. -> {'freigegeben': [...names], 'gesperrt': [...names]} (names only)"""
    conf = conf or CONF
    devs = vm_geraete() if vm is None else vm
    if devs is None:
        raise RuntimeError("VM retina not reachable: nothing seeded")
    legacy = {d["name"]: bool(d.get("approved")) for d in devs if d.get("name") in G.LEGACY}
    recs = []
    for src in (srcs if srcs is not None else real_sources()):
        try:
            recs += src()
        except Exception:                               # noqa: BLE001
            pass
    flie = list(lines_for(recs)) + [G.kanal_geraet(k) for k in ("mail", "wa", "phone")] + list(G.STATIC_INHALT)
    seen, uniq = set(), []
    for d in flie:
        if d.name not in seen:
            seen.add(d.name)
            uniq.append(d)
    neu, ja, nein = G.migration_seed(G.wahl_laden(conf), uniq, legacy, jetzt or time.time())
    G.wahl_speichern(conf, neu)
    return {"freigegeben": ja, "gesperrt": nein}


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "register":
        print(json.dumps({"registriert": sorted(register()), "hinweis": "Andreas gibt jedes Geraet einzeln im Desk (Reiter Geraete) frei; ohne Freigabe kommt nichts an."}))
    elif cmd == "status":
        print(json.dumps(status()))
    elif cmd == "migrate":
        print(json.dumps(migrate()))
    elif cmd in ("once", "daemon"):
        zeige = "--zeige" in argv
        shown = []
        real = real_push()

        class Zeig:
            ensure = staticmethod(real.ensure)

            def __call__(self, dev, text):
                if zeige:
                    print("[%s]\n%s" % (dev.name, text))
                else:
                    shown.append((dev.name, len(text)))
                return real(dev, text)
        f = Feeder(real_sources(), Zeig(), static=G.STATIC_FEED)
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
