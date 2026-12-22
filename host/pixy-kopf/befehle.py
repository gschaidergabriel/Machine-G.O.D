"""befehle.py -- die Befehle des Steuerwegs (Unix-Socket steuer.sock, nur lokal; aus der VM nur ueber den vorhandenen, leasegesicherten Host-Zugang mgd-hostzugang).
Jede Funktion bekommt den Kopfd und das Request-Dict und gibt ein JSON-faehiges Dict zurueck. Nichts hier sendet an Dritte."""
import json
import math
import os
import sqlite3
import subprocess
import time

import firmware as FW
import regler as RG
import uvc

PIXY = os.path.expanduser("~/.local/bin/pixy")
PROFILE_DB = os.path.expanduser("~/.local/share/profile/profile.db")
RICHTUNG_GRAD = 35.0
KIPP_GRAD = 22.0


def pan_rechts_plus(d):
    return d.kal.pan_vz > 0


def tilt_oben_plus(d):
    return d.kal.tilt_vz < 0


def profil_suche(name, limit=8):
    """nur LESEN (profile.db); -> [(id, anzeigename)]"""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % PROFILE_DB, uri=True, timeout=5)
        q = "%" + str(name).strip().replace("%", "") + "%"
        rows = c.execute("SELECT id, COALESCE(NULLIF(display_name,''), clean_name) FROM contact WHERE display_name LIKE ? OR clean_name LIKE ? ORDER BY id LIMIT ?", (q, q, limit)).fetchall()
        c.close()
        return [(r[0], r[1]) for r in rows]
    except Exception:
        return []


def profil_name(pid):
    try:
        c = sqlite3.connect("file:%s?mode=ro" % PROFILE_DB, uri=True, timeout=5)
        r = c.execute("SELECT COALESCE(NULLIF(display_name,''), clean_name) FROM contact WHERE id=?", (int(pid),)).fetchone()
        c.close()
        return r[0] if r else None
    except Exception:
        return None


def faces_jetzt(d):
    """aktuelle Gesichter (letzte Nachricht <= 3 s alt) als Textwerte"""
    m = d.letzte
    out = []
    if not m or time.time() - d.t_msg > 3.0:
        return out
    for f in m.get("faces", []):
        tr = None
        for t in d.tracker.tracks.values():
            if t.box == f["box"] and t.t == m["ts"]:
                tr = t
        if tr is None:
            continue
        g = d.tracker.glatt.get(tr.id, {})
        sp, n = d.tracker.spricht(tr, m["ts"] - 3.0, m["ts"])
        e = {"track": tr.id, "person_id": tr.person_id, "person": d.personen.anzeige(tr.person_id) if tr.person_id else "unerkannt", "score": round(tr.score, 2),
             "abstand_cm": None if g.get("abst") is None else round(g["abst"]), "gier": None if g.get("gier") is None else round(g["gier"]),
             "nick": None if g.get("nick") is None else round(g["nick"]), "spricht": bool(sp > 0.05 and n >= 3), "mundbewegung": round(sp, 3), "box": f["box"]}
        if getattr(d, "wahr", None) is not None:        # Blick (zu mir/weg), Geste (nickt/schuettelt), Ort im Raum, seit wann da
            try:
                e.update(d.wahr.fuer_gesicht(tr.id, tr.person_id, f, g, (d.bew.ist[0] if getattr(d, "bew", None) else None), pan_rechts_plus(d),
                                             m.get("w"), m.get("h"), m.get("f"), m["ts"]))
            except Exception:
                pass
        out.append(e)
    return out


def erkennungsrate(d, fenster=60.0):
    jetzt = time.time()
    v = [x for t, x in d.verlauf_det if jetzt - t <= fenster]
    return None if len(v) < 5 else {"bilder": len(v), "mit_gesicht": sum(v), "anteil": round(sum(v) / len(v), 2), "hz": round(len(v) / fenster, 2)}


def zentrierung(d, fenster=60.0):
    jetzt = time.time()
    v = [(ex, ey) for t, ex, ey in d.fehler if jetzt - t <= fenster]
    if len(v) < 5:
        return None
    ax = sum(abs(a) for a, _ in v) / len(v)
    ay = sum(abs(b) for _, b in v) / len(v)
    drin = sum(1 for a, b in v if abs(a) <= 8 and abs(b) <= 8) / len(v)
    return {"bilder": len(v), "mittel_fehler_pan_grad": round(ax, 1), "mittel_fehler_tilt_grad": round(ay, 1), "anteil_innerhalb_8_grad": round(drin, 2)}


