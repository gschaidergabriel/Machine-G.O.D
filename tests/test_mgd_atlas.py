"""Tests for sync/mgd_atlas.py (Desk page "Atlas"). Small throw-away databases + a dummy profile-ui on loopback; no real data, nothing is written
into the test databases (checked by hash)."""
import hashlib
import http.server
import importlib
import json
import os
import sqlite3
import stat
import sys
import threading
import urllib.error
import urllib.request

import pytest

SYNC = os.path.join(os.path.dirname(__file__), "..", "sync")

PROFILE_SQL = """
CREATE TABLE contact (id INTEGER PRIMARY KEY, google_resource_name TEXT, display_name TEXT NOT NULL, name_fallback INTEGER DEFAULT 0, given_name TEXT,
  middle_name TEXT, family_name TEXT, nickname TEXT, honorific_prefix TEXT, honorific_suffix TEXT, clean_name TEXT, deleted_upstream INTEGER DEFAULT 0,
  privat_klasse TEXT, first_seen TEXT, source_updated TEXT);
CREATE TABLE contact_field (id INTEGER PRIMARY KEY, contact_id INTEGER, kind TEXT, value TEXT, label TEXT, norm TEXT, source TEXT, confidence REAL DEFAULT .9,
  derived INTEGER DEFAULT 0, active INTEGER DEFAULT 1);
CREATE TABLE place (id INTEGER PRIMARY KEY, contact_id INTEGER, kind TEXT, country_code TEXT, postal_code TEXT, city TEXT, street TEXT, derived INTEGER DEFAULT 0,
  source TEXT, confidence REAL DEFAULT .9, active INTEGER DEFAULT 1);
CREATE TABLE interest (id INTEGER PRIMARY KEY, contact_id INTEGER, topic TEXT, kind TEXT DEFAULT 'interesse', source TEXT DEFAULT 'google:biographies', active INTEGER DEFAULT 1);
CREATE TABLE tag (id INTEGER PRIMARY KEY, contact_id INTEGER, tag TEXT, tag_kind TEXT DEFAULT 'label', active INTEGER DEFAULT 1);
CREATE TABLE channel (id INTEGER PRIMARY KEY, contact_id INTEGER, platform TEXT, handle TEXT, handle_norm TEXT, profile_url TEXT, verified INTEGER DEFAULT 0,
  candidate INTEGER DEFAULT 0, confidence REAL DEFAULT .5, source TEXT, active INTEGER DEFAULT 1);
CREATE VIEW v_channel_aggregiert AS SELECT contact_id, platform, COALESCE(handle_norm, '') AS handle_norm, MAX(handle) AS handle, MAX(profile_url) AS profile_url,
  MAX(verified) AS verified, MIN(candidate) AS nur_kandidat, MAX(confidence) AS confidence, COUNT(*) AS n_quellen, GROUP_CONCAT(DISTINCT source) AS quellen
  FROM channel WHERE active = 1 GROUP BY contact_id, platform, COALESCE(handle_norm, '');
CREATE TABLE interaction (id INTEGER PRIMARY KEY, contact_id INTEGER, platform TEXT, occurred_at TEXT, direction TEXT, summary_text TEXT, active INTEGER DEFAULT 1);
CREATE TABLE summary (id INTEGER PRIMARY KEY, contact_id INTEGER, platform TEXT, period_from TEXT, period_to TEXT, text TEXT, generated_by TEXT, generated_at TEXT);
CREATE TABLE contact_note_raw (id INTEGER PRIMARY KEY, contact_id INTEGER, text TEXT, masked_text TEXT, active INTEGER DEFAULT 1);
CREATE TABLE sammler_text (id INTEGER PRIMARY KEY AUTOINCREMENT, contact_id INTEGER, platform TEXT, richtung TEXT, zeit TEXT, text TEXT);
"""

