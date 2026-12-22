"""gespraech.py -- Gespraech ueber den Kopf, wie ein lebendes Gegenueber:
  hoeren    Aeusserungen des Ohr-Dienstes (self.db, nur lesend, Text von Whisper); weitergegeben wird NUR, was Machine God anspricht
            (Name im Satz, oder eine Folgefrage binnen FOLGE_S nach seiner Antwort); Modus in hoeren.json: angesprochen (Standard) | alles | aus
  denken    der Geist (mgd-mind, Claude als Machine God) antwortet im Gespraechsfaden "stimme"; seine [kopf: ...]-Anweisungen fuehrt er selbst aus
  ansehen   vor der Antwort schaut der Kopf den Sprecher an (bekannte Person per Stimme, sonst das sprechende Gesicht); 15 s danach darf der eigene Blick weiter
  nicken    beginnt die Antwort mit Ja/Nein, nickt oder schuettelt der Kopf (gesten.polaritaet), sofern der Geist nicht selbst schon eine Geste gab
  sprechen  Stimm-Server :8886 (Piper + WORLD-Vocoder) -> WAV -> pw-play auf den Rechner-Lautsprecher (die PIXY hat nur ein Mikrofon, keinen Lautsprecher)
  pruefen   eigene Stimme: Probesatz abspielen, gleichzeitig das PIXY-Mikro mitlesen (RAM), Pegel gegen Grundpegel (hoert man etwas?), Whisper ueber
            den Stimm-Server (versteht man es? Wortfehlerrate) -> nicht hoerbar: stumm aufheben / lauter (bis 0.85); nicht verstanden: klarere Stimme (human_hq),
            dann die alte (monster). Bestes Ergebnis bleibt in stimme.json. Es werden nur Zahlen gespeichert, nie Abschriften.
Ehrliche Grenzen: Objekte im Raum kennt der Kopf nicht (nur Gesichter), also kann er Dinge, die er nennt, nicht ansehen; der Ohr-Dienst transkribiert
unter Last verzoegert (Sekunden), und Whisper kann Fremdgeraeusche als Worte deuten."""
import io
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.request
import wave

import numpy as np

import gesten
import stimme as STM

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
RUN = os.environ.get("PIXY_KOPF_RUN") or ("/run/user/%d/pixy-kopf" % os.getuid())
MIND = "http://127.0.0.1:%s" % os.environ.get("MGD_MIND_PORT", "8889")
STIMME_URL = "http://127.0.0.1:%s" % os.environ.get("MGD_VOICE_PORT", "8886")
GUI = "http://127.0.0.1:%s" % os.environ.get("MGD_GUI_PORT", "8867")
HOEREN_DATEI = os.path.join(DATA, "hoeren.json")
STIMME_DATEI = os.path.join(DATA, "stimme.json")
PROTOKOLL = os.path.join(DATA, "gespraech.jsonl")
NAMEN = ("machine god", "maschinengott", "maschinen gott", "machinegod", "maschine god", "hey gott", "hallo gott", "frankenstein", "mg")
FOLGE_S = 25.0
PROBE = "Hallo Andreas, hier spricht der Kopf auf deinem Schreibtisch. Hörst du mich gut und verstehst du mich?"   # ohne Zahlen und ohne englischen Namen: Whisper schreibt 'Marine Gott' und '1, 2, 3'
ZAHL = {"0": "null", "1": "eins", "2": "zwei", "3": "drei", "4": "vier", "5": "funf", "6": "sechs", "7": "sieben", "8": "acht", "9": "neun", "10": "zehn"}
SR = 16000
HUELLE_S = 0.05                                          # Huellkurven-Fenster fuer die Selbstpruefung
KORR_MIN = 0.45                                          # ab dieser Huellkurven-Korrelation gilt die eigene Stimme als im Raum gehoert (Rauschen allein: gemessen < 0.3)
VOR_S, NACH_S = 2.0, 1.5                                 # Aufnahme beginnt 2 s vor dem Sprechen (Grundpegel) und laeuft 1,5 s nach (Anlaufzeit der Aufnahme)
LAUT_MAX = 0.85


def _n(t):
    return gesten.norm(t)


