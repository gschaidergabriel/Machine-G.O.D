#!/usr/bin/env python3
"""okulus_inhalt: the HOST side of Okulus' CONTENT track (Andreas 2026-12-09: message contents/excerpts flow through Okulus). Spec: docs/umzug/inhalte.md. Tests: test_okulus_inhalt.py.
Reads (READ-ONLY, sends nothing, marks nothing as read, changes/deletes nothing) NEW messages of three channels and pushes ONE excerpt line per message into the VM's Retina device `host-inhalt`:
  N|<kanal>|<id12>|<alias>|<klasse>|<art>|<ts>|<auszug>       kanal mail|wa|phone; id = keyed hash of the source's message id; alias = keyed hash of the sender (a name never leaves, only a class + alias);
                                                              klasse bekannt|unbekannt|newsletter|system|gruppe; art text|bild|sprache|anhang (non-text carries NO text); auszug <= 240 chars, secrets redacted.
  mail  : IMAP (GNOME Online Accounts, like bin/mail-wichtig-telegram.py), INBOX selected read-only, BODY.PEEK (sets no flag), only text parts (attachments: neither content nor file name), first run = baseline (no backlog).
  wa    : the desktop notifications of WhatsApp Web via dbus-monitor (listening only, everything that is not WhatsApp is dropped at once).
  phone : `dumpsys notification` over the running adb server (only messenger/SMS/mail apps leave; nothing when no phone is bound).
Gates: ONE Retina device per channel (`Inhalt Mail`, `Inhalt WhatsApp`, `Inhalt Handy`, 2026-12-15; before: one collective `host-inhalt`), each needs Andreas' approval in the GUI (until then THAT channel's source is not even asked), switch files in the config dir (INHALT_AUS, INHALT_MAIL_AUS, INHALT_WA_AUS, INHALT_PHONE_AUS),
hourly caps per channel. The service is NOT enabled by this file (no systemd entry): `bin/mgd-okulus-inhalt register|status|once [--zeige]|daemon|trocken [n]`.
`trocken` (dry run) prints ONLY channel, length and classes, never text."""
import collections, email, email.header, email.utils, hashlib, hmac, html, importlib.util, json, os, re, sqlite3, subprocess, sys, threading, time, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import okulus_feed as F
import okulus_geraete as G

HOME = os.path.expanduser("~")
CONF = F.CONF
GUEST_OPT = F.GUEST_OPT
PROFILE_DB = os.environ.get("MGD_FEED_PROFILE_DB", os.path.join(HOME, ".local", "share", "profile", "profile.db"))
MAIL_STATE = os.environ.get("MGD_FEED_INHALT_MAIL_STATE", os.path.join(HOME, ".local", "state", "mgd-inhalt-mail.json"))
MAIL_SCRIPT = os.environ.get("MGD_FEED_MAIL_SCRIPT", os.path.join(HOME, "bin", "mail-wichtig-telegram.py"))
KANAELE = ("mail", "wa", "phone")
TTL_S, TAKT_S, PUSH_MAX, TEXT_MAX, FETCH_BYTES, DEDUP_MAX = 3600.0, 20.0, 1900, 240, 30000, 5000
CAPS = {"mail": 30, "wa": 60, "phone": 60}                                  # lines per hour and channel (more is dropped and counted)
FLAG_ALL, FLAG_KANAL = "INHALT_AUS", "INHALT_%s_AUS"


def _N():
    """the guest's content grammar and redactor (one source of truth)"""
    if GUEST_OPT not in sys.path:
        sys.path.insert(0, GUEST_OPT)
    import mgd_inhalt
    return mgd_inhalt


# ---------------------------------------------------------------- excerpt, alias, id, line
def auszug(*teile):
    """the parts -> ONE redacted excerpt line <= 240 chars (no '|', no line break). The host redactor (okulus_feed.scrub) first, then the guest's (IBAN, cards, codes, passwords, links, addresses, numbers)."""
    t = " ".join(str(x) for x in teile if x)
    t = F.scrub(t)
    t = _N().schwaerze(t)
    return re.sub(r"\s+", " ", t).strip()[:TEXT_MAX]