UNIFIED_SQL = """
CREATE TABLE ent_entitaet(ent_id TEXT PRIMARY KEY, typ TEXT NOT NULL, name TEXT NOT NULL, parent_id TEXT, quelle TEXT NOT NULL DEFAULT '', erstellt REAL NOT NULL);
CREATE TABLE ent_alias(alias_norm TEXT NOT NULL, ent_id TEXT NOT NULL, alias TEXT NOT NULL, PRIMARY KEY(alias_norm, ent_id));
CREATE TABLE ent_verweis(memory_id TEXT NOT NULL, ent_id TEXT NOT NULL, rolle TEXT NOT NULL, konfidenz REAL NOT NULL DEFAULT 1.0, quelle TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(memory_id, ent_id, rolle));
CREATE TABLE graph_nodes(node_id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT NOT NULL, source_table TEXT NOT NULL, source_id TEXT NOT NULL);
CREATE TABLE graph_edges(edge_id TEXT PRIMARY KEY, src TEXT NOT NULL, dst TEXT NOT NULL, kind TEXT NOT NULL, provenance TEXT NOT NULL);
INSERT INTO ent_entitaet VALUES ('projekt:seimensch','projekt','SeiMensch',NULL,'seed',0), ('person:andreas','person','Andreas',NULL,'seed',0),
  ('maschine:maco','maschine','maco','person:andreas','seed',0), ('modul:bd','modul','bd',NULL,'seed',0);
INSERT INTO ent_alias VALUES ('verein sei mensch','projekt:seimensch','Verein Sei Mensch');
INSERT INTO ent_verweis VALUES ('m1','projekt:seimensch','thema',1,''), ('m2','projekt:seimensch','thema',1,'');
INSERT INTO graph_nodes VALUES ('anker:seimensch','entitaet','seimensch','anker','seimensch'), ('artikel:x','artikel','Stammdaten','a','x');
INSERT INTO graph_edges VALUES ('e1','artikel:x','anker:seimensch','erwaehnt','kw');
"""

CHRONIK_SQL = """
CREATE TABLE artefakt (id INTEGER PRIMARY KEY, typ TEXT, name TEXT, pfad TEXT, zweck TEXT, status TEXT DEFAULT 'aktiv');
CREATE VIRTUAL TABLE fts_artefakt USING fts5(name, pfad, zweck, typ, content='artefakt', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TABLE lernprozess (id INTEGER PRIMARY KEY, zeit TEXT, art TEXT, titel TEXT, inhalt TEXT, gilt_fuer TEXT, ausloeser TEXT, beleg TEXT, status TEXT DEFAULT 'aktiv');
CREATE VIRTUAL TABLE fts_lern USING fts5(titel, inhalt, gilt_fuer, art, ausloeser, beleg, content='lernprozess', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TABLE kommunikation_schritt (id INTEGER PRIMARY KEY, zeit TEXT, kanal TEXT, richtung TEXT, schritt TEXT, gegenueber TEXT, sache TEXT, text TEXT, werkzeug TEXT);
CREATE VIRTUAL TABLE fts_schritt USING fts5(gegenueber, sache, text, schritt, kanal, werkzeug, content='kommunikation_schritt', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
INSERT INTO artefakt VALUES (1,'skill','willhaben-wache','/x/wache','Liest Willhaben-Chats','aktiv'), (2,'dienst','profile-ui','/x/ui','Kontaktsuche','aktiv');
INSERT INTO fts_artefakt(fts_artefakt) VALUES ('rebuild');
INSERT INTO lernprozess VALUES (1,'2026-12-01','feedback_regel','Willhaben: einmal danken','geheimer Inhalt','willhaben','','','aktiv');
INSERT INTO fts_lern(fts_lern) VALUES ('rebuild');
INSERT INTO kommunikation_schritt VALUES (1,'2026-12-01','willhaben','ein','nachricht','X','Tisch','Ist der Tisch noch da?','wache'),
  (2,'2026-12-02','willhaben','aus','antwort','X','Tisch','Ja','wache');
INSERT INTO fts_schritt(fts_schritt) VALUES ('rebuild');
"""

DE_MSGS = ["Hallo, ich bin morgen um 10 Uhr da, danke", "Vielen Dank, das ist sehr schön und gut", "Bitte gib mir noch Bescheid, ich habe Zeit"]
EN_MSGS = ["Hello, thank you very much for the nice stay", "We are looking forward to see you, best regards", "Please send me the address, thanks"]


