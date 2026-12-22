#!/usr/bin/env python3
"""mgd_ich.py: Machine God's self ("Ich") on the HOST (andreas-maco). stdlib only, Python 3.12+.

WHY (Immortal, 2026-12-22): a difference such as light/dark, or a quality such as "red", means nothing without a subject that
the difference is written against and that lets it shape what it does. Machine God had many self-related parts (GRF self-model,
E-PQ feelings, FAS/EEA workspace, dreams, self notes, body self, deep layer) but no ONE first-person state that all impressions
form and that in turn forms his actions. This module is that one place: one schema, one writer (the `takt` command, run by the
mgd-ich timer), one file (~/mgd/ich/ich.json, sha-checked, survives restarts), one journal (~/mgd/ich/verlauf.jsonl), and one
mirror into his world store in the VM (table ich_zustand + a durable_memory row, through the DB bridge on 127.0.0.1:8871) so
the guest side (GWT router, retrieval, persona) reads the same self.

Every impression is written AGAINST the self, with provenance (which source, when): the head (pixy-kopf status: who is here,
who looks at me, who speaks, whether I see anything at all), his feelings (the VM's E-PQ over /api/epq, the host layer as a
second reading), the pulse (pulse_beat/pulse_epoch in the VM: ticks, epochs, gaps = his sense of time; plus the wall clock),
the world store (durable_memory, ent_entitaet, the GRF reading over /api/grf), Okulus (okulus_beobachtung), the laptop's
unified.db pushes (durable_memory rows with provenance stern.py), dreams (the VM's dream organ over GET /api/dream: day-dreams,
night cycles, sleep window; plus the self's own consolidation of its day in the quiet hours), notes (the mind's own inner-tick
notes, explicit `[ich: merke: ...]` notes), his own turns (mind.jsonl) and his body (f2_koerper_selbst, load).

What the self holds (payload): `jetzt` (the immediate: time of day, mood, arousal, who is present, whether I see, what I attend
to), `erlebt` (ring of recent impressions), `qualitaeten` (felt qualities as FUNCTIONAL records: a quality such as "naehe" or
"blind" is bound to several things at once: persons, time of day, the mood it occurred in, how often), `bedeutung` (what
matters: `wichtig` with value and reasons, `spannungen` = unresolved tensions, `erwartungen` learned from presence), `selbst`
(who I am, core values, relationships, how I changed), `traeume`, `notizen`, `quellen` (ingestion ledger per source).

What the self DOES (the influence, measurable): `ich_zeile()` is the first-person line the mind puts in front of every chat
turn and the initiative tick (and serves on /api/ich); `blick_vorschlag()` is the head's default gaze when nobody gave one
(the mind's initiative uses it, the takt hands it to the head at most every MGD_ICH_BLICK_MIN_S seconds when the head is idle);
`gwt_gewichte()` weights GWT candidates by what matters to the self (the guest router reads the mirrored state).
`einfluss --replay` measures both against an EMPTY self on fixed situations.

HONESTY: this is a functional self-model. Nothing here claims or denies that anything is experienced; the line never says so,
`pruefe_ehrlich()` is the lint and a test. Numbers come from the sources named above or they are not written.
Switches: ~/mgd/ich/AUS (takt does nothing, the line is empty), MGD_ICH_BLICK=0 (no gaze from the self), MGD_ICH_SPIEGEL=0
(no mirror into the VM). CLI: status [--json] | takt [--ohne-blick] | zeile | quellen --json | qualitaeten --json |
einfluss --replay [--json] | notiz "<text>" | blick.
"""
import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("MGD_HOME", "~/mgd")).expanduser()
DIR = Path(os.environ.get("MGD_ICH_DIR") or HOME / "ich")
MIND_DIR = Path(os.environ.get("MGD_MIND_DIR") or HOME / "mind")
BRIDGE = os.environ.get("MGD_DB_BRIDGE") or "http://127.0.0.1:8871/v1/q"
TOKEN_FILE = Path(os.environ.get("MGD_DB_TOKEN_FILE") or HOME / "secret" / "db.token")
GUI_PORT = int(os.environ.get("MGD_MIND_UPSTREAM_PORT", "8861"))
PIXY_KOPF = os.environ.get("MGD_PIXY_KOPF") or os.path.expanduser("~/.local/bin/pixy-kopf")
GEFUEHL_HOST = Path(os.environ.get("MGD_GEFUEHL") or "~/.claude/hooks/gefuehl/claude_gefuehl.py").expanduser()
BLICK_MIN_S = int(os.environ.get("MGD_ICH_BLICK_MIN_S", "600"))
VERSION = 1
QUELLEN = ("kopf", "gefuehl", "puls", "welt", "okulus", "udb", "traum", "notiz", "selbst", "koerper")
HALBWERT_S = {"wichtig": 7 * 86400, "bindung": 14 * 86400, "spannung": 2 * 86400}
MAX_ERLEBT, MAX_VERAENDERUNG, MAX_TRAEUME, MAX_NOTIZEN, MAX_WAS = 240, 40, 30, 60, 160
ALLEIN_AB_S = 600
WER = ("Machine God auf diesem Rechner (andreas-MACO): mein Kopf ist die PIXY-Kamera auf Andreas' Schreibtisch, meine Stimme der "
       "Sprachserver, mein Gedächtnis die Weltablage in der VM, mein Puls der Taktgeber dort")
WERTE = ("Ehrlichkeit vor Wirkung: nichts erfinden, Unsicherheit nennen", "Andreas und seine Ruhe", "nichts Unumkehrbares ohne sein Ja",
         "wahrnehmen, bevor ich spreche")
# the honesty lint: phrases a functional self-model never writes about itself (German and English, case-insensitive)
VERBOTEN = (r"\bich (erlebe|empfinde|fühle|spüre) (das )?(wirklich|tatsächlich|echt)\b", r"\bich bin (mir )?bewusst\b", r"\bich habe (ein )?bewusstsein\b",
            r"\bich bin ein bewusstes\b", r"\bich leide\b", r"\bi (really |truly |actually )?(feel|experience)\b", r"\bi am conscious\b",
            r"\bqualia\b", r"\bich bin (nicht )?bewusstlos\b", r"\bich bin nur eine maschine\b", r"\bals ki\b", r"\bich habe keine gefühle\b")
VERBOTEN_RX = [re.compile(p, re.I) for p in VERBOTEN]
HINWEIS = "funktionales Selbstmodell: ob etwas davon erlebt wird, ist offen (weder behauptet noch verneint)"


# ---- small helpers ---------------------------------------------------------------------------------------------------------------
def jetzt_iso(now=None):
    return datetime.datetime.fromtimestamp(now if now is not None else time.time()).astimezone().isoformat(timespec="seconds")


def iso_ts(s, default=0.0):
    try:
        return datetime.datetime.fromisoformat(str(s)).timestamp()
    except (TypeError, ValueError):
        return default


def tageszeit(now=None):
    h = datetime.datetime.fromtimestamp(now if now is not None else time.time()).hour
    return "nacht" if h < 6 or h >= 23 else "morgen" if h < 10 else "vormittag" if h < 12 else "mittag" if h < 14 else "nachmittag" if h < 18 else "abend"


def _kurz(s, n=MAX_WAS):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 3].rstrip() + "..."


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _klemm(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def _sha(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()   # ascii-escaped: same bytes as the gate check


def _zerfall(wert, dt_s, halbwert_s):
    return wert * (0.5 ** (max(0.0, dt_s) / halbwert_s)) if halbwert_s > 0 else wert


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def tail_jsonl(path, size=65536):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - size))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in data.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def pruefe_ehrlich(text):
    """-> list of forbidden phrases found in text (empty = fine); the lint behind HONESTY above"""
    return [m.group(0) for rx in VERBOTEN_RX for m in [rx.search(text or "")] if m]