class Salz:
    """a private random key (0600) that makes alias and id unlinkable outside this machine"""
    def __init__(self, conf=None):
        conf = conf or CONF
        os.makedirs(conf, mode=0o700, exist_ok=True)
        p = os.path.join(conf, "inhalt-salz")
        try:
            self.wert = bytes.fromhex(open(p).read().strip())
        except (OSError, ValueError):
            self.wert = os.urandom(16)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(self.wert.hex())


def _mac(salz, *parts):
    return hmac.new(salz, "|".join(str(p) for p in parts).encode("utf-8", "replace"), hashlib.sha256).hexdigest()


def alias(salz, kanal, ident):
    return "a-" + _mac(salz, "alias", kanal, str(ident).strip().lower())[:6]


def msg_id(salz, kanal, uid):
    return _mac(salz, "id", kanal, uid)[:12]


def zeile(rec, salz):
    """record {kanal,uid,ident,klasse,art,ts,text} -> the feed line or None (rejected by the guest's own strict parser too). Non-text carries no text."""
    N = _N()
    try:
        kanal, klasse, art = rec["kanal"], rec["klasse"], rec["art"]
        if kanal not in KANAELE or klasse not in N.KLASSEN or art not in N.ARTEN:
            return None
        text = auszug(rec.get("text")) if art == "text" else ""
        ident = str(rec.get("ident") or "").strip()
        a = alias(salz, kanal, ident) if ident else "-"
        ln = "N|%s|%s|%s|%s|%s|%d|%s" % (kanal, msg_id(salz, kanal, rec["uid"]), a, klasse, art, int(rec["ts"]), text)
    except (KeyError, TypeError, ValueError):
        return None
    return ln if N.parse_n(ln) else None


def trocken_text(rows):
    return "\n".join("kanal=%s laenge=%d klasse=%s art=%s" % (r["kanal"], r["laenge"], r["klasse"], r["art"]) for r in rows) or "(nichts)"


# ---------------------------------------------------------------- who is known (read-only, in memory: only a yes/no leaves)
_BEK = {"t": -1e18, "d": None}


def bekannte_laden(db=None, jetzt=None):
    now = jetzt or time.time()
    if _BEK["d"] is not None and now - _BEK["t"] < 3600:
        return _BEK["d"]
    d = {"mail": set(), "namen": set(), "tel": set()}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % (db or PROFILE_DB), uri=True, timeout=5)
        try:
            for (n,) in c.execute("SELECT display_name FROM contact WHERE display_name<>''"):
                d["namen"].add(str(n).strip().lower())
            for kind, v, norm in c.execute("SELECT kind, value, norm FROM contact_field WHERE kind IN ('email','phone')"):
                if kind == "email":
                    d["mail"].add(str(v).strip().lower())
                else:
                    digits = re.sub(r"\D", "", str(norm or v))
                    if len(digits) >= 7:
                        d["tel"].add(digits[-9:])
        finally:
            c.close()
    except Exception:                                   # noqa: BLE001  no contacts: everybody is a stranger, which is the cautious reading
        pass
    _BEK.update(t=now, d=d)
    return d


def _art_von(text):
    """notification text -> 'sprache'|'bild'|'anhang'|'text' (WhatsApp/Android show a symbol or a word instead of the content)"""
    t = str(text or "").strip().lower()
    if re.match(r"^(\U0001F3A4|\U0001F399|♪)|^(sprachnachricht|voice message|audio|sprachmemo|sprachaufnahme)\b", t):
        return "sprache"
    if re.match(r"^(\U0001F4F7|\U0001F5BC|\U0001F3A5|\U0001F4F9)|^(foto|photo|bild|image|sticker|gif|video)\b", t):
        return "bild"
    if re.match(r"^(\U0001F4C4|\U0001F4CE)|^(dokument|document|datei|file|anhang)\b", t):
        return "anhang"
    return "text"


