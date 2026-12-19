#!/usr/bin/env python3
"""mgd_kanaele: mail, WhatsApp and phone connected to the GWT (router producer, Okulus input, immune alarm) WITHOUT their content. Spec: docs/umzug/kanaele.md. Tests: test_mgd_kanaele.py.
The tools themselves (read/send) stay in the main layer, unchanged. This module only carries STATE:
  - klassen(raw): raw numbers/flags -> classes (connected?, counters in buckets, age class, stranger flag, urgency class). Everything else is dropped; text in a number field becomes "unknown".
  - zeile()/parse_zeile(): the Okulus feed line `Z|kanal-<mail|wa|phone>|z=..;neu=..;...` (format: docs/umzug/vorstufen.md, channel Z). Strict grammar, enums only: no name, number, subject or text fits in.
  - Produzent: reads the guest Retina's channel lines (only from the host feed device), debounces outages, posts router kinds kanal.zustand (news only: routine stays with Okulus' thalamus) and kanal.ausfall.
  - alarm_immune(): outage -> alert row of the GWT immune system (with a rest period).
  - abruf(): content ONLY on call by the main layer, read-only tools, secrets redacted, length-limited; send/change tools are refused (they need Andreas' explicit release in chat, outside this module).
  - mail_zaehler/wa_zaehler/phone_zaehler: optional adapters that turn a tool's answer into numbers and drop the rest (nothing starts them here).
Never sends, never reads on its own, no network, no model."""
import json, math, re, time
from email.utils import parsedate_to_datetime

KANAELE = ("mail", "wa", "phone")
LABEL = {"mail": "mail", "wa": "WhatsApp", "phone": "phone"}
Z_ENUM = ("ok", "getrennt", "fehler", "aus", "unbekannt")
BUCKET = ("0", "1-3", "4-9", "10+")
ENUMS = {"z": Z_ENUM, "neu": BUCKET, "ung": BUCKET + ("-",), "alter": ("keine", "frisch", "heute", "alt", "unbekannt"), "abs": ("keine", "bekannt", "unbekannt", "gemischt", "n/a"),
         "dring": ("normal", "erhoeht", "hoch"), "fehler": ("0", "1-2", "3+"), "burst": ("0", "1")}
KEYS = tuple(ENUMS)
SEVERITY_OUTAGE = {"mail": 0.8, "wa": 0.8, "phone": 0.6}      # >= .8 = the router interrupts the main layer once; the phone is often just unplugged: immune and Okulus hear it, the main layer not
SEVERITY_DRING = {"normal": 0.3, "erhoeht": 0.5, "hoch": 0.7}
BAD = ("getrennt", "fehler", "stumm")
FRESH_S, TODAY_S = 600.0, 86400.0
_LINE = re.compile(r"^Z\|kanal-(mail|wa|phone)\|([a-z0-9=;+\-/]{1,200})$")
_SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|nvapi-\S+|gh[po]_[A-Za-z0-9]{12,}|Bearer\s+\S+|(?i:api[_-]?key|token|password|passwort|secret)\s*[=:]\s*\S+|[A-Za-z0-9+/_-]{32,}")
READ_TOOLS = {"mail": ("mail_accounts", "mail_list", "mail_read"), "wa": (), "phone": ("info", "battery", "apps")}
CAPS_CHARS = 7500


# ---------------------------------------------------------------- classes
def _n(x):
    """a plain finite non-negative number, else None (strings, lists, NaN, bool never count)"""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
        return None
    return min(float(x), 1e6)


def _t(x):
    """a plain finite timestamp (seconds since 1970), else None"""
    return None if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not 0 <= x <= 4e9 else float(x)


def _bucket(n):
    return "0" if not n else "1-3" if n <= 3 else "4-9" if n <= 9 else "10+"