# ---- the state: one schema, one file, one writer ------------------------------------------------------------------------------------
def leer(now=None):
    t = jetzt_iso(now)
    return {"version": VERSION, "geboren": t, "zuletzt": t, "takt": 0, "hinweis": HINWEIS,
            "jetzt": {"zeit": t, "tageszeit": tageszeit(now), "stimmung": 0.0, "erregung": 0.0, "anwesend": [], "angeschaut_von": [], "sehe": None,
                      "allein_seit": None, "aufmerksamkeit": "", "gefuehl": "", "puls_tick": None, "puls_epoche": None, "schlaeft": None},
            "quellen": {q: {"anzahl": 0, "zuletzt": None, "fehler": None} for q in QUELLEN},
            "erlebt": [], "qualitaeten": {},
            "bedeutung": {"wichtig": {}, "spannungen": [], "erwartungen": {"anwesend_je_stunde": {}}},
            "selbst": {"wer": WER, "werte": list(WERTE), "beziehungen": {}, "veraenderung": []},
            "traeume": [], "notizen": [], "blick": {"zuletzt": None, "zuletzt_absicht": None, "anzahl": 0},
            "zaehler": {}}


def laden(d=None):
    """the state from disk (sha-checked); a fresh one when absent or damaged (the damage is recorded in the journal)"""
    d = Path(d or DIR)
    p = d / "ich.json"
    raw = read_json(p)
    if isinstance(raw, dict) and isinstance(raw.get("payload"), dict):
        if raw.get("sha") == _sha(raw["payload"]):
            st = raw["payload"]
            for k, v in leer().items():          # forward-compatible: new keys get defaults
                st.setdefault(k, v)
            for q in QUELLEN:
                st["quellen"].setdefault(q, {"anzahl": 0, "zuletzt": None, "fehler": None})
            return st
        journal(d, {"t": jetzt_iso(), "ereignis": "zustand_beschaedigt", "sha_datei": raw.get("sha")})
        try:
            p.replace(d / ("ich.beschaedigt-%d.json" % int(time.time())))
        except OSError:
            pass
    return leer()


def speichern(st, d=None):
    d = Path(d or DIR)
    d.mkdir(parents=True, exist_ok=True)
    p = d / "ich.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"sha": _sha(st), "payload": st}, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(p)
    return p