# ---------------------------------------------------------------- mail
def _dec(v):
    try:
        return str(email.header.make_header(email.header.decode_header(str(v or ""))))
    except Exception:                                   # noqa: BLE001
        return str(v or "")


def _text_von(msg):
    """(text, hat_anhang): text/plain first, else tags stripped from text/html; attachment parts are skipped entirely (not even the file name is looked at)"""
    plain, htm, anhang = [], [], False
    for part in msg.walk():
        if part.is_multipart():
            continue
        if part.get_filename() or "attachment" in str(part.get("Content-Disposition") or "").lower():
            anhang = True
            continue
        ct = part.get_content_type()
        if ct not in ("text/plain", "text/html"):
            continue
        try:
            t = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:                               # noqa: BLE001
            continue
        if ct == "text/plain":
            plain.append(t)
        else:
            t = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", t)
            htm.append(html.unescape(re.sub(r"<[^>]+>", " ", t)))
    pt, ht = " ".join(plain).strip(), " ".join(htm).strip()
    return (pt or ht), anhang


def mail_klasse(msg, adr, bekannt):
    if msg.get("List-Unsubscribe") or msg.get("List-Id") or str(msg.get("Precedence") or "").lower() in ("bulk", "list", "junk"):
        return "newsletter"
    auto = str(msg.get("Auto-Submitted") or "no").strip().lower()
    if (auto and auto != "no") or re.match(r"(?i)(no-?reply|do-?not-?reply|mailer-daemon|notifications?@|bounce)", adr or ""):
        return "system"
    return "bekannt" if adr and adr.lower() in bekannt["mail"] else "unbekannt"


def mail_record(raw, konto, uid, bekannt, jetzt):
    msg = email.message_from_bytes(raw)
    name, adr = email.utils.parseaddr(_dec(msg.get("From")))
    text, anhang = _text_von(msg)
    betreff = _dec(msg.get("Subject"))
    try:
        ts = email.utils.parsedate_to_datetime(msg.get("Date")).timestamp()
    except Exception:                                   # noqa: BLE001
        ts = jetzt
    art = "anhang" if (anhang and not text.strip()) else "text"
    return {"kanal": "mail", "uid": "%s/%s" % (konto, uid), "ident": (adr or name).lower(), "klasse": mail_klasse(msg, adr, bekannt), "art": art, "ts": min(ts, jetzt),
            "text": auszug("Betreff: " + betreff, text) if art == "text" else ""}