def status(d, req=None):
    pos = d.kopf.lies() if d.kopf else (None, None)
    cpu = time.process_time() - d.cpu_t0[0]
    wall = time.time() - d.cpu_t0[1]
    return {"ok": True, "pan": pos[0], "tilt": pos[1], "regler": d.regler.zustand, "regler_modus": d.regler.modus, "modus": d.firmware_modus,
            "bewegung": d.bew.stand() if getattr(d, "bew", None) else None,
            "kalibriert": d.kal.bekannt, "kal": d.kal.als_dict(), "pan_plus_ist_rechts": pan_rechts_plus(d), "tilt_plus_ist_oben": tilt_oben_plus(d),
            "gesichter": faces_jetzt(d), "bilder": d.msgs, "bilder_alter_s": round(time.time() - d.t_msg, 1) if d.t_msg else None,
            "einlernen": None if not d.einlern else {"n": d.einlern["n"], "rest_s": max(0, round(d.einlern["bis"] - time.time()))},
            "gespraech": (d.gespraech.stand() if getattr(d, "gespraech", None) else None), "geste": d.bew.geste if getattr(d, "bew", None) else None,
            "mgd_pushes": (getattr(d, "zub", None).gesendet if getattr(d, "zub", None) else None), "helfer_stat": (d.letzte or {}).get("stat"), "ms_yunet": (d.letzte or {}).get("ms_yn"), "stimme": d.stimme, "kal_phase": None if not d.kal_lauf else d.kal_lauf["phase"], "meldung": d.status_text, "wahrnehmung": (d.wahr.stand(d.personen.anzeige) if getattr(d, "wahr", None) is not None else None), "erkennungsrate_60s": erkennungsrate(d), "zentrierung_60s": zentrierung(d), "cpu_prozent_kopfd": round(100.0 * cpu / max(wall, 1), 1), "laufzeit_s": round(wall),
            "objekte": objekte_stand(d)}


def objekte_stand(d):
    ob = getattr(d, "objekte", None)
    if ob is None:
        return None
    try:
        return ob.stand(getattr(d, "detektor", None))
    except Exception as e:
        return {"fehler": "%s: %s" % (type(e).__name__, e)}


def geste_starten(d, name):
    """feste oder gelernte Geste ab der jetzigen Lage starten (d.lock muss gehalten sein); die Bewegungsschicht faehrt sie, der Regler pausiert solange"""
    import gesten
    lib = getattr(d, "gesten", None) or gesten.Bibliothek()
    n = gesten.name_norm(name)
    n = gesten.ALIAS.get(n, n)
    schritte = lib.hole(n)
    if schritte is None:
        return {"ok": False, "fehler": "Bewegung '%s' unbekannt" % name, "bekannt": sorted(lib.bekannt())}
    if d.kopf is None or getattr(d, "bew", None) is None:
        return {"ok": False, "fehler": "Kopf nicht da"}
    basis = d.bew.ist
    plan = gesten.absolut(schritte, basis, pan_rechts_plus(d), tilt_oben_plus(d), lambda p, t: (RG.klemme(p, RG.PAN_MIN, RG.PAN_MAX), RG.klemme(t, RG.TILT_MIN, RG.TILT_MAX)))
    d.bew.folge(plan, n)
    d.geste_zuletzt = time.time()
    return {"ok": True, "geste": n, "schritte": len(plan), "ab": basis}


def bewegung_befehl(d, req):
    """bewegung <Name> | lerne NAME: Schritte in Worten | vergiss NAME | liste | stopp  (alles nach Absicht, keine Winkel von aussen)"""
    import gesten
    lib = getattr(d, "gesten", None)
    if lib is None:
        lib = d.gesten = gesten.Bibliothek()
    w = str(req.get("wert", "liste")).strip()
    if w in ("", "liste"):
        return {"ok": True, "laeuft": d.bew.geste if getattr(d, "bew", None) else None, **lib.liste()}
    if w == "lerne":
        try:
            n, schritte = lib.lerne(req.get("name", ""), req.get("koerper", ""))
        except ValueError as e:
            return {"ok": False, "fehler": str(e), "grammatik": "links|rechts|hoch|runter [Grad], warte N, langsam|schnell, Nx, Name einer bekannten Bewegung; Schritte durch Komma oder 'dann' getrennt"}
        return {"ok": True, "gelernt": n, "schritte": len(schritte), "plan": schritte}
    if w == "vergiss":
        return {"ok": lib.vergiss(req.get("name", "")), "vergessen": gesten.name_norm(req.get("name", ""))}
    if w == "stopp":
        d.bew.stopp()
        return {"ok": True}
    return geste_starten(d, w)


def sprich(d, req):
    """laut sprechen (Stimm-Server -> Rechner-Lautsprecher); laeuft OHNE d.lock, weil es Sekunden dauert"""
    g = getattr(d, "gespraech", None)
    if g is None:
        return {"ok": False, "fehler": "Gespraech-Modul nicht gestartet"}
    text = str(req.get("text", "")).strip()
    if not text:
        return {"ok": False, "fehler": "sprich <Text>"}
    with d.lock:
        if getattr(d, "blick", None) is not None:
            d.blick.mg_bis = max(d.blick.mg_bis, time.time() + 10)      # beim Sprechen nicht wegschauen
    return g.s.sprich(text, req.get("modus") or None)


