#!/usr/bin/env python3
"""Atlas bridge for the Desk page "Atlas" (host side, loopback only, stdlib only, READ ONLY).
Atlas = people profiles + world model + chronicle in one place, with search and filters (gender, country, language, place,
channel, age, guest, interests, labels, data points ...). Every database is opened with `mode=ro` (URI) and `query_only`;
this bridge never writes into profile.db / unified.db / chronik.db. Its only own files are the language cache
(sprache_cache.json, chmod 600) next to the first-name list.

  python3 sync/mgd_atlas.py serve [PORT]      default 8881, 127.0.0.1 only
  python3 sync/mgd_atlas.py index             build the index once and print the overview (for checks)

GET /atlas/status                 index state (ready, size, age, sources)
GET /atlas/suche?q=&lang=de|en&geschlecht=&land=&sprache=&ort=&kanal=&alter=&gast=&gastjahr=&interesse=&label=&hat=&stufe=&min_punkte=&nur_belegt=&sort=&seite=&pro=
                                  free text (own gender/language words + the profile-ui search on 8641) + facet filters
                                  (comma = OR inside one facet, AND across facets) -> hits (no phone numbers / mails) + facet counters
GET /atlas/person?id=             all data points of one person, grouped, with source and certainty (phone/mail only here)
GET /atlas/welt?q=&typ=           world model (entities, aliases, graph neighbours) + chronicle (artefacts, learning steps, step counts)
GET /atlas/ueberblick             numbers for the start view
Only Desk origins, loopback Host. Environment (tests): MGD_ATLAS_PORT, MGD_ATLAS_PROFILE_DB, MGD_ATLAS_UNIFIED_DB, MGD_ATLAS_CHRONIK_DB,
MGD_ATLAS_SUCHE_URL ('' = no profile-ui), MGD_ATLAS_DIR, MGD_ATLAS_INTERVALL, MGD_ATLAS_HEUTE (YYYY-MM-DD).
"""
import datetime
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

H = Path.home()
E = os.environ.get
PROFILE_DB = Path(E("MGD_ATLAS_PROFILE_DB", str(H / ".local/share/profile/profile.db"))).expanduser()
UNIFIED_DB = Path(E("MGD_ATLAS_UNIFIED_DB", str(H / ".local/share/agentzero/unified.db"))).expanduser()
CHRONIK_DB = Path(E("MGD_ATLAS_CHRONIK_DB", str(H / ".local/share/chronik/chronik.db"))).expanduser()
SUCHE_URL = E("MGD_ATLAS_SUCHE_URL", "http://127.0.0.1:8641").rstrip("/")
ATLAS_DIR = Path(E("MGD_ATLAS_DIR", str(H / ".local/share/profile/atlas"))).expanduser()
PORT = int(E("MGD_ATLAS_PORT", "8881"))
INTERVALL = int(E("MGD_ATLAS_INTERVALL", "600"))
PROFILE_UI = "http://127.0.0.1:8641"
ORIGINS = {"http://%s:%s" % (h, p) for h in ("127.0.0.1", "localhost")
           for p in (E("MGD_GUI_PORT", "8861"), E("MGD_DESK_PORT", "8867"), "8861", "8867", "8874", "8875")}
PRO_SEITE = 50
SUCHE_MAX_SEITEN = 10            # profile-ui: at most 10 x 200 hits per free-text query
log_lock = threading.Lock()


def heute():
    h = E("MGD_ATLAS_HEUTE")
    if h:
        return datetime.date.fromisoformat(h)
    return datetime.date.today()


def falte(s):
    """lower case, umlauts written out, accents removed ("Müller" -> "mueller")."""
    s = str(s or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


# ---------------------------------------------------------------- read-only database access
def oeffne(path, timeout=3.0, budget=4.0):
    """sqlite read only (URI mode=ro + query_only). A progress handler stops any query after `budget` seconds."""
    con = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(str(path)), uri=True, timeout=timeout, check_same_thread=False)
    con.execute("PRAGMA query_only=1")
    t0 = time.monotonic()
    con.set_progress_handler(lambda: 1 if time.monotonic() - t0 > budget else 0, 20000)
    return con


# ---------------------------------------------------------------- languages
SPRACHEN = OrderedDict([
    ("de", ("Deutsch", "German")), ("en", ("Englisch", "English")), ("fr", ("Französisch", "French")), ("it", ("Italienisch", "Italian")),
    ("es", ("Spanisch", "Spanish")), ("pt", ("Portugiesisch", "Portuguese")), ("nl", ("Niederländisch", "Dutch")), ("pl", ("Polnisch", "Polish")),
    ("cs", ("Tschechisch", "Czech")), ("sk", ("Slowakisch", "Slovak")), ("hu", ("Ungarisch", "Hungarian")), ("sl", ("Slowenisch", "Slovenian")),
    ("hr", ("Kroatisch", "Croatian")), ("sr", ("Serbisch", "Serbian")), ("ro", ("Rumänisch", "Romanian")), ("bg", ("Bulgarisch", "Bulgarian")),
    ("ru", ("Russisch", "Russian")), ("uk", ("Ukrainisch", "Ukrainian")), ("tr", ("Türkisch", "Turkish")), ("el", ("Griechisch", "Greek")),
    ("da", ("Dänisch", "Danish")), ("sv", ("Schwedisch", "Swedish")), ("no", ("Norwegisch", "Norwegian")), ("fi", ("Finnisch", "Finnish")),
    ("ja", ("Japanisch", "Japanese")), ("zh", ("Chinesisch", "Chinese")), ("ar", ("Arabisch", "Arabic")),
])
# words that name a language (German + English), folded -> code
SPRACH_WORT = {}
for _c, (_de, _en) in SPRACHEN.items():
    SPRACH_WORT[falte(_de)] = _c
    SPRACH_WORT[falte(_en)] = _c
SPRACH_WORT.update({"hollaendisch": "nl", "flaemisch": "nl", "tschechich": "cs", "englich": "en", "schwyzerduetsch": "de", "oesterreichisch": "de"})

# stop words: only words that are typical for ONE language (or few); a word in several lists counts split
_STOP = {
    "de": "und ich nicht ist das mit auf fuer für wir bitte danke ein eine einen auch noch schon aber wenn dann kann habe haben sind wird gerne heute "
          "wie bei oder mir dir uns euch hallo liebe lg grüße grüsse gruss gruß servus bin bist schön nur gut nein ihr ihnen leider vielen dank "
          "morgen jetzt hier gibt sehr weil ob kommen würde wäre möchte möchten freue uhr",
    "en": "the and you are thank thanks please have with this that would can our your hello dear regards best just what when there here see from "
          "it my not we they will be been were could should about very much looking forward great",
    "fr": "le la les et je vous nous est pas une des du pour avec merci bonjour oui très tres que qui dans sur mais ce cette au aux bien être suis avons "
          "votre notre cordialement salut",
    "it": "il lo gli sono che non per della grazie ciao buongiorno anche molto siamo sei questo questa bene abbiamo ho hai dove quando vorrei "
          "cordiali saluti",
    "es": "el los las que gracias hola por para estoy estamos muy pero como buenos días dias tengo tenemos usted nosotros está esta saludos",
    "pt": "obrigado obrigada não você olá ola bom muito com uma sim estou estamos também",
    "nl": "het een ik niet van wij jullie bedankt groeten graag zijn hebben ook maar kunnen onze heel alvast weer nog bij naar mijn groetjes dag",
    "pl": "nie jest się sie że ze dziękuję dziekuje dzień dzien dobry proszę prosze jak tak czy mam jestem będzie bedzie tylko bardzo już juz "
          "ale mnie pan pani",
    "cs": "děkuji dekuji dobrý dobry prosím prosim ano jsem bude velmi také take máme mame není neni který ktery jsme ještě jeste",
    "sk": "ďakujem dakujem prosím prosim áno ano som bude veľmi velmi tiež tiez sme ešte este ktorý ktory dobrý dobry",
    "hu": "és hogy nem köszönöm koszonom igen vagyok van jó szia kérem kerem mert csak már még egy az ez lesz holnap nagyon köszi koszi",
    "sl": "hvala lep pozdrav sem smo tudi zelo lahko kje bomo imam prosim dober",
    "hr": "hvala pozdrav molim sam smo vrlo dobar kako što sto gdje imam možete mozete ste može moze",
    "ro": "și si este nu pentru mulțumesc multumesc bună buna sunt vă va cu ce care foarte că ca",
    "tr": "ve bir bu için icin teşekkür tesekkur merhaba ben sen değil degil evet var çok cok iyi",
    "ru": "и в не на что я с это спасибо здравствуйте привет да как мы вы",
    "uk": "і що це ви ми дякую привіт так",
    "bg": "и не на да е съм ще благодаря здравейте",
}
STOP_LANG = {}
for _l, _ws in _STOP.items():
    for _w in _ws.split():
        STOP_LANG.setdefault(_w, set()).add(_l)