class MailQuelle:
    def __init__(self, factory, konten, state=None, bekannte=None, clock=time.time, max_neu=10):
        """factory(konto) -> an imaplib-like client or None; konten = tuple or callable; bekannte() -> {'mail','namen','tel'}"""
        self.factory, self._konten, self.state, self.bekannte, self.clock, self.max_neu = factory, konten, state or MAIL_STATE, bekannte or bekannte_laden, clock, max_neu

    def konten(self):
        return tuple(self._konten() if callable(self._konten) else self._konten)

    def _laden(self):
        try:
            d = json.load(open(self.state, encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _speichern(self, d):
        os.makedirs(os.path.dirname(self.state), exist_ok=True)
        fd = os.open(self.state + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(d, fh)
        os.replace(self.state + ".tmp", self.state)

    @staticmethod
    def _uids(cli, *crit):
        typ, d = cli.uid("SEARCH", None, *crit)
        return sorted(int(x) for x in (d[0].split() if typ == "OK" and d and d[0] else []))

    @staticmethod
    def _roh(cli, uid):
        typ, k = cli.uid("FETCH", str(uid), "(BODY.PEEK[]<0.%d>)" % FETCH_BYTES)         # PEEK: sets no \\Seen flag
        return k[0][1] if typ == "OK" and k and isinstance(k[0], tuple) else None

    def __call__(self):
        out, st = [], self._laden()
        bek = self.bekannte()
        for konto in self.konten():
            try:
                cli = self.factory(konto)
            except Exception:                           # noqa: BLE001  one broken account never stops the others
                continue
            if cli is None:
                continue
            try:
                cli.select("INBOX", readonly=True)
                if konto not in st:                     # first run of this account: remember where we are, no backlog
                    alle = self._uids(cli, "ALL")
                    st[konto] = max(alle) if alle else 0
                    continue
                neu = [u for u in self._uids(cli, "UID", "%d:*" % (st[konto] + 1)) if u > st[konto]][:self.max_neu]
                for u in neu:
                    st[konto] = u
                    raw = self._roh(cli, u)
                    if raw:
                        out.append(mail_record(raw, konto, u, bek, self.clock()))
            except Exception:                           # noqa: BLE001
                pass
            finally:
                try:
                    cli.logout()
                except Exception:                       # noqa: BLE001
                    pass
        try:
            self._speichern(st)
        except OSError:
            pass
        return out

    def trocken(self, n=3):
        """dry run: the last n messages per account -> ONLY [{kanal, laenge, klasse, art}]; no text, no state change"""
        rows, bek = [], self.bekannte()
        for konto in self.konten():
            try:
                cli = self.factory(konto)
                if cli is None:
                    continue
                try:
                    cli.select("INBOX", readonly=True)
                    for u in self._uids(cli, "ALL")[-max(1, int(n)):]:
                        raw = self._roh(cli, u)
                        if raw:
                            r = mail_record(raw, konto, u, bek, self.clock())
                            rows.append({"kanal": "mail", "laenge": len(r["text"]), "klasse": r["klasse"], "art": r["art"]})
                finally:
                    try:
                        cli.logout()
                    except Exception:                   # noqa: BLE001
                        pass
            except Exception:                           # noqa: BLE001
                continue
        return rows


# ---------------------------------------------------------------- WhatsApp: desktop notifications (listening only)
_BLOCK = re.compile(r"^(?=method call |method return |signal |error )", re.M)
_STR = re.compile(r'^   string "(.*?)"\n(?=   (?:uint32|string|array|int32|byte|boolean|variant)\b)', re.M | re.S)
_ORIGIN = re.compile(r"(?i)^(?:https?://)?web\.whatsapp\.com\s*\n")
_SAMMEL = re.compile(r"(?i)^\d+\s+(neue\s+)?(nachrichten|messages|chats)|neue nachrichten von \d+|checking for new messages|new messages$")
_PREFIX = re.compile(r"^([A-ZÄÖÜ][\w.\- ]{0,30}): \S")


def wa_klasse(titel, rest, bekannt):
    t = str(titel).strip().lower()
    if t in bekannt["namen"]:
        return "bekannt"
    if _PREFIX.match(rest or ""):
        return "gruppe"
    return "unbekannt"


class WaQuelle:
    def __init__(self, bekannte=None, clock=time.time, autostart=False):
        self.bekannte, self.clock, self.autostart = bekannte or bekannte_laden, clock, autostart
        self.q, self.proc, self.seen = collections.deque(maxlen=200), None, {}

    def _block(self, text):
        if "member=Notify" not in text.split("\n", 1)[0]:
            return
        body = text.split("\n", 1)[1] if "\n" in text else ""
        s = [m.group(1) for m in _STR.finditer(body)][:4]
        if len(s) < 4:
            return
        app, summary, text_roh = s[0], s[2], s[3]
        low = (app + "\n" + text_roh).lower()
        if not (_ORIGIN.match(text_roh) or "whatsapp" in app.lower() or "whatsapp" in low.split("\n", 1)[0]):
            return                                      # not WhatsApp: dropped at once, nothing kept
        rest = _ORIGIN.sub("", text_roh, count=1)
        if _SAMMEL.search(summary) or _SAMMEL.search(rest):
            return
        now = self.clock()
        k = hashlib.sha1((summary + "\n" + rest).encode("utf-8", "replace")).hexdigest()
        if now - self.seen.get(k, -1e18) < 5.0:         # GNOME sends some notifications twice
            return
        self.seen = {x: t for x, t in self.seen.items() if now - t < 60.0}
        self.seen[k] = now
        art = _art_von(rest.split("\n", 1)[0])
        bek = self.bekannte()
        ident = summary.strip()
        self.q.append({"kanal": "wa", "uid": "wa/%s/%d" % (k[:16], int(now // 10)), "ident": ident, "klasse": wa_klasse(ident, rest, bek), "art": art, "ts": now,
                       "text": auszug(rest) if art == "text" else ""})

    def einspeisen(self, text):
        """the output of dbus-monitor (whole or in pieces) -> blocks -> notifications; the rest is dropped"""
        for p in _BLOCK.split(text if text.endswith("\n") else text + "\n"):
            if p.strip():
                self._block(p)

    def start(self):
        if self.proc is not None:
            return
        self.proc = subprocess.Popen(["dbus-monitor", "--session", "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")

        def lesen():
            cur = []
            for ln in self.proc.stdout:
                if _BLOCK.match(ln) and cur:
                    self.einspeisen("".join(cur))
                    cur = []
                cur.append(ln)
            if cur:
                self.einspeisen("".join(cur))
        threading.Thread(target=lesen, daemon=True).start()

    def __call__(self):
        if self.autostart and self.proc is None:
            try:
                self.start()
            except OSError:
                return []
        out = list(self.q)
        self.q.clear()
        return out


# ---------------------------------------------------------------- phone: adb notification list
MESSENGER = {"com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "org.thoughtcrime.securesms", "com.google.android.apps.messaging", "com.android.mms", "com.samsung.android.messaging", "com.facebook.orca"}
MAILAPPS = {"com.google.android.gm", "com.android.email", "com.samsung.android.email.provider", "ch.protonmail.android"}
_REC = re.compile(r"(?m)^\s*NotificationRecord\(")
_FIELD = r"android\.%s=(?:\w*String \((.*)\)|(.*?) \(\w*String\)|(.*))\s*$"


def _extra(block, name):
    m = re.search(_FIELD % name, block, re.M)
    if not m:
        return ""
    v = next((g for g in m.groups() if g is not None), "")
    return "" if v.strip() == "null" else v.strip()


class PhoneQuelle:
    def __init__(self, abruf, bekannte=None, clock=time.time):
        """abruf() -> (connected, dumpsys text)"""
        self.abruf, self.bekannte, self.clock = abruf, bekannte or bekannte_laden, clock
        self.seen, self.erster = set(), True

    def lesen(self, alle=False):
        try:
            ok, text = self.abruf()
        except Exception:                               # noqa: BLE001
            return []
        if not ok or not text:
            return []
        bek, out, now = self.bekannte(), [], self.clock()
        for blk in _REC.split(text)[1:]:
            pkg = re.search(r"pkg=(\S+)", blk[:400])
            key = re.search(r"key=([^\s:]+)", blk[:600])
            if not pkg or pkg.group(1) not in MESSENGER | MAILAPPS:
                continue                                # everything but messengers/SMS/mail apps stays on the phone
            titel, roh = _extra(blk, "title"), _extra(blk, "text")
            if not titel and not roh:
                continue
            art = _art_von(roh)
            klasse = "bekannt" if titel.lower() in bek["namen"] else ("gruppe" if _PREFIX.match(roh) and pkg.group(1) in MESSENGER else "unbekannt")
            uid = "ph/%s/%s" % ((key.group(1) if key else pkg.group(1)), hashlib.sha1((titel + "\n" + roh).encode("utf-8", "replace")).hexdigest()[:10])
            out.append({"kanal": "phone", "uid": uid, "ident": titel, "klasse": klasse, "art": art, "ts": now, "text": auszug(roh) if art == "text" else ""})
        return out

    def __call__(self):
        recs = self.lesen()
        neu = [r for r in recs if r["uid"] not in self.seen]
        self.seen = {r["uid"] for r in recs}
        if self.erster:
            self.erster = False
            return []                                   # what is already in the shade when we start is no news
        return neu


def phone_abruf(run=None):
    """(connected, dumpsys text): only when the adb server runs and a device is bound; never starts adb, never touches the phone otherwise"""
    st = F._adb_status(run)
    if st.get("schritt") != "verbunden":
        return False, ""
    p = subprocess.run([F.ADB, "-L", "tcp:localhost:5037", "shell", "dumpsys", "notification", "--noredact"], capture_output=True, text=True, timeout=20, errors="replace")
    return p.returncode == 0, p.stdout


# ---------------------------------------------------------------- the feeder
class InhaltFeeder:
    def __init__(self, sources, push, conf=None, clock=time.time, caps=None):
        """sources {kanal: callable -> [record]}; push(kanal, text) delivers to the channel's OWN device `Inhalt <Kanal>` (PermissionError = that device is not approved / blocked)"""
        self.sources, self.push, self.conf, self.clock = dict(sources), push, conf or CONF, clock
        self.caps = dict(CAPS, **(caps or {}))
        self.salz = Salz(self.conf).wert
        self.outbox, self.ids, self.sent = [], collections.OrderedDict(), {k: collections.deque() for k in KANAELE}

    def an(self, kanal):
        return not os.path.exists(os.path.join(self.conf, FLAG_ALL)) and not os.path.exists(os.path.join(self.conf, FLAG_KANAL % kanal.upper()))

    def beat(self):
        """-> {gesendet, gedrosselt, denied, denied_kanaele, aus}. Never raises. While a channel's device is blocked (or the VM is down), THAT channel's source is not asked; the other channels go on."""
        res = {"gesendet": 0, "gedrosselt": 0, "denied": False, "denied_kanaele": [], "aus": False}
        now = self.clock()
        if os.path.exists(os.path.join(self.conf, FLAG_ALL)):
            res["aus"] = True
            return res
        ens = getattr(self.push, "ensure", None)
        for kanal in KANAELE if ens else ():             # the three devices exist (blocked) from the first beat, so Andreas finds them in the Desk even before a channel has anything to say
            try:
                ens(kanal)
            except Exception:                           # noqa: BLE001  VM down: next beat
                break
        for kanal, src in self.sources.items():
            if kanal not in KANAELE or not self.an(kanal):
                continue
            try:
                self.push(kanal, "")                    # probe: the Retina answers 403 for a device Andreas has not approved (or has blocked)
            except PermissionError:
                res["denied"] = True
                res["denied_kanaele"].append(kanal)
                continue
            except Exception:                           # noqa: BLE001  VM down / GUI not up: try again next beat
                continue
            try:
                recs = src() or []
            except Exception:                           # noqa: BLE001  one broken source never stops the others
                continue
            for r in recs:
                try:
                    if now - float(r["ts"]) > TTL_S:
                        continue
                    ln = zeile(r, self.salz)
                except (KeyError, TypeError, ValueError):
                    continue
                if not ln:
                    continue
                i = ln.split("|", 3)[2]
                if i in self.ids:
                    continue
                q = self.sent[kanal]
                while q and now - q[0] > 3600.0:
                    q.popleft()
                if len(q) + sum(1 for o in self.outbox if o[1] == kanal) >= self.caps[kanal]:
                    res["gedrosselt"] += 1
                    continue
                self.ids[i] = now
                while len(self.ids) > DEDUP_MAX:
                    self.ids.popitem(last=False)
                self.outbox.append((now, kanal, ln))
        self.outbox = [o for o in self.outbox if now - o[0] <= TTL_S]
        for kanal in KANAELE:
            if kanal in res["denied_kanaele"]:
                continue
            mine = [o for o in self.outbox if o[1] == kanal]
            for chunk in F.chunks([o[2] for o in mine], PUSH_MAX):
                lines = chunk.split("\n")
                try:
                    self.push(kanal, chunk)
                except PermissionError:
                    res["denied"] = True
                    res["denied_kanaele"].append(kanal)
                    break
                except Exception:                       # noqa: BLE001
                    break
                for ln in lines:
                    self.sent[ln.split("|", 2)[1]].append(now)
                self.outbox = [o for o in self.outbox if o[2] not in lines]
                res["gesendet"] += len(lines)
        return res


# ---------------------------------------------------------------- real sources, transport, command line
_MAILMOD = {}


def _mailmod():
    if "m" not in _MAILMOD:
        spec = importlib.util.spec_from_file_location("mail_wichtig_inhalt", MAIL_SCRIPT)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)                      # only definitions (the script's main() is behind __name__)
        _MAILMOD["m"] = m
    return _MAILMOD["m"]


def real_konten():
    try:
        return tuple(_mailmod().KONTEN)
    except Exception:                                   # noqa: BLE001
        return ()


def real_factory(konto):
    return _mailmod().goa_dienst(konto)


def real_sources(conf=None):
    """constructing starts nothing: the dbus listener starts at the first call of the WhatsApp source"""
    return {"mail": MailQuelle(real_factory, real_konten), "wa": WaQuelle(autostart=True), "phone": PhoneQuelle(phone_abruf)}


class _Push:
    """push(kanal, text) through the channel's own device; `.ensure(kanal)` registers it (blocked)"""
    def __init__(self, transport):
        self.t = transport

    def __call__(self, kanal, text):
        return self.t(G.inhalt_geraet(kanal), text)

    def ensure(self, kanal):
        return self.t.ensure(G.inhalt_geraet(kanal))


def real_push(conf=None, req=None, vm=None):
    return _Push(G.Transport("inhalt", req or F._req, conf or CONF, vm_ids=F.vm_ids if vm is None else vm))


def register(req=None, conf=None):
    """create the three content devices once (tokens into geraete-inhalt.json, 0600, never printed). NOT approved: Andreas approves each channel in the Desk. -> {device name: id}"""
    p = real_push(conf, req, vm=False)
    return {G.inhalt_geraet(k).name: p.ensure(k)["id"] for k in KANAELE}


def status(conf=None):
    c = conf or CONF
    vm = F.vm_geraete()
    byid = {x.get("id"): x for x in (vm or [])}
    reg = G.registry_laden(c, "inhalt")
    kan = {}
    for k in KANAELE:
        e = reg.get(G.inhalt_geraet(k).key)
        kan[k] = {"registriert": bool(e), "freigegeben": (byid.get(e["id"]) or {}).get("approved") if e and vm is not None else None}
    return {"vm_erreichbar": vm is not None, "kanaele": kan,
            "schalter": {"global": not os.path.exists(os.path.join(c, FLAG_ALL)), **{k: not os.path.exists(os.path.join(c, FLAG_KANAL % k.upper())) for k in KANAELE}}}


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "register":
        print(json.dumps({"registriert": sorted(register()), "hinweis": "Andreas gibt jeden Kanal (Inhalt Mail/WhatsApp/Handy) einzeln im Desk (Reiter Geraete) frei; ohne Freigabe kommt nichts an."}))
    elif cmd == "status":
        print(json.dumps(status()))
    elif cmd == "trocken":
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 3
        src = real_sources()
        print(trocken_text(src["mail"].trocken(n)))
        print("wa: Live-Strom (dbus-monitor), kein Trockenlauf; phone: " + ("verbunden" if phone_abruf()[0] else "kein Geraet gebunden"))
    elif cmd in ("once", "daemon"):
        zeige = "--zeige" in argv
        push = real_push()

        class Zeig:
            ensure = staticmethod(push.ensure)

            def __call__(self, kanal, text):
                if zeige and text:
                    print(text)
                return push(kanal, text)
        f = InhaltFeeder(real_sources(), Zeig())
        while True:
            r = f.beat()
            if cmd == "once":
                print(json.dumps(r))
                return 0
            time.sleep(TAKT_S)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