def stimme_befehl(d, req):
    """stimme pruefen | stand | modus <hybrid|human_hq|monster|...>  (Selbstpruefung: hoert und versteht man mich? sonst nachkalibrieren); OHNE d.lock"""
    g = getattr(d, "gespraech", None)
    if g is None:
        return {"ok": False, "fehler": "Gespraech-Modul nicht gestartet"}
    w = str(req.get("wert", "stand"))
    if w == "pruefen":
        r = g.s.pruefe_und_kalibriere()
        if not r.get("ok"):
            return {"ok": False, "fehler": r.get("grund"), "verdict": "nicht pruefbar: %s" % r.get("grund"), "versuche": r.get("versuche"), "lautstaerke": r.get("lautstaerke")}
        b = r["ergebnis"] or {}
        verdict = ("hoerbar und verstaendlich" if b.get("verstanden") else "hoerbar, schlecht verstaendlich") if b.get("gehoert") else "nicht hoerbar"
        return {"ok": True, "verdict": verdict, "gehoert": b.get("gehoert"), "verstanden": b.get("verstanden"), "wer": b.get("wer"), "pegel": b.get("pegel"), "grundpegel": b.get("grundpegel"),
                "lautstaerke": b.get("lautstaerke"), "modus": b.get("modus"), "versuche": r["versuche"], "massnahmen": r["massnahmen"], "verlauf": r["verlauf"], "zeile": g.s.zeile()}
    if w == "modus":
        g.s.setze_modus(str(req.get("modus", "")).strip())
        return {"ok": True, "modus": g.s.stand_.get("modus")}
    return {"ok": True, "zeile": g.s.zeile(), **g.s.stand()}


def hoeren_befehl(d, req):
    """hoeren status | modus <angesprochen|alles|aus> | an | aus | test <Text> [--stumm]  (test: als haette jemand das gesagt -> Geist -> Geste -> Stimme); OHNE d.lock"""
    g = getattr(d, "gespraech", None)
    if g is None:
        return {"ok": False, "fehler": "Gespraech-Modul nicht gestartet"}
    w = str(req.get("wert", "status"))
    if w == "modus":
        try:
            g.h.setze_modus(str(req.get("modus", "")).strip())
        except ValueError as e:
            return {"ok": False, "fehler": str(e)}
        return {"ok": True, "hoeren": g.h.modus}
    if w in ("an", "aus"):
        g.aktiv = (w == "an")
        p = os.path.join(os.path.dirname(d.gesten.pfad), "GESPRAECH_AUS")
        if w == "aus":
            open(p, "w").write("per Befehl")
        elif os.path.exists(p):
            os.remove(p)
        return {"ok": True, "aktiv": g.aktiv}
    if w == "test":
        text = str(req.get("text", "")).strip()
        if not text:
            return {"ok": False, "fehler": "hoeren test <Text>"}
        r = g.antworte(text, str(req.get("sprecher") or "test"), sprechen=not req.get("stumm"), mit_text=True)
        r["ok"] = bool(r.get("antwort_zeichen"))
        return r
    return {"ok": True, **g.stand()}


def schau(d, req):
    ziel = str(req.get("ziel", "")).strip().lower()
    sek = float(req.get("sekunden", 40))
    now = time.time()
    if ziel in ("links", "rechts", "oben", "unten", "mitte"):
        pan, tilt = d.kopf.lies()
        if ziel == "mitte":
            p, t = 0.0, 0.0
        elif ziel in ("links", "rechts"):
            vz = 1.0 if (ziel == "rechts") == pan_rechts_plus(d) else -1.0
            p, t = pan + vz * RICHTUNG_GRAD, tilt
        else:
            vz = 1.0 if (ziel == "oben") == tilt_oben_plus(d) else -1.0
            p, t = pan, tilt + vz * KIPP_GRAD
        d.ziel_person, d.ziel_sprecher = None, False
        d.regler.befehl_halten(p, t, now, sek)
        return {"ok": True, "schaut": ziel, "pan_soll": RG.klemme(p, RG.PAN_MIN, RG.PAN_MAX), "tilt_soll": RG.klemme(t, RG.TILT_MIN, RG.TILT_MAX), "haelt_s": sek}
    if ziel.startswith("zu "):
        was = ziel[3:].strip()
        if was in ("sprecher", "sprechendem", "dem sprecher"):
            d.ziel_person, d.ziel_sprecher = None, True
            d.regler.befehl_folgen()
            return {"ok": True, "schaut_zu": "dem Gesicht mit der meisten Mundbewegung", "hinweis": "keine Richtungsortung aus dem Ton (1 Mikro); es zaehlt nur die Mundbewegung im Bild"}
        pid = d.personen.finde(was)
        if pid is None:
            return {"ok": False, "fehler": "Person '%s' nicht bekannt (siehe: pixy-kopf personen)" % was}
        d.ziel_person, d.ziel_sprecher = pid, False
        d.regler.befehl_folgen()
        d.regler.t_gesehen = now - d.regler.SUCHE_NACH_S        # sofort suchen, falls sie nicht im Bild ist
        return {"ok": True, "schaut_zu": d.personen.anzeige(pid), "person_id": pid}
    if ziel in ("winkel", "pan"):
        p = float(req.get("pan", 0.0))
        t = float(req.get("tilt", 0.0))
        d.ziel_person = None
        d.regler.befehl_halten(p, t, now, sek)
        return {"ok": True, "pan_soll": RG.klemme(p, RG.PAN_MIN, RG.PAN_MAX), "tilt_soll": RG.klemme(t, RG.TILT_MIN, RG.TILT_MAX), "haelt_s": sek}
    return {"ok": False, "fehler": "schau <links|rechts|oben|unten|mitte|zu <person>|winkel PAN TILT>"}