def fill_profile(con):
    c = con.executescript
    c(PROFILE_SQL)
    ins = con.execute
    # 1 Anna (w by first name), German, Graz, guest 2025 with camper, speaks English in her messages
    ins("INSERT INTO contact (id, display_name, given_name, family_name, clean_name) VALUES (1,'Anna Muster','Anna','Muster','Anna Muster')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'phone','+49 170 1234567','+491701234567','mobile','google:phoneNumbers')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'email','anna@example.org','anna@example.org','','google:emailAddresses')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'stay','2025-07-30','2025-07-30','Anreise','google:names')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'vehicle','Wohnmobil','wohnmobil','','google:names')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'birthday','1980-01-20','1980-01-20','','google:birthdays')")
    ins("INSERT INTO contact_field (contact_id, kind, value, norm, label, source) VALUES (1,'fact','IBAN AT61 1904 3002 3457 3201','','','google:biographies')")
    ins("INSERT INTO place (contact_id, kind, country_code, city, source) VALUES (1,'adresse','DE','Graz','google:addresses')")
    ins("INSERT INTO interest (contact_id, topic) VALUES (1,'Wandern')")
    ins("INSERT INTO tag (contact_id, tag) VALUES (1,'_AirbnbBookP4n')")
    for i, m in enumerate(EN_MSGS):
        ins("INSERT INTO interaction (contact_id, platform, occurred_at, direction) VALUES (1,'whatsapp',?, 'in')", ("2025-07-%02dT10:00:00Z" % (i + 1),))
        ins("INSERT INTO sammler_text (contact_id, platform, richtung, text) VALUES (1,'whatsapp','in',?)", (m,))
    ins("INSERT INTO sammler_text (contact_id, platform, richtung, text) VALUES (1,'whatsapp','out',?)", (DE_MSGS[0],))   # Andreas' own text: ignored
    ins("INSERT INTO summary (contact_id, platform, text, generated_by, generated_at) VALUES (1,'','Gast im Sommer','pool','2025-08-01')")
    # 2 "Frau" in the salutation -> stated female; Austrian by phone prefix only; German messages
    ins("INSERT INTO contact (id, display_name, given_name, honorific_prefix, clean_name) VALUES (2,'Kim Berger','Kim','Frau','Kim Berger')")
    ins("INSERT INTO place (contact_id, kind, country_code, derived, source) VALUES (2,'land','AT',1,'abgeleitet:vorwahl')")
    ins("INSERT INTO channel (contact_id, platform, handle, handle_norm, candidate, source) VALUES (2,'whatsapp','+43664','+43664',1,'abgeleitet:telefon')")
    for m in DE_MSGS:
        ins("INSERT INTO sammler_text (contact_id, platform, richtung, text) VALUES (2,'whatsapp','in',?)", (m,))
    # 3 Peter (m by first name), title "Geschäftsführer" says nothing, language stated
    ins("INSERT INTO contact (id, display_name, given_name, clean_name) VALUES (3,'Peter Klein','Peter','Peter Klein')")
    ins("INSERT INTO contact_field (contact_id, kind, value, source) VALUES (3,'language','Französisch','google:biographies')")
    ins("INSERT INTO contact_field (contact_id, kind, value, source) VALUES (3,'title','Geschäftsführer','google:organizations')")
    ins("INSERT INTO channel (contact_id, platform, handle, handle_norm, verified, source) VALUES (3,'willhaben','pk','pk',1,'willhaben')")
    # 4 unknown first name, Geschäftsführerin -> stated female; 5 deleted at Google -> never shown
    ins("INSERT INTO contact (id, display_name, given_name, clean_name) VALUES (4,'Xyzzy Firma','Xyzzy','Xyzzy Firma')")
    ins("INSERT INTO contact_field (contact_id, kind, value, source) VALUES (4,'title','Geschäftsführerin','google:organizations')")
    ins("INSERT INTO contact (id, display_name, given_name, clean_name, deleted_upstream) VALUES (5,'Weg Person','Anna','Weg Person',1)")
    # 6 no first name match at all -> unknown
    ins("INSERT INTO contact (id, display_name, given_name, clean_name) VALUES (6,'Qwrt','Qwrt','Qwrt')")
    ins("INSERT INTO contact_field (contact_id, kind, value, source, active) VALUES (6,'phone','+43 1','google:phoneNumbers',0)")   # inactive: no data point
    # 7 no name at all: Google shows the mail as name -> the list must not show it
    ins("INSERT INTO contact (id, display_name, name_fallback, clean_name) VALUES (7,'info@firma-test.at',1,'info@firma-test.at')")
    ins("INSERT INTO tag (contact_id, tag) VALUES (7,'Firmen')")
    con.commit()