WORT_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
LAND_SPRACHE = {"AT": ["de"], "DE": ["de"], "LI": ["de"], "CH": ["de"], "LU": ["de", "fr"], "GB": ["en"], "US": ["en"], "IE": ["en"], "AU": ["en"],
                "CA": ["en"], "NZ": ["en"], "FR": ["fr"], "BE": ["nl", "fr"], "IT": ["it"], "SM": ["it"], "ES": ["es"], "MX": ["es"], "AR": ["es"],
                "CO": ["es"], "CL": ["es"], "PT": ["pt"], "BR": ["pt"], "NL": ["nl"], "PL": ["pl"], "CZ": ["cs"], "SK": ["sk"], "HU": ["hu"],
                "SI": ["sl"], "HR": ["hr"], "BA": ["hr"], "RS": ["sr"], "RO": ["ro"], "MD": ["ro"], "BG": ["bg"], "RU": ["ru"], "BY": ["ru"],
                "UA": ["uk"], "TR": ["tr"], "GR": ["el"], "CY": ["el"], "DK": ["da"], "SE": ["sv"], "NO": ["no"], "FI": ["fi"], "JP": ["ja"],
                "CN": ["zh"], "TW": ["zh"], "EG": ["ar"], "MA": ["ar"], "TN": ["ar"], "SA": ["ar"], "AE": ["ar"]}


def sprache_nachricht(text):
    """-> language code of one message or None (needs >= 2 stop-word points and a clear lead)."""
    score = Counter()
    for w in WORT_RE.findall(str(text or "").lower()):
        ls = STOP_LANG.get(w)
        if ls:
            for l in ls:
                score[l] += 1.0 / len(ls)
    if not score:
        return None
    (l1, s1), *rest = score.most_common(2)
    s2 = rest[0][1] if rest else 0.0
    if s1 >= 2 and s1 >= 1.5 * s2:
        return l1
    return None


def sprachen_aus_zaehlung(counts, min_nachrichten=2, min_anteil=0.2):
    """{lang: messages} -> languages that are carried by enough messages (sorted by count)."""
    tot = sum(counts.values())
    if tot < min_nachrichten:
        return []
    return [l for l, n in sorted(counts.items(), key=lambda x: -x[1]) if n >= min_nachrichten and n >= min_anteil * tot]


def sprache_aus_text(wert):
    """free text of a 'language' field ("Englisch", "wenigDeutsch", "Gaestesprache: fr") -> codes."""
    f = falte(wert)
    out = []
    for wort, code in SPRACH_WORT.items():
        if len(wort) >= 4 and wort in f and code not in out:
            out.append(code)
    for tok in re.findall(r"\b([a-z]{2})\b", f):
        if tok in SPRACHEN and tok not in out and tok not in ("da", "no", "es", "it"):   # 2-letter codes, ambiguous words left out
            out.append(tok)
    return out


# ---------------------------------------------------------------- gender (only stated or guessed from the first name, never from looks/origin)
WEIBLICH_ANREDE = re.compile(r"^(frau|fr\.?|mrs\.?|ms\.?|miss|madame|mme\.?|signora)$")
MAENNLICH_ANREDE = re.compile(r"^(herr|hr\.?|hrn\.?|mr\.?|monsieur|signor)$")
WEIBLICH_TITEL = re.compile(r"^(mag\.?a\.?|maga\.?|magistra|dr\.?in|di\.?in|ing\.?in|chefin|.{3,}(er|or|ent|ant|ist|log|eur|ör|oer|ar|är|aer|ier|at|ekt|ot|ent)in(nen)?)$")


def geschlecht_aus_text(text):
    """'Frau', 'Mag.a', 'Geschäftsführerin', 'Mr.' ... -> 'w' | 'm' | None (only clear words)."""
    for tok in re.split(r"[\s,;/()]+", str(text or "").strip().lower()):
        tok = tok.strip(".:-") if tok not in ("fr.", "hr.", "mr.", "mrs.", "ms.", "mag.a", "dr.in", "di.in", "ing.in") else tok
        if not tok:
            continue
        if WEIBLICH_ANREDE.match(tok) or WEIBLICH_TITEL.match(tok):
            return "w"
        if MAENNLICH_ANREDE.match(tok):
            return "m"
    return None


def vorname_schluessel(given):
    t = re.split(r"[\s\-]+", str(given or "").strip())
    return t[0].lower() if t and t[0] else ""


# ---------------------------------------------------------------- free text: own gender/language words, rest goes to the profile-ui
G_WORT = {"frauen": "w", "weiblich": "w", "weibliche": "w", "weiblichen": "w", "damen": "w", "women": "w", "female": "w", "females": "w", "ladies": "w",
          "maenner": "m", "maennlich": "m", "maennliche": "m", "maennlichen": "m", "herren": "m", "men": "m", "male": "m", "males": "m", "gentlemen": "m"}
FUELL = {"die", "der", "das", "den", "welche", "welcher", "und", "who", "that", "which", "and", "sprechen", "spricht", "sprechende", "sprechenden",
         "speak", "speaks", "speaking", "sprache", "sprachen", "language", "languages", "people", "personen", "leute"}
SPRECH = {"spricht", "sprechen", "sprechende", "sprechenden", "speak", "speaks", "speaking", "speakers", "sprache"}


# the profile-ui understands only German: a few English words are put into German before the rest is sent there
EN_DE = {"guests": "Gäste", "guest": "Gast", "from": "aus", "with": "mit", "camper": "Wohnmobil", "campers": "Wohnmobil", "motorhome": "Wohnmobil",
         "campervan": "Wohnmobil", "rv": "Wohnmobil", "birthday": "Geburtstag", "birthdays": "Geburtstag", "interest": "Interesse", "label": "Label",
         "germany": "Deutschland", "austria": "Österreich", "switzerland": "Schweiz", "italy": "Italien", "netherlands": "Niederlanden",
         "holland": "Niederlanden", "czechia": "Tschechien", "poland": "Polen", "france": "Frankreich", "hungary": "Ungarn", "slovenia": "Slowenien",
         "croatia": "Kroatien", "slovakia": "Slowakei", "spain": "Spanien", "belgium": "Belgien", "denmark": "Dänemark", "britain": "Großbritannien",
         "uk": "Großbritannien", "england": "Großbritannien", "usa": "USA", "vienna": "Wien", "styria": "Steiermark",
         "january": "Januar", "february": "Februar", "march": "März", "april": "April", "may": "Mai", "june": "Juni", "july": "Juli",
         "august": "August", "september": "September", "october": "Oktober", "november": "November", "december": "Dezember",
         "german": "deutsche", "austrian": "österreichische", "dutch": "niederländische", "italian": "italienische", "french": "französische",
         "czech": "tschechische", "polish": "polnische", "swiss": "schweizer", "british": "britische", "hungarian": "ungarische", "slovenian": "slowenische"}