def modus(d, req):
    m = str(req.get("modus", "")).strip().lower()
    node = FW.hidraw_knoten()
    if m == "retina-fuehrt":
        if d.firmware_modus == "privat":
            subprocess.run([PIXY, "an"], timeout=30)
        FW.setze_modus("leerlauf", node)
        d.firmware_modus = "retina-fuehrt"
        d.regler.modus = "folgen"
        d.regler.befehl_folgen()
    elif m == "firmware-folgt":
        if d.firmware_modus == "privat":
            subprocess.run([PIXY, "an"], timeout=30)
        FW.setze_modus("tracking", node)
        d.firmware_modus = "firmware-folgt"
    elif m == "privat":
        subprocess.run([PIXY, "aus"], timeout=30)
        d.firmware_modus = "privat"
    else:
        return {"ok": False, "fehler": "modus <retina-fuehrt|firmware-folgt|privat> (Framing: nicht belegt, siehe Bericht)"}
    time.sleep(0.4)
    return {"ok": True, "modus": d.firmware_modus, "firmware_meldet": FW.lies_modus(node)}


def rauschfilter(d, req):
    w = str(req.get("wert", "")).lower()
    m = {"an": "nc", "nc": "nc", "aus": "original", "original": "original", "live": "live"}.get(w)
    if not m:
        return {"ok": False, "fehler": "rauschfilter <an|aus|live>"}
    node = FW.hidraw_knoten()
    FW.setze_audio(m, node)
    time.sleep(0.3)
    return {"ok": True, "audio": m, "firmware_meldet": FW.lies_audio(node), "hinweis": "UNBELEGT: Befehl wird angenommen, Rueckmeldung bleibt 'live', im Rauschpegel kein messbarer Unterschied"}


def geste(d, req):
    an = str(req.get("wert", "")).lower() in ("an", "1", "ja")
    node = FW.hidraw_knoten()
    FW.setze_geste(an, node)
    time.sleep(0.3)
    return {"ok": True, "geste": an, "firmware_meldet": FW.lies_geste(node), "hinweis": "UNBELEGT: die Rueckmeldung der Firmware aendert sich nicht mit dem Setzen, es kamen in 30 s keine Ereignisse"}


def linse(d, req):
    w = str(req.get("wert", "")).lower()
    z = {"weit": 100, "tele": 150}.get(w)
    if z is None:
        try:
            z = int(w)
        except ValueError:
            return {"ok": False, "fehler": "linse <weit|tele|100..150> (UVC-Zoom 1,0x bis 1,5x)"}
    z = max(100, min(150, z))
    return {"ok": True, "zoom": d.kopf.zoom(z), "hinweis": "UVC-Zoom 100..150; ob dabei die Tele-Linse benutzt wird, ist nicht belegt"}


def personen(d, req=None):
    out = []
    for p in d.personen.alle():
        z = d.personen.c.execute("SELECT profile_id, profil_name, quelle FROM profilzuordnung WHERE person_id=?", (p["id"],)).fetchone()
        sl = d.personen.c.execute("SELECT rself_name, ja, nein, status FROM stimmlink WHERE person_id=?", (p["id"],)).fetchall()
        out.append({"id": p["id"], "bezeichnung": p["name"] or p["label"], "art": p["kind"], "gesichtsvektoren": len(d.personen.vecs(p["id"])), "zuletzt_gesehen_s": None if not p["last_seen"] else round(time.time() - p["last_seen"]),
                    "profil": None if not z else {"id": z[0], "name": z[1], "quelle": z[2]}, "stimmen": [{"rself": s[0], "ja": s[1], "nein": s[2], "status": s[3]} for s in sl]})
    return {"ok": True, "personen": out}


