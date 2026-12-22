#!/usr/bin/env python3
"""lage: Machine God's overview of Andreas's place ("Lage zuhause") from EVERY Retina camera Andreas has released (Gabriel 2026-12-22).

Why: retina-kamerad analyses the six network cameras one by one (YOLO, scene words, counts, events) and the Okulus feed hands them on as six
single lines, but nothing put them together: no picture of the whole place, no change events, no blind/stale mark, nothing in Machine God's
mind or world store. The cortex (sensor:cortex) is not released and would only ever see the PIXY head; it is reported, never worked around.

What it does, every 30 s (timer mgd-lage, own CPU/RAM quota, stdlib only, nothing added to retina-kamerad which runs at its memory limit):
  reads  ~/vision/kameras_state.json (the camera service's state), kamerad/ereignisse.db (arrivals of the last hour), kamerad/protokoll.db
         (alarms really sent or shown, doorbell presses), the approval register (~/vision/freigabe.py: camera released AND stage 'claude'
         on, the same gate the Okulus feed uses), the lock state of Andreas's seat (loginctl LockedHint: head and screen pause while
         locked, the network cameras keep going)
  writes ~/mgd/mind/lage.json (schema MGD_LAGE/v1: one place per released camera with freshness, counts, objects, movement, night, short
         line, last event; the change events of the last hour; the rendered `zeile` <= 560 chars for the mind; two Okulus lines),
         ~/mgd/mind/lage_ereignisse.jsonl (own transitions: camera blind/back, service paused/active, screen locked/unlocked, cortex on/off),
         Machine God's world store in the VM through the DB bridge: durable_memory lage:aktuell (replaced when the picture changes or every
         10 min), lage:ereignis:<ts>:<ort> (<= 40 per hour, people/vehicles/alarms/doorbell/own transitions), ent_entitaet ort:<slug>.
Fail-closed: no register -> no camera; a camera without a fresh entry is 'blind' and its counts are None, never 0. Words and numbers only,
never an image; camera addresses never appear (the state carries none, every text is scrubbed). Nothing here changes an approval.
Usage: lage.py [--einmal] | --status | --zeige   (--status prints numbers only; --zeige prints the lines: Andreas only)."""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request

HOME = os.path.expanduser("~")
VISION = os.environ.get("MGD_LAGE_VISION") or os.path.join(HOME, "vision")
MGD_HOME = os.path.expanduser(os.environ.get("MGD_HOME") or os.path.join(HOME, "mgd"))
MIND_DIR = os.environ.get("MGD_MIND_DIR") or os.path.join(MGD_HOME, "mind")
BRIDGE_URL = os.environ.get("MGD_DB_BRIDGE") or "http://127.0.0.1:8871/v1/q"
BRIDGE_TOKEN = os.environ.get("MGD_DB_TOKEN_FILE") or os.path.join(MGD_HOME, "secret", "db.token")
WELT_USER, QUELLE = "andreas", "host:lage"
SCHEMA = "MGD_LAGE/v1"
FRISCH_S = 30.0                                   # service state + newest frame at most this old (retina_sicht.KAM_MAX_ALTER_S)
STUNDE_S = 3600.0
ZEILE_MAX, OKULUS_MAX, OKULUS_FRISCH_S = 560, 240, 180.0
EREIGNIS_MAX = 40                                 # events per hour kept in lage.json and written to the world store
WELT_ALLE_S, ENT_ALLE_S = 600.0, 6 * 3600.0
FAHRZEUGE = ("Auto", "Lkw", "Bus", "Motorrad", "Fahrrad")
STUFEN = (("einfahrt", "Einfahrt", ("tor", "zufahrt", "reolink", "einfahrt", "strasse")),
          ("hof", "Hof", ("klingel", "werkstatt", "garten", "hof", "haus", "terrasse")))