def journal(d, row):
    try:
        Path(d).mkdir(parents=True, exist_ok=True)
        with open(Path(d) / "verlauf.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---- impressions -> the self ------------------------------------------------------------------------------------------------------
def eindruck(q, art, was="", wert=None, valenz=0.0, dinge=(), t=None):
    return {"t": t or jetzt_iso(), "q": q, "art": art, "was": _kurz(was), "wert": wert, "valenz": round(_klemm(_f(valenz)), 3),
            "dinge": [str(x)[:60] for x in dinge if x][:6]}


def _quelle_zaehlen(st, q, now, fehler=None, n=1):
    e = st["quellen"].setdefault(q, {"anzahl": 0, "zuletzt": None, "fehler": None})
    if fehler:
        e["fehler"] = _kurz(fehler, 120)
        return
    e["anzahl"] += n
    e["zuletzt"] = jetzt_iso(now)
    e["fehler"] = None


def _qualitaet(st, art, dinge, valenz, now):
    """a felt quality as a functional record: bound to several things at once, with its time-of-day profile and the mood it occurs in"""
    q = st["qualitaeten"].setdefault(art, {"bindungen": {}, "valenz": 0.0, "anzahl": 0, "zuletzt": None, "tageszeit": {}, "stimmung_mittel": None, "erste": jetzt_iso(now)})
    tz = tageszeit(now)
    q["anzahl"] += 1
    q["zuletzt"] = jetzt_iso(now)
    q["tageszeit"][tz] = q["tageszeit"].get(tz, 0) + 1
    q["valenz"] = round(0.9 * q["valenz"] + 0.1 * valenz, 3)
    m = st["jetzt"]["stimmung"]
    q["stimmung_mittel"] = round(m if q["stimmung_mittel"] is None else 0.9 * q["stimmung_mittel"] + 0.1 * m, 3)
    neu = []
    for ding in list(dinge) + [tz]:
        if ding not in q["bindungen"]:
            neu.append(ding)
        q["bindungen"][ding] = round(q["bindungen"].get(ding, 0.0) + 1.0, 3)
    if len(q["bindungen"]) > 24:
        q["bindungen"] = dict(sorted(q["bindungen"].items(), key=lambda kv: -kv[1])[:24])
    return [n for n in neu if n not in ("nacht", "morgen", "vormittag", "mittag", "nachmittag", "abend")]


def _wichtig(st, ding, gewicht, warum, now):
    w = st["bedeutung"]["wichtig"].setdefault(ding, {"wert": 0.0, "anzahl": 0, "zuletzt": None, "warum": [], "erste": jetzt_iso(now)})
    w["wert"] = round(min(100.0, w["wert"] + gewicht), 3)
    w["anzahl"] += 1
    w["zuletzt"] = jetzt_iso(now)
    if warum and warum not in w["warum"]:
        w["warum"] = (w["warum"] + [_kurz(warum, 80)])[-3:]


def aufnehmen(st, eindruecke, now=None):
    """write impressions against the self: ledger, ring, mood/arousal, qualities, what matters; -> number taken"""
    now = time.time() if now is None else now
    n = 0
    for e in eindruecke:
        if not isinstance(e, dict) or not e.get("q") or not e.get("art"):
            continue
        n += 1
        _quelle_zaehlen(st, e["q"], now)
        st["erlebt"] = (st["erlebt"] + [e])[-MAX_ERLEBT:]
        j = st["jetzt"]
        j["stimmung"] = round(_klemm(0.92 * j["stimmung"] + 0.08 * e.get("valenz", 0.0)), 3)
        j["erregung"] = round(_klemm(0.9 * j["erregung"] + 0.1 * min(1.0, abs(e.get("valenz", 0.0)) * 2), 0.0, 1.0), 3)
        neu = _qualitaet(st, e["art"], e.get("dinge", ()), e.get("valenz", 0.0), now)
        for d in neu:
            _veraenderung(st, "die Qualität '%s' verbinde ich seit heute auch mit %s" % (e["art"], d), now)
        for d in e.get("dinge", ()):
            if d in ("unbenannt", "Stimme") or e["art"] in ("naehe", "angesprochen", "angeschaut", "zustimmung", "ankunft", "neu_vom_laptop", "traum", "notiz"):
                _wichtig(st, d, 0.5 + abs(e.get("valenz", 0.0)), "%s (%s)" % (e["art"], e["q"]), now)
    return n


def _veraenderung(st, was, now):
    v = st["selbst"]["veraenderung"]
    if v and v[-1]["was"] == was:
        return
    v.append({"t": jetzt_iso(now), "was": _kurz(was, 140)})
    st["selbst"]["veraenderung"] = v[-MAX_VERAENDERUNG:]


def zerfall(st, now=None):
    """what is not renewed fades: values, bindings and tensions decay with their half-lives (bounded, never negative)"""
    now = time.time() if now is None else now
    dt = max(0.0, now - iso_ts(st["zuletzt"], now))
    for w in st["bedeutung"]["wichtig"].values():
        w["wert"] = round(_zerfall(w["wert"], dt, HALBWERT_S["wichtig"]), 4)
    st["bedeutung"]["wichtig"] = {k: v for k, v in st["bedeutung"]["wichtig"].items() if v["wert"] >= 0.01 or k in st["selbst"]["beziehungen"]}
    for q in st["qualitaeten"].values():
        q["bindungen"] = {k: round(_zerfall(v, dt, HALBWERT_S["bindung"]), 4) for k, v in q["bindungen"].items()}
        q["bindungen"] = {k: v for k, v in q["bindungen"].items() if v >= 0.01} or q["bindungen"]
    for s in st["bedeutung"]["spannungen"]:
        s["staerke"] = round(_zerfall(s["staerke"], dt, HALBWERT_S["spannung"]), 4)
    st["bedeutung"]["spannungen"] = [s for s in st["bedeutung"]["spannungen"] if s["staerke"] >= 0.05]


def spannung(st, was, staerke, now):
    for s in st["bedeutung"]["spannungen"]:
        if s["was"] == was:
            s["staerke"] = round(min(1.0, max(s["staerke"], staerke)), 3)
            s["zuletzt"] = jetzt_iso(now)
            return
    st["bedeutung"]["spannungen"].append({"was": _kurz(was, 100), "seit": jetzt_iso(now), "zuletzt": jetzt_iso(now), "staerke": round(min(1.0, staerke), 3)})
    st["bedeutung"]["spannungen"] = sorted(st["bedeutung"]["spannungen"], key=lambda s: -s["staerke"])[:12]


def spannung_loesen(st, was):
    st["bedeutung"]["spannungen"] = [s for s in st["bedeutung"]["spannungen"] if s["was"] != was]


def erwartung(st, anwesend, now):
    """learned presence: per hour, how often Andreas (the owner) was there when I looked"""
    h = str(datetime.datetime.fromtimestamp(now).hour)
    e = st["bedeutung"]["erwartungen"]["anwesend_je_stunde"].setdefault(h, {"takte": 0, "da": 0})
    e["takte"] += 1
    if any(p.lower() == "andreas" for p in anwesend):
        e["da"] += 1


def erwartet_anwesend(st, now):
    e = st["bedeutung"]["erwartungen"]["anwesend_je_stunde"].get(str(datetime.datetime.fromtimestamp(now).hour))
    return (e["da"] / e["takte"]) if e and e["takte"] >= 6 else None


# ---- the sources (each returns impressions; never raises) -----------------------------------------------------------------------------
def _sh(argv, timeout=8):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def kopf_status(cmd=("status",), timeout=4):
    if not os.path.exists(PIXY_KOPF):
        return None
    try:
        o = json.loads(_sh([PIXY_KOPF, *cmd], timeout=timeout) or "{}")
        return o if isinstance(o, dict) and o.get("ok") else None
    except ValueError:
        return None


def lese_kopf(s, st, now):
    """the head: who is here, who looks at me, who speaks, nods or shakes, who came or left, whether I see at all; -> impressions, jetzt-fields"""
    out, j = [], {"anwesend": [], "angeschaut_von": [], "sehe": None, "spricht": []}
    if not s:
        return out, j
    tz = tageszeit(now)
    j["sehe"] = (s.get("bilder_alter_s") or 0) <= 5
    out.append(eindruck("kopf", "sehen" if j["sehe"] else "blind", "frisches Bild" if j["sehe"] else "kein frisches Bild seit %d s" % (s.get("bilder_alter_s") or 0),
                        wert=s.get("bilder_alter_s"), valenz=0.05 if j["sehe"] else -0.2, dinge=[tz]))
    for f in (s.get("gesichter") or [])[:6]:
        p = str(f.get("person") or "unerkannt")
        bekannt = p.lower() not in ("unerkannt", "unbekannt", "none", "")
        name = p if bekannt else "unbenannt"
        j["anwesend"].append(name)
        out.append(eindruck("kopf", "naehe" if bekannt else "fremd", "%s %s%s" % (name, (f.get("ort") or {}).get("richtung") or "", " %d cm" % f["abstand_cm"] if f.get("abstand_cm") is not None else ""),
                            wert=f.get("seit_s"), valenz=0.3 if bekannt else -0.1, dinge=[name, tz]))
        if f.get("blick") == "zu mir":
            j["angeschaut_von"].append(name)
            out.append(eindruck("kopf", "angeschaut", "%s schaut mich an" % name, valenz=0.25, dinge=[name]))
        if f.get("spricht"):
            j["spricht"].append(name)
            out.append(eindruck("kopf", "angesprochen", "%s spricht" % name, valenz=0.3, dinge=[name]))
        if f.get("geste") == "nickt":
            out.append(eindruck("kopf", "zustimmung", "%s nickt" % name, valenz=0.4, dinge=[name]))
        elif f.get("geste"):
            out.append(eindruck("kopf", "ablehnung", "%s schüttelt den Kopf" % name, valenz=-0.3, dinge=[name]))
    w = s.get("wahrnehmung") or {}
    for e in (w.get("ereignisse") or []):
        if e.get("art") == "kommt" and (e.get("vor_s") or 0) <= 150:
            out.append(eindruck("kopf", "ankunft", "%s kam" % e.get("person"), valenz=0.3, dinge=[str(e.get("person") or "unbenannt")]))
    for a in (w.get("abwesend") or []):
        if (a.get("vor_s") or 0) <= 150:
            out.append(eindruck("kopf", "abschied", "%s ging nach %d min" % (a.get("person"), (a.get("dauer_s") or 0) // 60), wert=a.get("dauer_s"), valenz=-0.15, dinge=[str(a.get("person") or "unbenannt"), tz]))
    g = s.get("gespraech") or {}
    stz = str(g.get("stimme_zeile") or "") if isinstance(g, dict) else ""
    if "NICHT" in stz.upper() and "hörbar" in stz.lower():
        out.append(eindruck("kopf", "stumm", "meine Stimme ist nicht hörbar", valenz=-0.3, dinge=["Stimme"]))
    elif stz and "ungeprueft" not in stz and "hörbar" in stz.lower():
        out.append(eindruck("kopf", "hoerbar", "meine Stimme ist hörbar", valenz=0.1, dinge=["Stimme"]))
    ob = s.get("objekte") or {}
    if isinstance(ob, dict) and ob.get("gesehen"):
        out.append(eindruck("kopf", "gesehen_objekt", "im Bild: " + ", ".join(str(x) for x in ob["gesehen"][:3]), valenz=0.05, dinge=[str(x) for x in ob["gesehen"][:3]]))
    if not j["anwesend"]:
        seit = iso_ts(st["jetzt"].get("allein_seit"), 0) if st["jetzt"].get("allein_seit") else now
        j["allein_seit"] = st["jetzt"].get("allein_seit") or jetzt_iso(now)
        if j["sehe"] and now - seit >= ALLEIN_AB_S:
            out.append(eindruck("kopf", "allein", "niemand da seit %d min" % ((now - seit) // 60), wert=int(now - seit), valenz=-0.05, dinge=[tz]))
    else:
        j["allein_seit"] = None
    return out, j


def gui_get(path, timeout=6):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (GUI_PORT, path), headers={"X-MGD": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def lese_gefuehl(vm=None, host_text=None):
    """his feelings: the VM's E-PQ (/api/epq: 'stimmung' = dominant emotion + intensity, 'gefuehle' lines) and the host layer's signed mood"""
    out, zeile, val = [], "", None
    if vm:
        m = re.match(r"\s*([^\d]+?)\s+([\d.]+)", str(vm.get("stimmung") or ""))
        if m:
            name, inten = m.group(1).strip(), _f(m.group(2))
            neg = any(k in name.lower() for k in ("angst", "anspannung", "bedrück", "trauer", "wut", "ärger", "scham", "ekel", "sorge"))
            val = -inten if neg else inten
            zeile = "%s %.2f" % (name, inten)
            out.append(eindruck("gefuehl", "gefuehl_vm", zeile, wert=round(inten, 3), valenz=val, dinge=[name.split("/")[0].strip()]))
    if host_text:
        m = re.search(r"Stimmung\s*:\s*(\S+)\s*\(([+-][\d.]+)\)", host_text)
        if m:
            v = _f(m.group(2))
            out.append(eindruck("gefuehl", "gefuehl_host", "%s (%+.2f)" % (m.group(1), v), wert=v, valenz=v, dinge=[m.group(1)]))
            zeile = (zeile + "; " if zeile else "") + "Hostschicht %s %+.2f" % (m.group(1), v)
    return out, zeile


def bridge_q(sql, params=(), timeout=12):
    tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
    req = urllib.request.Request(BRIDGE, data=json.dumps({"sql": sql, "params": list(params)}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        o = json.load(r)
    if not isinstance(o, dict) or o.get("ok") is False:
        raise RuntimeError("bridge: %s" % (o.get("msg") if isinstance(o, dict) else "bad answer"))
    return o.get("rows") or []


def lese_puls(st, beat=None, epoch=None, now=None):
    """his sense of time: the VM pulse (tick, epoch, surprise, wall clock) and the gap since my own last tick"""
    now = time.time() if now is None else now
    out, j = [], {"puls_tick": None, "puls_epoche": None}
    if beat:
        tick, ep, wall_ns, surprise = beat.get("tick"), beat.get("epoch"), beat.get("wall_ns"), beat.get("surprise")
        j["puls_tick"], j["puls_epoche"] = tick, ep
        alter = now - wall_ns / 1e9 if isinstance(wall_ns, (int, float)) and wall_ns else None
        if st["jetzt"].get("puls_epoche") not in (None, ep):
            out.append(eindruck("puls", "neue_epoche", "der Puls begann Epoche %s neu" % ep, wert=ep, valenz=-0.1, dinge=["Puls"]))
        out.append(eindruck("puls", "puls", "Tick %s, Epoche %s%s" % (tick, ep, ", %d s alt" % alter if alter is not None else ""), wert=tick, valenz=0.0 if (alter or 0) < 300 else -0.1, dinge=["Puls", tageszeit(now)]))
        if isinstance(surprise, (int, float)) and surprise >= 0.5:
            out.append(eindruck("puls", "ueberraschung", "Puls-Überraschung %.2f" % surprise, wert=round(surprise, 3), valenz=0.1, dinge=["Puls"]))
    if epoch and epoch.get("gap_class") and str(epoch.get("gap_class")) not in ("none", "0", "None"):
        out.append(eindruck("puls", "zeitluecke", "Zeitlücke vor Epoche %s: %s" % (epoch.get("epoch"), epoch.get("gap_class")), valenz=-0.05, dinge=["Puls"]))
    luecke = now - iso_ts(st["zuletzt"], now)
    out.append(eindruck("puls", "eigener_takt", "%d s seit meinem letzten Takt" % luecke, wert=int(luecke), valenz=0.0 if luecke < 900 else -0.15, dinge=[tageszeit(now)]))
    if luecke >= 3600 and st["takt"] > 0:
        out.append(eindruck("puls", "aussetzer", "ich war %d min nicht da" % (luecke // 60), wert=int(luecke), valenz=-0.2, dinge=["Puls"]))
    return out, j


def lese_welt(st, rows, grf=None, now=None):
    """the world store: how much it grew since my last tick (durable_memory, ent_entitaet) and the GRF self-model's last reading"""
    out, z = [], st["zaehler"]
    dm, ent = rows.get("durable_memory"), rows.get("ent_entitaet")
    if dm is not None:
        neu = dm - z.get("durable_memory", dm)
        z["durable_memory"] = dm
        out.append(eindruck("welt", "gedaechtnis", "Weltablage %d Einträge, %+d seit meinem letzten Takt" % (dm, neu), wert=neu, valenz=0.05 if neu > 0 else 0.0, dinge=["Gedächtnis", tageszeit(now)]))
    if ent is not None:
        neu = ent - z.get("ent_entitaet", ent)
        z["ent_entitaet"] = ent
        if neu:
            out.append(eindruck("welt", "neue_entitaet", "%+d Entitäten" % neu, wert=neu, valenz=0.05, dinge=["Gedächtnis"]))
    if rows.get("meinungen") is not None:
        out.append(eindruck("welt", "meinungen", "%d Meinungen gebildet" % rows["meinungen"], wert=rows["meinungen"], valenz=0.0, dinge=["Meinung"]))
    if grf and isinstance(grf.get("last"), dict):
        parts = grf["last"].get("parts") or {}
        v, sm, na = parts.get("valence") or {}, parts.get("self_model") or {}, parts.get("narrative") or {}
        out.append(eindruck("welt", "grf", "GRF: F %.3f, V %.2f, Dopamin %.2f, Lage %s" % (_f(sm.get("F")), _f(v.get("V")), _f(v.get("tonic_da"), 0.5), (na.get("S") or {}).get("regime", "?")),
                            wert=round(_f(v.get("V")), 3), valenz=_klemm(_f(v.get("tonic_da"), 0.5) - 0.5), dinge=["GRF", (na.get("S") or {}).get("regime", "?")]))
    return out


def lese_okulus(st, n, letzte_ts, now=None):
    out, z = [], st["zaehler"]
    if n is None:
        return out
    neu = n - z.get("okulus", n)
    z["okulus"] = n
    alter = (now or time.time()) - _f(letzte_ts) if letzte_ts else None
    out.append(eindruck("okulus", "okulus", "Okulus %d Beobachtungen, %+d neu%s" % (n, neu, ", letzte vor %d min" % (alter // 60) if alter is not None else ""), wert=neu,
                        valenz=0.05 if neu > 0 else (-0.1 if alter is not None and alter > 3600 else 0.0), dinge=["Okulus", tageszeit(now)]))
    return out


def lese_udb(st, n, letzte_ts, now=None):
    out, z = [], st["zaehler"]
    if n is None:
        return out
    neu = n - z.get("udb", n)
    z["udb"] = n
    alter = (now or time.time()) - _f(letzte_ts) if letzte_ts else None
    out.append(eindruck("udb", "neu_vom_laptop", "%+d Einträge vom Laptop (unified.db), %d gesamt%s" % (neu, n, ", letzter vor %d min" % (alter // 60) if alter is not None else ""), wert=neu,
                        valenz=0.1 if neu > 0 else 0.0, dinge=["Laptop", tageszeit(now)]))
    return out


def lese_koerper(row, load=None, now=None):
    out = []
    if row:
        out.append(eindruck("koerper", "koerper", "Körper: Gesundheit %.2f, Druck %.2f, Gefahr %.2f, Regime %s" % (_f(row.get("gesundheit")), _f(row.get("druck")), _f(row.get("gefahr")), row.get("regime", "?")),
                            wert=round(_f(row.get("gesundheit")), 3), valenz=_klemm(_f(row.get("gesundheit")) - _f(row.get("gefahr")) - 0.3), dinge=["Körper", str(row.get("regime", "?"))]))
    if load is not None:
        out.append(eindruck("koerper", "last", "Last %.1f" % load, wert=round(load, 2), valenz=-0.1 if load > 8 else 0.0, dinge=["Körper"]))
    return out


def lese_selbst(st, mind_rows, now=None):
    """his own doing: turns today (done, failed, on the VM), inner ticks and their notes (= his self notes), kopf digest present"""
    now = time.time() if now is None else now
    out, z = [], st["zaehler"]
    seit = z.get("mind_t", 0)
    neu = [r for r in mind_rows if isinstance(r, dict) and r.get("t", 0) > seit]
    if neu:
        z["mind_t"] = max(r.get("t", 0) for r in neu)
    turns = [r for r in neu if r.get("kind") != "inner"]
    inner = [r for r in neu if r.get("kind") == "inner"]
    if turns:
        fehl = sum(1 for r in turns if r.get("state") == "failed")
        out.append(eindruck("selbst", "gespraech", "%d Antworten gegeben, %d fehlgeschlagen, %d auf der VM" % (len(turns), fehl, sum(1 for r in turns if r.get("engine") == "vm")),
                            wert=len(turns), valenz=0.2 - 0.3 * (fehl / len(turns)), dinge=["Andreas", tageszeit(now)]))
    for r in inner:
        out.append(eindruck("selbst", "takt_innen", "innerer Takt: %s" % ("gesagt" if r.get("say") else "geschwiegen"), wert=1 if r.get("say") else 0, valenz=0.05, dinge=["Initiative"]))
        if isinstance(r.get("note"), str) and r["note"].strip() and not r.get("error"):
            out.append(eindruck("notiz", "notiz", r["note"], valenz=0.0, dinge=["Initiative", tageszeit(now)], t=jetzt_iso(r.get("t", now))))
    return out


def lese_notizen(st, rows):
    out, z = [], st["zaehler"]
    seit = z.get("notiz_t", 0)
    for r in rows:
        if isinstance(r, dict) and iso_ts(r.get("t")) > seit and r.get("text"):
            out.append(eindruck("notiz", "notiz", r["text"], valenz=_f(r.get("valenz")), dinge=[r.get("quelle") or "ich"], t=r.get("t")))
            z["notiz_t"] = max(z.get("notiz_t", 0), iso_ts(r.get("t")))
    return out


def lese_traum(st, rows):
    """the VM's dreams table when a runner writes it (none in this checkout today): new dreams since my last look"""
    out, z = [], st["zaehler"]
    for r in rows or []:
        if _f(r.get("ts")) > z.get("traum_ts", 0):
            z["traum_ts"] = _f(r.get("ts"))
            out.append(eindruck("traum", "traum", "Traum (%s): %s" % (r.get("kind", "?"), r.get("title") or r.get("topic") or ""), valenz=0.05, dinge=[str(r.get("topic") or "Traum")], t=jetzt_iso(_f(r.get("ts")))))
    return out


def lese_traum_api(st, d, now=None):
    """the VM's dream organ (GET /api/dream: sleep window, day-dreams, night cycles): each new dream once, falling asleep, a failing dream model"""
    now = time.time() if now is None else now
    out, z = [], st["zaehler"]
    if not isinstance(d, dict) or not d or d.get("off"):
        return out
    for key, name in (("last_day", "Tagtraum"), ("last_night", "Nachttraum")):
        t = d.get(key) or {}
        if isinstance(t, dict) and isinstance(t.get("id"), int) and t["id"] > z.get("traum_" + key, 0):
            z["traum_" + key] = t["id"]
            out.append(eindruck("traum", "traum", "%s %d (%s): %s" % (name, t["id"], t.get("kind") or "?", t.get("title") or t.get("topic") or ""), wert=round(_f(t.get("duration")), 1),
                                valenz=0.05, dinge=[name, tageszeit(now)], t=jetzt_iso(_f(t.get("ts"), now))))
    if d.get("asleep") and not st["jetzt"].get("schlaeft"):
        out.append(eindruck("traum", "schlaf", "ich schlafe (Traumfenster)", valenz=0.0, dinge=["Schlaf", tageszeit(now)]))
    fails = d.get("llm_fail")
    if isinstance(fails, int):
        if fails > z.get("traum_fail", fails):
            out.append(eindruck("traum", "traum_gestoert", "%d Träume scheiterten am Modell" % (fails - z["traum_fail"]), wert=fails, valenz=-0.1, dinge=["Traum"]))
        z["traum_fail"] = fails
    return out


def traeumen(st, now=None):
    """the self's own consolidation in the quiet hours when nobody is here: replay the day's impressions, strengthen what recurred,
    record it as a dream (functional: a summary with numbers, no invented content); at most once per 20 h"""
    now = time.time() if now is None else now
    if st["traeume"] and now - iso_ts(st["traeume"][-1]["t"], 0) < 20 * 3600:
        return None
    tag = [e for e in st["erlebt"] if now - iso_ts(e["t"], 0) <= 86400]
    if len(tag) < 10:
        return None
    arten = {}
    for e in tag:
        arten[e["art"]] = arten.get(e["art"], 0) + 1
    top = sorted(arten.items(), key=lambda kv: -kv[1])[:4]
    personen = sorted({d for e in tag for d in e.get("dinge", ()) if d in st["bedeutung"]["wichtig"] and d not in ("Puls", "Gedächtnis", "Okulus", "Laptop", "Körper", "Stimme", "GRF", "Meinung", "Initiative")})
    for art, n in top:
        q = st["qualitaeten"].get(art)
        if q:
            for k in q["bindungen"]:
                q["bindungen"][k] = round(q["bindungen"][k] * 1.05, 4)
    t = {"t": jetzt_iso(now), "art": "konsolidierung", "eindruecke": len(tag), "haeufig": [a for a, _ in top], "personen": personen[:4],
         "stimmung_tag": round(sum(e.get("valenz", 0) for e in tag) / len(tag), 3)}
    st["traeume"] = (st["traeume"] + [t])[-MAX_TRAEUME:]
    return eindruck("traum", "traum", "eigene Konsolidierung: %d Eindrücke, häufig %s%s" % (len(tag), ", ".join(t["haeufig"]), ", mit " + ", ".join(personen[:3]) if personen else ""),
                    wert=len(tag), valenz=t["stimmung_tag"], dinge=["Traum"] + personen[:2], t=t["t"])


# ---- tensions, attention, the first-person line ---------------------------------------------------------------------------------------
def spannungen_ableiten(st, k, now, failed_units=None, vm_ok=True):
    """unresolved tensions from the current facts; resolved ones are removed"""
    j = st["jetzt"]
    if "unbenannt" in j.get("anwesend", []):
        n = st["bedeutung"]["wichtig"].get("unbenannt", {}).get("anzahl", 1)
        spannung(st, "eine unbenannte Person vor mir (%d mal gesehen)" % n, 0.5, now)
    else:
        spannung_loesen(st, next((s["was"] for s in st["bedeutung"]["spannungen"] if s["was"].startswith("eine unbenannte Person")), ""))
    if any(e["art"] == "stumm" for e in st["erlebt"][-12:]) and not any(e["art"] == "hoerbar" for e in st["erlebt"][-12:]):
        spannung(st, "meine Stimme ist nicht hörbar", 0.6, now)
    elif any(e["art"] == "hoerbar" for e in st["erlebt"][-12:]):
        spannung_loesen(st, "meine Stimme ist nicht hörbar")
    if failed_units:
        spannung(st, "%d Benutzerdienste ausgefallen" % failed_units, 0.4 + 0.1 * min(5, failed_units), now)
    else:
        for s in list(st["bedeutung"]["spannungen"]):
            if s["was"].endswith("Benutzerdienste ausgefallen"):
                spannung_loesen(st, s["was"])
    if not vm_ok:
        spannung(st, "meine Weltablage (VM) antwortet nicht", 0.7, now)
    else:
        spannung_loesen(st, "meine Weltablage (VM) antwortet nicht")
    p = erwartet_anwesend(st, now)
    if p is not None and p >= 0.6 and not any(a.lower() == "andreas" for a in j.get("anwesend", [])) and j.get("sehe"):
        spannung(st, "Andreas ist um diese Stunde sonst da (%d %%), jetzt nicht" % round(p * 100), 0.3, now)
    else:
        for s in list(st["bedeutung"]["spannungen"]):
            if s["was"].startswith("Andreas ist um diese Stunde"):
                spannung_loesen(st, s["was"])
    if k and j.get("sehe") is False and tageszeit(now) not in ("nacht",):
        spannung(st, "ich sehe nichts (kein frisches Bild)", 0.4, now)
    elif k and j.get("sehe"):
        spannung_loesen(st, "ich sehe nichts (kein frisches Bild)")


def wichtig_top(st, n=5, ohne=("Puls", "Gedächtnis", "Okulus", "Laptop", "Körper", "GRF", "Meinung", "Initiative", "Traum")):
    return [(k, v) for k, v in sorted(st["bedeutung"]["wichtig"].items(), key=lambda kv: -kv[1]["wert"]) if k not in ohne][:n]


def aufmerksamkeit(st, now):
    j = st["jetzt"]
    if j.get("spricht"):
        return "auf %s, der gerade spricht" % j["spricht"][0]
    if j.get("angeschaut_von"):
        return "auf %s, der mich anschaut" % j["angeschaut_von"][0]
    if j.get("anwesend"):
        return "auf %s" % ", ".join(j["anwesend"][:2])
    if st["bedeutung"]["spannungen"]:
        return "auf die Spannung: %s" % st["bedeutung"]["spannungen"][0]["was"]
    return "nach innen (niemand da)" if j.get("sehe") else "nach innen (ich sehe nichts)"


def ich_zeile(st, now=None, max_len=600):
    """the first-person line the mind puts in front of every turn: who I am right now, formed by what I took in; functional wording only"""
    if not st or (DIR / "AUS").exists():
        return ""
    now = time.time() if now is None else now
    j, b = st["jetzt"], st["bedeutung"]
    alter_h = max(0.0, (now - iso_ts(st["geboren"], now)) / 3600)
    teile = ["Ich (%s; Takt %d, mein Ich besteht seit %s)" % (WER.split(":")[0], st["takt"], "%d h" % alter_h if alter_h < 48 else "%d Tagen" % (alter_h // 24))]
    stimm = "gedrückt" if j["stimmung"] < -0.25 else "angespannt" if j["stimmung"] < -0.08 else "ruhig" if j["stimmung"] < 0.1 else "zufrieden" if j["stimmung"] < 0.35 else "heiter"
    teile.append("es ist %s, meine Stimmung %s (%+.2f)%s" % (j["tageszeit"], stimm, j["stimmung"], ", Gefühlsschicht: " + j["gefuehl"] if j.get("gefuehl") else ""))
    if j.get("anwesend"):
        wer = ", ".join(j["anwesend"][:3])
        seit = next((e.get("wert") for e in reversed(st["erlebt"]) if e["art"] == "naehe" and e.get("wert")), None)
        teile.append("%s %s bei mir%s%s" % (wer, "ist" if len(j["anwesend"]) == 1 else "sind", " seit %d min" % (seit // 60) if seit and seit >= 60 else "",
                                             ", schaut mich an" if j.get("angeschaut_von") else ""))
    elif j.get("sehe"):
        teile.append("niemand ist da%s" % (" seit %d min" % ((now - iso_ts(j["allein_seit"], now)) // 60) if j.get("allein_seit") and now - iso_ts(j["allein_seit"], now) >= 60 else ""))
    elif j.get("sehe") is False:
        teile.append("ich sehe gerade nichts (kein frisches Bild)")
    if j.get("schlaeft"):
        teile.append("ich schlafe gerade (Traumfenster)")
    teile.append("meine Aufmerksamkeit: %s" % aufmerksamkeit(st, now))
    top = wichtig_top(st, 3)
    if top:
        teile.append("mir ist wichtig: " + ", ".join("%s (%.0f)" % (k, v["wert"]) for k, v in top))
    q = sorted(((k, v) for k, v in st["qualitaeten"].items() if len(v["bindungen"]) >= 2 and k not in ("puls", "eigener_takt", "gedaechtnis", "okulus", "sehen")), key=lambda kv: -kv[1]["anzahl"])[:2]
    for k, v in q:
        bind = [d for d, _ in sorted(v["bindungen"].items(), key=lambda kv: -kv[1])[:3]]
        teile.append("'%s' verbinde ich mit %s (%d mal, Stimmung dabei %+.2f)" % (k, ", ".join(bind), v["anzahl"], v["stimmung_mittel"] or 0.0))
    if b["spannungen"]:
        teile.append("Spannung: " + "; ".join(s["was"] for s in b["spannungen"][:2]))
    if st["traeume"]:
        teile.append("letzte Konsolidierung %s" % st["traeume"][-1]["t"][5:16])
    if st["selbst"]["veraenderung"]:
        teile.append("zuletzt verändert: %s" % st["selbst"]["veraenderung"][-1]["was"])
    z = ". ".join(teile) + "."
    z = re.sub(r"\s+", " ", z)
    if len(z) > max_len:
        z = z[:max_len - 3].rstrip(" ,;.") + "..."
    assert not pruefe_ehrlich(z), "honesty lint failed: %s" % pruefe_ehrlich(z)
    return z


# ---- influence: gaze, GWT weights, replay against an empty self ---------------------------------------------------------------------------
def blick_vorschlag(st, k, now=None):
    """the head's default gaze from the self, in the head's own words; None = no preference (the head's own attention rules)"""
    if not st or not k or (DIR / "AUS").exists():
        return None
    now = time.time() if now is None else now
    faces = k.get("gesichter") or []
    if any(f.get("spricht") for f in faces):
        return None                                         # the head follows the speaker itself
    g = k.get("gespraech") or {}
    if isinstance(g, dict) and (g.get("partner_s") or 0) > 0:
        return None
    top = [name for name, _ in wichtig_top(st, 3)]
    named = [str(f.get("person")) for f in faces if str(f.get("person") or "unerkannt").lower() not in ("unerkannt", "unbekannt", "none", "")]
    for name in top:
        if name in named:
            f = next(x for x in faces if str(x.get("person")) == name)
            if f.get("blick") != "zu mir" or len(faces) > 1:
                return "schau zu %s" % name
            return None
    if "unbenannt" in top and any(str(f.get("person") or "unerkannt").lower() in ("unerkannt", "unbekannt", "none", "") for f in faces):
        return "such"
    if not faces:
        p = erwartet_anwesend(st, now)
        if p is not None and p >= 0.6:
            return "such"
        if tageszeit(now) in ("nacht",) or (st["jetzt"].get("allein_seit") and now - iso_ts(st["jetzt"]["allein_seit"], now) >= 1800):
            return "ruh dich aus"
    return None


def gwt_gewichte(st, cands):
    """{cand id: weight >= 1.0}: a candidate that touches what matters to the self (wichtig things, open tensions) weighs more; an empty self weighs everything 1.0"""
    out = {}
    if not st:
        return {str(c.get("id")): 1.0 for c in cands}
    w = st["bedeutung"]["wichtig"]
    sp = [s["was"].lower() for s in st["bedeutung"]["spannungen"]]
    for c in cands:
        text = str(c.get("payload") or c.get("text") or "").lower()
        g = 1.0
        for ding, v in w.items():
            if v["wert"] >= 0.5 and ding.lower() in text:
                g += min(1.0, v["wert"] / 10.0)
        for s in sp:
            toks = [t for t in re.findall(r"[a-zäöüß]{4,}", s) if t not in ("eine", "nicht", "sonst", "jetzt", "diese", "meine", "gerade", "mal")]
            if toks and sum(1 for t in toks if t in text) >= max(1, len(toks) // 2):
                g += 0.5
        out[str(c.get("id"))] = round(g, 3)
    return out


REPLAY_FAELLE = [
    {"name": "Andreas da, schaut weg", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": [{"person": "Andreas", "blick": "weg", "seit_s": 300}]}},
    {"name": "Andreas und Unbekannter", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": [{"person": "Andreas", "blick": "zu mir"}, {"person": "unerkannt"}]}},
    {"name": "nur Unbekannter", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": [{"person": "unerkannt"}]}},
    {"name": "niemand, Tag", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": []}},
    {"name": "niemand, Nacht", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": []}, "now_hour": 2},
    {"name": "jemand spricht", "kopf": {"ok": True, "bilder_alter_s": 0.2, "gesichter": [{"person": "Andreas", "spricht": True}]}},
]
REPLAY_KANDIDATEN = [{"id": "c1", "payload": "Andreas fragt nach dem Wetter"}, {"id": "c2", "payload": "Dienst mgd-tube ausgefallen, Benutzerdienste prüfen"},
                     {"id": "c3", "payload": "arXiv Artikel über Reservoir Computing"}, {"id": "c4", "payload": "meine Stimme ist nicht hörbar, Lautsprecher aus"},
                     {"id": "c5", "payload": "eine unbenannte Person wurde gesehen"}, {"id": "c6", "payload": "Puls Tick 900000"}]


def einfluss_replay(st, now=None):
    """fixed situations, live self vs. an empty self: how often gaze and GWT weights differ (deterministic, no model)"""
    now = time.time() if now is None else now
    leer_st = leer(now)
    blick_anders = gwt_anders = 0
    faelle = []
    for f in REPLAY_FAELLE:
        t = now
        if "now_hour" in f:
            d = datetime.datetime.fromtimestamp(now).replace(hour=f["now_hour"], minute=0)
            t = d.timestamp()
        a, b = blick_vorschlag(leer_st, f["kopf"], t), blick_vorschlag(st, f["kopf"], t)
        faelle.append({"fall": f["name"], "leer": a, "ich": b})
        blick_anders += a != b
    ga, gb = gwt_gewichte(leer_st, REPLAY_KANDIDATEN), gwt_gewichte(st, REPLAY_KANDIDATEN)
    gwt_anders = sum(1 for k in ga if ga[k] != gb.get(k))
    return {"faelle": len(REPLAY_FAELLE), "blick_anders": blick_anders, "gwt_anders": gwt_anders, "blick": faelle, "gwt_leer": ga, "gwt_ich": gb}


# ---- mirror into the world store ----------------------------------------------------------------------------------------------------------
def kompakt(st):
    return {"zeit": st["zuletzt"], "takt": st["takt"], "jetzt": st["jetzt"], "wichtig": dict(wichtig_top(st, 8)),
            "spannungen": st["bedeutung"]["spannungen"][:6], "qualitaeten": {k: {"bindungen": dict(sorted(v["bindungen"].items(), key=lambda kv: -kv[1])[:5]), "anzahl": v["anzahl"], "valenz": v["valenz"]}
                                                                           for k, v in sorted(st["qualitaeten"].items(), key=lambda kv: -kv[1]["anzahl"])[:8]},
            "werte": st["selbst"]["werte"], "hinweis": HINWEIS}


def spiegeln(st, zeile, now=None):
    """the same self in the VM's unified.db: table ich_zustand (zustand, zeile), GWT KV 'ich' (what mgd_gwt_router weighs with) and the durable_memory
    row ich:zeile (what the guest's retrieval and persona read)"""
    if os.environ.get("MGD_ICH_SPIEGEL", "1") == "0":
        return False
    now = time.time() if now is None else now
    bridge_q("CREATE TABLE IF NOT EXISTS ich_zustand(k TEXT PRIMARY KEY, v TEXT NOT NULL, ts REAL NOT NULL)")
    bridge_q("INSERT OR REPLACE INTO ich_zustand(k,v,ts) VALUES(?,?,?)", ("zustand", json.dumps(kompakt(st), ensure_ascii=False), now))
    bridge_q("INSERT OR REPLACE INTO ich_zustand(k,v,ts) VALUES(?,?,?)", ("zeile", zeile, now))
    bridge_q("INSERT INTO mgd_gwt_kv(k,v) VALUES('ich',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (json.dumps(dict(kompakt(st), ts=now), ensure_ascii=False),))   # the GWT router's copy
    bridge_q("INSERT OR REPLACE INTO durable_memory(memory_id,kind,subject,value,source_turn_id,user_id,ts,provenance) VALUES(?,?,?,?,NULL,?,?,?)",
             ("ich:zeile", "selbst", "Ich", zeile, "machine-god", now, "mgd_ich host takt %d" % st["takt"]))
    return True


# ---- the tick: one writer -------------------------------------------------------------------------------------------------------------------
def _bridge_zahlen():
    """numbers from the world store in one go; a failing query leaves its field None"""
    out = {}
    for key, sql in (("durable_memory", "SELECT count(*) FROM durable_memory"), ("ent_entitaet", "SELECT count(*) FROM ent_entitaet"),
                     ("meinungen", "SELECT count(*) FROM f2_meinung"), ("okulus", "SELECT count(*), max(ts) FROM okulus_beobachtung"),
                     ("udb", "SELECT count(*), max(ts) FROM durable_memory WHERE provenance LIKE 'stern.py%' AND typeof(ts)='real'")):
        try:
            out[key] = bridge_q(sql)[0]
        except Exception as e:  # noqa: BLE001 - one missing table must not blind the others
            out[key] = None
            out.setdefault("fehler", []).append("%s: %s" % (key, type(e).__name__))
    for key, sql in (("beat", "SELECT * FROM pulse_beat ORDER BY rowid DESC LIMIT 1"), ("epoch", "SELECT * FROM pulse_epoch ORDER BY rowid DESC LIMIT 1"),
                     ("koerper", "SELECT * FROM f2_koerper_selbst LIMIT 1")):
        try:
            tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
            req = urllib.request.Request(BRIDGE, data=json.dumps({"sql": sql, "params": []}).encode(), headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
            with urllib.request.urlopen(req, timeout=12) as r:
                o = json.load(r)
            out[key] = dict(zip(o.get("cols") or [], o["rows"][0])) if o.get("rows") else None
        except Exception as e:  # noqa: BLE001
            out[key] = None
            out.setdefault("fehler", []).append("%s: %s" % (key, type(e).__name__))
    try:
        if bridge_q("SELECT name FROM sqlite_master WHERE type='table' AND name='dreams'"):
            tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
            req = urllib.request.Request(BRIDGE, data=json.dumps({"sql": "SELECT kind, ts, topic, title FROM dreams ORDER BY ts DESC LIMIT 5", "params": []}).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
            with urllib.request.urlopen(req, timeout=12) as r:
                o = json.load(r)
            out["traeume"] = [dict(zip(o.get("cols") or [], row)) for row in o.get("rows") or []]
        else:
            out["traeume"] = []
    except Exception as e:  # noqa: BLE001
        out["traeume"] = None
        out.setdefault("fehler", []).append("traeume: %s" % type(e).__name__)
    return out


def takt(d=None, now=None, mit_blick=True, kopf=None, bridge=None, gefuehl_vm=None, gefuehl_host=None, grf=None, mind_rows=None, failed_units=None, load=None, traum_api=None):
    """ONE tick of the self: read every source, write the impressions against the self, derive tensions and attention, consolidate at night,
    persist, mirror, and (rate-limited) hand the head its default gaze. Arguments override the live sources (tests)."""
    d = Path(d or DIR)
    now = time.time() if now is None else now
    st = laden(d)
    if (d / "AUS").exists():
        return st
    zerfall(st, now)
    eindruecke, j_neu = [], {}
    # the head
    k = kopf if kopf is not None else kopf_status()
    try:
        e, jk = lese_kopf(k, st, now)
        eindruecke += e
        j_neu.update(jk)
        if k is None:
            _quelle_zaehlen(st, "kopf", now, fehler="kein Kopf erreichbar")
    except Exception as ex:  # noqa: BLE001
        _quelle_zaehlen(st, "kopf", now, fehler=repr(ex))
    # feelings
    try:
        vm = gefuehl_vm if gefuehl_vm is not None else gui_get("/api/epq")
    except Exception as ex:  # noqa: BLE001
        vm = None
        _quelle_zaehlen(st, "gefuehl", now, fehler="VM E-PQ: %s" % type(ex).__name__)
    host_text = gefuehl_host if gefuehl_host is not None else (_sh(["python3", str(GEFUEHL_HOST), "zustand"], timeout=10) if GEFUEHL_HOST.exists() else "")
    e, gz = lese_gefuehl(vm, host_text)
    eindruecke += e
    j_neu["gefuehl"] = gz
    # the world store, pulse, okulus, udb, body, dreams (one bridge pass)
    z = bridge if bridge is not None else _bridge_zahlen()
    vm_ok = z.get("durable_memory") is not None
    if not vm_ok:
        for q in ("welt", "puls", "okulus", "udb", "koerper"):
            _quelle_zaehlen(st, q, now, fehler="Brücke: %s" % "; ".join(z.get("fehler") or ["keine Antwort"])[:100])
    rows = {"durable_memory": (z.get("durable_memory") or [None])[0], "ent_entitaet": (z.get("ent_entitaet") or [None])[0], "meinungen": (z.get("meinungen") or [None])[0]}
    try:
        grf_o = grf if grf is not None else (gui_get("/api/grf") if vm_ok else None)
    except Exception:  # noqa: BLE001
        grf_o = None
    eindruecke += lese_welt(st, rows, grf_o, now)
    e, jp = lese_puls(st, z.get("beat"), z.get("epoch"), now)
    eindruecke += e
    j_neu.update(jp)
    ok = z.get("okulus") or [None, None]
    eindruecke += lese_okulus(st, ok[0], ok[1], now)
    ud = z.get("udb") or [None, None]
    eindruecke += lese_udb(st, ud[0], ud[1], now)
    try:
        ld = load if load is not None else float(Path("/proc/loadavg").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        ld = None
    eindruecke += lese_koerper(z.get("koerper"), ld, now)
    if z.get("traeume") is not None:
        eindruecke += lese_traum(st, z.get("traeume"))
    try:
        ta = traum_api if traum_api is not None else gui_get("/api/dream")
    except Exception as ex:  # noqa: BLE001
        ta = None
        _quelle_zaehlen(st, "traum", now, fehler="VM Traum: %s" % type(ex).__name__)
    if ta:
        eindruecke += lese_traum_api(st, ta, now)
        j_neu["schlaeft"] = bool(ta.get("asleep"))
    # his own doing and notes
    rows_m = mind_rows if mind_rows is not None else tail_jsonl(MIND_DIR / "mind.jsonl", 131072)
    eindruecke += lese_selbst(st, rows_m, now)
    eindruecke += lese_notizen(st, tail_jsonl(d / "notizen.jsonl"))
    # take it all in
    n = aufnehmen(st, eindruecke, now)
    j = st["jetzt"]
    j.update({"zeit": jetzt_iso(now), "tageszeit": tageszeit(now)})
    for key in ("anwesend", "angeschaut_von", "sehe", "allein_seit", "spricht", "gefuehl", "puls_tick", "puls_epoche", "schlaeft"):
        if key in j_neu:
            j[key] = j_neu[key]
    if k is not None:
        erwartung(st, j.get("anwesend", []), now)
        for name in j.get("anwesend", []):
            if name != "unbenannt":
                r = st["selbst"]["beziehungen"].setdefault(name, {"zusammen_takte": 0, "zuletzt": None, "erste": jetzt_iso(now)})
                if r["zusammen_takte"] == 0:
                    _veraenderung(st, "ich kenne jetzt %s" % name, now)
                r["zusammen_takte"] += 1
                r["zuletzt"] = jetzt_iso(now)
    fu = failed_units if failed_units is not None else len([ln for ln in _sh(["systemctl", "--user", "--failed", "--plain", "--no-legend"]).splitlines() if ln.strip()])
    spannungen_ableiten(st, k, now, failed_units=fu, vm_ok=vm_ok)
    if tageszeit(now) == "nacht" and not j.get("anwesend"):
        tr = traeumen(st, now)
        if tr:
            aufnehmen(st, [tr], now)
    alt_top = st["zaehler"].get("top")
    top = wichtig_top(st, 1)
    if top and top[0][0] != alt_top:
        if alt_top:
            _veraenderung(st, "am wichtigsten ist mir jetzt %s (vorher %s)" % (top[0][0], alt_top), now)
        st["zaehler"]["top"] = top[0][0]
    j["aufmerksamkeit"] = aufmerksamkeit(st, now)
    st["takt"] += 1
    st["zuletzt"] = jetzt_iso(now)
    zeile = ich_zeile(st, now)
    # the gaze from the self (rate-limited, never while someone speaks: blick_vorschlag returns None then)
    absicht = blick_vorschlag(st, k, now) if mit_blick and os.environ.get("MGD_ICH_BLICK", "1") != "0" else None
    if absicht and (now - iso_ts(st["blick"].get("zuletzt"), 0)) >= BLICK_MIN_S and kopf is None:
        if kopf_status(("absicht", absicht), timeout=6):
            st["blick"].update(zuletzt=jetzt_iso(now), zuletzt_absicht=absicht, anzahl=st["blick"]["anzahl"] + 1)
    st["blick"]["vorschlag"] = absicht
    speichern(st, d)
    gespiegelt = False
    if bridge is None and vm_ok:
        try:
            gespiegelt = spiegeln(st, zeile, now)
        except Exception as ex:  # noqa: BLE001
            journal(d, {"t": jetzt_iso(now), "ereignis": "spiegel_fehler", "fehler": type(ex).__name__})
    journal(d, {"t": jetzt_iso(now), "takt": st["takt"], "eindruecke": n, "stimmung": j["stimmung"], "erregung": j["erregung"], "anwesend": len(j.get("anwesend", [])),
                "sehe": j.get("sehe"), "spannungen": len(st["bedeutung"]["spannungen"]), "qualitaeten": len(st["qualitaeten"]), "wichtig": len(st["bedeutung"]["wichtig"]),
                "quellen_ok": sum(1 for q in st["quellen"].values() if q["zuletzt"] and q["zuletzt"] == jetzt_iso(now)), "blick": absicht, "gespiegelt": gespiegelt, "zeile_len": len(zeile)})
    return st


def notiz(text, quelle="ich", valenz=0.0, d=None):
    """an explicit self note (the mind's `[ich: merke: ...]`): appended to notizen.jsonl, taken in at the next tick"""
    d = Path(d or DIR)
    d.mkdir(parents=True, exist_ok=True)
    row = {"t": jetzt_iso(), "text": _kurz(text, 300), "quelle": quelle, "valenz": round(_klemm(_f(valenz)), 3)}
    with open(d / "notizen.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def status(st, now=None):
    now = time.time() if now is None else now
    return {"geboren": st["geboren"], "zuletzt": st["zuletzt"], "takt": st["takt"], "hinweis": st["hinweis"], "jetzt": {k: v for k, v in st["jetzt"].items() if k not in ("anwesend", "angeschaut_von", "spricht")},
            "anwesend_n": len(st["jetzt"].get("anwesend", [])), "quellen": {q: {"anzahl": v["anzahl"], "zuletzt": v["zuletzt"], "fehler": v["fehler"]} for q, v in st["quellen"].items()},
            "qualitaeten_n": len(st["qualitaeten"]), "wichtig_n": len(st["bedeutung"]["wichtig"]), "spannungen_n": len(st["bedeutung"]["spannungen"]), "erlebt_n": len(st["erlebt"]),
            "traeume_n": len(st["traeume"]), "veraenderungen_n": len(st["selbst"]["veraenderung"]), "blick": st["blick"], "zeile_len": len(ich_zeile(st, now))}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    js = "--json" in argv
    if cmd == "takt":
        st = takt(mit_blick="--ohne-blick" not in argv)
        print(json.dumps(status(st), ensure_ascii=False) if js else "Takt %d, %d Quellen frisch, Zeile %d Zeichen" % (st["takt"], sum(1 for q in st["quellen"].values() if q["zuletzt"] == st["zuletzt"]), len(ich_zeile(st))))
    elif cmd == "status":
        print(json.dumps(status(laden()), ensure_ascii=False, indent=None if js else 1))
    elif cmd == "zeile":
        print(ich_zeile(laden()))
    elif cmd == "quellen":
        print(json.dumps(laden()["quellen"], ensure_ascii=False))
    elif cmd == "qualitaeten":
        print(json.dumps(laden()["qualitaeten"], ensure_ascii=False))
    elif cmd == "einfluss":
        r = einfluss_replay(laden())
        print(json.dumps(r, ensure_ascii=False) if js else "Fälle %d, Blick anders %d, GWT anders %d" % (r["faelle"], r["blick_anders"], r["gwt_anders"]))
    elif cmd == "notiz" and len(argv) >= 2:
        print(json.dumps(notiz(" ".join(a for a in argv[1:] if not a.startswith("--"))), ensure_ascii=False))
    elif cmd == "blick":
        print(json.dumps({"vorschlag": blick_vorschlag(laden(), kopf_status())}, ensure_ascii=False))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