def benennen(d, req):
    pid = d.personen.finde(req.get("person", ""))
    if pid is None:
        return {"ok": False, "fehler": "Person nicht gefunden"}
    name = str(req.get("name", "")).strip()
    prof = req.get("profil_id")
    if prof is not None:
        pn = profil_name(prof)
        if pn is None:
            return {"ok": False, "fehler": "Profil-ID %s nicht in profile.db" % prof}
        d.personen.benenne(pid, name or pn, int(prof), pn, req.get("quelle", "andreas"))
        return {"ok": True, "person_id": pid, "name": name or pn, "profil": {"id": int(prof), "name": pn}}
    if not name:
        return {"ok": False, "fehler": "name oder profil_id angeben"}
    tr = profil_suche(name)
    d.personen.benenne(pid, name)
    return {"ok": True, "person_id": pid, "name": name, "profil_kandidaten": tr, "hinweis": "Profil noch nicht verknuepft: pixy-kopf benennen <person> --profil-id N" if tr else "kein Profil gefunden"}


def einlernen(d, req):
    wer = req.get("person", "andreas")
    pid = d.owner if str(wer).lower() in ("andreas", "owner") else d.personen.finde(wer)
    if pid is None:
        return {"ok": False, "fehler": "Person nicht gefunden"}
    sek = float(req.get("sekunden", 60))
    r = d.starte_einlernen(pid, sek)
    if pid == d.owner and req.get("stimme", True) and getattr(d, "stm", None) is not None:
        import threading
        threading.Thread(target=d.stm.einlernen, args=(sek,), daemon=True, name="stimm-einlernen").start()
        r["stimme"] = "laeuft (nur Abschnitte, bei denen du allein im Bild bist und der Mund sich bewegt)"
    return r


def einlernen_ende(d, req):
    e = d.einlern
    if not e:
        return {"ok": True, "laeuft": False}
    nach = len(d.personen.vecs(e["person"]))
    stm = getattr(d, "stm", None)
    return {"ok": True, "laeuft": time.time() < e["bis"], "bilder": e["n"], "sim_zu_vorhandenen": e["sims"][-40:], "gier": e["yaws"][-40:],
            "vektoren_vorher": e["vorher"], "vektoren_nachher": nach, "stimme": None if stm is None else stm.enrol}


def kal(d, req):
    d.kal.bekannt = False
    d.kal_lauf = None
    return {"ok": True, "hinweis": "Kalibrierung startet, sobald ein Gesicht ruhig im Bild ist"}


def zusammenfuehren(d, req):
    a, b = d.personen.finde(req.get("behalte", "")), d.personen.finde(req.get("weg", ""))
    if a is None or b is None:
        return {"ok": False, "fehler": "Person nicht gefunden"}
    return {"ok": bool(d.personen.zusammenfuehren(a, b))}


def folgen(d, req):
    d.ziel_person, d.ziel_sprecher = None, False
    d.regler.modus = "folgen"
    d.regler.befehl_folgen()
    return {"ok": True}


def stopp(d, req):
    d.regler.modus = "aus"
    return {"ok": True, "hinweis": "Regler aus; `pixy-kopf folgen` schaltet ihn wieder ein"}


def ruhe(d, req):
    d.ziel_person = None
    d.regler.befehl_halten(RG.Regler.RUHE[0], RG.Regler.RUHE[1], time.time(), float(req.get("sekunden", 20)))
    return {"ok": True}


def geraete(d, req):
    """Retina-Geraete 'PIXY Kopf Augen/Ohren' registrieren; mit freigeben=true auch freigeben (Andreas' Wort 15.12.2026)."""
    z = getattr(d, "zub", None)
    if z is None:
        return {"ok": False, "fehler": "Zubringer laeuft nicht"}
    out = {}
    for key in ("augen", "ohren"):
        i, _ = z.t.sicherstellen(key)
        out[key] = i
        if req.get("freigeben") and i:
            z.t.freigeben(key)
    return {"ok": True, "geraete": out, "freigegeben": bool(req.get("freigeben"))}


def firmware(d, req):
    node = FW.hidraw_knoten()
    return {"ok": True, "hidraw": node, "modus_firmware": FW.lies_modus(node), "audio": FW.lies_audio(node), "geste": FW.lies_geste(node), "modus_kopf": d.firmware_modus}


def stimmen(d, req):
    import stimme
    n = stimme.rself_faceprint_saeen(d)
    return {"ok": True, "faceprint_gesaeht": n, "verknuepft": d.stm.verknuepfe_vorhandene(float(req.get("schwelle", 0.55)))}


def babbeln(d, req):
    import threading
    import lernlauf
    if d.babbel_stand and d.babbel_stand.get("laeuft"):
        return {"ok": False, "fehler": "laeuft schon", "stand": d.babbel_stand}
    d.babbel_stand = {}
    threading.Thread(target=lernlauf.babbeln, args=(d, int(req.get("n", 60)), int(req.get("seed", 1)), d.babbel_stand), daemon=True, name="babbeln").start()
    return {"ok": True, "hinweis": "Motor-Babbling laeuft (ca. %d s): Andreas sitzt bitte moeglichst ruhig vor dem Kopf" % int(int(req.get("n", 60)) * 4.4)}