def klassen(raw, now):
    """raw {verbunden True|False|None|'aus', fehler, neu, ungelesen, letzte_ts, bekannt, unbekannt, burst} -> the class dict (the ONLY thing that leaves the host's reading)"""
    raw = raw if isinstance(raw, dict) else {}
    v, fehler, neu, ung = raw.get("verbunden"), _n(raw.get("fehler")) or 0, _n(raw.get("neu")) or 0, _n(raw.get("ungelesen"))
    last, bek, unb = _t(raw.get("letzte_ts")), _n(raw.get("bekannt")), _n(raw.get("unbekannt"))
    burst = raw.get("burst") is True
    z = "aus" if v == "aus" else "unbekannt" if v is not True and v is not False else "getrennt" if v is False else "fehler" if fehler >= 3 else "ok"
    if last is None:
        alter = "keine" if not neu and not ung else "unbekannt"
    else:
        age = max(0.0, now - last)
        alter = "frisch" if age < FRESH_S else "heute" if age < TODAY_S else "alt"
    if bek is None and unb is None:
        ab = "n/a"
    elif not (bek or 0) and not (unb or 0):
        ab = "keine"
    else:
        ab = "gemischt" if (bek or 0) and (unb or 0) else "unbekannt" if unb else "bekannt"
    nb = _bucket(neu)
    dring = "hoch" if burst else "erhoeht" if (nb in ("4-9", "10+") or (ab in ("unbekannt", "gemischt") and neu)) else "normal"
    return {"z": z, "neu": nb, "ung": "-" if ung is None else _bucket(ung), "alter": alter, "abs": ab, "dring": dring,
            "fehler": "0" if not fehler else "1-2" if fehler < 3 else "3+", "burst": "1" if burst else "0"}


def zeile(kanal, kl):
    if kanal not in KANAELE or not isinstance(kl, dict) or any(kl.get(k) not in ENUMS[k] for k in KEYS):
        return None
    return "Z|kanal-%s|%s" % (kanal, ";".join("%s=%s" % (k, kl[k]) for k in KEYS))


def parse_zeile(text):
    """strict: one known channel, exactly the eight keys in order, every value inside its enum, nothing else -> (kanal, classes) or None"""
    m = _LINE.match(text) if isinstance(text, str) else None
    if not m:
        return None
    parts = [p.partition("=") for p in m.group(2).split(";")]
    if [p[0] for p in parts] != list(KEYS) or any(not p[1] or p[2] not in ENUMS[p[0]] for p in parts):
        return None
    return m.group(1), {p[0]: p[2] for p in parts}


def text_von(kanal, kl):
    return "Kanal %s: %s, neu %s, ungelesen %s, letzte Nachricht %s, Absender %s, Dringlichkeit %s%s" % (
        LABEL[kanal], kl["z"], kl["neu"], kl["ung"], kl["alter"], kl["abs"], kl["dring"], ", Burst" if kl["burst"] == "1" else "")


def bedeutsam(prev, cur):
    """news worth the router; routine drift (a normal mail, a changed counter) is not: Okulus' thalamus judges that from the feed"""
    rank = ENUMS["dring"].index
    if prev is None:
        return cur["dring"] != "normal" or cur["burst"] == "1"
    if cur["z"] != prev["z"] and cur["z"] not in BAD:
        return True
    if rank(cur["dring"]) > rank(prev["dring"]) or (cur["burst"] == "1" and prev["burst"] == "0"):
        return True
    if cur["abs"] in ("unbekannt", "gemischt") and prev["abs"] not in ("unbekannt", "gemischt"):
        return True
    return cur["neu"] in ("4-9", "10+") and BUCKET.index(cur["neu"]) > BUCKET.index(prev["neu"])