def wer(soll, ist):
    """Wortfehlerrate (Levenshtein auf Woertern, normalisiert); 1.0 wenn nichts erkannt"""
    a = [ZAHL.get(w, w) for w in re.sub(r"[^a-z0-9 ]", " ", _n(soll)).split()]
    b = [ZAHL.get(w, w) for w in re.sub(r"[^a-z0-9 ]", " ", _n(ist)).split()]
    if not a:
        return 0.0
    if not b:
        return 1.0
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
            prev = cur
    return round(min(1.0, d[len(b)] / len(a)), 3)


def _rms(x):
    return float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0


def normiert(pcm, ziel=0.5):
    """Mikro-Aufnahme auf normalen Pegel heben (Spitze 99,5 % -> ziel), Gleichanteil weg: der Lautsprecher kommt am PIXY-Mikro leise an (gemessen p95 0,03)"""
    x = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32)
    if not len(x):
        return pcm
    x = x - float(x.mean())
    spitze = float(np.percentile(np.abs(x), 99.5))
    if 0 < spitze < ziel * 32767:
        x = x * min(30.0, ziel * 32767 / spitze)
    return np.clip(x, -32767, 32767).astype(np.int16).tobytes()


def wav_signal(wav):
    """WAV -> (float32 mono -1..1, Abtastrate); leer bei Fehler oder fremder Breite"""
    try:
        with wave.open(io.BytesIO(wav)) as r:
            sr, ch, sw = r.getframerate(), r.getnchannels(), r.getsampwidth()
            raw = r.readframes(r.getnframes())
        if sw != 2 or not raw:
            return np.zeros(0, np.float32), sr or SR
        x = np.frombuffer(raw[: len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
        return x, sr
    except Exception:
        return np.zeros(0, np.float32), SR


def huellkurve(x, sr, fenster=HUELLE_S):
    """RMS-Huellkurve in Fenstern von `fenster` s (Standard 50 ms) -> float32-Array"""
    n = int(fenster * sr)
    m = len(x) // n if n > 0 else 0
    if m < 1:
        return np.zeros(0, np.float32)
    return np.sqrt(np.mean(x[: m * n].reshape(m, n) ** 2, axis=1)).astype(np.float32)


def finde_wiedergabe(rec, soll):
    """Wo in der Aufnahme (Huellkurve rec) liegt das Gespielte (Huellkurve soll)? -> (Fenster-Index, Korrelation)
    Pearson-Korrelation der beiden Huellkurven ueber alle Verschiebungen: robust gegen die Anlaufzeit von ffmpeg/PipeWire (gemessen 0..2 s) und gegen
    Regelautomatik im Mikro. Flache Soll-Huellkurve (Testton): lautestes Fenster, Korrelation None (dann zaehlt nur der Pegel)."""
    M, N = len(soll), len(rec)
    if M < 4 or N < M + 1:
        return 0, None
    lags = N - M + 1
    s = soll - soll.mean()
    ss = float(np.sqrt((s ** 2).sum()))
    if ss < 1e-4 * M:
        summen = np.array([float(rec[i:i + M].sum()) for i in range(lags)])
        return int(summen.argmax()), None
    best, best_r = 0, -1.0
    for i in range(lags):
        w = rec[i:i + M]
        w = w - w.mean()
        sw = float(np.sqrt((w ** 2).sum()))
        r = float((s * w).sum()) / (ss * sw) if sw > 1e-9 else 0.0
        if r > best_r:
            best, best_r = i, r
    return best, round(max(0.0, best_r), 3)


def wav_dauer(wav):
    try:
        with wave.open(io.BytesIO(wav)) as r:
            return r.getnframes() / float(r.getframerate() or 1)
    except Exception:
        return 0.0


def sprechbar(text):
    """Antworttext fuer die Stimme: Markdown, Listenzeichen, Links, uebrig gebliebene Anweisungen weg"""
    t = re.sub(r"\[kopf:[^\]]*\]", " ", text or "", flags=re.I)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"https?://\S+", "Link", t)
    t = re.sub(r"^\s*[-*•]\s+", "", t, flags=re.M)
    t = re.sub(r"[*_#>|]+", " ", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t).strip()
    return t[:900]


class Hoeren:
    def __init__(self, db=None, modus_datei=HOEREN_DATEI, gui=GUI, uhr=time.time):
        self.db = db or STM.SELF_DB
        self.modus_datei, self.gui, self.uhr = modus_datei, gui, uhr
        self.modus = self._lade_modus()
        self.last_id = None
        self._name = ("", 0.0)
        self.gelesen = 0

    def _lade_modus(self):
        try:
            m = json.load(open(self.modus_datei)).get("modus")
            return m if m in ("angesprochen", "alles", "aus") else "angesprochen"
        except Exception:
            return "angesprochen"

    def setze_modus(self, m):
        if m not in ("angesprochen", "alles", "aus"):
            raise ValueError("Modus: angesprochen | alles | aus")
        self.modus = m
        os.makedirs(os.path.dirname(self.modus_datei), mode=0o700, exist_ok=True)
        tmp = self.modus_datei + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"modus": m, "ts": self.uhr()}, fh)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.modus_datei)

    def zweitname(self):
        """der selbstgewaehlte zweite Name aus der Machine-God-Oberflaeche (/api/name), 2 min gepuffert, fail-silent"""
        if self.uhr() - self._name[1] < 120:
            return self._name[0]
        name = ""
        try:
            d = json.load(urllib.request.urlopen(self.gui + "/api/name", timeout=1.5))
            for k in ("name", "zweitname", "second_name", "chosen"):
                v = d.get(k) if isinstance(d, dict) else None
                if isinstance(v, str) and 2 <= len(v.strip()) <= 30:
                    name = v.strip()
                    break
        except Exception:
            pass
        self._name = (name, self.uhr())
        return name

    def angesprochen(self, text, partner_bis=0.0, jetzt=None):
        if self.modus == "aus":
            return False
        if self.modus == "alles":
            return True
        t = _n(text)
        namen = list(NAMEN)
        z = _n(self.zweitname())
        if len(z) >= 2:
            namen.append(z)
        for n in namen:
            if re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", t):
                return True
        return (jetzt or self.uhr()) < partner_bis

    def neue(self):
        """neue Mikro-Aeusserungen mit Text -> [{id, ts, text, speaker, dur, flags}]; beim Start wird nichts Altes nachgeholt.
        Eine frische Zeile ohne Text (Whisper noch nicht fertig) haelt die Reihe bis zu 25 s an, damit nichts uebersprungen wird."""
        try:
            c = sqlite3.connect("file:%s?mode=ro" % self.db, uri=True, timeout=5)
        except sqlite3.Error:
            return []
        try:
            if self.last_id is None:
                r = c.execute("SELECT COALESCE(MAX(id),0) FROM utterance").fetchone()
                self.last_id = r[0]
                return []
            rows = c.execute("SELECT id,ts,text,speaker,dur_ms,flags FROM utterance WHERE id>? AND source='mic' ORDER BY id LIMIT 40", (self.last_id,)).fetchall()
        except sqlite3.Error:
            return []
        finally:
            c.close()
        out = []
        jetzt = self.uhr()
        for uid, ts, text, speaker, dur, flags in rows:
            if text is None and jetzt - (ts or 0) < 25:
                break
            self.last_id = uid
            self.gelesen += 1
            out.append({"id": uid, "ts": ts or 0.0, "text": text or "", "speaker": speaker or "unknown", "dur": (dur or 0) / 1000.0, "flags": flags or ""})
        return out


