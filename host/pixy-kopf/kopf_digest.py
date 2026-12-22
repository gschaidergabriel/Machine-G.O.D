#!/usr/bin/env python3
"""kopf_digest.py -- the PIXY head's daily learning digest for Machine God's mind: text, numbers and names only, never an image or a vector.

Reads the head's own stores read-only (kopf.db: persons, face sightings, voice votes, events, profile links; blick/protokoll.jsonl: gaze
decisions) for the last N hours (default 24) plus a 7-day baseline of the owner's presence, resolves each person's profile in Andreas's
profile store (~/.local/share/profile/profile.db, read-only: the display name of a linked profile, up to 3 candidates for a named person
without a link), and writes
  <out>/kopf_digest.md     the current digest as Markdown (overwritten each run)
  <out>/kopf_digest.jsonl  one line per run: the numbers and a 'kurz' summary (<= 480 chars) that the mind reads in its inner tick
With --verbinden the digest is also connected to the two stores it belongs to (both idempotent, both fail-soft: the digest files are written
first and a store that is missing or refuses is reported in the 'verbunden' key, never raised):
  profile  one interaction per profile-linked person seen in the window (ProfilDB.add_interaction, platform pixy_kopf, source pixy-kopf,
           source_ref kopf_digest:<tag>:<person_id>; a second run confirms instead of duplicating)
  world    Machine God's world model in the VM through the DB bridge (127.0.0.1:8871, bearer token ~/mgd/secret/db.token): the day's digest
           as a durable_memory 'ereignis', every named person seen as a durable_memory 'person' (with the profile id when linked) and as an
           ent_entitaet entity person:kopf:<id> (quelle 'pixy-kopf profil:<contact_id>'); durable_memory is what the guest's retrieval reads.
Plain Python, stdlib only, no model call: the mind runs on the owner's claude quota, so this must cost nothing.

  kopf_digest.py [--stunden 24] [--out ~/mgd/mind] [--data ~/.local/share/pixy-kopf] [--jetzt EPOCH] [--quelle NAME] [--json] [--stdout]
                 [--auto] [--force] [--verbinden] [--profile-db PFAD] [--bridge URL] [--token PFAD]
  --auto   timer mode: nothing in quiet hours (22-07 local), nothing when a digest younger than 20 h exists outside the 21 h slot,
           nothing while <out>/kopf_digest.off exists; --force overrides all three. Exit 0 in every skip case (prints why).
"""
import argparse
import collections
import datetime
import json
import os
import sqlite3
import sys
import time
import urllib.request

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
OUT = os.path.expanduser(os.environ.get("MGD_MIND_DIR") or os.path.join(os.environ.get("MGD_HOME", "~/mgd"), "mind"))
PROFILE_DB = os.environ.get("PROFILE_DB") or os.path.expanduser("~/.local/share/profile/profile.db")   # Andreas's profile store (profildb.py)
PROFILE_SRC = os.environ.get("PROFILE_SRC") or os.path.expanduser("~/profile")                        # where profildb.py lives
BRIDGE_URL = os.environ.get("MGD_DB_BRIDGE") or "http://127.0.0.1:8871/v1/q"                          # host -> VM unified.db
BRIDGE_TOKEN = os.environ.get("MGD_DB_TOKEN_FILE") or os.path.expanduser(os.path.join(os.environ.get("MGD_HOME", "~/mgd"), "secret", "db.token"))
QUIET_FROM, QUIET_TO = 22, 7          # same quiet hours as mgd_mind.py
SLOT_H = 21                           # the evening slot: here a run is always due
STALE_H = 20.0                        # catch-up slot runs only when the last digest is older than this
LUECKE_S = 600.0                      # a gap above this splits two presence sessions
GESPRAECH_FENSTER_S = 300.0           # two people who both speak inside one 5-minute window spoke with each other
MIN_SICHT_S = 60.0                    # one lone sighting counts as a minute
KURZ_MAX = 480
BASELINE_TAGE = 7
KANDIDATEN_MAX = 3                    # profile candidates offered for a named person without a link
WELT_USER = "andreas"                 # user_id of the world rows, like the host's other feeds


# ---- time helpers -----------------------------------------------------------------------------------------------------------------
def lokal(ts):
    return datetime.datetime.fromtimestamp(float(ts))


def hhmm(ts):
    return lokal(ts).strftime("%H:%M")