# ---------------------------------------------------------------- router producer
class Produzent:
    def __init__(self, router, lines, clock=time.time, on_ausfall=None, quellen=("Kanal Mail", "Kanal WhatsApp", "Kanal Handy", "host-sehen"), stumm_s=360.0, entprell_s=60.0, alt_s=3600.0, reassert_s=1200.0):
        """lines() -> newest-first [{age_s,name,line}] (mgd_retina.Retina.recent); only devices named in `quellen` may speak for the channels"""
        self.router, self.lines, self.clock, self.on_ausfall = router, lines, clock, on_ausfall
        self.quellen, self.stumm_s, self.entprell_s, self.alt_s, self.reassert_s = tuple(quellen), stumm_s, entprell_s, alt_s, reassert_s
        self.st = {}

    def _read(self):
        latest = {}
        try:
            for x in self.lines() or []:
                p = parse_zeile(x.get("line")) if isinstance(x, dict) and x.get("name") in self.quellen else None
                age = _n(x.get("age_s")) if isinstance(x, dict) else None
                if p and age is not None and age <= self.alt_s and p[0] not in latest:
                    latest[p[0]] = (p[1], age)
        except Exception:                                   # noqa: BLE001  a broken source never stops the beat
            pass
        return latest

    def _post(self, out, kind, key, text, sev, value):
        try:
            r = self.router.post("kanaele", kind, key, text, sev, value)
        except Exception:                                   # noqa: BLE001
            return
        if isinstance(r, dict) and r.get("accepted"):
            out.append({"kind": kind, "key": key, "value": value, "sig": r.get("sig")})

    def _alarm(self, kanal, zustand, text):
        if self.on_ausfall:
            try:
                self.on_ausfall(kanal, zustand, text)
            except Exception:                               # noqa: BLE001
                pass

    def tick(self):
        now, posted, ruhig = self.clock(), [], 0
        for kanal, (cl, age) in self._read().items():
            s = self.st.setdefault(kanal, {"cl": None, "seen": now - age, "bad_since": None, "ausfall": False, "z": "ok", "n": 0, "post_t": 0.0})
            s["seen"] = max(s["seen"], now - age)
            if s["cl"] != cl:
                if s["cl"] is not None and not bedeutsam(s["cl"], cl):
                    ruhig += 1
                elif bedeutsam(s["cl"], cl):
                    sev = max(SEVERITY_DRING[cl["dring"]], 0.6 if cl["z"] not in ("ok", "aus") else 0.0)
                    self._post(posted, "kanal.zustand", kanal, text_von(kanal, cl), sev, "|".join(cl[k] for k in KEYS))
                s["cl"] = cl
        for kanal, s in self.st.items():
            z = "stumm" if now - s["seen"] > self.stumm_s else s["cl"]["z"]
            s["z"] = z
            if z in BAD:
                s["bad_since"] = now if s["bad_since"] is None else s["bad_since"]
                if now - s["bad_since"] < self.entprell_s:
                    continue
                if not s["ausfall"] or now - s["post_t"] >= self.reassert_s:
                    first = not s["ausfall"]
                    s["ausfall"], s["post_t"], s["n"] = True, now, s["n"] + 1
                    text = "Kanal %s: Verbindung weg (%s)" % (LABEL[kanal], z)
                    self._post(posted, "kanal.ausfall", kanal, text, SEVERITY_OUTAGE[kanal], "%s#%d" % (z, s["n"]))
                    if first:
                        self._alarm(kanal, z, text)
            else:
                s["bad_since"] = None
                if s["ausfall"]:
                    s["ausfall"], s["post_t"], s["n"] = False, now, s["n"] + 1
                    text = "Kanal %s: wieder verbunden" % LABEL[kanal] if z == "ok" else "Kanal %s: nicht mehr gestoert (%s)" % (LABEL[kanal], z)
                    self._post(posted, "kanal.ausfall", kanal, text, 0.2, "ok#%d" % s["n"])
                    self._alarm(kanal, "ok", text)
        return {"posted": posted, "ruhig": ruhig, "kanaele": {k: dict(s["cl"], z=s["z"]) for k, s in self.st.items()}}

    def view(self):
        """what the GUI may show: classes, outage flags, seconds since the feed last spoke; no content"""
        now = self.clock()
        return {"kanaele": {k: dict(s["cl"], z=s["z"], ausfall=s["ausfall"]) for k, s in self.st.items()}, "ausfaelle": sorted(k for k, s in self.st.items() if s["ausfall"]),
                "gesehen_s": {k: round(now - s["seen"], 1) for k, s in self.st.items()}}


# ---------------------------------------------------------------- immune
def alarm_immune(im):
    """-> on_ausfall hook for the Produzent: an outage becomes an `alert:kanal-<x>` row of the GWT immune system (shown in its actions, with its rest period); recovery and bad calls do nothing"""
    def hook(kanal, zustand, text):
        try:
            if kanal not in KANAELE or zustand in (None, "ok"):
                return None
            knob = "alert:kanal-" + kanal
            if im._cooling(knob):
                return None
            return im._act(knob, str(text)[:200], None, None, "kanal", verdict="alert")
        except Exception:                                   # noqa: BLE001
            return None
    return hook