class FakeUI(http.server.BaseHTTPRequestHandler):
    log = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        type(self).log.append({"path": self.path, "host": self.headers.get("Host")})
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        text = (q.get("q") or [""])[0]
        if "Deutschland" in text:
            body = {"verstanden": [{"text": "aus Deutschland", "filter": "land:DE"}], "terme": [], "total": 1, "seiten": 1,
                    "treffer": [{"id": 1}, {"id": 5}]}                    # 5 is deleted at Google: dropped by the bridge
        elif "Graz" in text:
            body = {"verstanden": [], "terme": ["Graz"], "total": 1, "seiten": 1, "treffer": [{"id": 1}]}
        else:
            body = {"verstanden": [], "terme": [text], "total": 0, "seiten": 1, "treffer": []}
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


import urllib.parse  # noqa: E402  (used by FakeUI)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    d = tmp_path_factory.mktemp("atlas")
    pdb, udb, cdb = d / "profile.db", d / "unified.db", d / "chronik.db"
    con = sqlite3.connect(pdb)
    fill_profile(con)
    con.close()
    for path, sql in ((udb, UNIFIED_SQL), (cdb, CHRONIK_SQL)):
        con = sqlite3.connect(path)
        con.executescript(sql)
        con.commit()
        con.close()
    adir = d / "atlas"
    adir.mkdir()
    (adir / "vornamen_geschlecht.json").write_text(json.dumps({"anna": "w", "peter": "m", "kim": "u"}), encoding="utf-8")
    ui = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeUI)
    threading.Thread(target=ui.serve_forever, daemon=True).start()
    os.environ.update({"MGD_ATLAS_PROFILE_DB": str(pdb), "MGD_ATLAS_UNIFIED_DB": str(udb), "MGD_ATLAS_CHRONIK_DB": str(cdb), "MGD_ATLAS_DIR": str(adir),
                       "MGD_ATLAS_SUCHE_URL": "http://127.0.0.1:%d" % ui.server_address[1], "MGD_ATLAS_HEUTE": "2026-01-05"})
    sys.path.insert(0, SYNC)
    import mgd_atlas
    M = importlib.reload(mgd_atlas)
    hashes = {p: sha(p) for p in (pdb, udb, cdb)}
    M.IDX.neu()
    assert M.IDX.daten is not None, M.IDX.fehler
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), M.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"M": M, "port": srv.server_address[1], "dir": d, "adir": adir, "hashes": hashes, "pdb": pdb, "ui": ui}
    srv.shutdown()
    ui.shutdown()


def get(env, path, origin=None, host=None, method="GET"):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (env["port"], path), method=method)
    if origin:
        req.add_header("Origin", origin)
    if host:
        req.add_header("Host", host)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), dict(e.headers)


def p_by_id(env, cid):
    return env["M"].IDX.daten["nach_id"].get(cid)


# ---------------------------------------------------------------- pure helpers
def test_language_of_messages(env):
    M = env["M"]
    assert M.sprache_nachricht(DE_MSGS[1]) == "de"
    assert M.sprache_nachricht(EN_MSGS[0]) == "en"
    assert M.sprache_nachricht("Merci beaucoup, nous sommes très contents") == "fr"
    assert M.sprache_nachricht("ok") is None                                  # too little evidence
    assert M.sprachen_aus_zaehlung({"de": 1}) == []                           # one message is not enough
    assert M.sprachen_aus_zaehlung({"de": 8, "en": 2}) == ["de", "en"]
    assert M.sprachen_aus_zaehlung({"de": 20, "en": 2}) == ["de"]             # 2 of 22 is below 20 %
    assert M.sprache_aus_text("wenigEnglisch") == ["en"] and M.sprache_aus_text("Deutsch (einfach)") == ["de"]