EIGENE = ("blind", "wieder", "pause", "weiter", "gesperrt", "entsperrt", "cortex_an", "cortex_aus", "alarm", "klingel")
ART_WORT = {"erscheint": "erscheint", "verschwindet": "weg"}
GEHEIM = re.compile(r"\S+://\S+|\b\d{1,3}(?:\.\d{1,3}){3}\b|(?i:passw\w*|token|secret|api[_-]?key)\s*[=:]\s*\S+")


# ---- words -------------------------------------------------------------------------------------------------------------------------------
def wort(t, n=80):
    """text for the mind: no control chars, no '|', no address or credential, at most n chars"""
    t = GEHEIM.sub("[adresse]", re.sub(r"[\x00-\x1f\x7f|]+", " ", str(t or "")))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def slug(t, n=24):
    t = str(t).lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:n] or "x"


def stufe_von(*namen):
    """place -> stage of the picture (Einfahrt / Hof) by the words in its names; unknown places belong to the Hof"""
    s = " ".join(str(n or "") for n in namen).lower()
    for key, _, woerter in STUFEN:
        if any(w in s for w in woerter):
            return key
    return STUFEN[-1][0]


def uhr(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts))


def kurz_kern(kurz, *namen):
    """the camera's own short line without its name prefix ('Kamera Garten: 2 Tiere, ruhig' -> '2 Tiere, ruhig')"""
    k = wort(kurz, 160)
    k = re.sub(r"^Kamera\s+", "", k)
    for n in sorted((str(x) for x in namen if x), key=len, reverse=True):
        if k.lower().startswith(n.lower()):
            k = k[len(n):].lstrip(" :,;-")
            break
    return k[:140]


# ---- sources -----------------------------------------------------------------------------------------------------------------------------
def register(vision=None):
    """-> (kameras [(gid, label)], stufe_fn(gid, name) -> bool, cortex_ok, grund). Fail-closed: any error -> no camera, the reason in words."""
    v = vision or VISION
    try:
        if v not in sys.path:
            sys.path.insert(0, v)
        import freigabe as FR
        if FR.notaus_aktiv():
            return [], (lambda g, s: False), False, "Not-Aus im Register"
        kams = [(d["id"], d.get("label") or d["id"]) for d in FR.quellen_geraete() if d.get("typ") == "kamerad" and FR.erlaubt(d["id"])]
        return kams, FR.stufe, bool(FR.erlaubt(FR.ID_CORTEX)), ""
    except Exception as e:                                                                    # noqa: BLE001
        return [], (lambda g, s: False), False, "Register nicht lesbar (%s)" % type(e).__name__


def _run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=3).stdout


def gesperrt(run=_run):
    """Andreas's seat0 session locked? True/False, None when unknown (never guessed). loginctl only, like sichtguard."""
    try:
        sid = None
        for line in run(["loginctl", "list-sessions", "--no-legend"]).splitlines():
            f = line.split()
            if len(f) >= 4 and f[3] == "seat0":
                sid = f[0]
                break
        if not sid:
            return None
        v = run(["loginctl", "show-session", sid, "-p", "LockedHint", "--value"]).strip()
        return True if v == "yes" else False if v == "no" else None
    except Exception:                                                                         # noqa: BLE001
        return None


def lade_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def tail_jsonl(p, size=65536):
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - size))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in data.splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if isinstance(o, dict) and isinstance(o.get("ts"), (int, float)):
            out.append(o)
    return out


def _ro(p):
    return sqlite3.connect("file:%s?mode=ro" % p, uri=True, timeout=2)


def db_ereignisse(p, seit):
    """kamerad/ereignisse.db: arrivals (and persons leaving) with a class since `seit` -> [{ts, kamera, ref, art, klasse, anzahl}]; [] on any error"""
    try:
        c = _ro(p)
        try:
            rows = c.execute("SELECT ts, kamera, kamera_ref, art, klasse, anzahl FROM ereignisse WHERE ts > ? AND art IN ('erscheint','verschwindet') "
                             "AND klasse IS NOT NULL ORDER BY ts DESC LIMIT 400", (seit,)).fetchall()
        finally:
            c.close()
        return [{"ts": float(r[0]), "kamera": r[1], "ref": r[2], "art": str(r[3]), "klasse": str(r[4]), "anzahl": int(r[5] or 1)} for r in rows
                if r[3] == "erscheint" or r[4] == "Person"]
    except Exception:                                                                         # noqa: BLE001
        return []


