"""gesten.py -- Gesten des PIXY-Kopfes: feste (nicken, schuetteln, ...) und GELERNTE Bewegungen, alle nach Absicht in Worten, nie in Winkeln.
Eine Geste ist eine Folge von Schritten relativ zur Ausgangslage: (rechts_grad, hoch_grad, tempo, halt_s); am Ende steht der Kopf wieder dort, wo er anfing.
Richtungen sind semantisch (rechts/hoch); das Vorzeichen fuer Pan/Tilt kennt nur befehle.py (Kalibrierung), nicht dieses Modul.
Gelernte Gesten liegen in ~/.local/share/pixy-kopf/gesten.json (0600). Wortgrammatik (Machine God oder Andreas):
  "lerne Bewegung Winken: links 10, rechts 10, dann nicken, warte 1, hoch 5 langsam, 2x schuetteln"
  Schritte getrennt durch Komma/Semikolon/"dann"/"danach"; Richtung links|rechts|hoch|oben|runter|unten [Grad]; warte N; langsam|schnell;
  Nx|zweimal|dreimal wiederholt den Schritt; der Name einer bekannten Geste setzt sie ein (eine Ebene tief). Reine Logik, testbar."""
import json
import os
import re
import time
import unicodedata

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
DATEI = os.path.join(DATA, "gesten.json")
MAX_SCHRITTE, MAX_GRAD, MAX_HALT = 24, 40.0, 3.0

# feste Gesten: (rechts, hoch, tempo, halt_s); die Rueckkehr zur Ausgangslage wird beim Planen angehaengt
FEST = {
    "nicken":         [(0, -6, "geste", 0.05), (0, 1, "geste", 0.05), (0, -6, "geste", 0.05)],
    "nicken_langsam": [(0, -5, "blick", 0.25), (0, 0, "blick", 0.15), (0, -5, "blick", 0.25)],
    "schuetteln":     [(-8, 0, "geste", 0.03), (8, 0, "geste", 0.03), (-8, 0, "geste", 0.03), (5, 0, "geste", 0.03)],
    "kopf_heben":     [(0, 5, "blick", 0.7)],
    "kopf_senken":    [(0, -6, "blick", 0.9)],
    "umschauen":      [(-20, 0, "blick", 0.5), (20, 0, "blick", 0.5)],
    "zucken":         [(0, 3, "geste", 0.05)],
}
ALIAS = {"ja": "nicken", "zustimmen": "nicken", "bejahen": "nicken", "nick": "nicken", "nicke": "nicken",
         "nein": "schuetteln", "verneinen": "schuetteln", "kopfschuetteln": "schuetteln", "schuttle": "schuetteln", "schuttel": "schuetteln", "schutteln": "schuetteln",
         "zogern": "nicken_langsam", "zogernd": "nicken_langsam", "langsam_nicken": "nicken_langsam",
         "aufmerksam": "kopf_heben", "aufhorchen": "kopf_heben", "nachdenklich": "kopf_senken", "nachdenken": "kopf_senken",
         "umsehen": "umschauen", "umschaun": "umschauen", "erschrecken": "zucken"}
RICHTUNG = {"links": (-1, 0), "rechts": (1, 0), "hoch": (0, 1), "oben": (0, 1), "rauf": (0, 1), "runter": (0, -1), "unten": (0, -1), "senken": (0, -1), "heben": (0, 1)}
ZAHLWORT = {"einmal": 1, "zweimal": 2, "dreimal": 3, "viermal": 4, "doppelt": 2}


def norm(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.replace("ae", "a").replace("oe", "o").replace("ue", "u")).strip(" .!?")


def name_norm(n):
    return re.sub(r"[^a-z0-9_]", "_", norm(n)).strip("_")[:32]


def definition_erkennen(text):
    """'lerne Bewegung NAME: koerper' / 'merk dir die Bewegung NAME: ...' -> (name, koerper) oder None"""
    m = re.search(r"(?:lern\w*|merk\w*)\s+(?:dir\s+)?(?:die\s+|eine\s+|neue\s+)?(?:bewegung|geste)\s+(?:namens\s+)?[\"']?([a-z0-9_\- ]{2,40}?)[\"']?\s*[:=]\s*(.+)$", norm(text))
    if not m:
        return None
    return name_norm(m.group(1)), m.group(2).strip()


def vergessen_erkennen(text):
    m = re.search(r"(?:vergiss|losch\w*|entfern\w*)\s+(?:die\s+)?(?:bewegung|geste)\s+[\"']?([a-z0-9_\- ]{2,40})[\"']?$", norm(text))
    return name_norm(m.group(1)) if m else None