def test_gender_words(env):
    M = env["M"]
    assert M.geschlecht_aus_text("Frau") == "w" and M.geschlecht_aus_text("Mag.a") == "w" and M.geschlecht_aus_text("Geschäftsführerin") == "w"
    assert M.geschlecht_aus_text("Herr") == "m" and M.geschlecht_aus_text("Mr.") == "m"
    assert M.geschlecht_aus_text("Geschäftsführer") is None and M.geschlecht_aus_text("Dipl.-Ing.") is None and M.geschlecht_aus_text("Allgemeinmedizin") is None


def test_free_text_parsing(env):
    M = env["M"]
    f, rest, v = M.deute_freitext("Frauen aus Deutschland, die Englisch sprechen")
    assert f == {"geschlecht": ["w"], "sprache": ["en"]} and rest == "aus Deutschland," and len(v) == 2
    f, rest, _ = M.deute_freitext("englischsprachige Männer")
    assert f == {"geschlecht": ["m"], "sprache": ["en"]} and rest == ""
    f, rest, _ = M.deute_freitext("German guests", englisch=True)                           # "German" alone = country: goes to the profile-ui in German
    assert f["sprache"] == [] and rest == "deutsche Gäste"
    f, rest, _ = M.deute_freitext("women who speak German")
    assert f == {"geschlecht": ["w"], "sprache": ["de"]} and rest == ""
    f, rest, _ = M.deute_freitext("Gäste mit Wohnmobil 2025")                  # nothing of ours: untouched
    assert f == {"geschlecht": [], "sprache": []} and rest == "Gäste mit Wohnmobil 2025"


# ---------------------------------------------------------------- index
def test_index_people(env):
    d = env["M"].IDX.daten
    assert sorted(d["nach_id"]) == [1, 2, 3, 4, 6, 7]                         # 5 is deleted at Google
    a, k, p, x, q = (p_by_id(env, i) for i in (1, 2, 3, 4, 6))
    assert (a["g"], a["gq"]) == ("w", "vorname") and (k["g"], k["gq"]) == ("w", "angegeben") and (p["g"], p["gq"]) == ("m", "vorname")
    assert (x["g"], x["gq"]) == ("w", "angegeben") and q["g"] == "u"
    assert a["sprachen"]["en"] == "nachrichten" and a["sprachen"]["de"] == "land"     # country DE -> German is only guessed
    assert k["sprachen"] == {"de": "nachrichten"} and k["laender"] == {"AT": "Telefonvorwahl"}
    assert p["sprachen"] == {"fr": "angegeben"}
    assert a["gast"] and a["gastjahre"] == ["2025"] and not p["gast"]
    assert a["alter"] == 45 and a["ag"] == "40-49" and a["geb_bald"]          # birthday 20.01., "today" is 05.01.2026
    assert "whatsapp" in a["kanaele"] and "whatsapp" not in k["kanaele"] and p["kanaele"] == ["willhaben"]   # candidates are no channel
    assert q["punkte"] == 0 and q["stufe"] == "leer"
    # fields 6 + place 1 + interest 1 + tag 1 + interactions 3 + summary 1 + channel (whatsapp via traffic is not a channel row) = 13
    assert a["punkte"] == 13 and a["stufe"] == "mittel"


def test_language_cache_600_and_incremental(env):
    M = env["M"]
    p = env["adir"] / "sprache_cache.json"
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    data = json.loads(p.read_text())
    assert data["kontakte"]["1"]["z"] == {"en": 3} and "text" not in p.read_text().lower().split('"kontakte"')[0]
    assert DE_MSGS[0] not in p.read_text()                                    # no message text in the cache
    c = M.SprachCache(p)
    con = M.oeffne(env["pdb"])
    try:
        assert c.aktualisieren(con) == 0                                      # nothing new -> nothing read again
    finally:
        con.close()