class Stimme:
    """Sprechen und Selbstpruefung. Die Werkzeuge (tts, spiele, aufnahme, stt, lautstaerke) sind Attribute, damit Tests sie ersetzen koennen."""

    def __init__(self, url=STIMME_URL, datei=STIMME_DATEI, run=RUN, uhr=time.time):
        self.url, self.datei, self.run, self.uhr = url, datei, run, uhr
        self.stand_ = {"modus": None, "lautstaerke": None, "pruefungen": 0, "letzte": None}
        try:
            d = json.load(open(self.datei))
            if isinstance(d, dict):
                self.stand_.update(d)
        except Exception:
            pass
        self.spricht_von = self.spricht_bis = 0.0           # Zeitfenster der eigenen Stimme aus dem Lautsprecher (Ohr-Zeilen darin werden verworfen)
        self.gesprochen = 0
        self.schlaf = time.sleep
        self.fehler = None
        self.lock = threading.Lock()
        self.tts, self.spiele, self.aufnahme, self.stt = self._tts, self._spiele, self._aufnahme, self._stt
        self.lautstaerke, self.setze_lautstaerke, self.sinks = self._lautstaerke, self._setze_lautstaerke, self._sinks
        self._sink_override = None                           # waehrend der Kalibrierung: anderen Ausgang probieren (z. B. HDMI-Monitor statt Klinke)

    # ---------------------------------------------------------------- Werkzeuge
    def _tts(self, text, modus=None, timeout=90):
        body = json.dumps({"text": text, **({"mode": modus} if modus else {})}).encode()
        req = urllib.request.Request(self.url + "/tts", data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                wav = r.read()
            self.fehler = None
            return wav if wav[:4] == b"RIFF" else None
        except urllib.error.HTTPError as e:
            self.fehler = "stimm-server %d%s" % (e.code, " (voice_blocked: Andreas hat die Stimme gesperrt)" if e.code == 403 else "")
        except Exception as e:
            self.fehler = "stimm-server nicht erreichbar (%s)" % type(e).__name__
        return None

    def _spiele(self, wav):
        """WAV auf den Standard-Ausgang (pw-play, blockierend) -> Dauer s"""
        os.makedirs(self.run, mode=0o700, exist_ok=True)
        p = os.path.join(self.run, "sprich.wav")
        with open(p, "wb") as fh:
            fh.write(wav)
        os.chmod(p, 0o600)
        dauer = wav_dauer(wav)
        self.spricht_von = self.uhr()
        self.spricht_bis = self.spricht_von + dauer + 0.8
        sink = self._sink_override or self.stand_.get("sink")
        try:
            subprocess.run(["pw-play"] + (["--target", str(sink)] if sink else []) + [p], capture_output=True, timeout=dauer + 15)
        finally:
            try:
                os.remove(p)
            except OSError:
                pass
        return dauer

    def _aufnahme(self, dauer):
        """Mikro (Standardquelle) dauer s lang in den Arbeitsspeicher lesen: 16 kHz mono s16le, nichts auf die Platte"""
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-i", "@DEFAULT_SOURCE@", "-ac", "1", "-ar", str(SR), "-t", "%.2f" % dauer, "-f", "s16le", "-"]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=dauer + 10)
            return r.stdout
        except Exception:
            return b""

    def _stt(self, pcm, timeout=90):
        req = urllib.request.Request(self.url + "/stt", data=pcm, headers={"Content-Type": "application/octet-stream", "X-Sample-Rate": str(SR), "X-Speechgate": "off"})   # eigener Probesatz: der Husten-Filter des Servers (Stimmhaftigkeit) verwirft Lautsprecherschall im Raum, Whisper selbst versteht ihn
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return str(json.loads(r.read().decode() or "{}").get("text") or "")
        except Exception as e:
            self.fehler = "stt: %s" % type(e).__name__
            return ""

    def _sink_ziel(self):
        sink = self._sink_override or self.stand_.get("sink")
        return str(sink) if sink else "@DEFAULT_AUDIO_SINK@"

    def _sinks(self):
        """alle Ausgaenge: [(id, name, vol, ist_standard)] aus `wpctl status`, Abschnitt Sinks"""
        try:
            out = subprocess.run(["wpctl", "status"], capture_output=True, text=True, timeout=5).stdout
        except Exception:
            return []
        res, drin = [], False
        for line in out.splitlines():
            if "Sinks:" in line:
                drin = True
                continue
            if drin and ("Sources:" in line or "Filters:" in line):
                break
            m = re.search(r"(\*)?\s*(\d+)\.\s+(.+?)\s*\[vol:\s*([0-9.]+)", line) if drin else None
            if m:
                res.append((int(m.group(2)), m.group(3).strip(), float(m.group(4)), m.group(1) == "*"))
        return res

    def _lautstaerke(self):
        """-> (0..1 oder None, stumm) des benutzten Ausgangs"""
        try:
            out = subprocess.run(["wpctl", "get-volume", self._sink_ziel()], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r"Volume:\s*([0-9.]+)", out)
            return (float(m.group(1)) if m else None), ("MUTED" in out)
        except Exception:
            return None, False

    def _setze_lautstaerke(self, v, sink=None):
        v = max(0.1, min(LAUT_MAX, float(v)))
        ziel = str(sink) if sink else self._sink_ziel()
        try:
            subprocess.run(["wpctl", "set-mute", ziel, "0"], capture_output=True, timeout=5)
            subprocess.run(["wpctl", "set-volume", ziel, "%.2f" % v], capture_output=True, timeout=5)
            return True
        except Exception:
            return False

    # ---------------------------------------------------------------- Sprechen
    def sprich(self, text, modus=None):
        text = sprechbar(text)
        if not text:
            return {"ok": False, "grund": "nichts zu sagen"}
        with self.lock:
            wav = self.tts(text, modus or self.stand_.get("modus"))
            if wav is None:
                return {"ok": False, "grund": self.fehler or "keine Stimme"}
            dauer = self.spiele(wav)
            self.gesprochen += 1
        return {"ok": True, "dauer_s": round(dauer, 1), "bytes": len(wav), "modus": modus or self.stand_.get("modus") or "server"}

    # ---------------------------------------------------------------- Selbstpruefung
    def pruefe(self, satz=PROBE, modus=None):
        """einmal: Probesatz sprechen und gleichzeitig mithoeren -> nur Zahlen (keine Abschrift)"""
        vol, stumm = self.lautstaerke()
        wav = self.tts(satz, modus)
        if wav is None:
            return {"ok": False, "grund": self.fehler or "keine Stimme", "lautstaerke": vol, "stumm": stumm}
        dauer = wav_dauer(wav)
        vor, nach = VOR_S, NACH_S
        rec = {}

        def auf():
            rec["pcm"] = self.aufnahme(vor + dauer + nach)
        th = threading.Thread(target=auf, daemon=True)
        th.start()
        self.schlaf(vor)
        with self.lock:
            self.spiele(wav)
        th.join(timeout=vor + dauer + nach + 12)
        pcm = rec.get("pcm") or b""
        x = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32) / 32768.0
        if len(x) < SR * (vor + 0.5):
            return {"ok": False, "grund": "Mikro liefert nichts (Aufnahme %.1f s)" % (len(x) / SR), "lautstaerke": vol, "stumm": stumm}
        # wo liegt das Gespielte in der Aufnahme? (Huellkurven-Korrelation statt fester Zeiten: Anlauf der Aufnahme schwankt, gemessen 0..2 s)
        soll, soll_sr = wav_signal(wav)
        lag, korr = finde_wiedergabe(huellkurve(x, SR), huellkurve(soll, soll_sr))
        t0 = lag * HUELLE_S
        a, b = int(t0 * SR), int((t0 + dauer) * SR)
        waehrend = x[a:b]
        pegel = float(np.percentile(np.abs(waehrend), 95)) if len(waehrend) else 0.0
        ausser = np.concatenate([x[: a], x[b:]])
        f = int(0.8 * SR)
        grund = min(_rms(ausser[i:i + f]) for i in range(0, len(ausser) - f + 1, f // 2)) if len(ausser) >= f else _rms(x[:f])
        if korr is None:
            gehoert = bool(pegel >= max(0.006, 3.0 * grund))                       # Testton ohne Huellkurve: nur der Pegel zaehlt
        else:
            gehoert = bool(korr >= KORR_MIN and pegel >= 0.001)                       # Raumboden am PIXY-Mikro gemessen 0.0002
        text = self.stt(normiert(pcm[max(0, int((t0 - 0.4) * SR)) * 2: int((t0 + dauer + 0.6) * SR) * 2])) if gehoert else ""
        w = wer(satz, text)
        return {"ok": True, "gehoert": gehoert, "verstanden": bool(gehoert and w <= 0.35), "wer": w, "pegel": round(pegel, 4), "grundpegel": round(grund, 4),
                "korrelation": korr, "verzoegerung_s": round(t0 - vor, 2),
                "lautstaerke": vol, "stumm": stumm, "dauer_s": round(dauer, 1), "modus": modus or self.stand_.get("modus") or "server", "worte_erkannt": len(text.split()),
                "ausgang": self._sink_override or self.stand_.get("sink") or "standard"}

    def pruefe_und_kalibriere(self, satz=PROBE):
        """pruefen; nicht hoerbar -> Stummschaltung aufheben, lauter (0.6/0.75/0.85), dann jeden anderen Ausgang (HDMI-Monitor statt Klinke) probieren;
        nicht verstanden -> klarere Stimme (human_hq), dann monster. Bestes bleibt (stimme.json). Boxen, die aus oder abgesteckt sind, kann nur Andreas einschalten."""
        versuche = [self.pruefe(satz, self.stand_.get("modus"))]
        r = versuche[-1]
        if not r.get("ok"):
            self._merke(None, versuche)
            return {"ok": False, "grund": r.get("grund"), "versuche": 1, "lautstaerke": r.get("lautstaerke")}
        massnahmen = []
        if not r["gehoert"]:
            vol = r.get("lautstaerke") or 0.0
            stufen = ([vol or 0.5] if r.get("stumm") else []) + [v for v in (0.6, 0.75, LAUT_MAX) if v > vol + 0.04]
            for v in stufen[:3]:
                self.setze_lautstaerke(v)
                massnahmen.append("lautstaerke %.2f" % v)
                r = self.pruefe(satz, self.stand_.get("modus"))
                versuche.append(r)
                if r.get("ok") and r["gehoert"]:
                    break
        if r.get("ok") and not r["gehoert"]:
            benutzt = self.stand_.get("sink")
            for sid, name, _v, standard in self.sinks():
                if (benutzt is None and standard) or (benutzt is not None and str(sid) == str(benutzt)):
                    continue                                         # der schon benutzte Ausgang
                self._sink_override = sid
                self.setze_lautstaerke(0.7, sid)
                massnahmen.append("ausgang %s (%s)" % (sid, name[:40]))
                r = self.pruefe(satz, self.stand_.get("modus"))
                versuche.append(r)
                if r.get("ok") and r["gehoert"]:
                    self.stand_["sink"] = sid
                    break
            self._sink_override = None
        if r.get("ok") and r["gehoert"] and not r["verstanden"]:
            for m in ("human_hq", "monster"):
                if m == (self.stand_.get("modus") or "server"):
                    continue
                massnahmen.append("stimme %s" % m)
                r2 = self.pruefe(satz, m)
                versuche.append(r2)
                if r2.get("ok") and r2["verstanden"]:
                    break
        gute = [v for v in versuche if v.get("ok")]
        best = min(gute, key=lambda v: (not v["gehoert"], not v["verstanden"], v["wer"])) if gute else None
        self._merke(best, versuche, massnahmen)
        return {"ok": True, "ergebnis": best, "versuche": len(versuche), "massnahmen": massnahmen,
                "verlauf": [{k: v.get(k) for k in ("gehoert", "verstanden", "wer", "pegel", "korrelation", "verzoegerung_s", "lautstaerke", "modus", "ausgang")} for v in versuche]}

    def _merke(self, best, versuche, massnahmen=()):
        self.stand_["pruefungen"] = int(self.stand_.get("pruefungen") or 0) + 1
        self.stand_["ts"] = self.uhr()
        if best:
            if best.get("verstanden") and best.get("modus") not in (None, "server"):
                self.stand_["modus"] = best["modus"]
            if best.get("gehoert") and best.get("lautstaerke") is not None:
                self.stand_["lautstaerke"] = best["lautstaerke"]
            self.stand_["letzte"] = {k: best.get(k) for k in ("gehoert", "verstanden", "wer", "pegel", "lautstaerke", "modus", "ausgang")}
            self.stand_["letzte"]["massnahmen"] = list(massnahmen)
        else:
            self.stand_["letzte"] = {"gehoert": False, "verstanden": False, "grund": (versuche[-1] or {}).get("grund")}
        self._speichern()

    def _speichern(self):
        try:
            os.makedirs(os.path.dirname(self.datei), mode=0o700, exist_ok=True)
            tmp = self.datei + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(self.stand_, fh)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.datei)
        except OSError:
            pass

    def setze_modus(self, m):
        self.stand_["modus"] = m or None
        self._speichern()

    def stand(self):
        d = dict(self.stand_)
        d["gesprochen"] = self.gesprochen
        d["fehler"] = self.fehler
        return d

    def zeile(self):
        """eine Zeile fuer den Geist: ob er gehoert und verstanden wird"""
        l = self.stand_.get("letzte")
        if not l:
            return "Stimme: ungeprueft"
        if l.get("grund"):
            return "Stimme: nicht pruefbar (%s)" % l["grund"]
        if not l.get("gehoert"):
            return "Stimme: NICHT hoerbar, auch auf keinem anderen Ausgang (Lautsprecher aus, stumm oder abgesteckt? nur Andreas kann sie einschalten)"
        return "Stimme: hoerbar, %s (Wortfehler %d %%%s)" % ("verstaendlich" if l.get("verstanden") else "schlecht verstaendlich", round(100 * (l.get("wer") or 0)),
                                                            (", Ausgang %s" % self.stand_["sink"]) if self.stand_.get("sink") else "")


class Gespraech:
    def __init__(self, kopfd, hoeren=None, stimme=None, mind=MIND, uhr=time.time):
        self.k = kopfd
        self.h = hoeren or Hoeren(uhr=uhr)
        self.s = stimme or Stimme(uhr=uhr)
        self.mind, self.uhr = mind, uhr
        self.partner = None            # (speaker, pid, bis)
        self.letzte = None
        self.n = {"gehoert": 0, "angesprochen": 0, "beantwortet": 0, "gesprochen": 0, "gesten": 0, "fehler": 0}
        self.aktiv = not os.path.exists(os.path.join(DATA, "GESPRAECH_AUS"))
        self.lock = threading.Lock()

    # ---------------------------------------------------------------- Schleife
    def lauf(self):
        while not self.k.stop.is_set():
            try:
                self.takt()
            except Exception:
                traceback.print_exc()
            time.sleep(1.5)

    def takt(self):
        if not self.aktiv or self.h.modus == "aus":
            return
        jetzt = self.uhr()
        for u in self.h.neue():
            self.n["gehoert"] += 1
            if "echo" in u["flags"] or (self.s.spricht_von - 1.0 < u["ts"] < self.s.spricht_bis + 0.5):
                continue                                                   # die eigene Stimme aus dem Lautsprecher
            if not u["text"].strip():
                continue
            if not self.h.angesprochen(u["text"], self.partner[2] if self.partner else 0.0, jetzt):
                continue
            self.n["angesprochen"] += 1
            self.antworte(u["text"], u["speaker"])

    # ---------------------------------------------------------------- Hilfen
    def pid_fuer(self, speaker):
        k = self.k
        if not speaker or speaker == "unknown":
            return None
        try:
            with k.lock:
                owner = open(os.path.expanduser("~/.local/share/retina-self/OWNER")).read().strip() if os.path.exists(os.path.expanduser("~/.local/share/retina-self/OWNER")) else "andreas"
                if speaker == owner:
                    return k.owner
                r = k.personen.c.execute("SELECT person_id FROM stimmlink WHERE rself_name=? AND status='fest'", (speaker,)).fetchone()
                return r[0] if r else None
        except Exception:
            return None

    def ansehen(self, pid):
        """den Gespraechspartner ansehen: bekannte Person folgen (und suchen, falls nicht im Bild), sonst das Gesicht mit Mundbewegung"""
        k = self.k
        try:
            with k.lock:
                if getattr(k, "blick", None) is not None:
                    k.blick.mg_befehl()
                k.ziel_tid_zwang = None
                k.regler.suche_erlaubt = True
                if pid is not None:
                    k.ziel_person, k.ziel_sprecher = pid, False
                    k.regler.t_gesehen = self.uhr() - k.regler.SUCHE_NACH_S
                else:
                    k.ziel_person, k.ziel_sprecher = None, True
                k.regler.befehl_folgen()
            return "person %s" % pid if pid is not None else "sprecher"
        except Exception as e:
            return "nicht moeglich (%s)" % type(e).__name__

    def freigeben(self, nach_s=15.0):
        k = self.k
        try:
            with k.lock:
                if getattr(k, "blick", None) is not None:
                    k.blick.mg_bis = min(k.blick.mg_bis, self.uhr() + nach_s)
        except Exception:
            pass

    def _http(self, method, path, body=None, timeout=10):
        req = urllib.request.Request(self.mind + path, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")

    def frage_geist(self, text, name, timeout=70.0):
        """-> (antwort, engine, dauer_s, fehler)"""
        t0 = self.uhr()
        frage = ("Gehört über deinen Kopf (%s sagt): %s\n(Antworte gesprochen, in ein bis zwei kurzen Sätzen, ohne Markdown; "
                 "bei einer Ja/Nein-Frage beginne mit Ja oder Nein.)" % (name, text.strip()))
        try:
            j = self._http("POST", "/api/chat/send", {"text": frage, "conv": "stimme"})
        except Exception as e:
            return "", None, round(self.uhr() - t0, 1), "geist nicht erreichbar (%s)" % type(e).__name__
        if "error" in j:
            return "", None, round(self.uhr() - t0, 1), "geist: %s" % j["error"]
        jid, after, texte, engine = j["job"], 0, [], None
        while self.uhr() - t0 < timeout:
            time.sleep(1.0)
            try:
                p = self._http("GET", "/api/chat/poll?job=%s&after=%d" % (jid, after))
            except Exception:
                continue
            after = p.get("next", after)
            engine = p.get("engine") or engine
            for e in p.get("events", []):
                if e.get("kind") in ("text", "result") and e.get("text") and not e.get("error"):
                    texte.append(e["text"])
            if p.get("done"):
                break
        else:
            try:
                self._http("POST", "/api/chat/cancel", {"job": jid})
            except Exception:
                pass
            return "", engine, round(self.uhr() - t0, 1), "geist zu langsam (> %d s)" % int(timeout)
        return (texte[-1] if texte else ""), engine, round(self.uhr() - t0, 1), (None if texte else "geist ohne Antwort")

    # ---------------------------------------------------------------- ein Wortwechsel
    def antworte(self, text, speaker="unknown", sprechen=True, mit_text=False):
        t0 = self.uhr()
        pid = self.pid_fuer(speaker)
        blick = self.ansehen(pid)
        try:
            name = self.k.personen.anzeige(pid) if pid is not None else ("Stimme %s" % speaker if speaker and speaker != "unknown" else "jemand Unbekanntes")
        except Exception:
            name = speaker or "jemand"
        antwort, engine, dauer, fehler = self.frage_geist(text, name)
        res = {"ts": round(t0), "sprecher_bekannt": pid is not None, "blick": blick, "engine": engine, "geist_s": dauer, "antwort_zeichen": len(antwort or ""),
               "fehler": fehler, "gesprochen": False, "geste": None}
        if antwort:
            pol = gesten.polaritaet(antwort)
            if pol and not self.k.bew.geste_laeuft() and self.uhr() - getattr(self.k, "geste_zuletzt", 0.0) > 5.0:
                try:
                    import befehle
                    with self.k.lock:
                        g = befehle.geste_starten(self.k, pol)
                    if g.get("ok"):
                        res["geste"] = pol
                        self.n["gesten"] += 1
                except Exception as e:
                    res["geste_fehler"] = type(e).__name__
            if sprechen:
                sp = self.s.sprich(antwort)
                res["gesprochen"] = bool(sp.get("ok"))
                res["sprech_s"] = sp.get("dauer_s")
                res["grund"] = sp.get("grund")
                if sp.get("ok"):
                    self.n["gesprochen"] += 1
            self.freigeben(15.0)
            self.partner = (speaker, pid, self.uhr() + FOLGE_S)
            self.n["beantwortet"] += 1
            if mit_text:
                res["antwort"] = antwort
        else:
            self.n["fehler"] += 1
            self.freigeben(5.0)
        self.letzte = res
        self._protokoll(res)
        return res

    def _protokoll(self, res):
        try:
            os.makedirs(DATA, mode=0o700, exist_ok=True)
            with open(PROTOKOLL, "a") as fh:
                fh.write(json.dumps({k: v for k, v in res.items() if k != "antwort"}) + "\n")
            os.chmod(PROTOKOLL, 0o600)
        except OSError:
            pass

    def stand(self):
        return {"aktiv": self.aktiv, "hoeren": self.h.modus, "zaehler": dict(self.n), "partner_s": (round(self.partner[2] - self.uhr()) if self.partner and self.partner[2] > self.uhr() else 0),
                "letzte": self.letzte, "stimme": self.s.stand(), "stimme_zeile": self.s.zeile()}