def db_protokoll(p, seit):
    """kamerad/protokoll.db: alarms really sent or shown (never the dry ones) and doorbell presses -> [{ts, art, klasse, kamera, ref, ort_text, anzahl}]"""
    out = []
    try:
        c = _ro(p)
        try:
            for r in c.execute("SELECT ts, art, ort, kamera FROM alarme WHERE ts > ? AND status IN ('gesendet','hinweis') ORDER BY ts DESC LIMIT 50", (seit,)):
                out.append({"ts": float(r[0]), "art": "alarm", "klasse": wort(r[1], 20), "kamera": r[3], "ref": None, "ort_text": r[2], "anzahl": 1})
            for r in c.execute("SELECT ts, kamera_ref, person_n FROM klingel_knopf WHERE ts > ? ORDER BY ts DESC LIMIT 20", (seit,)):
                out.append({"ts": float(r[0]), "art": "klingel", "klasse": "", "kamera": None, "ref": r[1], "ort_text": None, "anzahl": int(r[2] or 0)})
        finally:
            c.close()
    except Exception:                                                                         # noqa: BLE001
        pass
    return out


# ---- the picture -------------------------------------------------------------------------------------------------------------------------
def orte_bauen(state, kameras, stufe_fn, now):
    """kameras_state.json dict (or None) + released cameras -> one place per camera whose stage 'claude' is on, in the service's order.
    Fresh = service state <= FRISCH_S old, not paused, camera 'aktiv', newest frame <= FRISCH_S. Not fresh = blind: counts None, no text."""
    doc_alter = None if not state else max(0.0, now - float(state.get("ts_write") or 0))
    pause = bool((state or {}).get("paused"))
    nach_id = {k.get("id"): k for k in ((state or {}).get("kameras") or []) if isinstance(k, dict) and k.get("id")}
    reihe = {gid: i for i, gid in enumerate(nach_id)}
    out = []
    for gid, label in sorted(kameras, key=lambda x: reihe.get(x[0], 99)):
        if not stufe_fn(gid, "claude"):
            continue
        k = nach_id.get(gid) or {}
        name = wort(k.get("anzeige") or k.get("ort") or k.get("name") or label, 40)
        alter = None if (not k or k.get("alter_s") is None or doc_alter is None) else float(k["alter_s"]) + doc_alter
        frisch = bool(k) and not pause and k.get("status") == "aktiv" and alter is not None and alter <= FRISCH_S
        if frisch:
            grund = ""
        elif not k or doc_alter is None:
            grund = "Kameradienst liefert nichts"
        elif pause:
            grund = "Kameradienst pausiert"
        elif k.get("status") != "aktiv":
            grund = wort(k.get("status_text") or k.get("status") or "nicht aktiv", 60)
        else:
            grund = "Bild %d s alt" % (alter or 0)
        objekte = {}
        for o in k.get("objekte") or []:
            if isinstance(o, dict) and o.get("klasse") and not o.get("fraglich"):
                objekte[str(o["klasse"])] = objekte.get(str(o["klasse"]), 0) + 1
        ev = k.get("ereignis_letztes") if isinstance(k.get("ereignis_letztes"), dict) else {}
        out.append({
            "ort": name, "slug": slug(name), "stufe": stufe_von(name, k.get("ort"), k.get("name")), "kamera_id": gid,
            "kamera_name": wort(k.get("name") or label, 40), "ref": k.get("ref") if isinstance(k.get("ref"), str) else None,
            "status": wort(k.get("status") or "unbekannt", 20), "grund": grund, "alter_s": None if alter is None else round(alter, 1), "frisch": frisch,
            "personen": int(k.get("personen") or 0) if frisch else None, "fahrzeuge": int(k.get("fahrzeuge") or 0) if frisch else None,
            "tiere": int(k.get("tiere") or 0) if frisch else None,
            "objekte": [{"klasse": wort(c, 20), "n": n} for c, n in sorted(objekte.items(), key=lambda x: -x[1])][:6] if frisch else [],
            "bewegt": bool(k.get("bewegt")) if frisch else None, "nacht": (bool(k.get("nacht")) if k.get("nacht") is not None else None) if frisch else None,
            "kurz": kurz_kern(k.get("kurz"), name, k.get("name"), label) if frisch else "",
            "letztes_ereignis": ({"ts": float(ev["ts"]), "alter_s": round(max(0.0, now - float(ev["ts"]))), "art": wort(ev.get("art"), 20), "klasse": wort(ev.get("klasse"), 20)}
                                 if isinstance(ev.get("ts"), (int, float)) else None)})
    return out


