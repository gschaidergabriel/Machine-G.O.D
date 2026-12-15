#!/usr/bin/env python3
"""mgd_pool_router: guest port of the host pool router (pool_router.py, 2026-09-30; 'Claude is coordinator, routine work goes to the free pool').
Here the pool IS the omnipool (mgd_omni.py): no llm.py cascade, no key handling in this file. Stdlib only, every function fails open.
  gate_entscheidung(tool, input, sid) -> ("erlauben"|"sperren", reason)   used by hooks/pool_gate.py (PreToolUse)
  aufgabe_text / aufgabe_verdichten                                       routine text work through the omnipool (+ pool_routing log)
  statistik / kurzzeile                                                   counters from table pool_routing
Switches in star_konfig (same keys as the host): pool_router.aktiv (1/0), pool_router.sperre (1/0).
Not ported (host tools that do not exist in the VM): mail-zusammenfassung, kontakt-abgleich (mail-genuinos.py, kontakt-info.py)."""
import json, os, re, sqlite3, sys, time

HOME = os.path.expanduser("~")
AUSFALL_MARKER = os.path.join(HOME, ".cache", "pool_router_ausfall")
AUSFALL_ENTSPERR_SEKUNDEN = 1800


def _dbpfad():
    return os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")


KLASSEN = {
    "mail_lesen": {"ausfuehrer": "pool", "erzwingung": "sperre", "weg": "mgd_pool_router.py text -k mail_lesen '<Rohtext>' (omnipool)"},
    "kontakt_abgleich": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k kontakt_abgleich '<Anfrage>'"},
    "kalender_pflege": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k kalender_pflege '<Auftrag>' (Vorschlag)"},
    "uebersetzung": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k uebersetzung '<Text>'"},
    "entwurf": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k entwurf '<Auftrag>'"},
    "text_masse": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k text_masse '<Auftrag>'"},
    "willhaben_wache": {"ausfuehrer": "pool", "erzwingung": "log", "weg": "mgd_pool_router.py text -k willhaben_wache '<Nachrichten>'"},
    "retina": {"ausfuehrer": "claude", "erzwingung": "log", "weg": "mgd_pool_router.py verdichten -k retina <Datei|stdin> (Vorfilter; Claude nur bei UNSICHER)"},
    "entscheidung": {"ausfuehrer": "claude", "erzwingung": "-", "weg": "Claude: Entscheidung, Verantwortung, riskante Schreib-Freigabe"},
}
BASH_MUSTER = [
    (re.compile(r"mail-genuinos\.py\s+lesen|mail-spam-check\.py|mail-monitor-buchung\.py(?!\S)|mgd-mail-call\s+(?:read|list|inbox)"), "mail_lesen"),
    (re.compile(r"\bkontakt-info\.py\b|\bkontakt-cache\.py\b"), "kontakt_abgleich"),
    (re.compile(r"\bkalender-suche\.py\b|\bkalender-export\.py\b"), "kalender_pflege"),
    (re.compile(r"\bwillhaben-wache\.py\b|\bwillhaben\.py\b"), "willhaben_wache"),
    (re.compile(r"\bretina_(pipeline|wache)\.py\b|\b(nagel|nasen|schneuz)wache\.py\b"), "retina"),
]
MCP_MUSTER = [
    (re.compile(r"^mcp__claude_ai_Gmail__(search_threads|get_thread|get_message|list_drafts|get_draft)$"), "mail_lesen"),
    (re.compile(r"^mcp__claude_ai_Google_Calendar__(list_events|search_events|get_event)$"), "kalender_pflege"),
]
OVERRIDE = re.compile(r"POOL_OVERRIDE=(\S+)")
REDAKTION = [
    (re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b"), "[IBAN]"),
    (re.compile(r"(?i)\b(t(?:ü|ue)rcode|code|pin|passwort|password|kennwort)\b(\W{0,4})\S+"), r"\1\2[ENTFERNT]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[KARTE]"),
]


def _db():
    c = sqlite3.connect(_dbpfad(), timeout=3.0)
    c.execute("""CREATE TABLE IF NOT EXISTS pool_routing(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, klasse TEXT,
        ausfuehrer TEXT NOT NULL, engine TEXT, in_tokens INTEGER, out_tokens INTEGER,
        status TEXT NOT NULL, detail TEXT, session_id TEXT)""")
    return c


def konfig(schluessel, default):
    try:
        c = sqlite3.connect("file:%s?mode=ro" % _dbpfad(), uri=True, timeout=2.0)
        try:
            r = c.execute("SELECT wert FROM star_konfig WHERE schluessel=?", (schluessel,)).fetchone()
        finally:
            c.close()
        return r[0] if r else default
    except Exception:
        return default


def logge(klasse, ausfuehrer, status, engine=None, tin=None, tout=None, detail=None, session=None):
    try:
        c = _db()
        try:
            c.execute("INSERT INTO pool_routing(ts,klasse,ausfuehrer,engine,in_tokens,out_tokens,status,detail,session_id) VALUES(?,?,?,?,?,?,?,?,?)",
                      (time.time(), klasse, ausfuehrer, engine, tin, tout, status, (detail or "")[:500], session))
            c.commit()
        finally:
            c.close()
    except Exception:
        pass


def pool_ausfall_aktiv():
    try:
        return time.time() - os.path.getmtime(AUSFALL_MARKER) < AUSFALL_ENTSPERR_SEKUNDEN
    except OSError:
        return False


def klassifiziere_werkzeug(tool_name, tool_input):
    if tool_name == "Bash":
        cmd = (tool_input or {}).get("command", "") or ""
        if "pool-router" in cmd or "mgd_pool_router" in cmd:
            return None
        for rx, kl in BASH_MUSTER:
            if rx.search(cmd):
                return kl
        return None
    for rx, kl in MCP_MUSTER:
        if rx.match(tool_name or ""):
            return kl
    return None


def gate_entscheidung(tool_name, tool_input, session_id=None):
    """-> (aktion, grund) aktion in {"erlauben","sperren"}. Fail-open."""
    try:
        if str(konfig("pool_router.aktiv", "1")) != "1":
            return "erlauben", None
        kl = klassifiziere_werkzeug(tool_name, tool_input)
        if kl is None:
            return "erlauben", None
        regel = KLASSEN[kl]
        cmd = (tool_input or {}).get("command", "") if tool_name == "Bash" else ""
        m = OVERRIDE.search(cmd or "")
        sperre_an = str(konfig("pool_router.sperre", "1")) == "1"
        if regel["erzwingung"] != "sperre" or not sperre_an:
            logge(kl, "claude", "direkt_geloggt", detail=(cmd or tool_name)[:200], session=session_id)
            return "erlauben", None
        if pool_ausfall_aktiv():
            logge(kl, "claude", "direkt_pool_ausfall", detail=(cmd or tool_name)[:200], session=session_id)
            return "erlauben", None
        if m:
            logge(kl, "claude", "direkt_override", detail=m.group(1)[:200], session=session_id)
            return "erlauben", None
        logge(kl, "claude", "gesperrt", detail=(cmd or tool_name)[:200], session=session_id)
        return "sperren", ("POOL-ROUTER: Aufgabenklasse '%s' laeuft ueber den Omnipool, nicht ueber Claude direkt. Weg: %s. "
                           "Nur wenn der Pool ausgefallen ist oder Rohtext unvermeidbar: dem Befehl 'POOL_OVERRIDE=<kurzer Grund>' voranstellen (wird protokolliert)." % (kl, regel["weg"]))
    except Exception:
        return "erlauben", None


def redigiere(text):
    for rx, ers in REDAKTION:
        text = rx.sub(ers, text)
    return text


def pool_chat(klasse, system, prompt, max_tokens=1500, session=None):
    """-> (text, engine). Raises RuntimeError on total failure (marker set, so the gate lets Claude work for 30 min)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mgd_omni
    text = mgd_omni.chat(redigiere(prompt), max_tokens=max_tokens, system=system)
    if not text:
        try:
            os.makedirs(os.path.dirname(AUSFALL_MARKER), exist_ok=True)
            open(AUSFALL_MARKER, "w").close()
        except OSError:
            pass
        logge(klasse, "pool", "ausfall", engine="omnipool", session=session)
        raise RuntimeError("omnipool gave no answer")
    logge(klasse, "pool", "ok", engine="omnipool", tin=len(prompt) // 4, tout=len(text) // 4, session=session)
    return text, "omnipool"


def aufgabe_text(klasse, auftrag, session=None):
    return pool_chat(klasse, "Du erledigst Routine-Textarbeit knapp und sachlich. Nichts erfinden. Deutsch, wenn der Auftrag deutsch ist.", auftrag, session=session)


def aufgabe_verdichten(klasse, daten, session=None):
    return pool_chat(klasse, "Verdichte die Daten auf das Wesentliche (max. 12 Zeilen). Ende mit EINER Zeile 'URTEIL: OK|UNSICHER'.", daten[:12000], session=session)


def statistik(stunden=24):
    try:
        c = _db()
        try:
            rows = c.execute("SELECT ausfuehrer, status, count(*) FROM pool_routing WHERE ts>? GROUP BY ausfuehrer, status", (time.time() - stunden * 3600,)).fetchall()
        finally:
            c.close()
        return {"%s/%s" % (a, s): n for a, s, n in rows}
    except Exception:
        return {}


def kurzzeile(stunden=24):
    s = statistik(stunden)
    return "pool-router %dh: " % stunden + (", ".join("%s %d" % kv for kv in sorted(s.items())) or "nichts")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("text", "verdichten", "stat", "gate"):
        print(__doc__)
        return 2
    if a[0] == "stat":
        print(kurzzeile())
        return 0
    if a[0] == "gate":
        print(json.dumps(gate_entscheidung(a[1], {"command": " ".join(a[2:])}), ensure_ascii=False))
        return 0
    klasse = "text_masse"
    if "-k" in a:
        i = a.index("-k")
        klasse = a[i + 1]
        del a[i:i + 2]
    body = " ".join(a[1:]) or sys.stdin.read()
    try:
        t, _e = (aufgabe_text if a[0] == "text" else aufgabe_verdichten)(klasse, body)
        print(t)
        return 0
    except Exception as e:
        print("POOL-AUSFALL: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