def motorik_befehl(d, req):
    import motorik
    w = str(req.get("wert", "stand"))
    if w == "stand":
        return {"ok": True, "aktiv": None if d.regler.netz is None else "netz", "version": motorik.aktives_netz() and json.load(open(os.path.join(motorik.MDIR, "aktiv.json"))).get("version"),
                "hinweis": "Bewegungsschicht aktiv (regler.glatt): das Netz entscheidet nicht, der Regler gibt die Zielpose und bewegung.py faehrt weich hin" if d.regler.glatt else None,
                "babbeln": d.babbel_stand, "vergleich": d.vergleich_stand,
                "lernen": None if not getattr(d, "lerner", None) else {"beispiele": d.lerner.st.get("beispiele_gesamt"), "seit_letztem_training": d.lerner.st.get("beispiele_gesamt", 0) - d.lerner.st.get("beim_letzten_training", 0),
                                                                          "schatten": None if not d.lerner.shadow else {k: (round(v, 2) if isinstance(v, float) else v) for k, v in d.lerner.shadow.items() if k in ("version", "n", "r_act", "r_kand")},
                                                                          "kpi": d.lerner.kpi_zeile(), "sprecher_treffer": d.lerner.hits}}
    if w == "aus":
        d.regler.netz = None
        motorik.setze_aktiv(0)
        return {"ok": True, "aktiv": "regler"}
    ver = int(str(w).lstrip("v"))
    n = motorik.Netz.laden(os.path.join(motorik.MDIR, "v%03d.json" % ver))
    d.regler.netz = n
    motorik.setze_aktiv(ver)
    return {"ok": True, "aktiv": "netz", "version": ver}


def vergleich_befehl(d, req):
    import threading
    import lernlauf
    import motorik
    if d.vergleich_stand and d.vergleich_stand.get("laeuft"):
        return {"ok": False, "fehler": "laeuft schon", "stand": d.vergleich_stand}
    ver = int(str(req.get("version", 1)).lstrip("v"))
    netz = motorik.Netz.laden(os.path.join(motorik.MDIR, "v%03d.json" % ver))
    d.vergleich_stand = {}
    threading.Thread(target=lernlauf.vergleich, args=(d, int(req.get("n", 12)), netz, d.vergleich_stand), daemon=True, name="vergleich").start()
    return {"ok": True, "hinweis": "A/B-Vergleich laeuft (ca. %d s)" % int(int(req.get("n", 12)) * 2 * 19)}


def suchen(d, req):
    d.ziel_person, d.ziel_sprecher = None, False
    d.regler.befehl_folgen()
    d.regler.t_gesehen = time.time() - d.regler.SUCHE_NACH_S
    return {"ok": True, "hinweis": "Suchlauf beginnt (lokal, dann weit), bis ein Gesicht da ist"}


def absicht_befehl(d, req):
    import absicht
    r = absicht.parse(req.get("text", ""))
    if r is None:
        return {"ok": False, "fehler": "Absicht nicht verstanden", "beispiele": ["schau zu Andreas", "hoer zum Sprecher", "schau nach links", "schau auf die Tasse", "sieh dir das Buch an", "such", "ruh dich aus", "verfolge Person 2"]}
    if r["cmd"] in OHNE_LOCK:
        a = TABELLE[r["cmd"]](d, r)                        # wartet selbst auf Bilder und nimmt das Lock nur kurz
    else:
        with d.lock:
            a = TABELLE[r["cmd"]](d, r)
    a["absicht"] = r
    return a


OBJEKT_BEISPIELE = ["Tasse", "Flasche", "Handy", "Buch", "Tastatur", "Laptop", "Maus", "Stuhl", "Pflanze", "Uhr", "Schere"]