def ort_fuer(orte, kamera=None, ref=None, ort_text=None):
    for o in orte:
        if (kamera and kamera in (o["kamera_name"], o["ort"])) or (ref and ref == o.get("ref")) or (ort_text and ort_text == o["ort"]):
            return o
    return None


def ereignis(ts, art, ort, klasse="", anzahl=1, now=None, text=None):
    n = anzahl if isinstance(anzahl, int) and anzahl > 1 else 0
    t = text or ("%s%s %s %s" % ("%d " % n if n else "", klasse, ART_WORT.get(art, art), ort)).strip()
    return {"ts": round(float(ts), 1), "zeit": uhr(ts), "alter_s": round(max(0.0, (now or time.time()) - ts)), "ort": ort, "slug": slug(ort),
            "stufe": stufe_von(ort) if ort != "alle" else "alle", "art": art, "klasse": wort(klasse, 20), "text": wort(t, 80)}


def prio(e):
    """0 = own transitions, alarms, doorbell; 1 = persons; 2 = vehicles; 3 = everything else (animals): the cap keeps the important ones"""
    if e["art"] in EIGENE:
        return 0
    if e["klasse"] == "Person":
        return 1
    return 2 if e["klasse"] in FAHRZEUGE else 3


def uebergaenge(prev, orte, pause, gesperrt_jetzt, cortex_ok, now):
    """own change events against the previous lage.json; the first run has nothing to compare and invents no history"""
    out = []
    if not prev:
        return out
    alt = {o.get("slug"): o for o in prev.get("orte") or [] if isinstance(o, dict)}
    for o in orte:
        a = alt.get(o["slug"])
        if a is None:
            continue
        if a.get("frisch") and not o["frisch"]:
            out.append(ereignis(now, "blind", o["ort"], now=now, text="Kamera %s blind (%s)" % (o["ort"], o["grund"] or "keine frischen Daten")))
        elif o["frisch"] and a.get("frisch") is False:
            out.append(ereignis(now, "wieder", o["ort"], now=now, text="Kamera %s wieder da" % o["ort"]))
    pk = (prev.get("kamerad") or {}).get("paused")
    if pk is not None and bool(pk) != pause:
        out.append(ereignis(now, "pause" if pause else "weiter", "alle", now=now, text="Kameradienst pausiert" if pause else "Kameradienst wieder aktiv"))
    pg = prev.get("gesperrt")
    if pg is not None and gesperrt_jetzt is not None and pg != gesperrt_jetzt:
        out.append(ereignis(now, "gesperrt" if gesperrt_jetzt else "entsperrt", "alle", now=now,
                            text="Bildschirm gesperrt (Kopf und Schirm pausieren, Kameras laufen)" if gesperrt_jetzt else "Bildschirm entsperrt"))
    pc = (prev.get("cortex") or {}).get("freigegeben")
    if pc is not None and bool(pc) != cortex_ok:
        out.append(ereignis(now, "cortex_an" if cortex_ok else "cortex_aus", "alle", now=now, text="Cortex freigegeben" if cortex_ok else "Cortex nicht mehr freigegeben"))
    return out