def test_databases_untouched(env):
    for path, h in env["hashes"].items():
        assert sha(path) == h, path


# ---------------------------------------------------------------- HTTP
def test_status_and_overview(env):
    code, s, _ = get(env, "/atlas/status")
    assert code == 200 and s["bereit"] and s["personen"] == 6
    code, u, _ = get(env, "/atlas/ueberblick")
    assert code == 200 and u["personen"] == 6 and u["geschlecht"]["w"] == 3 and u["geschlecht"]["m"] == 1 and u["geschlecht"]["u"] == 2
    assert u["personen_sprache_nachrichten"] == 2 and u["gaeste"] == 1 and u["welt"]["entitaeten"]["projekt"] == 1 and u["welt"]["lernprozesse"] == 1


def test_filters_and_facets(env):
    code, r, _ = get(env, "/atlas/suche?land=DE&geschlecht=w")
    assert code == 200 and [t["id"] for t in r["treffer"]] == [1]
    code, r, _ = get(env, "/atlas/suche?geschlecht=w,m&sort=name")
    assert [t["name"] for t in r["treffer"]] == ["Anna Muster", "Kim Berger", "Peter Klein", "Xyzzy Firma"]
    g = {x["wert"]: x["n"] for x in r["facetten"]["geschlecht"]}
    assert g == {"w": 3, "m": 1, "u": 2}                                     # own facet ignores its own selection
    code, r, _ = get(env, "/atlas/suche?sprache=de")
    assert sorted(t["id"] for t in r["treffer"]) == [1, 2]
    code, r, _ = get(env, "/atlas/suche?sprache=de&nur_belegt=1")             # without country guesses only Kim stays
    assert [t["id"] for t in r["treffer"]] == [2]
    code, r, _ = get(env, "/atlas/suche?geschlecht=w&nur_belegt=1")
    assert sorted(t["id"] for t in r["treffer"]) == [2, 4]
    code, r, _ = get(env, "/atlas/suche?gast=ja&alter=40-49&hat=fahrzeug,telefon&ort=graz&interesse=wandern&gastjahr=2025")
    assert [t["id"] for t in r["treffer"]] == [1]
    code, r, _ = get(env, "/atlas/suche?min_punkte=5")
    assert [t["id"] for t in r["treffer"]] == [1]
    code, r, _ = get(env, "/atlas/suche?kanal=willhaben")
    assert [t["id"] for t in r["treffer"]] == [3]
    code, r, _ = get(env, "/atlas/suche?land=JP")
    assert r["total"] == 0 and {"wert": "JP", "n": 0, "an": True} in r["facetten"]["land"]   # chosen value stays visible


def test_list_has_no_phone_or_mail(env):
    code, r, _ = get(env, "/atlas/suche?q=Graz")
    raw = json.dumps(r)
    assert code == 200 and r["treffer"] and "+49" not in raw and "example.org" not in raw and "1701234567" not in raw


def test_mail_as_name_is_hidden_in_lists(env):
    code, r, _ = get(env, "/atlas/suche?label=Firmen")
    assert code == 200 and [t["name"] for t in r["treffer"]] == ["[E-Mail]"] and "firma-test" not in json.dumps(r)
    code, p, _ = get(env, "/atlas/person?id=7")
    assert p["name"] == "info@firma-test.at"                                 # only the single view shows it
    M = env["M"]
    assert M.ohne_kontaktdaten("Anna (0664/123 45 67)") == "Anna ([Telefon])" and M.ohne_kontaktdaten("Hans 2025") == "Hans 2025"


def test_english_words_go_to_the_profile_ui_in_german(env):
    M = env["M"]
    assert M.deute_freitext("guests from the Netherlands", True)[1] == "Gäste aus Niederlanden"
    assert M.deute_freitext("May Berger")[1] == "May Berger"                   # German page: a name stays a name
    assert M.deute_freitext("women from Germany who speak English", True)[:2] == ({"geschlecht": ["w"], "sprache": ["en"]}, "aus Deutschland")
    assert M.auf_deutsch("Anna in Graz") == "Anna in Graz"                    # nothing English: untouched