def objekt_befehl(d, req):
    """"schau auf die Tasse": Objektwunsch setzen (60 s wie die Blick-Absichten), Erkenner laden, auf die ersten Bilder warten; der Treffer wird in kopfd.bild_loop
    in Pan/Tilt umgerechnet und gehalten. Antwort ehrlich: ok True mit Ziel, oder ok False mit grund "nicht im Bild" / "kein Bild"."""
    import objekte as OB
    name = str(req.get("name") or "").strip()
    k = req.get("klasse") if req.get("klasse") in OB.COCO else OB.klasse(name)
    if k is None:
        return {"ok": False, "fehler": "kenne das Objekt nicht: %s" % (name or "?"), "beispiele": OBJEKT_BEISPIELE, "klassen": sorted(set(OB.DEUTSCH.values()))}
    ob = getattr(d, "objekte", None)
    if ob is None:
        return {"ok": False, "fehler": "Objektblick nicht geladen"}
    explizit = req.get("sekunden") is not None
    sek = float(req.get("sekunden") or OB.HALTEN_S)
    jetzt = time.time()
    with d.lock:
        d.ziel_person, d.ziel_sprecher, d.ziel_tid_zwang = None, False, None
        d.regler.suche_erlaubt = False
        ob.starte(name or OB.deutsch(k), k, sek, jetzt, halten=explizit)
        b0 = ob.bilder
    try:
        det = d.hole_detektor() if hasattr(d, "hole_detektor") else getattr(d, "detektor", None)
        if det is None:
            raise RuntimeError("kein Erkenner")
        det.laden()
    except Exception as e:
        with d.lock:
            ob.beende("erkenner fehlt")
            d.regler.suche_erlaubt = True
        return {"ok": False, "fehler": "Erkenner nicht ladbar: %s: %s" % (type(e).__name__, str(e)[:160])}
    frist = jetzt + float(req.get("warte_s") or 3.5)
    while True:
        with d.lock:
            tr, n = ob.treffer, ob.bilder - b0
        if tr is not None or n >= 3 or time.time() >= frist:
            break
        ob.ereignis.wait(max(0.05, min(0.5, frist - time.time())))
        ob.ereignis.clear()
    with d.lock:
        tr, n = ob.treffer, ob.bilder - b0
        gesehen = ob.gesehen_namen(3)
        ms = det.ms_letzte
        if tr is not None:
            return {"ok": True, "schaut_auf": tr["name"], "klasse": tr["klasse"], "score": tr["score"], "box": list(tr["box"]), "bild": [tr["w"], tr["h"]],
                    "pan_soll": tr.get("pan"), "tilt_soll": tr.get("tilt"), "ms": ms, "haelt_s": round(sek), "bilder": n, "gesehen": gesehen}
        if n == 0:
            ob.beende("kein Bild")
            d.regler.suche_erlaubt = True
            return {"ok": False, "grund": "kein Bild (der Sichtdienst liefert keine Bilder: laeuft retina-sichtd, ist die PIXY-Kamera im Gesichtsmodus?)", "gesucht": OB.deutsch(k), "klasse": k, "bilder": 0}
        if explizit:
            return {"ok": False, "grund": "nicht im Bild", "gesucht": OB.deutsch(k), "klasse": k, "bilder": n, "gesehen": gesehen, "ms": ms, "sucht_weiter_s": round(ob.rest_s())}
        ob.beende("nicht im Bild")
        d.regler.suche_erlaubt = True
        return {"ok": False, "grund": "nicht im Bild", "gesucht": OB.deutsch(k), "klasse": k, "bilder": n, "gesehen": gesehen, "ms": ms}




def blick_befehl(d, req):
    import blickwille
    b = d.blick
    w = str(req.get("wert", "status"))
    if b is None:
        return {"ok": False, "fehler": "Blickwille nicht geladen"}
    if w in ("an", "aus"):
        b.aktiv = (w == "an")
        p = os.path.join(blickwille.BDIR, "AUS")
        os.makedirs(blickwille.BDIR, mode=0o700, exist_ok=True)
        if w == "aus":
            open(p, "w").write("von Befehl")
        elif os.path.exists(p):
            os.remove(p)
        d.regler.suche_erlaubt = True if w == "aus" else d.regler.suche_erlaubt
        return {"ok": True, "blickwille": "an" if b.aktiv else "aus"}
    return {"ok": True, "aktiv": b.aktiv, "zeile": b.zeile(), "mg_haelt_s": max(0, round(b.mg_bis - time.time())), "gewichte": {k: round(v, 2) for k, v in b.g.q.items()}, "version": b.g.version,
            "blicke": b.blicke_gesamt, "funde": b.funde_gesamt, "ab": b.ab, "kandidat": b.kand is not None, "letzte": [(round(t % 100000), a, g) for t, a, g, z in b.protokoll[-8:]]}


def schirm_befehl(d, req):
    sc = getattr(d, "schirme", None)
    if sc is None:
        return {"ok": False, "fehler": "Schirm-Modul noch nicht gestartet"}
    w = str(req.get("wert", "status"))
    n = req.get("n")
    if w == "hier" and n:
        pan, tilt = d.kopf.lies()
        return {"ok": True, "punkt": sc.setze(int(n), pan, tilt, "einmessen")}
    if w == "setze" and n:
        return {"ok": True, "punkt": sc.setze(int(n), float(req["pan"]), float(req["tilt"]), "einmessen")}
    if w == "loeschen" and n:
        sc.loeschen(int(n))
        return {"ok": True}
    if w == "schau" and n:
        p = sc.punkte.get(str(n))
        if not p:
            return {"ok": False, "fehler": "Schirm %s: Blickpunkt unbekannt (pixy-kopf schirm hier %s)" % (n, n)}
        d.ziel_person, d.ziel_sprecher = None, False
        d.regler.befehl_halten(p["pan"], p["tilt"], time.time(), float(req.get("sekunden", 20)))
        return {"ok": True, "schaut_auf_schirm": int(n)}
    return {"ok": True, "punkte": sc.punkte, "info": sc.info, "ziele": [(a, b, c) for a, b, c, _ in sc.ziele()],
            "anleitung": "Kopf mit `pixy-kopf schau links|rechts|oben|unten` auf den Bildschirm richten, dann `pixy-kopf schirm hier N` (N = 1..4 wie in der Retina)"}