def parse_koerper(koerper, bekannt, tiefe=0):
    """Wortgrammatik -> Schritte [(rechts, hoch, tempo, halt_s)]. bekannt: name -> Schritte (feste + gelernte). Wirft ValueError bei Unsinn."""
    teile = [p.strip() for p in re.split(r"[,;]|\bdann\b|\bdanach\b|\bund dann\b|\banschliessend\b", norm(koerper)) if p.strip()]
    if not teile:
        raise ValueError("keine Schritte")
    schritte = []
    for teil in teile:
        w = teil.split()
        wdh, tempo, halt = 1, "geste", 0.05
        rest = []
        for tok in w:
            m = re.fullmatch(r"(\d+)\s*x", tok)
            if m:
                wdh = int(m.group(1))
            elif tok in ZAHLWORT:
                wdh = ZAHLWORT[tok]
            elif tok in ("langsam", "ruhig", "sanft"):
                tempo = "blick"
            elif tok in ("schnell", "zackig", "ruckartig"):
                tempo = "geste"
            elif tok in ("mal", "bitte", "kurz", "nach", "den", "kopf", "und", "wieder", "einmal_"):
                continue
            else:
                rest.append(tok)
        wdh = max(1, min(wdh, 4))
        if not rest:
            raise ValueError("Schritt ohne Inhalt: %r" % teil)
        m = re.fullmatch(r"(?:warte|halt|pause)\s*(\d+(?:[.,]\d+)?)?(?:\s*s(?:ek\w*)?)?", " ".join(rest))
        if m:
            h = min(MAX_HALT, float((m.group(1) or "1").replace(",", ".")))
            if schritte:
                r, o, t, _ = schritte[-1]
                schritte[-1] = (r, o, t, h)
            else:
                schritte.append((0, 0, tempo, h))
            continue
        m = re.fullmatch(r"(links|rechts|hoch|oben|rauf|runter|unten|senken|heben)\s*(\d+(?:[.,]\d+)?)?(?:\s*grad)?", " ".join(rest))
        if m:
            dx, dy = RICHTUNG[m.group(1)]
            g = min(MAX_GRAD, float((m.group(2) or "10").replace(",", ".")))
            for _ in range(wdh):
                schritte.append((dx * g, dy * g, tempo, halt))
                if wdh > 1:
                    schritte.append((0, 0, tempo, 0.05))
            continue
        name = name_norm("_".join(rest))
        name = ALIAS.get(name, name)
        if name in bekannt and tiefe < 1:
            for _ in range(wdh):
                schritte.extend(bekannt[name])
                schritte.append((0, 0, tempo, 0.05))
            continue
        raise ValueError("unbekannter Schritt: %r" % teil)
    if len(schritte) > MAX_SCHRITTE:
        raise ValueError("zu viele Schritte (%d > %d)" % (len(schritte), MAX_SCHRITTE))
    return schritte


class Bibliothek:
    def __init__(self, pfad=None):
        self.pfad = pfad or DATEI
        self.gelernt = {}
        try:
            d = json.load(open(self.pfad))
            if isinstance(d, dict):
                self.gelernt = {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("schritte"), list)}
        except Exception:
            self.gelernt = {}

    def speichern(self):
        os.makedirs(os.path.dirname(self.pfad), mode=0o700, exist_ok=True)
        tmp = self.pfad + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.gelernt, fh, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.pfad)

    def bekannt(self):
        d = dict(FEST)
        for k, v in self.gelernt.items():
            d[k] = [tuple(s) for s in v["schritte"]]
        return d

    def hole(self, name):
        """-> Schritte (mit Rueckkehr zur Ausgangslage) oder None"""
        n = name_norm(name)
        n = ALIAS.get(n, n)
        s = self.bekannt().get(n)
        if s is None:
            return None
        if n in self.gelernt:
            self.gelernt[n]["benutzt"] = self.gelernt[n].get("benutzt", 0) + 1
            self.gelernt[n]["zuletzt"] = time.time()
        return [tuple(x) for x in s] + [(0, 0, s[-1][2] if s else "geste", 0.0)]

    def lerne(self, name, koerper):
        n = name_norm(name)
        if not n or n in FEST or n in ALIAS:
            raise ValueError("Name fehlt oder ist eine feste Geste: %r" % name)
        schritte = parse_koerper(koerper, self.bekannt())
        self.gelernt[n] = {"schritte": [list(s) for s in schritte], "worte": str(koerper)[:300], "gelernt": time.time(), "benutzt": 0}
        self.speichern()
        return n, schritte

    def vergiss(self, name):
        n = name_norm(name)
        if n in self.gelernt:
            del self.gelernt[n]
            self.speichern()
            return True
        return False

    def liste(self):
        return {"fest": sorted(FEST), "gelernt": {k: {"schritte": len(v["schritte"]), "worte": v.get("worte", ""), "benutzt": v.get("benutzt", 0)} for k, v in self.gelernt.items()}}


def absolut(schritte, basis, pan_rechts_plus=True, tilt_oben_plus=True, klemme=None):
    """relative semantische Schritte -> absolute Zielposen [(pan, tilt, tempo, halt_s)] ab basis=(pan, tilt)"""
    out = []
    for r, o, tempo, halt in schritte:
        pan = basis[0] + (r if pan_rechts_plus else -r)
        tilt = basis[1] + (o if tilt_oben_plus else -o)
        if klemme:
            pan, tilt = klemme(pan, tilt)
        out.append((float(pan), float(tilt), tempo, float(halt)))
    return out


def polaritaet(antwort):
    """Ja/Nein am Anfang einer gesprochenen Antwort -> 'nicken' | 'schuetteln' | None (nur klare Faelle, kein Raten)"""
    t = norm(antwort)[:60]
    if re.match(r"^(ja|genau|richtig|stimmt|klar|naturlich|selbstverstandlich|sicher|yes|jawohl)\b", t):
        return "nicken"
    if re.match(r"^(nein|nee|no|leider nicht|nicht wirklich|keineswegs|falsch|stimmt nicht)\b", t):
        return "schuetteln"
    return None
