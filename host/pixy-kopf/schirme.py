"""schirme.py -- die Bildschirme als Blickziele des PIXY-Kopfes (Andreas 15.12. 20:48: Videos auf den Bildschirmen ueber die Retina ansehen).
Was auf einem Schirm laeuft, kommt NUR aus der Retina-Bildschirmsicht (Text/Zahlen der freigegebenen Geraete 'Bildschirm 1-4'), nie aus dem Kamerabild und nie als Bild.
Sperren der Retina bleiben: hook_sicht() liefert nur bei Zustand ok/veraltet Text; sonst keine Videoerkennung. Der Kopf liefert 'ich schaue auf Schirm N'.
Blickpunkte (Pan/Tilt je Schirm): (1) einmessen (`pixy-kopf schirm hier N`), (2) gelernt: Korrelation zwischen der Bewegung auf Schirm N und der Bewegung/Helligkeit im Kamerabild je Blickzelle. Versioniert."""
import json
import math
import os
import re
import sys
import time

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
SDIR = os.path.join(DATA, "blick")
VIDEO_WORTE = re.compile(r"video|film|streaming|youtube|wiedergabe|bewegtbild|bewegt|animation", re.I)
BEW_VIDEO = 0.04               # Bewegungsanteil eines Schirms (Retina-Zahl), ab dem es 'bewegtes Bild' ist
MIN_DAUER_S = 6.0


def _atomar(p, obj):
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    tmp = p + ".tmp"
    json.dump(obj, open(tmp, "w"))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


class Schirme:
    def __init__(self, ordner=None, uhr=time.time):
        self.dir = ordner or SDIR
        self.uhr = uhr
        self.pfad = os.path.join(self.dir, "schirme.json")
        try:
            self.punkte = json.load(open(self.pfad))
        except Exception:
            self.punkte = {}
        self.seit = {}                     # N -> Beginn der Bewegung
        self.info = {}                     # N -> dict(video, bew, text)
        self.korr = {}                     # (N, zelle) -> [n, sum_x, sum_y, sum_xx, sum_yy, sum_xy]

    # ------------------------------------------------------------ Lesen (nur Retina, mit deren Sperren)
    def lies(self, jetzt=None, state=None, hook=None):
        """state = state.json (Zahlen); hook = Ergebnis von retina_sicht.hook_sicht() (Text, gesperrt -> None/nicht ok). -> self.info"""
        jetzt = self.uhr() if jetzt is None else jetzt
        if hook is not None and hook.get("zustand") not in ("ok", "veraltet"):
            self.info, self.seit = {}, {}                    # Retina gesperrt/pausiert: nichts ableiten
            return self.info
        texte, aendert = {}, set()
        for z in ((hook or {}).get("zeilen") or []) + ((hook or {}).get("bild") or []):
            m = re.match(r"^Schirm\s*(\d+)\s*:\s*(.*)$", str(z))
            if m:
                texte[int(m.group(1))] = (texte.get(int(m.group(1)), "") + " " + m.group(2)).strip()
        for z in (hook or {}).get("live") or []:
            m = re.match(r"^Schirm\s*(\d+)\s*:\s*aendert sich", str(z))
            if m:
                aendert.add(int(m.group(1)))
        neu = {}
        for k, v in (state or {}).items():
            m = re.match(r"^schirm(\d+)$", k)
            if not m or not isinstance(v, dict) or not v.get("aktiv"):
                continue
            n = int(m.group(1)) + 1                           # state: schirm0..3 -> Schirm 1..4 (wie die Retina-Zeilen)
            bew = float(v.get("bewegung") or 0.0)
            text = texte.get(n) or ""
            if "[hidden" in text or "sensitive" in text:      # gesperrte Bereiche bleiben gesperrt
                continue
            bewegt = bew >= BEW_VIDEO or bool(VIDEO_WORTE.search(text))
            if bewegt:
                self.seit.setdefault(n, jetzt)
            else:
                self.seit.pop(n, None)
            video = bewegt and jetzt - self.seit.get(n, jetzt) >= MIN_DAUER_S
            neu[n] = {"video": video, "bew": bew, "text": text[:160]}
        self.info = neu
        return neu

    def ziele(self):
        """Schirme, auf denen ein Video laeuft UND deren Blickpunkt bekannt ist: [(N, pan, tilt, text)]"""
        out = []
        for n, i in self.info.items():
            p = self.punkte.get(str(n))
            if i["video"] and p:
                out.append((n, float(p["pan"]), float(p["tilt"]), i["text"]))
        return out

    # ------------------------------------------------------------ Blickpunkte
    def setze(self, n, pan, tilt, quelle="einmessen"):
        v = max([p.get("version", 0) for p in self.punkte.values()] or [0]) + 1
        self.punkte[str(n)] = {"pan": round(float(pan), 1), "tilt": round(float(tilt), 1), "quelle": quelle, "version": v, "t": int(self.uhr())}
        _atomar(self.pfad, self.punkte)
        _atomar(os.path.join(self.dir, "schirme-v%03d.json" % v), self.punkte)       # Rueckweg: jede Version bleibt
        return self.punkte[str(n)]

    def loeschen(self, n):
        self.punkte.pop(str(n), None)
        _atomar(self.pfad, self.punkte)

    # ------------------------------------------------------------ Lernen aus Korrelation
    def probe(self, zelle, cam_bew, schirm_bews):
        """eine Messung: Kamerabild-Bewegung/Helligkeitsaenderung bei Blick in `zelle`, gleichzeitig Bewegung je Schirm {N: bew}"""
        for n, b in schirm_bews.items():
            s = self.korr.setdefault((n, zelle), [0, 0.0, 0.0, 0.0, 0.0, 0.0])
            s[0] += 1
            s[1] += b
            s[2] += cam_bew
            s[3] += b * b
            s[4] += cam_bew * cam_bew
            s[5] += b * cam_bew

    @staticmethod
    def _r(s):
        n = s[0]
        if n < 8:
            return None
        cov = s[5] / n - (s[1] / n) * (s[2] / n)
        vx = s[3] / n - (s[1] / n) ** 2
        vy = s[4] / n - (s[2] / n) ** 2
        return None if vx < 1e-8 or vy < 1e-8 else cov / math.sqrt(vx * vy)

    def lerne(self, min_n=30, min_r=0.3, abstand=1.5):
        """Blickpunkt je Schirm = Zelle mit der staerksten Korrelation, wenn eindeutig (r >= min_r, n >= min_n, r >= abstand * zweitbeste). -> Liste neuer/geaenderter Punkte"""
        out = []
        for n in {k[0] for k in self.korr}:
            rs = sorted(((self._r(s), c, s[0]) for (nn, c), s in self.korr.items() if nn == n if self._r(s) is not None), reverse=True)
            if not rs or rs[0][0] is None or rs[0][0] < min_r or rs[0][2] < min_n:
                continue
            if len(rs) > 1 and rs[0][0] < abstand * max(rs[1][0], 0.05):
                continue
            c = rs[0][1]
            alt = self.punkte.get(str(n))
            if alt and alt.get("quelle") == "einmessen":
                continue                                        # von Hand eingemessene Punkte ueberschreibt das Lernen nie
            if alt and abs(alt["pan"] - c[0]) < 1 and abs(alt["tilt"] - c[1]) < 1:
                continue
            out.append((n, self.setze(n, c[0], c[1], "gelernt")))
        return out