def ruhepunkt(d, req):
    w = str(req.get("wert", "status"))
    p = os.path.join(d.lagen.lage_ordner() if getattr(d, "lagen", None) else os.path.expanduser("~/.local/share/pixy-kopf/blick"), "ruhe.json")
    if w == "hier":
        pan, tilt = d.kopf.lies()
    elif w == "setze":
        pan, tilt = float(req["pan"]), float(req["tilt"])
    else:
        return {"ok": True, "ruhe": RG.Regler.RUHE}
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    json.dump({"pan": pan, "tilt": tilt}, open(p, "w"))
    os.chmod(p, 0o600)
    RG.Regler.RUHE = (pan, tilt)
    return {"ok": True, "ruhe": RG.Regler.RUHE}


def sperre_befehl(d, req):
    sp = getattr(d, "sperre", None)
    if sp is None:
        return {"ok": False, "fehler": "Sperre-Modul noch nicht gestartet"}
    w = str(req.get("wert", "status"))
    if w == "video":                                    # Absicht von Machine God: 'schau Bildschirm/Video' -> ausdruecklich entsperren (nur mit Freigabe)
        ok, t = sp.entsperren("Video auf Schirm ansehen (Absicht von Machine God)", True)
        if ok:
            d.blick.mg_befehl()
        return {"ok": ok, "text": t}
    if w == "entsperren":
        ok, t = sp.entsperren(str(req.get("grund", "Befehl")), True)
        return {"ok": ok, "text": t}
    if w == "sperren":
        return {"ok": sp.sperren("Befehl")}
    return {"ok": True, "freigabe": os.path.exists(sp.freigabe), "notaus": os.path.exists(sp.notaus), "gesperrt": sp.gesperrt(), "pause_bis_s": max(0, round(sp.pause_bis - time.time())), "selbst_entsperrt": sp.t_entsperrt is not None}


def lage_befehl(d, req):
    lg = getattr(d, "lagen", None)
    if lg is None:
        return {"ok": False, "fehler": "Lagen-Modul noch nicht gestartet"}
    w = str(req.get("wert", "status"))
    if w in ("sitzen", "stehen"):
        d.lage_wechseln(w, "per Befehl (Label)", manuell=True)
        return {"ok": True, "lage": lg.aktuell, "hinweis": "gilt 6 h als Beschriftung; falsch beschriftete Referenzen der anderen Lage wurden entfernt"}
    if w == "bereinigen":
        return {"ok": True, "geloescht": lg.bereinigen()}
    refs = {l: len(lg.d["lagen"][l]["refs"]) for l in lg.d["lagen"]}
    return {"ok": True, "lage": lg.aktuell, "seit": time.strftime("%H:%M:%S", time.localtime(lg.d["seit"])), "referenzzellen": refs, "proben": lg.stat,
            "andreas_profil": {l: lg.d["lagen"][l]["andreas"] for l in lg.d["lagen"]}, "letzte_abstaende": list(lg.dlog)[-6:], "meldung": d.lage_meldung and d.lage_meldung[1],
            "uebersprungenes_lernen": d.blick.uebersprungen if d.blick else None}


TABELLE = {"bewegung": bewegung_befehl, "sprich": sprich, "stimme": stimme_befehl, "hoeren": hoeren_befehl, "lage": lage_befehl, "sperre": sperre_befehl, "ruhepunkt": ruhepunkt, "schirm": schirm_befehl, "blick": blick_befehl, "suchen": suchen, "absicht": absicht_befehl, "babbeln": babbeln, "motorik": motorik_befehl, "vergleich": vergleich_befehl, "stimmen": stimmen, "geraete": geraete, "firmware": firmware, "status": status, "schau": schau, "modus": modus, "rauschfilter": rauschfilter, "geste": geste, "linse": linse, "personen": personen, "benennen": benennen,
           "einlernen": einlernen, "einlernen_ende": einlernen_ende, "kal": kal, "zusammenfuehren": zusammenfuehren, "folgen": folgen, "stopp": stopp, "ruhe": ruhe, "objekt": objekt_befehl}
OHNE_LOCK = ("sprich", "stimme", "hoeren", "objekt", "absicht")   # dauern Sekunden (Sprechen, Mithoeren, Geist, Warten auf Bilder): nehmen das Lock selbst nur kurz


def ausfuehren(d, req):
    cmd = req.get("cmd")
    if cmd in ("schau", "absicht", "suchen", "ruhe", "folgen", "modus", "linse", "objekt") and getattr(d, "blick", None) is not None and not req.get("_blick"):
        with d.lock:
            d.blick.mg_befehl()
            d.regler.suche_erlaubt = True                   # Machine Gods Absichten gelten wie bisher (inkl. Suche)
            d.ziel_tid_zwang = None
    f = TABELLE.get(cmd)
    if f is None:
        return {"ok": False, "fehler": "unbekannter Befehl", "befehle": sorted(TABELLE)}
    if cmd in OHNE_LOCK:
        return f(d, req)
    with d.lock:
        return f(d, req)