EN_ARTIKEL = {"a", "an", "the"}


def auf_deutsch(rest):
    toks = rest.split()
    out, uebersetzt = [], False
    for t in toks:
        k = t.strip(",.;:!?").lower()
        if k in EN_DE:
            out.append(EN_DE[k])
            uebersetzt = True
        else:
            out.append(t)
    if uebersetzt:
        out = [t for t in out if t.lower() not in EN_ARTIKEL]
    return " ".join(out)


MAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
TEL_RE = re.compile(r"(?<!\w)\+?\d[\d \-/().]{6,}\d")


def ohne_kontaktdaten(s):
    """for lists: e-mail addresses and phone numbers inside names/labels are replaced (contacts without a name are named by their mail)."""
    s = MAIL_RE.sub("[E-Mail]", str(s or ""))
    return TEL_RE.sub("[Telefon]", s)


def deute_freitext(q, englisch=False):
    """English words are only put into German when the page runs in English (a German "May" or "Mark" stays a name).
    -> (filters {'geschlecht': [...], 'sprache': [...]}, rest text, understood [(text, filter)])."""
    words = str(q or "").split()
    f = {"geschlecht": [], "sprache": []}
    used = [False] * len(words)
    verstanden = []
    for i, w in enumerate(words):
        k = falte(w.strip(",.;:!?\"'()"))
        if k in G_WORT:
            g = G_WORT[k]
            if g not in f["geschlecht"]:
                f["geschlecht"].append(g)
            used[i] = True
            verstanden.append((w, "geschlecht:" + g))
            continue
        m = re.match(r"^([a-z]+?)-?sprachig(e|en|er|es)?$", k) or re.match(r"^([a-z]+?)-?speaking$", k)
        code = None
        if m and m.group(1) in SPRACH_WORT:
            code = SPRACH_WORT[m.group(1)]
        elif k in SPRACH_WORT:
            de_name = k in {falte(v[0]) for v in SPRACHEN.values()} or k in ("hollaendisch", "flaemisch")
            neighbour = any(falte(words[j].strip(",.;:!?")) in SPRECH for j in (i - 1, i + 1) if 0 <= j < len(words))
            if de_name or neighbour:          # "Englisch" always; "English"/"German" only next to speak/spricht
                code = SPRACH_WORT[k]
        if code:
            if code not in f["sprache"]:
                f["sprache"].append(code)
            used[i] = True
            verstanden.append((w, "sprache:" + code))
            for j in (i - 1, i + 1):
                if 0 <= j < len(words) and falte(words[j].strip(",.;:!?")) in SPRECH:
                    used[j] = True
    if verstanden:
        rest = [w for i, w in enumerate(words) if not used[i] and falte(w.strip(",.;:!?")) not in FUELL]
    else:
        rest = words
    rest_text = " ".join(rest).strip()
    if englisch:
        rest_text = auf_deutsch(rest_text)
    if not re.search(r"\w", rest_text):
        rest_text = ""
    return f, rest_text, verstanden


# ---------------------------------------------------------------- the index
STUFEN = [(0, "leer"), (1, "duenn"), (7, "mittel"), (15, "gut"), (40, "reich")]   # about the quartiles of the real data (median 10)
ALTERS_GRUPPEN = [(0, 17, "u18"), (18, 29, "18-29"), (30, 39, "30-39"), (40, 49, "40-49"), (50, 59, "50-59"), (60, 69, "60-69"), (70, 200, "70+")]
FACETTEN = ("geschlecht", "land", "sprache", "ort", "kanal", "alter", "gast", "gastjahr", "interesse", "label", "hat", "stufe")
LIST_FACETTEN = ("land", "sprache", "ort", "kanal", "gastjahr", "interesse", "label", "hat")


def stufe(punkte):
    s = "leer"
    for grenze, name in STUFEN:
        if punkte >= grenze:
            s = name
    return s


def altersgruppe(alter):
    if alter is None:
        return "unbekannt"
    for a, b, n in ALTERS_GRUPPEN:
        if a <= alter <= b:
            return n
    return "unbekannt"


def geburtsjahr(norm, heute_d):
    m = re.match(r"^(\d{4})-(\d\d)-(\d\d)$", str(norm or ""))
    if not m:
        return None
    y = int(m.group(1))
    if y < 1910 or y > heute_d.year:
        return None
    return y


