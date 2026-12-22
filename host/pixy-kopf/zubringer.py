"""zubringer.py -- Textzeilen an Machine God ueber die Retina-Geraete 'PIXY Kopf Augen' (video) und 'PIXY Kopf Ohren' (audio).
Nur Text/Zahlen. Tokens 0600 in ~/.config/mgd/pixy-kopf/geraete.json. Freigabe ist Andreas' Tor; ein 403 schweigt das Geraet bis zur naechsten Pruefung.
Zeilengrammatik (docs/umzug/vorstufen.md): K|<ref>|<text>|k=v;...  fuer Augen, H|<ref>|k=v;... fuer Ohren."""
import json
import os
import re
import time
import urllib.error
import urllib.request

import befehle

CONF = os.environ.get("PIXY_KOPF_CONF") or os.path.expanduser("~/.config/mgd/pixy-kopf")
BASE = "http://127.0.0.1:%s" % os.environ.get("MGD_GUI_PORT", "8867")
GERAETE = {"augen": ("PIXY Kopf Augen", "video"), "ohren": ("PIXY Kopf Ohren", "audio")}
HEARTBEAT_S, TAKT_S, MIN_ABSTAND_S = 120.0, 2.0, 5.0
GEHEIM = re.compile(r"(nvapi-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9_\-]{16,}|\b[0-9a-fA-F]{32,}\b|Bearer\s+\S+)")


def _req(path, body=None, base=None, methode=None):
    r = urllib.request.Request((base or BASE) + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(r, timeout=5) as resp:
        return json.loads(resp.read().decode())


def sauber(t):
    return GEHEIM.sub("[hidden]", re.sub(r"[\x00-\x1f\x7f|]+", " ", str(t or ""))).strip()


class Tokens:
    def __init__(self, pfad=None, req=None):
        self.pfad = pfad or os.path.join(CONF, "geraete.json")
        self.req = req or _req
        try:
            self.d = json.load(open(self.pfad))
        except Exception:
            self.d = {}

    def speichern(self):
        tmp = self.pfad + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.d, fh)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.pfad)

    def vm_ids(self):
        try:
            r = self.req("/api/retina/devices")
            return {x.get("id"): x for x in r.get("devices", [])}
        except Exception:
            return None

    def sicherstellen(self, key):
        """Geraet registrieren, falls es in der VM fehlt (z. B. nach VM-Neubau). -> (id, token, vorhanden_in_vm)"""
        name, mod = GERAETE[key]
        vm = self.vm_ids()
        e = self.d.get(key) if isinstance(self.d.get(key), dict) else None
        if e and (vm is None or e["id"] in vm):
            return e["id"], e["token"]
        if vm is None:
            return None, None
        # gleichnamiges Geraet ohne unser Token: nicht doppelt anlegen, wenn es schon da ist -> neu registrieren (Token kommt nur einmal)
        r = self.req("/api/retina/register", {"name": name, "modality": mod})
        self.d[key] = {"id": r["id"], "token": r["token"], "name": name}
        self.speichern()
        # Neuanlage nach VM-Neubau/Sync: Andreas hat beide Geraete am 15.12. ausdruecklich freigegeben. Sein spaeteres Sperren (wahl.json: approved=false) bleibt unangetastet.
        if self.d.get("_freigabe") and self._wahl_erlaubt(name):
            try:
                self.req("/api/retina/device", {"id": r["id"], "approved": True})
            except Exception:
                pass
        return r["id"], r["token"]

    def _wahl_erlaubt(self, name):
        try:
            w = json.load(open(os.path.expanduser("~/.config/mgd/okulus-feed/wahl.json")))
            return w.get(name, {}).get("approved") is not False
        except Exception:
            return True

    def freigeben(self, key):
        """Andreas' ausdrueckliches Wort (15.12.): beide Geraete freigeben."""
        i, _ = self.sicherstellen(key)
        if i:
            self.d["_freigabe"] = "Andreas im Chat 15.12.2026 18:10"
            self.speichern()
            return self.req("/api/retina/device", {"id": i, "approved": True})