def test_free_text_through_profile_ui(env):
    FakeUI.log.clear()
    code, r, _ = get(env, "/atlas/suche?q=" + urllib.parse.quote("Frauen aus Deutschland, die Englisch sprechen"))
    assert code == 200 and [t["id"] for t in r["treffer"]] == [1]
    assert r["suchquelle"] == "profile-ui" and r["gewaehlt"] == {"geschlecht": ["w"], "sprache": ["en"]}
    assert any(v["filter"] == "land:DE" and v.get("extern") for v in r["verstanden"])
    assert FakeUI.log and "Frauen" not in urllib.parse.unquote_plus(FakeUI.log[0]["path"]) and FakeUI.log[0]["host"].startswith("127.0.0.1:")
    code, r, _ = get(env, "/atlas/suche?q=" + urllib.parse.quote("Männer die Englisch sprechen"))
    assert r["total"] == 0 and len(FakeUI.log) == 1                          # only own words: the profile-ui is not asked


def test_free_text_fallback_without_profile_ui(env, monkeypatch):
    M = env["M"]
    monkeypatch.setattr(M, "SUCHE_URL", "http://127.0.0.1:9")                 # nothing listens there
    M._suche_cache.clear()
    code, r, _ = get(env, "/atlas/suche?q=Wandern")
    assert code == 200 and r["suchquelle"] == "eigene" and [t["id"] for t in r["treffer"]] == [1]


def test_person_detail(env):
    code, p, _ = get(env, "/atlas/person?id=1")
    assert code == 200 and p["name"] == "Anna Muster" and p["link"].endswith("/profile/k/1")
    assert p["felder"]["phone"][0]["wert"] == "+49 170 1234567"              # detail may show the phone number
    assert "AT61" not in json.dumps(p) and "[MASKIERT:konto]" in p["felder"]["fact"][0]["wert"]
    assert p["interaktionen"]["je_plattform"] == {"whatsapp": 3} and all("text" not in x for x in p["interaktionen"]["letzte"])
    assert p["nachrichtenauszuege"] == 4 and p["gq"] == "vorname"
    assert get(env, "/atlas/person?id=5")[1].get("error")                     # deleted at Google
    assert get(env, "/atlas/person?id=x")[1].get("error")


def test_world(env):
    code, w, _ = get(env, "/atlas/welt?q=sei%20mensch")
    assert code == 200 and [e["id"] for e in w["entitaeten"]] == ["projekt:seimensch"] and w["entitaeten"][0]["verweise"] == 2   # found by alias
    code, w, _ = get(env, "/atlas/welt?q=seimensch")
    assert w["graph"] and w["graph"][0]["nachbarn"] == [{"zu": "artikel:x", "art": "erwaehnt"}]
    code, w, _ = get(env, "/atlas/welt?q=willhaben")
    assert [a["name"] for a in w["artefakte"]] == ["willhaben-wache"] and w["lernprozesse"][0]["titel"].startswith("Willhaben")
    assert w["kommunikation"] == {"willhaben": 2}                            # only counts per channel
    assert "geheimer Inhalt" not in json.dumps(w) and "noch da" not in json.dumps(w)   # no texts of learning steps / messages
    code, w, _ = get(env, "/atlas/welt?q=")
    assert w["typen"]["maschine"] == 1 and w["lernprozesse"]
    code, w, _ = get(env, "/atlas/welt?q=Anna")
    assert w["menschen"] == [{"id": 1, "name": "Anna Muster"}]


def test_origin_host_and_methods(env):
    assert get(env, "/atlas/status", origin="http://evil.example")[0] == 403
    code, _, h = get(env, "/atlas/status", origin="http://127.0.0.1:8867")
    assert code == 200 and h.get("Access-Control-Allow-Origin") == "http://127.0.0.1:8867"
    assert get(env, "/atlas/status", host="evil.example")[0] == 403
    assert get(env, "/atlas/status", method="POST")[0] == 405
    assert get(env, "/atlas/nix")[0] == 404