def lade_vornamen():
    p = ATLAS_DIR / "vornamen_geschlecht.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return {str(k).lower(): v for k, v in d.items() if v in ("m", "w", "u")} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class SprachCache:
    """Language counts per contact from the person's own messages (direction 'in'). Incremental by max(sammler_text.id);
    stored in sprache_cache.json (600). Never keeps message texts."""
    VERSION = 2

    def __init__(self, path):
        self.path = Path(path)
        self.daten = {}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if d.get("version") == self.VERSION:
                self.daten = {int(k): v for k, v in d.get("kontakte", {}).items()}
        except (OSError, ValueError, AttributeError):
            self.daten = {}

    def aktualisieren(self, con):
        stand = {}
        for cid, mx, n in con.execute("SELECT contact_id, MAX(id), COUNT(*) FROM sammler_text WHERE richtung='in' AND text IS NOT NULL "
                                      "AND text != '' GROUP BY contact_id"):
            stand[cid] = (mx, n)
        neu = 0
        voll, inkr = [], {}
        for cid, (mx, n) in stand.items():
            alt = self.daten.get(cid)
            if not alt or alt.get("n", 0) > n or alt.get("max", 0) > mx:
                voll.append(cid)
            elif alt.get("max", 0) < mx:
                inkr[cid] = alt.get("max", 0)
        for cid in list(self.daten):
            if cid not in stand:
                del self.daten[cid]
        for cid in voll:
            self.daten[cid] = {"max": 0, "n": 0, "z": {}, "k": 0}
            inkr[cid] = 0
        if inkr:
            ab = min(inkr.values())
            cur = con.execute("SELECT id, contact_id, text FROM sammler_text WHERE richtung='in' AND text IS NOT NULL AND text != '' AND id > ? "
                              "ORDER BY id", (ab,))
            for rid, cid, text in cur:
                if cid not in inkr or rid <= inkr[cid]:
                    continue
                d = self.daten[cid]
                l = sprache_nachricht(text)
                if l:
                    d["z"][l] = d["z"].get(l, 0) + 1
                    d["k"] += 1
                neu += 1
            for cid in inkr:
                self.daten[cid]["max"], self.daten[cid]["n"] = stand[cid]
        if neu or voll:
            self.speichern()
        return neu

    def speichern(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"version": self.VERSION, "erzeugt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                           "kontakte": {str(k): v for k, v in self.daten.items()}}, fh, separators=(",", ":"))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def sprachen(self, cid):
        d = self.daten.get(cid)
        if not d:
            return [], 0
        return sprachen_aus_zaehlung(d.get("z", {})), d.get("n", 0)


def _gast_tag(t):
    return falte(t).startswith(("_airbnb", "airbnb", "booking", "gast"))


def baue_index():
    """-> dict with persons (list of compact dicts), meta, overview. Only reads."""
    t0 = time.time()
    hd = heute()
    vornamen = lade_vornamen()
    con = oeffne(PROFILE_DB, budget=120)
    try:
        P = {}
        for row in con.execute("SELECT id, display_name, clean_name, given_name, family_name, honorific_prefix, honorific_suffix, nickname, "
                               "name_fallback FROM contact WHERE deleted_upstream=0"):
            cid, dn, cn, gn, fn, hp, hs, nick, nfb = row
            P[cid] = {"id": cid, "name": (cn or dn or "").strip() or ("#%d" % cid), "gn": gn or "", "anrede": " ".join(x for x in (hp, hs) if x),
                      "nick": nick or "", "fn": fn or "", "punkte": 0, "laender": {}, "orte": [], "kanaele": [], "labels": [], "interessen": [],
                      "hat": set(), "sprachen": {}, "gast": False, "gastjahre": set(), "n_inter": 0, "letzte": "", "geb": None, "geb_md": None,
                      "g": None, "gq": "", "titel": [], "org": [], "fahrzeug": [], "such": []}
        gast_quelle = set()
        for cid, kind, value, norm, label, source, derived in con.execute(
                "SELECT contact_id, kind, value, norm, label, source, derived FROM contact_field WHERE active=1"):
            p = P.get(cid)
            if not p:
                continue
            p["punkte"] += 1
            if source == "google:names":
                gast_quelle.add(cid)
            if kind == "phone":
                p["hat"].add("telefon")
            elif kind == "email":
                p["hat"].add("email")
            elif kind == "birthday":
                p["hat"].add("geburtstag")
                y = geburtsjahr(norm or value, hd)
                if y and (p["geb"] is None):
                    p["geb"] = y
                m = re.match(r"^(?:\d{4}|-)-(\d\d)-(\d\d)$", str(norm or ""))
                if m and not p["geb_md"]:
                    p["geb_md"] = (int(m.group(1)), int(m.group(2)))
            elif kind == "language":
                for c in sprache_aus_text(value):
                    p["sprachen"].setdefault(c, "angegeben")
            elif kind == "nationality":
                code = (norm or value or "").strip().upper()
                if re.fullmatch(r"[A-Z]{2}", code):
                    p["laender"].setdefault(code, "Staatsangehoerigkeit")
            elif kind == "vehicle":
                p["hat"].add("fahrzeug")
                if value and len(p["fahrzeug"]) < 3:
                    p["fahrzeug"].append(value[:40])
            elif kind == "stay":
                p["hat"].add("aufenthalt")
                if label in ("Anreise", "Ankunft", "Aufenthalt", "Abreise", "Checkout"):
                    m = re.match(r"^(\d{4})-\d\d-\d\d", str(value or ""))
                    if m:
                        p["gastjahre"].add(m.group(1))
            elif kind == "org":
                p["hat"].add("firma")
                if value and len(p["org"]) < 2:
                    p["org"].append(value[:60])
            elif kind == "title":
                p["hat"].add("firma")
                if value and len(p["titel"]) < 2:
                    p["titel"].append(value[:60])
                g = geschlecht_aus_text(value)
                if g and p["g"] is None:
                    p["g"], p["gq"] = g, "angegeben"
            elif kind in ("url",):
                p["hat"].add("url")
            elif kind == "relation":
                p["hat"].add("beziehung")
        for cid, cc, city, kind, derived, source in con.execute(
                "SELECT contact_id, country_code, city, kind, derived, source FROM place WHERE active=1"):
            p = P.get(cid)
            if not p:
                continue
            p["punkte"] += 1
            if kind in ("adresse", "wohnort", "standort"):
                p["hat"].add("adresse")
            cc = (cc or "").strip().upper()
            if re.fullmatch(r"[A-Z]{2}", cc):
                q = "Telefonvorwahl" if derived else ("Adresse" if kind in ("adresse", "wohnort", "standort", "aufenthalt") else
                                                       "Geburtsort" if kind == "geburtsort" else "angegeben")
                alt = p["laender"].get(cc)
                if alt is None or alt == "Telefonvorwahl":
                    p["laender"][cc] = q
            if city and city.strip() and city.strip() not in p["orte"] and len(p["orte"]) < 4:
                p["orte"].append(city.strip()[:50])
        for cid, topic in con.execute("SELECT contact_id, topic FROM interest WHERE active=1"):
            p = P.get(cid)
            if p:
                p["punkte"] += 1
                if topic and topic not in p["interessen"] and len(p["interessen"]) < 12:
                    p["interessen"].append(topic[:50])
        for cid, tag in con.execute("SELECT contact_id, tag FROM tag WHERE active=1"):
            p = P.get(cid)
            if p:
                p["punkte"] += 1
                if tag and tag not in p["labels"] and len(p["labels"]) < 12:
                    p["labels"].append(tag[:50])
                if tag and _gast_tag(tag):
                    gast_quelle.add(cid)
        for cid, plat, nur_kand in con.execute("SELECT contact_id, platform, MIN(nur_kandidat) FROM v_channel_aggregiert GROUP BY contact_id, platform"):
            p = P.get(cid)
            if p and not nur_kand:
                p["punkte"] += 1
                if plat not in p["kanaele"]:
                    p["kanaele"].append(plat)
        for cid, plat in con.execute("SELECT DISTINCT contact_id, platform FROM interaction WHERE active=1"):
            p = P.get(cid)                    # real traffic on a platform = the channel is in use (even if the channel row is only a candidate)
            if not p or not plat:
                continue
            if plat == "kalender":
                p["hat"].add("kalender")
            elif plat not in p["kanaele"]:
                p["kanaele"].append(plat)
        for cid, n, last in con.execute("SELECT contact_id, COUNT(*), MAX(occurred_at) FROM interaction WHERE active=1 GROUP BY contact_id"):
            p = P.get(cid)
            if p:
                p["punkte"] += n
                p["n_inter"], p["letzte"] = n, (last or "")[:10]
                p["hat"].add("verlauf")
        for cid, n in con.execute("SELECT contact_id, COUNT(*) FROM summary GROUP BY contact_id"):
            p = P.get(cid)
            if p:
                p["punkte"] += n
                p["hat"].add("zusammenfassung")
        for cid, n, anfang in con.execute("SELECT contact_id, COUNT(*), MIN(substr(COALESCE(masked_text, ''), 1, 30)) FROM contact_note_raw "
                                          "WHERE active=1 GROUP BY contact_id"):
            p = P.get(cid)
            if p:
                p["punkte"] += n
                p["hat"].add("notiz")
                first = (anfang or "").strip().split(" ", 1)[0] if anfang else ""
                if p["g"] is None and first and (WEIBLICH_ANREDE.match(first.lower()) or MAENNLICH_ANREDE.match(first.lower())):
                    p["g"], p["gq"] = geschlecht_aus_text(first), "angegeben"
        cache = SprachCache(ATLAS_DIR / "sprache_cache.json")
        neu_gelesen = cache.aktualisieren(con)
    finally:
        con.close()

    personen = []
    n_nachrichten_sprache = 0
    for cid, p in P.items():
        if cid in gast_quelle:
            p["gast"] = True
        if p["hat"] & {"aufenthalt", "fahrzeug"}:
            p["gast"] = True
        # gender: stated (salutation/title/note) > first name list > unknown
        if p["g"] is None:
            g = geschlecht_aus_text(p["anrede"]) or (geschlecht_aus_text(p["name"].split(" ", 1)[0]) if re.match(r"^(Frau|Herr|Mr|Mrs|Ms)\b", p["name"]) else None)
            if g:
                p["g"], p["gq"] = g, "angegeben"
        if p["g"] is None:
            v = vornamen.get(vorname_schluessel(p["gn"]))
            if v in ("m", "w"):
                p["g"], p["gq"] = v, "vorname"
        if p["g"] is None:
            p["g"], p["gq"] = "u", ""
        # languages: stated > from messages > from the country
        ls, _n = cache.sprachen(cid)
        if ls:
            n_nachrichten_sprache += 1
        for c in ls:
            p["sprachen"].setdefault(c, "nachrichten")
        for cc, q in p["laender"].items():
            for c in LAND_SPRACHE.get(cc, []):
                p["sprachen"].setdefault(c, "land")
        alter = None
        if p["geb"]:
            alter = hd.year - p["geb"] - (1 if p["geb_md"] and (hd.month, hd.day) < p["geb_md"] else 0)
        bald = False
        if p["geb_md"]:
            try:
                d = datetime.date(hd.year, *p["geb_md"])
                if d < hd:
                    d = datetime.date(hd.year + 1, *p["geb_md"])
                bald = (d - hd).days <= 30
            except ValueError:
                bald = False
        land_haupt = ""
        for pref in ("Adresse", "Staatsangehoerigkeit", "angegeben", "Geburtsort", "Telefonvorwahl"):
            for cc, q in p["laender"].items():
                if q == pref:
                    land_haupt = cc
                    break
            if land_haupt:
                break
        such = " ".join([p["name"], p["gn"], p["fn"], p["nick"], " ".join(p["orte"]), " ".join(p["laender"]), " ".join(p["labels"]),
                         " ".join(p["interessen"]), " ".join(p["org"]), " ".join(p["titel"]), " ".join(p["fahrzeug"])])
        personen.append({
            "id": cid, "name": p["name"], "g": p["g"], "gq": p["gq"], "laender": p["laender"], "land": land_haupt, "orte": p["orte"],
            "sprachen": p["sprachen"], "kanaele": sorted(p["kanaele"]), "labels": p["labels"], "interessen": p["interessen"],
            "gast": p["gast"], "gastjahre": sorted(p["gastjahre"]), "hat": sorted(p["hat"]), "n_inter": p["n_inter"], "letzte": p["letzte"],
            "alter": alter, "ag": altersgruppe(alter), "geb_bald": bald, "punkte": p["punkte"], "stufe": stufe(p["punkte"]),
            "org": (p["org"] or p["titel"] or [""])[0], "fahrzeug": (p["fahrzeug"] or [""])[0], "_such": falte(such),
        })
    personen.sort(key=lambda x: (-x["punkte"], falte(x["name"])))
    welt = welt_groessen()
    return {"personen": personen, "nach_id": {x["id"]: x for x in personen}, "stand": time.strftime("%Y-%m-%d %H:%M:%S"),
            "dauer_s": round(time.time() - t0, 2), "vornamen": len(vornamen), "sprache_neu_gelesen": neu_gelesen,
            "personen_sprache_nachrichten": n_nachrichten_sprache, "welt": welt}


def welt_groessen():
    out = {"entitaeten": {}, "graph_knoten": 0, "graph_kanten": 0, "verweise": 0, "artefakte": 0, "lernprozesse": 0, "kommunikation": 0, "fehler": []}
    try:
        con = oeffne(UNIFIED_DB, budget=5)
        try:
            out["entitaeten"] = dict(con.execute("SELECT typ, COUNT(*) FROM ent_entitaet GROUP BY typ ORDER BY 2 DESC").fetchall())
            out["graph_knoten"] = con.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
            out["graph_kanten"] = con.execute("SELECT COUNT(*) FROM graph_edges").fetchone()[0]
            out["verweise"] = con.execute("SELECT COUNT(*) FROM ent_verweis").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error as e:
        out["fehler"].append("weltmodell: %s" % type(e).__name__)
    try:
        con = oeffne(CHRONIK_DB, budget=5)
        try:
            out["artefakte"] = con.execute("SELECT COUNT(*) FROM artefakt").fetchone()[0]
            out["lernprozesse"] = con.execute("SELECT COUNT(*) FROM lernprozess").fetchone()[0]
            out["kommunikation"] = con.execute("SELECT COUNT(*) FROM kommunikation_schritt").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error as e:
        out["fehler"].append("chronik: %s" % type(e).__name__)
    return out


class Index:
    def __init__(self):
        self.daten = None
        self.fehler = ""
        self.baut = False
        self.lock = threading.Lock()

    def neu(self):
        with self.lock:
            if self.baut:
                return
            self.baut = True
        try:
            d = baue_index()
            self.daten, self.fehler = d, ""
        except Exception as e:                    # keep the old index, remember only the kind of error
            self.fehler = "%s: %s" % (type(e).__name__, str(e)[:120])
        finally:
            self.baut = False

    def schleife(self):
        while True:
            self.neu()
            time.sleep(INTERVALL)


IDX = Index()


# ---------------------------------------------------------------- free-text search through the profile-ui (with own fallback)
_suche_cache = OrderedDict()
_suche_lock = threading.Lock()


def profile_ui_ids(rest):
    """-> (ids in relevance order, info dict) or (None, info) when the profile-ui is not reachable."""
    if not SUCHE_URL:
        return None, {"quelle": "eigene", "grund": "aus"}
    with _suche_lock:
        hit = _suche_cache.get(rest)
        if hit and time.time() - hit[0] < 300:
            _suche_cache.move_to_end(rest)
            return hit[1], hit[2]
    ids, info = [], {"quelle": "profile-ui", "verstanden": [], "terme": [], "total": 0, "gekappt": False}
    host = urlparse(SUCHE_URL).netloc
    t0 = time.monotonic()
    try:
        for seite in range(1, SUCHE_MAX_SEITEN + 1):
            url = "%s/profile/api/suche?%s" % (SUCHE_URL, urllib.parse.urlencode({"q": rest, "pro": 200, "seite": seite}))
            req = urllib.request.Request(url, headers={"Host": host, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
            if seite == 1:
                info["verstanden"] = [{"text": v.get("text", ""), "filter": v.get("filter", "")} for v in d.get("verstanden", [])][:10]
                info["terme"] = [str(t)[:40] for t in d.get("terme", [])][:10]
                info["total"] = d.get("total", 0)
            ids.extend(int(t["id"]) for t in d.get("treffer", []) if str(t.get("id", "")).isdigit())
            if seite >= int(d.get("seiten", 1) or 1):
                break
            if time.monotonic() - t0 > 15:
                info["gekappt"] = True
                break
        else:
            info["gekappt"] = info["total"] > len(ids)
    except Exception:
        return None, {"quelle": "eigene", "grund": "nicht erreichbar"}
    with _suche_lock:
        _suche_cache[rest] = (time.time(), ids, info)
        while len(_suche_cache) > 30:
            _suche_cache.popitem(last=False)
    return ids, info


def eigene_textsuche(personen, rest):
    toks = [falte(t) for t in re.findall(r"\w+", rest, re.UNICODE)]
    toks = [t for t in toks if t]
    if not toks:
        return [p["id"] for p in personen]
    return [p["id"] for p in personen if all(t in p["_such"] for t in toks)]


# ---------------------------------------------------------------- filtering + facets
def werte(p, facette, nur_belegt=False):
    if facette == "geschlecht":
        if nur_belegt and p["gq"] != "angegeben":
            return ["u"]
        return [p["g"]]
    if facette == "land":
        return list(p["laender"]) if not nur_belegt else [c for c, q in p["laender"].items() if q != "Telefonvorwahl"]
    if facette == "sprache":
        return [c for c, q in p["sprachen"].items() if not (nur_belegt and q == "land")]
    if facette == "ort":
        return p["orte"]
    if facette == "kanal":
        return p["kanaele"]
    if facette == "alter":
        return [p["ag"]]
    if facette == "gast":
        return ["ja" if p["gast"] else "nein"]
    if facette == "gastjahr":
        return p["gastjahre"]
    if facette == "interesse":
        return p["interessen"]
    if facette == "label":
        return p["labels"]
    if facette == "hat":
        return p["hat"] + (["geburtstag_bald"] if p["geb_bald"] else [])
    if facette == "stufe":
        return [p["stufe"]]
    return []


def _passt(p, facette, gewaehlt, nur_belegt):
    if not gewaehlt:
        return True
    if facette == "hat":                     # "has" means: all chosen data kinds are there
        w = set(werte(p, facette, nur_belegt))
        return all(g in w for g in gewaehlt)
    if facette in ("ort", "interesse", "label"):
        w = {falte(x) for x in werte(p, facette, nur_belegt)}
        return any(falte(g) in w for g in gewaehlt)
    w = werte(p, facette, nur_belegt)
    return any(g in w for g in gewaehlt)


def suche(params):
    d = IDX.daten
    if d is None:
        return {"bereit": False, "fehler": IDX.fehler, "treffer": [], "facetten": {}, "total": 0}
    def mehr(k):
        out = []
        for v in params.get(k, []):
            out.extend(x.strip() for x in str(v).split(",") if x.strip())
        return [x[:60] for x in out][:20]
    def eins(k, std=""):
        v = params.get(k)
        return str(v[-1])[:400] if v else std
    q = eins("q").strip()
    nur_belegt = eins("nur_belegt") in ("1", "ja", "true")
    gew = {f: mehr(f) for f in FACETTEN}
    try:
        min_punkte = max(0, int(eins("min_punkte", "0") or 0))
    except ValueError:
        min_punkte = 0
    nl_f, rest, verstanden = deute_freitext(q, englisch=eins("lang") == "en")
    for k in ("geschlecht", "sprache"):
        for v in nl_f[k]:
            if v not in gew[k]:
                gew[k].append(v)
    personen = d["personen"]
    info = {"quelle": "", "verstanden": [], "terme": []}
    if rest:
        ids, info = profile_ui_ids(rest)
        if ids is None:
            ids = eigene_textsuche(personen, rest)

        nach_id = d["nach_id"]
        basis = [nach_id[i] for i in dict.fromkeys(ids) if i in nach_id]
    else:
        basis = personen
    if min_punkte:
        basis = [p for p in basis if p["punkte"] >= min_punkte]
    # facets: disjunctive (counts for one facet ignore its own selection)
    ok = {f: [_passt(p, f, gew[f], nur_belegt) for p in basis] for f in FACETTEN}
    nfail = [sum(1 for f in FACETTEN if not ok[f][i]) for i in range(len(basis))]
    facetten = {}
    for f in FACETTEN:
        c = Counter()
        anzeige = {}
        for i, p in enumerate(basis):
            if nfail[i] == 0 or (nfail[i] == 1 and not ok[f][i]):
                for v in set(werte(p, f, nur_belegt)):
                    key = falte(v) if f in ("ort", "interesse", "label") else v
                    c[key] += 1
                    anzeige.setdefault(key, v)
        limit = 40 if f in ("ort", "interesse", "label", "land") else 60
        facetten[f] = [{"wert": ohne_kontaktdaten(anzeige[k]) if f in ("label", "ort", "interesse") else anzeige[k], "n": n, "an": any((falte(g) if f in ("ort", "interesse", "label") else g) == k for g in gew[f])}
                       for k, n in c.most_common(limit)]
        for g in gew[f]:                      # chosen values stay visible even with 0 hits
            key = falte(g) if f in ("ort", "interesse", "label") else g
            if key not in c:
                facetten[f].append({"wert": g, "n": 0, "an": True})
    treffer = [p for i, p in enumerate(basis) if nfail[i] == 0]
    sort = eins("sort") or ("relevanz" if rest else "punkte")
    if sort not in ("relevanz", "punkte", "name", "letzte") or (sort == "relevanz" and not rest):
        sort = "relevanz" if rest else "punkte"
    if sort == "name":
        treffer.sort(key=lambda p: falte(p["name"]))
    elif sort == "letzte":
        treffer.sort(key=lambda p: p["letzte"] or "", reverse=True)
    elif sort == "punkte":
        treffer.sort(key=lambda p: -p["punkte"])
    try:
        seite = max(1, int(eins("seite", "1") or 1))
    except ValueError:
        seite = 1
    try:
        pro = max(10, min(int(eins("pro", str(PRO_SEITE)) or PRO_SEITE), 200))
    except ValueError:
        pro = PRO_SEITE
    total = len(treffer)
    max_p = max((p["punkte"] for p in treffer), default=0)
    seite_treffer = treffer[(seite - 1) * pro: seite * pro]
    return {"bereit": True, "q": q, "rest": rest, "total": total, "seite": seite, "seiten": max(1, math.ceil(total / pro)), "pro": pro, "sort": sort,
            "gewaehlt": {k: v for k, v in gew.items() if v}, "nur_belegt": nur_belegt, "min_punkte": min_punkte,
            "verstanden": [{"text": t, "filter": f} for t, f in verstanden] + [{"text": v["text"], "filter": v["filter"], "extern": True} for v in info.get("verstanden", [])],
            "terme": info.get("terme", []), "suchquelle": info.get("quelle", ""), "gekappt": bool(info.get("gekappt")),
            "max_punkte": max_p, "treffer": [karte(p) for p in seite_treffer], "facetten": facetten, "stand": d["stand"]}


def karte(p):
    """list view of a person: no phone numbers, no mails, no texts."""
    return {"id": p["id"], "name": ohne_kontaktdaten(p["name"]), "g": p["g"], "gq": p["gq"], "land": p["land"], "laender": [{"c": c, "q": q} for c, q in p["laender"].items()],
            "orte": p["orte"][:2], "sprachen": [{"c": c, "q": q} for c, q in p["sprachen"].items()], "kanaele": p["kanaele"], "gast": p["gast"],
            "gastjahre": p["gastjahre"][-3:], "labels": [ohne_kontaktdaten(x) for x in p["labels"][:4]], "interessen": p["interessen"][:4], "n_inter": p["n_inter"],
            "letzte": p["letzte"], "alter": p["alter"], "ag": p["ag"], "geb_bald": p["geb_bald"], "punkte": p["punkte"], "stufe": p["stufe"],
            "org": ohne_kontaktdaten(p["org"]), "fahrzeug": ohne_kontaktdaten(p["fahrzeug"])}


# ---------------------------------------------------------------- detail of one person (live, read only)
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b")
KARTE_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
GEHEIM_RE = re.compile(r"(?i)(?<!MASKIERT:)\b(passwort|password|kennwort|pin|tan|puk|iban|bic|konto(?:nummer)?|ausweis(?:nummer)?|reisepass|pass(?:nummer)?|"
                       r"führerschein|fuehrerschein|svnr|sv-nummer|\w*code|wlan)\b\s*[:=]?\s*(?!\[MASKIERT)\S+")


def maskiere(text, kind=""):
    t = str(text or "")
    if kind in ("phone",):
        return t
    t = IBAN_RE.sub("[MASKIERT:konto]", t)
    t = KARTE_RE.sub("[MASKIERT:nummer]", t) if kind not in ("birthday", "event", "stay") else t
    t = GEHEIM_RE.sub(lambda m: m.group(1) + " [MASKIERT]", t)
    return t


def person(cid):
    d = IDX.daten
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return {"error": "Ungültige Nummer."}
    p = d["nach_id"].get(cid) if d else None
    con = oeffne(PROFILE_DB, budget=5)
    try:
        row = con.execute("SELECT id, display_name, clean_name, given_name, family_name, nickname, honorific_prefix, privat_klasse, first_seen, "
                          "source_updated FROM contact WHERE id=? AND deleted_upstream=0", (cid,)).fetchone()
        if not row:
            return {"error": "Diese Person gibt es nicht (oder sie ist bei Google gelöscht)."}
        felder = {}
        for kind, value, label, source, conf, derived in con.execute(
                "SELECT kind, value, label, source, confidence, derived FROM contact_field WHERE contact_id=? AND active=1 ORDER BY kind, confidence DESC", (cid,)):
            felder.setdefault(kind, []).append({"wert": maskiere(value, kind)[:300], "label": label or "", "quelle": source, "sicherheit": round(conf or 0, 2),
                                                "abgeleitet": bool(derived)})
        orte = [{"art": k, "land": cc or "", "plz": plz or "", "ort": city or "", "strasse": maskiere(st or "")[:120], "quelle": s, "sicherheit": round(c or 0, 2),
                 "abgeleitet": bool(dv)} for k, cc, plz, city, st, s, c, dv in con.execute(
            "SELECT kind, country_code, postal_code, city, street, source, confidence, derived FROM place WHERE contact_id=? AND active=1", (cid,))]
        kanaele = [{"plattform": pl, "handle": (h or "")[:120], "gesichert": bool(v), "nur_vermutet": bool(nk), "quellen": (qs or "")[:120]}
                   for pl, h, v, nk, qs in con.execute("SELECT platform, handle, verified, nur_kandidat, quellen FROM v_channel_aggregiert WHERE contact_id=? "
                                                       "ORDER BY verified DESC, nur_kandidat", (cid,))]
        interessen = [{"thema": t, "art": k, "quelle": s} for t, k, s in con.execute("SELECT topic, kind, source FROM interest WHERE contact_id=? AND active=1", (cid,))]
        labels = [{"label": t, "art": k} for t, k in con.execute("SELECT tag, tag_kind FROM tag WHERE contact_id=? AND active=1", (cid,))]
        zf = [{"plattform": pl or "alle", "von": (a or "")[:10], "bis": (b or "")[:10], "text": maskiere(t)[:2000], "von_wem": g or "", "wann": (w or "")[:16]}
              for pl, a, b, t, g, w in con.execute("SELECT platform, period_from, period_to, text, generated_by, generated_at FROM summary WHERE contact_id=? "
                                                   "ORDER BY generated_at DESC LIMIT 6", (cid,))]
        je_plattform = dict(con.execute("SELECT platform, COUNT(*) FROM interaction WHERE contact_id=? AND active=1 GROUP BY platform", (cid,)).fetchall())
        letzte = [{"wann": (o or "")[:16].replace("T", " "), "plattform": pl, "richtung": r} for o, pl, r in con.execute(
            "SELECT occurred_at, platform, direction FROM interaction WHERE contact_id=? AND active=1 ORDER BY occurred_at DESC LIMIT 12", (cid,))]
        n_notiz = con.execute("SELECT COUNT(*) FROM contact_note_raw WHERE contact_id=? AND active=1", (cid,)).fetchone()[0]
        n_text = con.execute("SELECT COUNT(*) FROM sammler_text WHERE contact_id=? AND text IS NOT NULL AND text != ''", (cid,)).fetchone()[0]
    finally:
        con.close()
    out = {"id": cid, "name": row[2] or row[1], "voller_name": row[1], "vorname": row[3] or "", "nachname": row[4] or "", "spitzname": row[5] or "",
           "anrede": row[6] or "", "privat_klasse": row[7] or "", "erstmals": (row[8] or "")[:10], "geaendert": (row[9] or "")[:10],
           "felder": felder, "orte": orte, "kanaele": kanaele, "interessen": interessen, "labels": labels, "zusammenfassungen": zf,
           "interaktionen": {"je_plattform": je_plattform, "letzte": letzte}, "notizen": n_notiz, "nachrichtenauszuege": n_text,
           "link": "%s/profile/k/%d" % (PROFILE_UI, cid)}
    if p:
        out.update({"g": p["g"], "gq": p["gq"], "sprachen": [{"c": c, "q": q} for c, q in p["sprachen"].items()],
                    "laender": [{"c": c, "q": q} for c, q in p["laender"].items()], "alter": p["alter"], "ag": p["ag"], "punkte": p["punkte"],
                    "stufe": p["stufe"], "gast": p["gast"], "gastjahre": p["gastjahre"], "geb_bald": p["geb_bald"]})
    return out


# ---------------------------------------------------------------- world model + chronicle
def fts_ausdruck(q):
    toks = [t for t in re.findall(r"\w+", str(q or ""), re.UNICODE) if len(t) >= 2][:6]
    return " ".join('"%s"*' % t.replace('"', "") for t in toks)


def welt(q, typ=""):
    q = str(q or "").strip()[:100]
    typ = str(typ or "").strip()[:30]
    out = {"q": q, "entitaeten": [], "typen": {}, "graph": [], "artefakte": [], "lernprozesse": [], "kommunikation": {}, "menschen": [], "fehler": []}
    like = "%" + q.replace("%", "").replace("_", "\\_") + "%"
    try:
        con = oeffne(UNIFIED_DB, budget=4)
        try:
            if q:
                rows = con.execute("SELECT DISTINCT e.ent_id, e.typ, e.name, e.parent_id, e.quelle FROM ent_entitaet e LEFT JOIN ent_alias a ON a.ent_id=e.ent_id "
                                   "WHERE e.name LIKE ? ESCAPE '\\' OR a.alias LIKE ? ESCAPE '\\' OR e.ent_id LIKE ? ESCAPE '\\' LIMIT 300",
                                   (like, like, like)).fetchall()
            else:
                rows = con.execute("SELECT ent_id, typ, name, parent_id, quelle FROM ent_entitaet WHERE typ NOT IN ('sitzung') ORDER BY typ, name LIMIT 300").fetchall()
            out["typen"] = dict(Counter(r[1] for r in rows))
            if typ:
                rows = [r for r in rows if r[1] == typ]
            rows = rows[:60]
            ids = [r[0] for r in rows]
            kinder, verweise, aliase = {}, {}, {}
            if ids:
                marks = ",".join("?" * len(ids))       # one query per kind instead of one per entity
                kinder = dict(con.execute("SELECT parent_id, COUNT(*) FROM ent_entitaet WHERE parent_id IN (%s) GROUP BY parent_id" % marks, ids).fetchall())
                verweise = dict(con.execute("SELECT ent_id, COUNT(*) FROM ent_verweis WHERE ent_id IN (%s) GROUP BY ent_id" % marks, ids).fetchall())
                for eid, a in con.execute("SELECT ent_id, alias FROM ent_alias WHERE ent_id IN (%s)" % marks, ids):
                    if len(aliase.setdefault(eid, [])) < 6:
                        aliase[eid].append(a)
            for eid, t, name, parent, quelle in rows:
                out["entitaeten"].append({"id": eid, "typ": t, "name": name, "eltern": parent or "", "quelle": (quelle or "")[:80], "kinder": kinder.get(eid, 0),
                                          "verweise": verweise.get(eid, 0), "aliase": aliase.get(eid, [])})
            if q:
                for nid, kind, label in con.execute("SELECT node_id, kind, label FROM graph_nodes WHERE label LIKE ? ESCAPE '\\' OR node_id LIKE ? ESCAPE '\\' LIMIT 30",
                                                    (like, like)).fetchall():
                    nachbarn = [{"zu": dst if src == nid else src, "art": k} for src, dst, k in con.execute(
                        "SELECT src, dst, kind FROM graph_edges WHERE src=? OR dst=? LIMIT 12", (nid, nid))]
                    out["graph"].append({"id": nid, "art": kind, "label": label, "nachbarn": nachbarn})
        finally:
            con.close()
    except sqlite3.Error as e:
        out["fehler"].append("weltmodell: %s" % type(e).__name__)
    try:
        con = oeffne(CHRONIK_DB, budget=4)
        try:
            ausdruck = fts_ausdruck(q)
            if ausdruck:
                out["artefakte"] = [{"typ": t, "name": n, "pfad": (p or "")[:160], "zweck": (z or "")[:240], "status": s} for t, n, p, z, s in con.execute(
                    "SELECT a.typ, a.name, a.pfad, a.zweck, a.status FROM fts_artefakt f JOIN artefakt a ON a.id=f.rowid WHERE fts_artefakt MATCH ? "
                    "ORDER BY rank LIMIT 30", (ausdruck,))]
                out["lernprozesse"] = [{"zeit": (z or "")[:10], "art": a, "titel": (t or "")[:200], "gilt_fuer": (g or "")[:80], "status": s} for z, a, t, g, s in con.execute(
                    "SELECT l.zeit, l.art, l.titel, l.gilt_fuer, l.status FROM fts_lern f JOIN lernprozess l ON l.id=f.rowid WHERE fts_lern MATCH ? "
                    "ORDER BY rank LIMIT 30", (ausdruck,))]
                out["kommunikation"] = dict(con.execute(
                    "SELECT k.kanal, COUNT(*) FROM fts_schritt f JOIN kommunikation_schritt k ON k.id=f.rowid WHERE fts_schritt MATCH ? GROUP BY k.kanal",
                    (ausdruck,)).fetchall())
            else:
                out["lernprozesse"] = [{"zeit": (z or "")[:10], "art": a, "titel": (t or "")[:200], "gilt_fuer": (g or "")[:80], "status": s} for z, a, t, g, s in con.execute(
                    "SELECT zeit, art, titel, gilt_fuer, status FROM lernprozess WHERE status='aktiv' ORDER BY zeit DESC LIMIT 15")]
        finally:
            con.close()
    except sqlite3.Error as e:
        out["fehler"].append("chronik: %s" % type(e).__name__)
    d = IDX.daten
    if d and q and len(q) >= 3:
        fq = falte(q)
        out["menschen"] = [{"id": p["id"], "name": ohne_kontaktdaten(p["name"])} for p in d["personen"] if fq in falte(p["name"]) and "@" not in p["name"]][:12]
    return out


# ---------------------------------------------------------------- overview + status
def ueberblick():
    d = IDX.daten
    if d is None:
        return {"bereit": False, "fehler": IDX.fehler}
    ps = d["personen"]
    g = Counter((p["g"], p["gq"]) for p in ps)
    laender = Counter(c for p in ps for c in p["laender"])
    laender_belegt = Counter(c for p in ps for c, q in p["laender"].items() if q != "Telefonvorwahl")
    spr = Counter()
    spr_q = {}
    for p in ps:
        for c, q in p["sprachen"].items():
            spr[c] += 1
            spr_q.setdefault(c, Counter())[q] += 1
    return {"bereit": True, "stand": d["stand"], "personen": len(ps),
            "geschlecht": {"w": g[("w", "angegeben")] + g[("w", "vorname")], "m": g[("m", "angegeben")] + g[("m", "vorname")], "u": g[("u", "")],
                           "w_angegeben": g[("w", "angegeben")], "m_angegeben": g[("m", "angegeben")], "w_vorname": g[("w", "vorname")], "m_vorname": g[("m", "vorname")]},
            "laender": [{"c": c, "n": n, "belegt": laender_belegt.get(c, 0)} for c, n in laender.most_common(20)],
            "ohne_land": sum(1 for p in ps if not p["laender"]),
            "sprachen": [{"c": c, "n": n, "angegeben": spr_q[c]["angegeben"], "nachrichten": spr_q[c]["nachrichten"], "land": spr_q[c]["land"]}
                         for c, n in spr.most_common(16)],
            "personen_sprache_nachrichten": d["personen_sprache_nachrichten"],
            "stufen": [{"s": s, "n": n} for s, n in sorted(Counter(p["stufe"] for p in ps).items(), key=lambda x: [n for _g, n in STUFEN].index(x[0]))],
            "alter": [{"ag": a, "n": n} for a, n in sorted(Counter(p["ag"] for p in ps).items())],
            "gaeste": sum(1 for p in ps if p["gast"]), "mit_geburtsjahr": sum(1 for p in ps if p["alter"] is not None),
            "geb_bald": sum(1 for p in ps if p["geb_bald"]),
            "kanaele": [{"k": k, "n": n} for k, n in Counter(k for p in ps for k in p["kanaele"]).most_common(12)],
            "datenpunkte": sum(p["punkte"] for p in ps), "vornamen": d["vornamen"], "welt": d["welt"]}


def status():
    d = IDX.daten
    return {"ok": d is not None, "bereit": d is not None, "baut": IDX.baut, "fehler": IDX.fehler, "stand": d["stand"] if d else "",
            "dauer_s": d["dauer_s"] if d else None, "personen": len(d["personen"]) if d else 0, "vornamen": d["vornamen"] if d else 0,
            "sprache_neu_gelesen": d["sprache_neu_gelesen"] if d else 0, "intervall_s": INTERVALL, "suche": SUCHE_URL or "aus"}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        org = self.headers.get("Origin", "")
        if org in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", org)
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _erlaubt(self):
        org = self.headers.get("Origin", "")
        host_ok = self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
        return host_ok and (not org or org in ORIGINS)

    def do_OPTIONS(self):
        if not self._erlaubt():
            return self._send(403, {"error": "forbidden"})
        self._send(204, {})

    def do_POST(self):
        self._send(405 if self._erlaubt() else 403, {"error": "nur lesen"})

    def do_GET(self):
        if not self._erlaubt():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = parse_qs(u.query, max_num_fields=60)
        p = u.path
        try:
            if p == "/atlas/status":
                return self._send(200, status())
            if p == "/atlas/suche":
                return self._send(200, suche(q))
            if p == "/atlas/person":
                return self._send(200, person((q.get("id") or [""])[0]))
            if p == "/atlas/welt":
                return self._send(200, welt((q.get("q") or [""])[0], (q.get("typ") or [""])[0]))
            if p == "/atlas/ueberblick":
                return self._send(200, ueberblick())
        except Exception as e:                       # never leak paths or texts
            return self._send(500, {"error": "Fehler: %s" % type(e).__name__})
        self._send(404, {"error": "not found"})


def serve(port=PORT):
    threading.Thread(target=IDX.schleife, daemon=True).start()
    print("mgd_atlas on 127.0.0.1:%d" % port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else PORT)
    elif sys.argv[1:2] == ["index"]:
        IDX.neu()
        print(json.dumps(status(), ensure_ascii=False))
        print(json.dumps(ueberblick(), ensure_ascii=False)[:3000])
    else:
        print(__doc__)