def ereignisse_stunde(orte, db_ev, prot_ev, eigene, now):
    """all events of the last hour that belong to a released place, newest first, at most EREIGNIS_MAX (important ones survive the cap)"""
    seit, out = now - STUNDE_S, []
    for e in db_ev:
        o = ort_fuer(orte, e.get("kamera"), e.get("ref"))
        if o is not None and e["ts"] >= seit:
            out.append(ereignis(e["ts"], e["art"], o["ort"], e["klasse"], e.get("anzahl", 1), now))
    for e in prot_ev:
        o = ort_fuer(orte, e.get("kamera"), e.get("ref"), e.get("ort_text"))
        if o is None or e["ts"] < seit:
            continue                                                  # a camera Andreas did not release for this stage: nothing about it leaves
        if e["art"] == "klingel":
            out.append(ereignis(e["ts"], "klingel", o["ort"], now=now, text="Klingel gedrückt (%s%s)" % (o["ort"], ", %d Pers." % e["anzahl"] if e.get("anzahl") else "")))
        else:
            out.append(ereignis(e["ts"], "alarm", o["ort"], e["klasse"], now=now, text="Alarm %s %s" % (e["klasse"], o["ort"])))
    out += [e for e in eigene if e.get("ts", 0) >= seit and e.get("text")]
    out.sort(key=lambda e: (prio(e), -e["ts"]))
    out = out[:EREIGNIS_MAX]
    out.sort(key=lambda e: -e["ts"])
    return out


def ort_kern(o):
    if not o["frisch"]:
        return "blind"
    teile = []
    if o["personen"]:
        teile.append("1 Person" if o["personen"] == 1 else "%d Pers." % o["personen"])
    if o["fahrzeuge"]:
        teile.append("1 Fahrzeug" if o["fahrzeuge"] == 1 else "%d Fzg." % o["fahrzeuge"])
    if o["tiere"]:
        teile.append("1 Tier" if o["tiere"] == 1 else "%d Tiere" % o["tiere"])
    if o["bewegt"]:
        teile.append("bewegt" if teile else "Bewegung")
    if o["nacht"]:
        teile.append("Nacht")
    return ", ".join(teile) or "ruhig"


def _gruppen(doc):
    out = []
    for key, titel, _ in STUFEN:
        os_ = [o for o in doc["orte"] if o["stufe"] == key]
        if os_:
            out.append("%s: %s" % (titel, "; ".join("%s %s" % (o["ort"], ort_kern(o)) for o in os_)))
    return out


def rendern(doc, max_n=ZEILE_MAX):
    """the line for the mind: head (clock, counts, lock), the places by stage, the last hour's events (shrunk to fit), the cortex note"""
    blind = doc["kameras_n"] - doc["frisch_n"]
    kopf = "Lage zuhause %s, %d Kameras (%d frisch%s)%s%s: " % (uhr(doc["ts"]), doc["kameras_n"], doc["frisch_n"], ", %d blind" % blind if blind else "",
                                                               ", Schirm gesperrt" if doc.get("gesperrt") else "", ", Kameradienst pausiert" if (doc.get("kamerad") or {}).get("paused") else "")
    gruppen = _gruppen(doc)
    body = ". ".join(gruppen) if gruppen else "keine Kamera freigegeben" + (" (%s)" % doc["register_grund"] if doc.get("register_grund") else "")
    evs = doc["ereignisse_1h"]
    cortex = "" if (doc.get("cortex") or {}).get("freigegeben") else " | Cortex: nicht freigegeben"

    def zeile(n_ev):
        if not evs:
            return kopf + body + " | letzte Stunde: keine Ereignisse" + cortex
        e = "; ".join("%s %s" % (x["zeit"], x["text"]) for x in evs[:n_ev])
        return kopf + body + " | letzte Stunde (%d): %s%s" % (len(evs), e, " …" if len(evs) > n_ev else "") + cortex

    n_ev = min(len(evs), 6)
    z = zeile(n_ev)
    while len(z) > max_n and n_ev > 1:
        n_ev -= 1
        z = zeile(n_ev)
    return z if len(z) <= max_n else z[:max_n - 1].rstrip() + "…"