# ---------------------------------------------------------------- content: only on call, read-only, redacted
def schwaerze(obj):
    if isinstance(obj, str):
        return _SECRET.sub("[redacted]", obj)
    if isinstance(obj, dict):
        return {k: schwaerze(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [schwaerze(v) for v in obj]
    return obj


def abruf(kanal, tool, args, handle, wer):
    """content of a channel for the MAIN LAYER on its own call: read tools only, secrets redacted, cut to a size. No background reader (Okulus, loops, this module) may call it; send/change tools are refused:
    they stay behind the tools' own gates and Andreas' explicit release in chat."""
    if wer != "hauptschicht":
        return {"ok": False, "grund": "Inhalt nur auf Abruf der Hauptschicht (kein Dauerstrom, nie an Free-Modelle)"}
    if kanal not in KANAELE or tool not in READ_TOOLS[kanal]:
        return {"ok": False, "grund": "%s ist kein reiner Lese-Weg dieses Moduls; Senden/Aendern braucht Andreas' ausdrueckliche Freigabe im Chat und laeuft ueber die Werkzeuge selbst" % str(tool)[:40]}
    try:
        res = handle(tool, args if isinstance(args, dict) else {})
    except Exception as e:                                  # noqa: BLE001
        return {"ok": False, "grund": "Werkzeug-Fehler: %s" % type(e).__name__}
    code, body = res if isinstance(res, tuple) and len(res) == 2 else (200, res)
    clean = schwaerze(body)
    txt = json.dumps(clean, ensure_ascii=False)
    if len(txt) > CAPS_CHARS:
        return {"ok": True, "code": code, "inhalt": txt[:CAPS_CHARS], "gekuerzt": True}
    return {"ok": True, "code": code, "inhalt": clean}


# ---------------------------------------------------------------- optional counting adapters: tool answer -> numbers, the rest is dropped
def _roh(**kw):
    return dict({"verbunden": None, "fehler": 0, "neu": 0, "ungelesen": None, "letzte_ts": None, "bekannt": None, "unbekannt": None, "burst": False}, **kw)


def _addr(frm):
    m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(frm or ""))
    return m.group(0).lower() if m else ""


def mail_zaehler(handle, account, bekannte, now):
    """one read-only unseen listing of the main layer's mail tool -> counters; From/Subject/Date are looked at in memory and dropped (stranger = sender not in `bekannte`)"""
    try:
        code, res = handle("mail_list", {"account": account, "unseen": True})
        if code != 200 or not isinstance(res, dict) or not isinstance(res.get("mails"), list):
            return _roh(verbunden=False, fehler=1)
        known = {str(a).lower() for a in (bekannte or ())}
        ts, bek, unb = [], 0, 0
        for m in res["mails"]:
            a = _addr(m.get("from")) if isinstance(m, dict) else ""
            bek, unb = (bek + 1, unb) if a and a in known else (bek, unb + 1)
            try:
                ts.append(parsedate_to_datetime(m.get("date")).timestamp())
            except Exception:                               # noqa: BLE001
                pass
        n = len(res["mails"])
        return _roh(verbunden=True, neu=n, ungelesen=n, letzte_ts=max(ts) if ts else None, bekannt=bek, unbekannt=unb)
    except Exception:                                       # noqa: BLE001
        return _roh(verbunden=False, fehler=1)


def wa_zaehler(hb, now, max_age_s=300.0):
    """the WhatsApp watch's heartbeat file (page state, time, last error) -> connected? Nothing of the chats is in it."""
    if not isinstance(hb, dict):
        return _roh(verbunden=None)
    ts = _t(hb.get("ts"))
    fresh = ts is not None and now - ts <= max_age_s
    return _roh(verbunden=bool(fresh and hb.get("wa_state") in (None, "ready")), fehler=1 if hb.get("last_error") else 0)


def phone_zaehler(status):
    """mgd_phone.status() -> connected?; serial and model never leave"""
    st = status if isinstance(status, dict) else {}
    schritt = st.get("schritt")
    if not st.get("adb") or schritt == "adb_fehlt":
        return _roh(verbunden=None)
    if schritt == "verbunden":
        return _roh(verbunden=True)
    if schritt == "nicht_autorisiert":
        return _roh(verbunden=True, fehler=3)
    return _roh(verbunden=False)