def utc_z(ts):
    """profile store time format: UTC JJJJ-MM-TTTHH:MM:SSZ"""
    return datetime.datetime.fromtimestamp(float(ts), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def quiet_now(now=None):
    h = (now or datetime.datetime.now()).hour
    return h >= QUIET_FROM or h < QUIET_TO


def sitzungen(zeiten, luecke=LUECKE_S):
    """sorted timestamps -> [(start, ende)] with gaps > luecke splitting sessions"""
    out = []
    for t in sorted(zeiten):
        if out and t - out[-1][1] <= luecke:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [(a, b) for a, b in out]


def minuten(sess, mindest=MIN_SICHT_S):
    return round(sum(max(mindest, b - a) for a, b in sess) / 60.0)


def bereiche(stunden):
    """sorted hour ints -> '08-12, 14-18 Uhr' (end exclusive); '' when empty"""
    if not stunden:
        return ""
    st = sorted(set(int(h) for h in stunden))
    teile, a, vorher = [], st[0], st[0]
    for h in st[1:]:
        if h != vorher + 1:
            teile.append((a, vorher + 1))
            a = h
        vorher = h
    teile.append((a, vorher + 1))
    return ", ".join("%02d-%02d" % p for p in teile) + " Uhr"


# ---- the stores (read-only) -------------------------------------------------------------------------------------------------------
def lade_db(pfad, t0, t1, t_basis):
    """persons (with their profile link) + per-person timestamps (sightings, speech) in [t0, t1] and the owner's timestamps since t_basis;
    empty when the db is missing"""
    personen, sicht, sprache, neu, basis_owner = {}, collections.defaultdict(list), collections.defaultdict(list), set(), []
    if not os.path.exists(pfad):
        return personen, sicht, sprache, neu, basis_owner
    c = sqlite3.connect("file:%s?mode=ro" % pfad, uri=True, timeout=5)
    try:
        for pid, kind, label, name, profile_id, created, last_seen in c.execute("SELECT id, kind, label, name, profile_id, created, last_seen FROM person"):
            personen[pid] = {"id": pid, "art": kind or "", "bezeichnung": (name or label or "Person %d" % pid), "benannt": bool(name),
                             "angelegt": created, "zuletzt": last_seen, "profil_id": int(profile_id) if profile_id else None, "profil_name": None}
        try:
            for pid, profile_id, profil_name in c.execute("SELECT person_id, profile_id, profil_name FROM profilzuordnung"):
                if pid in personen:
                    personen[pid]["profil_id"] = personen[pid]["profil_id"] or (int(profile_id) if profile_id else None)
                    personen[pid]["profil_name"] = profil_name
        except sqlite3.Error:
            pass
        owner = [p for p in personen.values() if p["art"] == "owner"]
        owner_id = owner[0]["id"] if owner else None
        for pid, ts in c.execute("SELECT person_id, ts FROM facevec WHERE ts BETWEEN ? AND ? AND person_id IS NOT NULL", (t0, t1)):
            sicht[pid].append(ts)
        for pid, ts in c.execute("SELECT person_id, ts FROM stimmvote WHERE ts BETWEEN ? AND ? AND person_id IS NOT NULL", (t0, t1)):
            sprache[pid].append(ts)
        for pid, ts, art in c.execute("SELECT person_id, ts, art FROM ereignis WHERE ts BETWEEN ? AND ?", (t0, t1)):
            if art == "neu" and pid is not None:
                neu.add(pid)
            elif art == "stimme" and pid is not None:
                sprache[pid].append(ts)
            elif pid is not None:
                sicht[pid].append(ts)
        if owner_id is not None:
            for (ts,) in c.execute("SELECT ts FROM facevec WHERE person_id=? AND ts BETWEEN ? AND ?", (owner_id, t_basis, t1)):
                basis_owner.append(ts)
            for (ts,) in c.execute("SELECT ts FROM stimmvote WHERE person_id=? AND ts BETWEEN ? AND ?", (owner_id, t_basis, t1)):
                basis_owner.append(ts)
    finally:
        c.close()
    return personen, sicht, sprache, neu, basis_owner


def lade_profile(personen, pfad=PROFILE_DB, max_kandidaten=KANDIDATEN_MAX):
    """read-only look into Andreas's profile store: {person_id: {'profil': {id, name, gefunden} | None, 'kandidaten': [[id, name], ...]}}.
    Linked persons get their profile's display name; named persons without a link (not the owner: he is not one of his own contacts) get
    up to 3 candidates by name. Empty when the store is missing; the link itself stays Andreas's decision (pixy-kopf benennen --profil-id)."""
    out = {}
    if not personen or not os.path.exists(pfad):
        return out
    try:
        c = sqlite3.connect("file:%s?mode=ro" % pfad, uri=True, timeout=5)
    except sqlite3.Error:
        return out
    try:
        for pid, p in personen.items():
            e = {"profil": None, "kandidaten": []}
            if p.get("profil_id"):
                r = c.execute("SELECT id, display_name FROM contact WHERE id=? AND deleted_at IS NULL", (p["profil_id"],)).fetchone()
                e["profil"] = {"id": p["profil_id"], "name": (r[1] if r and r[1] else None) or p.get("profil_name") or "Profil %d" % p["profil_id"],
                               "gefunden": bool(r)}
            elif p["benannt"] and p["art"] != "owner":
                muster = "%" + p["bezeichnung"].strip() + "%"
                e["kandidaten"] = [[int(i), n or "Profil %d" % i] for i, n in c.execute(
                    "SELECT id, display_name FROM contact WHERE deleted_at IS NULL AND (display_name LIKE ? OR clean_name LIKE ?) "
                    "ORDER BY last_seen DESC, id LIMIT ?", (muster, muster, max_kandidaten))]
            out[pid] = e
    except sqlite3.Error:
        pass
    finally:
        c.close()
    return out


def lade_protokoll(pfad, t_min, block=1 << 20):
    """gaze records with t >= t_min, read backwards from the end so a years-long file costs only its tail; corrupt lines are skipped"""
    if not os.path.exists(pfad):
        return []
    out, rest = [], b""
    with open(pfad, "rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        fertig = False
        while pos > 0 and not fertig:
            lesen = min(block, pos)
            pos -= lesen
            f.seek(pos)
            buf = f.read(lesen) + rest
            zeilen = buf.split(b"\n")
            rest = zeilen[0] if pos > 0 else b""
            for z in reversed(zeilen[1:] if pos > 0 else zeilen):
                if not z.strip():
                    continue
                try:
                    r = json.loads(z)
                    t = float(r.get("t"))
                except (ValueError, TypeError, AttributeError):
                    continue
                if t < t_min:
                    fertig = True
                    break
                out.append(r)
    out.reverse()
    return out


# ---- the analysis -----------------------------------------------------------------------------------------------------------------
def blick_statistik(records, t0, t1):
    rec = [r for r in records if t0 <= float(r.get("t", 0)) <= t1]
    grund = collections.Counter(str(r.get("grund") or "?") for r in rec)
    ausloeser = collections.Counter(str(r.get("ausloeser") or "?") for r in rec)
    ziele = collections.Counter()
    dwell = collections.Counter()
    pans, tilts, personen_verfolgt = [], [], collections.Counter()
    for r in rec:
        z = r.get("ziel") if isinstance(r.get("ziel"), dict) else {}
        d = float(r.get("dwell") or 0)
        if "track" in z or "person_id" in z:
            art = "person"
            if z.get("person_id") is not None:
                personen_verfolgt[int(z["person_id"])] += 1
        elif "schirm" in z:
            art = "schirm %s" % z.get("schirm")
        elif str(r.get("grund")) == "Pause":
            art = "pause"
        else:
            art = "position"
        ziele[art] += 1
        dwell[art.split()[0]] += d
        if isinstance(z.get("pan"), (int, float)):
            pans.append(float(z["pan"]))
        if isinstance(z.get("tilt"), (int, float)):
            tilts.append(float(z["tilt"]))
    return {"entscheidungen": len(rec), "grund": dict(grund.most_common()), "ausloeser": dict(ausloeser.most_common(6)),
            "ziele": dict(ziele.most_common()), "dwell_min": {k: round(v / 60.0) for k, v in dwell.items()},
            "pan": [round(min(pans)), round(max(pans))] if pans else None, "tilt": [round(min(tilts)), round(max(tilts))] if tilts else None,
            "personen_verfolgt": dict(personen_verfolgt)}


def gespraeche(sprache, fenster=GESPRAECH_FENSTER_S):
    """[(pid_a, pid_b, n_shared_windows)] for every pair that spoke inside the same 5-minute windows"""
    fenster_je = {pid: set(int(t // fenster) for t in ts) for pid, ts in sprache.items() if ts}
    out = []
    ids = sorted(fenster_je)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            n = len(fenster_je[a] & fenster_je[b])
            if n:
                out.append((a, b, n))
    out.sort(key=lambda x: -x[2])
    return out


def tischstunden(basis_ts, t1, tage=BASELINE_TAGE):
    """hours of the day in which the owner was seen on at least half of the days that saw him at all (7-day baseline)"""
    tage_je_stunde = collections.defaultdict(set)
    tage_gesehen = set()
    for ts in basis_ts:
        d = lokal(ts)
        tage_je_stunde[d.hour].add(d.date())
        tage_gesehen.add(d.date())
    if not tage_gesehen:
        return [], 0
    schwelle = max(1, (len(tage_gesehen) + 1) // 2)
    return sorted(h for h, ds in tage_je_stunde.items() if len(ds) >= schwelle), len(tage_gesehen)


def digest(data=DATA, jetzt=None, stunden=24, quelle="manuell", profile_db=PROFILE_DB):
    jetzt = time.time() if jetzt is None else float(jetzt)
    t1, t0 = jetzt, jetzt - stunden * 3600.0
    t_basis = jetzt - BASELINE_TAGE * 86400.0
    personen, sicht, sprache, neu, basis_owner = lade_db(os.path.join(data, "kopf.db"), t0, t1, t_basis)
    prot = lade_protokoll(os.path.join(data, "blick", "protokoll.jsonl"), t_basis)
    owner = [p for p in personen.values() if p["art"] == "owner"]
    owner_id = owner[0]["id"] if owner else None
    # tracked persons from the gaze protocol count as sightings too (the head looked at them on purpose)
    for r in prot:
        z = r.get("ziel") if isinstance(r.get("ziel"), dict) else {}
        pid = z.get("person_id")
        if pid is None:
            continue
        t = float(r.get("t", 0))
        if t0 <= t <= t1:
            sicht[int(pid)].append(t)
        if int(pid) == owner_id:
            basis_owner.append(t)
    rows = []
    for pid, p in sorted(personen.items()):
        zeiten = sicht.get(pid, []) + sprache.get(pid, [])
        if not zeiten and pid not in neu:
            continue
        sess = sitzungen(zeiten)
        sprach_min = len(set(int(t // 60) for t in sprache.get(pid, [])))
        rows.append({"id": pid, "bezeichnung": p["bezeichnung"], "art": p["art"], "benannt": p["benannt"], "neu": pid in neu,
                     "minuten": minuten(sess) if sess else 0, "sichtungen": len(sicht.get(pid, [])), "sprach_min": sprach_min,
                     "von": hhmm(sess[0][0]) if sess else None, "bis": hhmm(sess[-1][1]) if sess else None,
                     "t_von": round(sess[0][0]) if sess else None, "t_bis": round(sess[-1][1]) if sess else None,
                     "sitzungen": [[hhmm(a), hhmm(b)] for a, b in sess[:6]], "profil": None, "profil_kandidaten": []})
    rows.sort(key=lambda r: (r["art"] != "owner", -r["minuten"]))
    # profiles: Andreas's contacts, read-only
    prof = lade_profile({r["id"]: personen[r["id"]] for r in rows}, profile_db)
    for r in rows:
        e = prof.get(r["id"]) or {}
        r["profil"] = e.get("profil")
        r["profil_kandidaten"] = e.get("kandidaten", [])
    profile = {"verknuepft": [[r["bezeichnung"], r["profil"]["id"], r["profil"]["name"]] for r in rows if r["profil"]],
               "ohne": [r["bezeichnung"] for r in rows if r["benannt"] and r["art"] != "owner" and not r["profil"]],
               "kandidaten": {r["bezeichnung"]: r["profil_kandidaten"] for r in rows if r["profil_kandidaten"]},
               "store": os.path.exists(profile_db)}
    name = {r["id"]: r["bezeichnung"] for r in rows}
    name.update({pid: p["bezeichnung"] for pid, p in personen.items()})
    gesp = [[name.get(a, "Person %d" % a), name.get(b, "Person %d" % b), n] for a, b, n in gespraeche(sprache)]
    stunden_liste, basis_tage = tischstunden(basis_owner, t1)
    blick = blick_statistik(prot, t0, t1)
    unbenannt = [r for r in rows if not r["benannt"] and r["art"] != "owner"]
    d = {"tag": lokal(t1).date().isoformat(), "t": round(t1, 1), "von": lokal(t0).isoformat(timespec="minutes"), "bis": lokal(t1).isoformat(timespec="minutes"),
         "stunden": stunden, "quelle": quelle, "personen": rows, "gespraeche": gesp, "neu": [name.get(p, "Person %d" % p) for p in sorted(neu)],
         "unbenannt": [r["bezeichnung"] for r in unbenannt], "tisch_stunden": stunden_liste, "tisch_basis_tage": basis_tage, "blick": blick,
         "owner": name.get(owner_id) if owner_id is not None else None, "profile": profile}
    d["kurz"] = kurz(d)
    d["md"] = markdown(d)
    return d


def _person_satz(r):
    s = "%s %d min" % (r["bezeichnung"], r["minuten"])
    if r["von"] and r["bis"] and r["von"] != r["bis"]:
        s += " (%s-%s%s)" % (r["von"], r["bis"], ", %d Sitzungen" % len(r["sitzungen"]) if len(r["sitzungen"]) > 1 else "")
    if r["sprach_min"]:
        s += ", sprach %d min" % r["sprach_min"]
    if r["neu"]:
        s += ", NEU"
    return s


def _profil_satz(d):
    """'Profile: A=Profil 12 (Name); ohne Profil: B (2 Kandidaten), C.' or '' when nothing to say"""
    p = d.get("profile") or {}
    teile = []
    if p.get("verknuepft"):
        teile.append(", ".join("%s=Profil %d (%s)" % (b, i, n) for b, i, n in p["verknuepft"][:3]))
    if p.get("ohne"):
        teile.append("ohne Profil: " + ", ".join("%s%s" % (b, " (%d Kandidaten)" % len(p["kandidaten"][b]) if p.get("kandidaten", {}).get(b) else "")
                                                   for b in p["ohne"][:3]))
    return ("Profile: " + "; ".join(teile) + ".") if teile else ""


def kurz(d, n=KURZ_MAX):
    """<= n chars, German, the mind's inner tick reads this: who, how long, who with whom, unnamed, profiles, desk hours, gaze"""
    rows = d["personen"]
    teile = []
    if rows:
        teile.append("; ".join(_person_satz(r) for r in rows[:5]) + (" (+%d weitere)" % (len(rows) - 5) if len(rows) > 5 else "") + ".")
    else:
        teile.append("Niemand gesehen oder gehoert.")
    if d["gespraeche"]:
        teile.append("Gespraeche: " + ", ".join("%s mit %s (%d Fenster)" % (a, b, n) for a, b, n in d["gespraeche"][:3]) + ".")
    if d["unbenannt"]:
        teile.append("Ohne Namen: " + ", ".join(d["unbenannt"][:4]) + " - frag Andreas, wer das ist.")
    ps = _profil_satz(d)
    if ps:
        teile.append(ps)
    if d["tisch_stunden"]:
        teile.append("%s am Tisch meist %s (%d Tage)." % (d["owner"] or "Andreas", bereiche(d["tisch_stunden"]), d["tisch_basis_tage"]))
    b = d["blick"]
    if b["entscheidungen"]:
        g = ", ".join("%s %d" % kv for kv in list(b["grund"].items())[:4])
        teile.append("Blick: %d Entscheidungen (%s); Personen verfolgt %d, Schirme %d, Pause %d min." % (
            b["entscheidungen"], g, b["ziele"].get("person", 0), sum(v for k, v in b["ziele"].items() if k.startswith("schirm")), b["dwell_min"].get("pause", 0)))
    else:
        teile.append("Blick: kein Protokoll im Fenster.")
    s = " ".join(teile)
    if len(s) > n and b["entscheidungen"]:
        teile[-1] = "Blick: %d Entscheidungen." % b["entscheidungen"]   # the gaze detail is the least important part; the md keeps it
        s = " ".join(teile)
    if len(s) > n and len(rows) > 3:
        teile[0] = "; ".join(_person_satz(r) for r in rows[:3]) + " (+%d weitere)." % (len(rows) - 3)   # then fewer persons in full; the md has all
        s = " ".join(teile)
    return s if len(s) <= n else s[:n - 3].rstrip() + "..."


def markdown(d):
    z = ["# Kopf-Digest %s" % d["tag"], "", "Fenster: %s bis %s (%d h), Quelle %s. Nur Text und Zahlen aus kopf.db und blick/protokoll.jsonl; kein Bild, kein Vektor." % (
        d["von"][11:16], d["bis"][11:16], d["stunden"], d["quelle"]), "", "## Wer war da", ""]
    if d["personen"]:
        for r in d["personen"]:
            z.append("- %s%s: %d min, %d Sichtungen, sprach %d min%s%s%s" % (
                r["bezeichnung"], "" if r["benannt"] or r["art"] == "owner" else " (ohne Namen)", r["minuten"], r["sichtungen"], r["sprach_min"],
                ", Sitzungen " + " / ".join("%s-%s" % (a, b) for a, b in r["sitzungen"]) if r["sitzungen"] else "", ", NEU in diesem Fenster" if r["neu"] else "",
                ", Profil %d (%s)" % (r["profil"]["id"], r["profil"]["name"]) if r.get("profil") else ""))
    else:
        z.append("- niemand")
    z += ["", "## Wer sprach mit wem", ""]
    z += ["- %s mit %s: %d gemeinsame 5-Minuten-Fenster" % (a, b, n) for a, b, n in d["gespraeche"]] or ["- kein Gespraech zwischen zwei erkannten Personen"]
    z += ["", "## Neu oder ohne Namen", ""]
    z += ["- neu angelegt: " + (", ".join(d["neu"]) or "niemand"), "- ohne Namen gesehen: " + (", ".join(d["unbenannt"]) or "niemand")]
    p = d.get("profile") or {}
    z += ["", "## Profile (Andreas' Kontakte)", ""]
    if not p.get("store", True):
        z.append("- Profil-Speicher nicht erreichbar")
    z += ["- %s -> Profil %d (%s)" % (b, i, n) for b, i, n in p.get("verknuepft", [])]
    for b in p.get("ohne", []):
        k = p.get("kandidaten", {}).get(b) or []
        z.append("- %s: kein Profil verknuepft%s" % (b, ", Kandidaten: " + ", ".join("%d %s" % (i, n) for i, n in k) + " (pixy-kopf benennen ... --profil-id N)" if k else ""))
    if not p.get("verknuepft") and not p.get("ohne"):
        z.append("- keine benannte Person mit oder ohne Profil im Fenster")
    z += ["", "## %s am Tisch (7-Tage-Muster)" % (d["owner"] or "Andreas"), "",
          "- meist %s, aus %d Tagen mit Sichtung" % (bereiche(d["tisch_stunden"]), d["tisch_basis_tage"]) if d["tisch_stunden"] else "- noch kein Muster (keine Sichtungen in 7 Tagen)"]
    b = d["blick"]
    z += ["", "## Wohin der Kopf schaute", "", "- Entscheidungen: %d" % b["entscheidungen"]]
    if b["entscheidungen"]:
        z.append("- Gruende: " + ", ".join("%s %d" % kv for kv in b["grund"].items()))
        z.append("- Ausloeser: " + ", ".join("%s %d" % kv for kv in b["ausloeser"].items()))
        z.append("- Ziele: " + ", ".join("%s %d" % kv for kv in b["ziele"].items()))
        z.append("- Verweildauer (min): " + ", ".join("%s %d" % kv for kv in b["dwell_min"].items()))
        if b["pan"]:
            z.append("- Pan %d..%d Grad, Tilt %s Grad" % (b["pan"][0], b["pan"][1], "%d..%d" % tuple(b["tilt"]) if b["tilt"] else "?"))
    v = d.get("verbunden")
    if v:
        z += ["", "## Verbunden", ""]
        for k, titel in (("profil", "Profile (profile.db)"), ("welt", "Weltmodell (VM unified.db ueber die DB-Bruecke)")):
            e = v.get(k) or {}
            z.append("- %s: %s" % (titel, ("ok, " if e.get("ok") else "FEHLER, ") + ", ".join("%s %s" % (kk, vv) for kk, vv in e.items() if kk != "ok")))
    z += ["", "## Kurz (fuer den inneren Takt)", "", d["kurz"], ""]
    return "\n".join(z)


# ---- the connections (idempotent, fail-soft) --------------------------------------------------------------------------------------
def _gespraechspartner(d, bezeichnung):
    return sorted(set(b if a == bezeichnung else a for a, b, n in d["gespraeche"] if bezeichnung in (a, b)))


def profil_schreiben(d, pfad=PROFILE_DB, src=PROFILE_SRC):
    """one interaction per profile-linked person seen in the window, through Andreas's own write API (ProfilDB.add_interaction):
    platform pixy_kopf, direction beide, source pixy-kopf, source_ref kopf_digest:<tag>:<person_id> -> a second run confirms (0 new rows).
    Returns {ok, neu, bestaetigt, geaendert, ...} or {ok: False, fehler}. Never raises."""
    rows = [r for r in d["personen"] if r.get("profil") and (r["minuten"] or r["sprach_min"])]
    if not rows:
        return {"ok": True, "geschrieben": 0, "grund": "keine verknuepfte Person im Fenster"}
    if not os.path.exists(pfad):
        return {"ok": False, "fehler": "profile.db fehlt", "geschrieben": 0}
    try:
        if src not in sys.path:
            sys.path.insert(0, src)
        from profildb import ProfilDB  # Andreas's module, lives next to his store
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "fehler": "profildb nicht importierbar: %s" % str(e)[:120], "geschrieben": 0}
    stat = collections.Counter()
    try:
        with ProfilDB(pfad) as db:
            db.begin_run("pixy-kopf", "digest")
            for r in rows:
                partner = _gespraechspartner(d, r["bezeichnung"])
                text = "PIXY-Kopf: am %s %d min am Tisch gesehen (%s-%s, %d Sitzung%s)%s%s" % (
                    d["tag"], r["minuten"], r["von"], r["bis"], len(r["sitzungen"]), "en" if len(r["sitzungen"]) != 1 else "",
                    ", sprach %d min" % r["sprach_min"] if r["sprach_min"] else "", ", Gespraech mit " + ", ".join(partner) if partner else "")
                erg = db.add_interaction(int(r["profil"]["id"]), "pixy_kopf", utc_z(r["t_von"] or d["t"]), "beide", text, "pixy-kopf",
                                         "kopf_digest:%s:%d" % (d["tag"], r["id"]), confidence=0.7, observed_at=utc_z(d["t"]),
                                         extra={"person_id": r["id"], "minuten": r["minuten"], "sichtungen": r["sichtungen"], "sprach_min": r["sprach_min"],
                                                "sitzungen": r["sitzungen"], "gespraeche_mit": partner, "digest": d["tag"]},
                                         inhalt_klasse="normal", quelle_pfad="pc")
                stat[getattr(erg, "status", "ok")] += 1
            db.end_run(vollstaendig=True, extra=dict(stat))
            db.commit()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "fehler": str(e)[:200], "geschrieben": sum(stat.values())}
    return {"ok": True, "geschrieben": sum(stat.values()), **stat}


def _bridge(url, tok, sql, params, timeout=20):
    req = urllib.request.Request(url, data=json.dumps({"sql": sql, "params": params}).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.load(r)
    if not o.get("ok"):
        raise RuntimeError("bridge refused: %s" % str(o.get("msg") or o.get("etype") or o)[:120])
    return o


def welt_saetze(d):
    """[(sql, params)] for Machine God's world model: the day's digest as a durable_memory 'ereignis', every named person seen as a
    durable_memory 'person' (profile id when linked) and as an ent_entitaet entity person:kopf:<id>. Keys are stable -> reruns replace."""
    ts = float(d["t"])
    prof = d.get("profile") or {}
    dm = ("INSERT OR REPLACE INTO durable_memory(memory_id,kind,subject,value,source_turn_id,user_id,ts,provenance) VALUES(?,?,?,?,NULL,?,?,?)")
    saetze = [(dm, ["kopf_digest:%s" % d["tag"], "ereignis", "Kopf-Digest %s: was der PIXY-Kopf in %d h sah" % (d["tag"], int(d["stunden"])),
                    json.dumps({"kurz": d["kurz"], "personen": len(d["personen"]), "gespraeche": d["gespraeche"], "unbenannt": d["unbenannt"],
                                "profile_verknuepft": prof.get("verknuepft", []), "profile_ohne": prof.get("ohne", []), "tisch_stunden": d["tisch_stunden"],
                                "blick_entscheidungen": d["blick"]["entscheidungen"], "quelle": "host kopf_digest"}, ensure_ascii=False),
                    WELT_USER, ts, "host:kopf_digest"])]
    for r in d["personen"]:
        if not (r["benannt"] or r["art"] == "owner") or not (r["minuten"] or r["sprach_min"]):
            continue   # an unnamed auto person has no identity yet: it stays inside the digest text until Andreas names it
        p = r.get("profil")
        ent_id = "person:kopf:%d" % r["id"]
        quelle = "pixy-kopf" + (" profil:%d" % p["id"] if p else "")
        saetze.append(("INSERT INTO ent_entitaet(ent_id,typ,name,parent_id,quelle,erstellt) VALUES(?,?,?,NULL,?,?) "
                       "ON CONFLICT(ent_id) DO UPDATE SET name=excluded.name, quelle=excluded.quelle", [ent_id, "person", r["bezeichnung"], quelle, ts]))
        subject = "%s am %s vom PIXY-Kopf gesehen%s" % (r["bezeichnung"], d["tag"], " (Profil %d %s)" % (p["id"], p["name"]) if p else "")
        value = json.dumps({"text": _person_satz(r), "person_id": r["id"], "rolle": r["art"], "profil_id": p["id"] if p else None,
                            "profil_name": p["name"] if p else None, "minuten": r["minuten"], "sprach_min": r["sprach_min"], "sitzungen": r["sitzungen"],
                            "gespraeche_mit": _gespraechspartner(d, r["bezeichnung"]), "entitaet": ent_id, "quelle": "host kopf_digest"}, ensure_ascii=False)
        saetze.append((dm, ["kopf_digest:%s:person:%d" % (d["tag"], r["id"]), "person", subject, value, WELT_USER, ts, "host:kopf_digest"]))
    return saetze


def welt_schreiben(d, url=BRIDGE_URL, token_pfad=BRIDGE_TOKEN):
    """write welt_saetze(d) through the DB bridge into the VM's unified.db. Returns {ok, zeilen, personen} or {ok: False, fehler, zeilen}. Never raises."""
    try:
        with open(token_pfad) as f:
            tok = f.read().strip()
    except OSError:
        return {"ok": False, "fehler": "kein Bridge-Token", "zeilen": 0}
    if not tok:
        return {"ok": False, "fehler": "leerer Bridge-Token", "zeilen": 0}
    saetze = welt_saetze(d)
    n = 0
    for sql, params in saetze:
        try:
            _bridge(url, tok, sql, params)
            n += 1
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "fehler": str(e)[:200], "zeilen": n}
    return {"ok": True, "zeilen": n, "personen": (len(saetze) - 1) // 2}


def verbinden(d, profile_db=PROFILE_DB, profile_src=PROFILE_SRC, bridge=BRIDGE_URL, token=BRIDGE_TOKEN):
    """profiles + world model; the result lands in d['verbunden'] and the Markdown is rebuilt"""
    d["verbunden"] = {"profil": profil_schreiben(d, profile_db, profile_src), "welt": welt_schreiben(d, bridge, token)}
    d["md"] = markdown(d)
    return d["verbunden"]


# ---- output ----------------------------------------------------------------------------------------------------------------------
def schreibe(out, d):
    os.makedirs(out, exist_ok=True)
    md, js = os.path.join(out, "kopf_digest.md"), os.path.join(out, "kopf_digest.jsonl")
    zeile = {k: v for k, v in d.items() if k != "md"}
    with open(md + ".tmp", "w") as f:
        f.write(d["md"])
    os.replace(md + ".tmp", md)
    with open(js, "a") as f:
        f.write(json.dumps(zeile, ensure_ascii=False) + "\n")
    return md, js


def letzter_lauf(out):
    """epoch of the latest jsonl line, or None"""
    js = os.path.join(out, "kopf_digest.jsonl")
    try:
        with open(js, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 65536))
            zeilen = [z for z in f.read().decode("utf-8", "replace").splitlines() if z.strip()]
        return float(json.loads(zeilen[-1]).get("t")) if zeilen else None
    except (OSError, ValueError, TypeError, IndexError):
        return None


def auto_grund(out, now=None):
    """why --auto skips, or None when a run is due"""
    now = now or datetime.datetime.now()
    if os.path.exists(os.path.join(out, "kopf_digest.off")):
        return "off (kopf_digest.off)"
    if quiet_now(now):
        return "quiet hours %02d-%02d" % (QUIET_FROM, QUIET_TO)
    letzter = letzter_lauf(out)
    if now.hour != SLOT_H and letzter is not None and now.timestamp() - letzter < STALE_H * 3600:
        return "digest from %s is younger than %d h" % (hhmm(letzter), STALE_H)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--stunden", type=float, default=24)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--jetzt", type=float, default=None, help="epoch seconds for 'now' (tests)")
    ap.add_argument("--quelle", default=None, help="label stored in the jsonl line (timer|manuell|cli)")
    ap.add_argument("--json", action="store_true", help="print the digest as JSON (without md)")
    ap.add_argument("--stdout", action="store_true", help="print the Markdown")
    ap.add_argument("--auto", action="store_true", help="timer mode: respect quiet hours, staleness and the off switch")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--verbinden", action="store_true", help="also write the profile interactions and the world-model rows (idempotent)")
    ap.add_argument("--profile-db", default=PROFILE_DB, help="Andreas's profile store (read for names; written only with --verbinden)")
    ap.add_argument("--profile-src", default=PROFILE_SRC, help="directory holding profildb.py")
    ap.add_argument("--bridge", default=BRIDGE_URL, help="DB bridge URL into the VM's unified.db")
    ap.add_argument("--token", default=BRIDGE_TOKEN, help="file with the bridge's bearer token (never printed)")
    a = ap.parse_args(argv)
    out = os.path.expanduser(a.out)
    if a.auto and not a.force:
        grund = auto_grund(out)
        if grund:
            print(json.dumps({"ok": True, "skipped": grund}))
            return 0
    d = digest(os.path.expanduser(a.data), a.jetzt, a.stunden, a.quelle or ("timer" if a.auto else "manuell"), os.path.expanduser(a.profile_db))
    if a.verbinden:
        verbinden(d, os.path.expanduser(a.profile_db), os.path.expanduser(a.profile_src), a.bridge, os.path.expanduser(a.token))
    md, js = schreibe(out, d)
    if a.stdout:
        print(d["md"])
    if a.json:
        print(json.dumps({k: v for k, v in d.items() if k != "md"}, ensure_ascii=False, indent=1))
    if not (a.json or a.stdout):
        print(json.dumps({"ok": True, "md": md, "jsonl": js, "tag": d["tag"], "personen": len(d["personen"]), "kurz_chars": len(d["kurz"]),
                          "profile": {"verknuepft": len(d["profile"]["verknuepft"]), "ohne": len(d["profile"]["ohne"])}, "verbunden": d.get("verbunden")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