def okulus_zeilen(doc, max_n=OKULUS_MAX):
    """two lines for Okulus (Einfahrt / Hof): no clock in them, so the feed pushes them only when the scene or the events change"""
    out = {}
    for key, titel, _ in STUFEN:
        os_ = [o for o in doc["orte"] if o["stufe"] == key]
        evs = [e for e in doc["ereignisse_1h"] if e["stufe"] in (key, "alle")][:3]
        z = "%s: %s | 1h: %s" % (titel, "; ".join("%s %s" % (o["ort"], ort_kern(o)) for o in os_) or "keine Kamera freigegeben",
                                 "; ".join("%s %s" % (e["zeit"], e["text"]) for e in evs) or "ruhig")
        out[key] = z if len(z) <= max_n else z[:max_n - 1].rstrip() + "…"
    return out


def okulus_records(doc, now=None):
    """lage.json dict -> [('Z', 'lage-einfahrt', text), ('Z', 'lage-hof', text)] while the file is fresh (<= OKULUS_FRISCH_S), else []"""
    if not isinstance(doc, dict) or (now or time.time()) - float(doc.get("ts") or 0) > OKULUS_FRISCH_S:
        return []
    return [("Z", "lage-" + k, v[:OKULUS_MAX]) for k, v in (doc.get("zeilen_okulus") or {}).items() if isinstance(v, str) and v.strip()]


# ---- the world store ---------------------------------------------------------------------------------------------------------------------
DM_SQL = "INSERT OR REPLACE INTO durable_memory(memory_id,kind,subject,value,source_turn_id,user_id,ts,provenance) VALUES(?,?,?,?,NULL,?,?,?)"
ENT_SQL = ("INSERT INTO ent_entitaet(ent_id,typ,name,parent_id,quelle,erstellt) VALUES(?,?,?,NULL,?,?) "
           "ON CONFLICT(ent_id) DO UPDATE SET name=excluded.name, quelle=excluded.quelle")


def welt_bild(doc):
    return {"text": doc["zeile"], "gesperrt": doc.get("gesperrt"), "kameras_n": doc["kameras_n"], "frisch_n": doc["frisch_n"],
            "cortex_freigegeben": bool((doc.get("cortex") or {}).get("freigegeben")),
            "orte": [{k: o.get(k) for k in ("ort", "stufe", "frisch", "grund", "personen", "fahrzeuge", "tiere", "bewegt", "nacht", "kurz")} for o in doc["orte"]],
            "ereignisse_1h": [{"zeit": e["zeit"], "ort": e["ort"], "text": e["text"]} for e in doc["ereignisse_1h"]], "quelle": "host lage"}