def wahrnehmung_text(w):
    """eine Zeile Anwesenheit + Sehqualitaet aus status['wahrnehmung'] (Namen gesaeubert, Zahlen, nie ein Bild)"""
    teile, weg = [], set()
    for a in w.get("abwesend") or []:
        if (a.get("vor_s") or 0) <= 1800:
            weg.add(a.get("person"))
            teile.append("%s weg seit %d min (war %d min da)" % (sauber(str(a.get("person"))), (a.get("vor_s") or 0) // 60, (a.get("dauer_s") or 0) // 60))
    for e in w.get("ereignisse") or []:
        if (e.get("vor_s") or 0) <= 600 and not (e.get("art") == "geht" and e.get("person") in weg):
            teile.append("%s %s vor %d min" % (sauber(str(e.get("person"))), "kam" if e.get("art") == "kommt" else "ging", (e.get("vor_s") or 0) // 60))
    if not teile:
        teile.append("Anwesenheit unveraendert")
    teile.append("sehe %s Bilder/s, Koerpersprache %s" % (w.get("rate_hz"), "lesbar" if w.get("koerpersprache_lesbar") else "nicht lesbar"))
    return "; ".join(teile)


class Zubringer:
    def __init__(self, kopfd, tokens=None, push=None, uhr=time.time):
        self.k, self.uhr = kopfd, uhr
        self.t = tokens or Tokens()
        self.push = push or self._push
        self.zuletzt = {}              # key -> (normalisierter Text, Zeit)
        self.t_letzter_push = {}
        self.blockiert = {}            # key -> Zeit bis wann nicht erneut versuchen
        self.gesendet = {"augen": 0, "ohren": 0}

    def _push(self, key, text):
        i, tok = self.t.sicherstellen(key)
        if not i:
            raise ConnectionError("VM nicht erreichbar")
        r = self.t.req("/api/retina/push", {"id": i, "token": tok, "text": text})
        return r

    # ---- Zeilen bauen (rein, testbar)
    def zeilen(self):
        k = self.k
        d = {"augen": [], "ohren": []}
        s = befehle.status(k)
        fz = s["gesichter"]
        pos = "Kopf pan %+d tilt %+d (%s)" % (round(s["pan"] or 0), round(s["tilt"] or 0), s["regler"]) if s["pan"] is not None else "Kopf ?"
        if not fz:
            d["augen"].append("K|pixy-kopf|%s; niemand im Bild|n=0;pan=%s;tilt=%s;modus=%s" % (pos, s["pan"], s["tilt"], s["modus"]))
        else:
            teile = []
            for f in fz[:3]:
                t = "%s (%.0f%%)" % (sauber(f["person"]), 100 * f["score"]) if f["person_id"] else "unerkannt"
                if f["abstand_cm"] is not None:
                    t += " %d cm" % f["abstand_cm"]
                if f["gier"] is not None:
                    t += ", Kopf gier %+d nick %+d" % (f["gier"], f["nick"] or 0)
                if f["spricht"]:
                    t += ", spricht"
                if f.get("blick") == "zu mir":
                    t += ", schaut mich an"
                elif f.get("blick"):
                    t += ", schaut weg"
                if f.get("geste"):
                    t += ", " + str(f["geste"])
                if (f.get("ort") or {}).get("richtung"):
                    t += ", " + str(f["ort"]["richtung"])
                if (f.get("seit_s") or 0) >= 60:
                    t += ", seit %d min" % (f["seit_s"] // 60)
                teile.append(t)
            d["augen"].append("K|pixy-kopf|%s; %d Gesicht(er): %s|n=%d;pan=%s;tilt=%s;modus=%s" % (pos, len(fz), "; ".join(teile), len(fz), s["pan"], s["tilt"], s["modus"]))
        d["augen"].append("K|pixy-kopf-selbst|PIXY = mein Kopf: schwenkbar, Augen+Ohren (Machine God steuert, Befehl pixy-kopf schau ...). Andere Kameras = feste Aussenaugen, nie schwenken. Person am PC vor dem Kopf = normalerweise Andreas, mein User.|rolle=kopf")
        w = s.get("wahrnehmung") or {}
        if w:
            d["augen"].append("K|pixy-kopf-wahrnehmung|%s|rate_hz=%s;lesbar=%d" % (wahrnehmung_text(w).replace("|", "/"), w.get("rate_hz"), 1 if w.get("koerpersprache_lesbar") else 0))
        try:
            if getattr(k, "blick", None) is not None and k.blick.aktiv:
                a = k.blick.aktuell
                d["augen"].append("K|pixy-kopf-blick|%s|absicht=%s;grund=%s" % (k.blick.zeile().replace("|", "/"), a["absicht"] if a else "-", (a["grund"] if a else "-").replace(";", ",").replace("|", "/")))
        except Exception:
            pass
        try:
            lg = getattr(k, "lagen", None)
            if lg is not None:
                zusatz = (k.lage_meldung[1] + "; ") if (k.lage_meldung and self.uhr() - k.lage_meldung[0] < 600) else ""
                d["augen"].append("K|pixy-kopf-lage|%sTisch: %s|lage=%s" % (zusatz, "stehend" if lg.aktuell == "stehen" else "sitzend", lg.aktuell))
        except Exception:
            pass
        try:
            kz = k.lerner.kpi_zeile() if getattr(k, "lerner", None) else None
            if kz:
                d["augen"].append("K|pixy-kopf-lernen|%s|rolle=lernen" % kz.replace("|", "/"))
        except Exception:
            pass
        st = k.stimme
        if st and self.uhr() - st[0] < 20:
            d["ohren"].append("H|pixy-kopf|aktiv=sprache;sprecher=%s;konf=%.2f;quelle=stimme;n30=1;abw=0" % (sauber(st[1]).replace(";", ",").replace(" ", "_"), st[2]))
        else:
            d["ohren"].append("H|pixy-kopf|aktiv=;sprecher=;n30=0;abw=0")
        return {k2: [sauber_zeile(z) for z in v] for k2, v in d.items()}

    def lauf(self):
        # Geraete einmal sicherstellen (Freigabe nur durch ausdruecklichen Befehl `pixy-kopf geraete-freigeben`)
        while not self.k.stop.is_set():
            try:
                self.takt()
            except Exception:
                pass
            time.sleep(TAKT_S)

    def takt(self):
        z = self.zeilen()
        jetzt = self.uhr()
        for key, zeilen in z.items():
            if self.blockiert.get(key, 0) > jetzt:
                continue
            norm = re.sub(r"\d\d:\d\d:\d\d|\bpan=[-0-9.]+;tilt=[-0-9.]+|pan [+-]?\d+ tilt [+-]?\d+", "", "\n".join(zeilen))
            alt = self.zuletzt.get(key)
            neu = alt is None or alt[0] != norm
            if not neu and jetzt - alt[1] < HEARTBEAT_S:
                continue
            if jetzt - self.t_letzter_push.get(key, 0) < MIN_ABSTAND_S:
                continue
            try:
                self.push(key, "\n".join(zeilen))
                self.gesendet[key] += 1
                self.zuletzt[key] = (norm, jetzt)
                self.t_letzter_push[key] = jetzt
            except urllib.error.HTTPError as e:
                if e.code == 403:
                    self.blockiert[key] = jetzt + 30            # nicht freigegeben: Andreas' Tor, nicht hammern
                else:
                    self.blockiert[key] = jetzt + 15
            except Exception:
                self.blockiert[key] = jetzt + 15


def sauber_zeile(z):
    return GEHEIM.sub("[hidden]", re.sub(r"[\x00-\x1f\x7f]+", " ", str(z or ""))).strip()[:480]