def welt_saetze(doc, st, now):
    """-> ([(key, sql, params)], hash): lage:aktuell when the picture changed or WELT_ALLE_S passed; new events (<= EREIGNIS_MAX per hour,
    animals stay in the line only); each place as an entity every ENT_ALLE_S. `st` is the local write state (what was written when)."""
    bild = welt_bild(doc)
    h = hashlib.sha1(json.dumps({k: v for k, v in bild.items() if k != "text"}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    out = []
    if h != st.get("welt_hash") or now - float(st.get("welt_ts") or 0) >= WELT_ALLE_S:
        out.append(("lage:aktuell", DM_SQL, ["lage:aktuell", "lage", "Lage zuhause (alle freigegebenen Kameras), Stand %s" % uhr(now),
                                             json.dumps(dict(bild, ts=now, iso=iso(now)), ensure_ascii=False), WELT_USER, now, QUELLE]))
    geschrieben = {k: v for k, v in (st.get("welt_ereignisse") or {}).items() if now - float(v) < STUNDE_S}
    st["welt_ereignisse"] = geschrieben
    for e in doc["ereignisse_1h"]:
        if prio(e) > 2:
            continue
        mid = "lage:ereignis:%d:%s" % (int(e["ts"]), e["slug"])
        if mid in geschrieben or len(geschrieben) + sum(1 for k, _, _ in out if k.startswith("lage:ereignis:")) >= EREIGNIS_MAX:
            continue
        out.append((mid, DM_SQL, [mid, "lage_ereignis", "%s %s" % (e["zeit"], e["text"]),
                                  json.dumps({"text": e["text"], "ts": e["ts"], "ort": e["ort"], "stufe": e["stufe"], "art": e["art"], "klasse": e["klasse"], "quelle": "host lage"},
                                             ensure_ascii=False), WELT_USER, e["ts"], QUELLE]))
    ents = st.setdefault("ent_ts", {})
    for o in doc["orte"]:
        if now - float(ents.get(o["slug"]) or 0) >= ENT_ALLE_S:
            out.append(("ort:" + o["slug"], ENT_SQL, ["ort:" + o["slug"], "ort", o["ort"], QUELLE, now]))
    return out, h


def _bridge(url, tok, sql, params, timeout=10):
    req = urllib.request.Request(url, data=json.dumps({"sql": sql, "params": params}).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.load(r)
    if not o.get("ok"):
        raise RuntimeError("bridge refused: %s" % str(o.get("msg") or o.get("etype") or "?")[:80])
    return o


def welt_schreiben(saetze, h, st, now, url=BRIDGE_URL, token_pfad=BRIDGE_TOKEN, bridge=_bridge):
    """execute the sentences through the DB bridge, note each success in `st`. -> {ok, n, fehler?}; never raises, never shows the token"""
    if not saetze:
        return {"ok": True, "n": 0}
    try:
        with open(token_pfad) as f:
            tok = f.read().strip()
    except OSError:
        return {"ok": False, "n": 0, "fehler": "kein Bridge-Token"}
    if not tok:
        return {"ok": False, "n": 0, "fehler": "leerer Bridge-Token"}
    n, fehler = 0, None
    for key, sql, params in saetze:
        try:
            bridge(url, tok, sql, params)
        except Exception as e:                                                                # noqa: BLE001
            fehler = "%s: %s" % (type(e).__name__, wort(getattr(e, "reason", None) or str(e), 80))
            break
        n += 1
        if key == "lage:aktuell":
            st["welt_hash"], st["welt_ts"] = h, now
        elif key.startswith("lage:ereignis:"):
            st.setdefault("welt_ereignisse", {})[key] = now
        elif key.startswith("ort:"):
            st.setdefault("ent_ts", {})[key[4:]] = now
    return {"ok": fehler is None, "n": n, **({"fehler": fehler} if fehler else {})}


# ---- one run -----------------------------------------------------------------------------------------------------------------------------
def schreibe_json(p, d):
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def lauf(now=None, mind_dir=None, vision=None, reg=None, lock=None, welt=True, url=None, token_pfad=None, bridge=_bridge):
    """one picture: read, compare with the previous one, write lage.json + lage_ereignisse.jsonl + the world store. -> the document"""
    now = now or time.time()
    mind_dir, vision = mind_dir or MIND_DIR, vision or VISION
    kams, stufe_fn, cortex_ok, grund = (reg or register)()
    state = lade_json(os.path.join(vision, "kameras_state.json"))
    orte = orte_bauen(state, kams, stufe_fn, now)
    prev = lade_json(os.path.join(mind_dir, "lage.json"))
    st = lade_json(os.path.join(mind_dir, "lage_state.json")) or {}
    pause = bool((state or {}).get("paused"))
    gesp = (lock or gesperrt)()
    eig_pfad = os.path.join(mind_dir, "lage_ereignisse.jsonl")
    neu = uebergaenge(prev, orte, pause, gesp, cortex_ok, now)
    if neu:
        os.makedirs(mind_dir, mode=0o700, exist_ok=True)
        with open(eig_pfad, "a", encoding="utf-8") as fh:
            for e in neu:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        try:
            os.chmod(eig_pfad, 0o600)
        except OSError:
            pass
    eigene = tail_jsonl(eig_pfad)
    evs = ereignisse_stunde(orte, db_ereignisse(os.path.join(vision, "kamerad", "ereignisse.db"), now - STUNDE_S),
                            db_protokoll(os.path.join(vision, "kamerad", "protokoll.db"), now - STUNDE_S), eigene, now)
    doc = {"schema": SCHEMA, "ts": now, "iso": iso(now), "gesperrt": gesp,
           "kopf": {"pausiert": bool(gesp), "hinweis": "PIXY-Kopf und Bildschirm pausieren, solange Andreas's Sitzung gesperrt ist (sichtguard); die Netzkameras laufen weiter"},
           "cortex": {"freigegeben": cortex_ok, "hinweis": "" if cortex_ok else "sensor:cortex nicht freigegeben (Andreas's Klick im Retina-Fenster); der Cortex sähe ohnehin nur den Kopf"},
           "kamerad": {"alter_s": None if not state else round(max(0.0, now - float(state.get("ts_write") or 0)), 1), "paused": pause,
                       "n_gesamt": len((state or {}).get("kameras") or [])},
           "register_grund": grund, "kameras_n": len(orte), "frisch_n": sum(1 for o in orte if o["frisch"]), "blind_n": sum(1 for o in orte if not o["frisch"]),
           "orte": orte, "ereignisse_1h": evs, "alarme_1h": sum(1 for e in evs if e["art"] == "alarm"), "klingel_1h": sum(1 for e in evs if e["art"] == "klingel"),
           "eigene_neu": len(neu), "quelle": QUELLE}
    doc["zeile"] = rendern(doc)
    doc["zeilen_okulus"] = okulus_zeilen(doc)
    if welt:
        saetze, h = welt_saetze(doc, st, now)
        doc["welt"] = welt_schreiben(saetze, h, st, now, url or BRIDGE_URL, token_pfad or BRIDGE_TOKEN, bridge)
    else:
        doc["welt"] = {"ok": None, "n": 0}
    schreibe_json(os.path.join(mind_dir, "lage.json"), doc)
    schreibe_json(os.path.join(mind_dir, "lage_state.json"), st)
    return doc


def status_zahlen(doc, now=None):
    """numbers and booleans only (what a check may print): ages, counts, lengths, flags"""
    if not isinstance(doc, dict):
        return {"vorhanden": False}
    w = doc.get("welt") or {}
    return {"vorhanden": True, "schema_ok": doc.get("schema") == SCHEMA, "alter_s": round((now or time.time()) - float(doc.get("ts") or 0), 1),
            "kameras_n": doc.get("kameras_n"), "frisch_n": doc.get("frisch_n"), "blind_n": doc.get("blind_n"), "ereignisse_1h": len(doc.get("ereignisse_1h") or []),
            "alarme_1h": doc.get("alarme_1h"), "klingel_1h": doc.get("klingel_1h"), "zeile_len": len(doc.get("zeile") or ""),
            "okulus_len": {k: len(v) for k, v in (doc.get("zeilen_okulus") or {}).items()}, "gesperrt": doc.get("gesperrt"),
            "kamerad_paused": (doc.get("kamerad") or {}).get("paused"), "kamerad_alter_s": (doc.get("kamerad") or {}).get("alter_s"),
            "cortex_freigegeben": (doc.get("cortex") or {}).get("freigegeben"), "welt_ok": w.get("ok"), "welt_n": w.get("n"), "welt_fehler": bool(w.get("fehler"))}


def main(argv):
    if "--status" in argv:
        d = lade_json(os.path.join(MIND_DIR, "lage.json"))
        print(json.dumps(status_zahlen(d)))
        return 0 if d else 1
    d = lauf()
    if "--zeige" in argv:
        print(d["zeile"])
        print(json.dumps(d["zeilen_okulus"], ensure_ascii=False))
    else:
        print(json.dumps(status_zahlen(d)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
