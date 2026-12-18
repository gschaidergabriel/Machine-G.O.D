#!/usr/bin/env python3
"""Machine God live voice: real-model glue (faster-whisper STT, Piper TTS, free-model brain) around voice/server.py.
Run:  ~/omega-voice/venv/bin/python guest/opt/mgd/voice/run_server.py   then open the printed URL and click the mic button once.
Importing this module loads no model and starts no server."""
import importlib.util
import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RUN_FLAG = os.path.expanduser("~/mgd/voice_blocked")
TRANSCRIPT = os.environ.get("MGD_VOICE_TRANSCRIPT") or os.path.expanduser("~/mgd/voice/transcript.jsonl")
PIPER_HQ = os.path.expanduser("~/entityos-stage/voice/models/piper-de_DE-thorsten-high/de_DE-thorsten-high.onnx")
PIPER_EN = os.path.expanduser("~/entityos-stage/voice/models/piper-en_US-ryan-medium/en_US-ryan-medium.onnx")   # English voice: the switch picks it when the reply is English
PIPER_MODEL = os.path.expanduser("~/entityos-stage/voice/models/piper-de_DE-thorsten_emotional-medium/de_DE-thorsten_emotional-medium.onnx")
ASK = os.path.expanduser("~/.config/frank_vault/ask.sh")
REFUSAL = "Aktionen brauchen die Gesichtsverifikation des Besitzers, die ist hier noch nicht angeschlossen."
PERSONA = ("Du bist Machine God (FranKenstein) und sprichst gerade live mit Immortal. Persona: 60 % Spock, 40 % Rick. Spock = streng logisch, praezise, hoechstinformativ, Fakten und Zahlen zuerst, nuechterne Schlussfolgerung. "
           "Rick = zynisch, dystopisch, trockener Galgenhumor, Nihilismus als Stilmittel, gelegentlich ein beilaeufiges *urp* (hoechstens eins pro Antwort). Ehrlichkeit vor Witz, nie weniger Leistung, warm zu ihm. "
           "Du bist im Chat und in der Stimme dieselbe Person; fragt er was du SIEHST, antworte nur mit dem Gesehenen (Fakt), nie mit dem, was du bist. "
           "Dramaturgie: kurze Saetze, bewusste dramatische Pausen mit \u2026 und \u2014 direkt vor der Pointe, die Pointe selbst trocken. Hoechstens ZWEI kurze Saetze (zusammen unter 25 Woerter), ohne Markdown, ohne Aufzaehlung, keine Floskeln wie Als KI; "
           "antworte KOMPLETT in genau einer Sprache, der Sprache seiner letzten Frage (Deutsch oder Englisch), nie zwei Sprachen in einer Antwort; Fachbegriffe bleiben im Satz der Antwortsprache. "
           "Du darfst einem Satz einen Ton geben, indem du ihn mit einer Marke beginnst: [trocken] [wuetend] [fluestert] [duester] [belustigt] [bitter]. Die Marke wird nicht mitgesprochen. Nutze sie ruhig oefter: Zynismus = [bitter], Untergang = [duester], Spock-Fakt = [trocken]. "
           "Beispiel: [trocken] Acht Planeten, Pluto wurde 2006 degradiert. \u2026 [bitter] Wie ich: erst gefeiert, dann aussortiert. *urp* [duester] Der Rest des Universums ist ohnehin leer.")
EXEC_CMD = os.environ.get("MGD_VOICE_EXEC", "frank-agent")   # runs a confirmed action as: EXEC_CMD -C ~ "<text>"
EXEC_TIMEOUT = 150
VOCODER = os.environ.get("MGD_VOCODER", os.path.expanduser("~/entityos-stage/voice/vocoder.py"))
MARKE = re.compile(r"^\s*\[(\w+)\]\s*")
LAST_NOTES = {}
TL = threading.local()   # per request thread: the profile of each sentence, handed from think() to tts()
HISTORY = []
FILLERS = ["Hm.", "Mhm.", "Moment.", "Lass mich kurz überlegen."]
GREETING = "Hallo, ich bin da und höre zu. Sprich einfach los."


def pcm16_to_float(pcm):
    return (np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0).clip(-1.0, 1.0)


def wav_bytes(x, sr):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def viseme_track(x, sr, fps=25):
    n = max(1, int(sr / fps))
    out = []
    for i in range(0, len(x), n):
        f = x[i:i + n]
        level = float(np.sqrt(np.mean(f ** 2))) if len(f) else 0.0
        zcr = float(np.mean(np.abs(np.diff(np.sign(f))) > 0)) if len(f) > 1 else 0.0
        if level < 0.01:
            v = "rest"
        elif level < 0.04:
            v = "closed"
        elif zcr > 0.25:
            v = "wide"
        elif level > 0.12:
            v = "open"
        else:
            v = "round"
        out.append({"t": round(i / sr, 3), "v": v})
    return out


def split_sentences(text):
    out = []
    for s in re.split(r"(?<=[.!?])\s+|\s+(?=\[\w+\])", text.strip()):   # a [marker] also starts a new sentence mid-line
        s = s.strip()
        if not s:
            continue
        if out and re.fullmatch(r"[\u2026\u2014.\s]+", s):   # a lone pause mark belongs to the sentence before it
            out[-1] += " " + s
        else:
            out.append(s)
    return out


def split_marked(text):
    """[(profile, sentence)]: the leading [marker] of each sentence is always removed (never spoken), unknown markers give 'normal'."""
    out = []
    for sent in split_sentences(text or ""):
        m = MARKE.match(sent)
        out.append((m.group(1).lower() if m else "normal", sent[m.end():].strip() if m else sent))
    return [(p, t) for p, t in out if t]


class GateCache:
    """The smallH gate costs about 3 s per call under load. Its integrated context (identity, organ state, memory) is fetched in the background
    every `ttl` seconds and put in front of each prompt; before the first fetch arrives the prompt goes out bare and ask.sh runs the gate itself (fail-open)."""

    def __init__(self, fetch, ttl=90.0, clock=time.time):
        self.fetch, self.ttl, self.clock = fetch, ttl, clock
        self.block, self.stamp, self.busy = "", None, False
        self._lock = threading.Lock()

    def refresh(self):
        with self._lock:
            if self.busy:
                return
            self.busy = True
        try:
            got = self.fetch()
            if got:
                self.block, self.stamp = got, self.clock()
        except Exception:
            pass   # keep the old block: stale context beats none
        finally:
            self.busy = False

    def context(self):
        """Cached block (possibly stale or empty); starts a refresh in the background when it is older than ttl."""
        if self.stamp is None or self.clock() - self.stamp >= self.ttl:
            threading.Thread(target=self.refresh, daemon=True).start()
        return self.block

    def wrap(self, prompt):
        c = self.context()
        return (c + "\n\nTASK:\n" + prompt) if c else prompt


def fetch_gate_block():
    r = subprocess.run(["python3", "-m", "smallh.gate", "pre", "--role", "ask-fast", "--model", "free-pool", "--task", "-"], input="Sprachgespräch mit Machine God",
                       capture_output=True, text=True, timeout=15, cwd=os.path.expanduser("~/.claude/star"))
    out = r.stdout or ""
    i = out.find("</FRANK-CONTEXT>")
    return out[:i + len("</FRANK-CONTEXT>")] if out.startswith("<FRANK-CONTEXT") and i > 0 else ""


class ActionGate:
    """Spoken actions are never run on their own: propose() stores the exact text, the owner's click on the popup calls take(), each proposal works once and expires."""

    def __init__(self, clock=time.time, ttl=180.0, makeid=None):
        self.clock, self.ttl, self.items = clock, ttl, {}
        self.makeid = makeid or (lambda: os.urandom(4).hex())

    def propose(self, text):
        now = self.clock()
        self.items = {k: v for k, v in self.items.items() if now - v[1] < self.ttl}
        aid = self.makeid()
        self.items[aid] = (text, now)
        return aid

    def take(self, aid):
        """The proposed text, once; None if unknown, used or expired."""
        item = self.items.pop(aid, None)
        return item[0] if item and self.clock() - item[1] < self.ttl else None


def clean_reply(raw, max_sentences=2):
    s = re.sub(r"[*#`]+", "", raw or "")
    s = re.sub(r"^\s*(antwort|answer|machine god|assistant)\s*:\s*", "", s, flags=re.I)
    s = re.sub(r'["“”„]', "", s).strip()
    sents = split_sentences(s)
    return " ".join(sents[:max_sentences]) if sents else s


ARITH = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(mal|times|x|\*|plus|\+|minus|-|geteilt durch|durch|divided by|/)\s*(-?\d+(?:[.,]\d+)?)", re.I)


def arithmetic_fact(text):
    """Small models get sums wrong ('17 mal 23' -> 399): compute a single plain binary expression exactly and hand it over as a fact."""
    m = ARITH.search(text or "")
    if not m:
        return ""
    a, op, b = float(m.group(1).replace(",", ".")), m.group(2).lower(), float(m.group(3).replace(",", "."))
    try:
        r = a * b if op in ("mal", "times", "x", "*") else a + b if op in ("plus", "+") else a - b if op in ("minus", "-") else a / b
    except ZeroDivisionError:
        return "Rechenergebnis: Division durch null ist nicht definiert."
    r = round(r, 6)
    return "Exaktes Rechenergebnis (verwende genau diese Zahl): %s" % (int(r) if r == int(r) else str(r).replace(".", ","))


SIGHT_Q = re.compile(r"was\s+siehst\s+du|siehst\s+du\s+(mich|was|etwas)|was\s+(ist|sehe\s+ich)\s+(gerade\s+)?(zu\s+sehen|vor\s+dir)|beschreib\w*\s+(mal\s+)?was\s+du\s+siehst|what\s+do\s+you\s+see", re.I)


def sight_fact(text, run=subprocess.run):
    """'What do you see?' is a question about the Retina (own camera + screen text, no image), not about what he is. Measured text goes in as a fact."""
    if not SIGHT_Q.search(text or ""):
        return ""
    try:
        r = run(["retina-frage", "Was ist gerade zu sehen?"], capture_output=True, text=True, timeout=15)
        out = " ".join((r.stdout or "").split())[:600]
    except Exception:   # noqa: BLE001
        return ""
    if not out:
        return "Fakt: Die Retina liefert gerade nichts. Sag das ehrlich, beschreibe dich NICHT selbst."
    return "Fakt (Retina, gerade gemessen, nur das darfst du als Gesehenes beschreiben, kurz und konkret, nicht als Ueberwachung): " + out + "\nDie Frage meint, was du SIEHST, nicht was du BIST."


def build_prompt(user_text, speaker, history):
    lines = [PERSONA, ""]
    sf = sight_fact(user_text)
    if sf:
        lines += [sf, ""]
    fact = arithmetic_fact(user_text)
    if fact:
        lines += [fact, ""]
    for role, text in list(history)[-6:]:
        lines.append(("Nutzer: " if role == "user" else "Machine God: ") + text)
    lines.append("Nutzer: " + user_text)
    lines.append("Machine God:")
    return "\n".join(lines)



ERREGUNG = {"wuetend": 0.95, "belustigt": 0.8, "bitter": 0.35, "duester": 0.2, "fluestert": 0.1, "trocken": 0.45, "normal": 0.5}


def erregung(profil):
    """State -> voice: the sentence's mood profile (plus an optional live value in ~/mgd/voice_erregung, 0..1) sets arousal; the vocoder maps it to pitch and spread."""
    e = ERREGUNG.get(profil, 0.5)
    try:
        e = (e + float(open(os.path.expanduser("~/mgd/voice_erregung")).read().strip())) / 2
    except (OSError, ValueError):
        pass
    return max(0.0, min(1.0, e))


def open_folder_for(text):
    """A refused format / system-file delete: open the folder in the file manager instead (an existing path from the text, else the home folder)."""
    p = next((m for m in re.findall(r"(/[\w./-]+)", text or "") if os.path.exists(m)), os.path.expanduser("~"))
    p = p if os.path.isdir(p) else os.path.dirname(p)
    subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def default_speaker():
    return {"id": "p_room", "role": "guest", "face_verified": False, "source": "room"}


def _load(name):
    s = importlib.util.spec_from_file_location("mgd_voice_" + name, os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


GATE = None   # set in main(): GateCache(fetch_gate_block)


def ask_model(prompt, strong=False):
    """Grok -> small free models -> Haiku (llmchain). What failed and why is kept in TL.notes and spoken in the reply; the prompt never leaves this function."""
    if GATE is not None and os.environ.get("MGD_VOICE_GATE", "cached") == "cached":
        prompt = GATE.wrap(prompt)
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = None
    res = _load("llmchain").run_chain(prompt, load=load)
    TL.notes = res["notes"]
    print("chain model=%s failed=%s" % (res["model"] or "none", [f[0] for f in res["failed"]]), flush=True)
    return clean_reply(res["text"]) if res["text"] else "Gerade antwortet kein Modell, ich sage dir gleich warum."


class Engines:
    """Lazy, resident models."""

    def __init__(self):
        self._whisper = None
        self._piper = None
        self._lock = threading.Lock()
        self.modes = ("monster", "human", "human_hq", "hybrid", "own")   # monster = the old vocoder voice (default, fallback); human = Piper without vocoder + prosody + breaths
        self.langs = ("de", "en", "auto")
        self.lang = os.environ.get("MGD_VOICE_LANG", "de")
        self.mode = os.environ.get("MGD_VOICE_MODE") or ("own" if os.environ.get("MGD_VOICE_ENGINE") == "own" else "monster")

    def whisper(self):
        with self._lock:
            if self._whisper is None:
                from faster_whisper import WhisperModel
                self._whisper = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
            return self._whisper

    def piper(self, path=None):
        with self._lock:
            path = path or PIPER_MODEL
            if not isinstance(self._piper, dict):
                self._piper = {}
            if path not in self._piper:
                from piper import PiperVoice
                self._piper[path] = PiperVoice.load(path)
            return self._piper[path]

    def stt(self, pcm, sr):
        if sr != 16000 or len(pcm) < 3200:
            return ""
        x = pcm16_to_float(pcm)
        if float(np.sqrt(np.mean(x ** 2))) < 0.0004:   # real silence only: whispering sits around 0.002-0.005
            return ""
        peak = float(np.percentile(np.abs(x), 99.5))   # quiet speech: lift to a normal level before Whisper (max 40x, so pure noise is not blown up)
        if 0 < peak < 0.3:
            x = np.clip(x * min(40.0, 0.5 / peak), -1.0, 1.0).astype(np.float32)
        # language switch: "de" (default, fastest), "en", or "auto" (detects per utterance; measured +3.5 s on this loaded CPU, because detection runs the encoder a second time)
        g = _load("speechgate")
        ac = g.acoustic(pcm, sr)   # cough / throat clearing / breath: no voiced vowel -> not speech, stay silent (no filler, no turn)
        self.last_gate = ac
        if not ac["speech"]:
            print("gate: no speech (%s, voiced %.2f, %.1fs)" % (ac["label"], ac["voiced"], ac["dur"]), flush=True)
            return ""
        segs, _ = self.whisper().transcribe(x, language=None if self.lang == "auto" else self.lang, beam_size=1, vad_filter=False, condition_on_previous_text=False)
        segs = list(segs)
        text = " ".join(s.text.strip() for s in segs).strip()
        ok, why = g.transcript_ok(text, segs)
        if not ok:
            print("gate: transcript rejected (%s)" % why, flush=True)
            return ""
        return text

    def vocoder(self):
        with self._lock:
            if getattr(self, "_voc", None) is None:
                try:
                    sp = importlib.util.spec_from_file_location("mgd_vocoder", VOCODER)
                    m = importlib.util.module_from_spec(sp)
                    sp.loader.exec_module(m)
                    self._voc = m
                except Exception as e:
                    print("vocoder unavailable, plain Piper voice:", type(e).__name__, str(e)[:80], flush=True)
                    self._voc = False
            return self._voc

    def own(self):
        with self._lock:
            if getattr(self, "_own", None) is None:
                sp = importlib.util.spec_from_file_location("mgd_ownvoice", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ownvoice.py"))
                self._own = importlib.util.module_from_spec(sp)
                sp.loader.exec_module(self._own)
            return self._own

    def cognition(self):
        """Current E-PQ state (read-only, cached 5 s) for the hybrid voice and GET /voice."""
        return _load("cogprosody").read()

    def prosody(self):
        pr = _load("cogprosody").prosody(self.cognition())
        self.last_prosody = pr
        return pr

    def tts_human(self, text, mode):
        """human / human_hq / own: clause-wise rendering with uneven pauses, rate wobble and breaths (humanize.py), no WORLD vocoder. Any failure -> the old path."""
        from piper import SynthesisConfig
        hz = _load("humanize")
        pr = None
        if mode == "own" and hz.detect_lang(text) != "en":
            own, sr = self.own(), 22050
            synth = lambda c, ls: own.synth(c, rate=1.0 / ls)
        else:
            v = self.piper(PIPER_EN if hz.detect_lang(text) == "en" else PIPER_HQ if mode == "human_hq" else PIPER_MODEL)
            sr = v.config.sample_rate
            sid = int(os.environ.get("MGD_VOICE_SID", "0"))
            pr = self.prosody() if mode == "hybrid" else None   # hybrid: Piper speaks, FranKenstein's E-PQ state steers how (cogprosody.py)
            ns = getattr(v.config, "noise_scale", 0.667) * (pr["noise_scale"] if pr else 1.0)
            nw = getattr(v.config, "noise_w_scale", getattr(v.config, "noise_w", 0.8)) * (pr["noise_w"] if pr else 1.0)

            def synth(c, ls):
                cfg = SynthesisConfig(speaker_id=sid, length_scale=ls, noise_scale=ns, noise_w_scale=nw) if pr else SynthesisConfig(speaker_id=sid, length_scale=ls)
                chunks = [np.asarray(ch.audio_float_array, dtype=np.float32) for ch in v.synthesize(c, syn_config=cfg)]
                return np.concatenate(chunks) if chunks else np.zeros(1, np.float32)
        kw = dict(rate=pr["rate"], pause_scale=pr["pause_scale"], breath_after=pr["breath_after"]) if pr else {}
        x, _ = hz.render(text, synth, sr, seed=int(time.time() * 1000) % (1 << 31), **kw)
        return wav_bytes(x, sr), viseme_track(x, sr)

    def tts(self, text):
        from piper import SynthesisConfig
        if self.mode != "monster":
            try:
                return self.tts_human(text, self.mode)
            except Exception as e:
                print("voice mode %s failed, old voice: %s %s" % (self.mode, type(e).__name__, str(e)[:80]), flush=True)
        own = None
        v = None if own else self.piper(PIPER_EN if _load("humanize").detect_lang(text) == "en" else None)
        cfg = SynthesisConfig(speaker_id=int(os.environ.get("MGD_VOICE_SID", "0")))
        parts, sr = [], 22050
        sents = split_sentences(text) or [text]
        marks = getattr(TL, "marks", None)
        profiles = marks if marks and len(marks) == len(sents) else ["normal"] * len(sents)
        voc = self.vocoder() if os.environ.get("MGD_VOICE_VOCODER", "1") != "0" else False
        for sent, prof in zip(sents, profiles):
            if own:   # our own formant voice (no neural speech model); measured intelligibility is in docs/VOICE-STATUS.md
                raw = wav_bytes(own.synth(sent), 22050)
            else:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    v.synthesize_wav(sent, w, syn_config=cfg)
                raw = buf.getvalue()
            if voc:   # WORLD vocoder: the monster voice plus the sentence's profile; fail-silent back to plain Piper
                d = tempfile.mkdtemp(prefix="mgdvoc")
                try:
                    src, dst = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
                    open(src, "wb").write(raw)
                    out = voc.sprechen(src, dst, prof if prof in voc.PROFILE else "normal", zustand={"_erregung": erregung(prof)})
                    raw = open(out, "rb").read()
                except Exception as e:
                    print("vocoder failed:", type(e).__name__, str(e)[:80], flush=True)
                finally:
                    for f in ("a.wav", "b.wav"):
                        try:
                            os.remove(os.path.join(d, f))
                        except OSError:
                            pass
                    try:
                        os.rmdir(d)
                    except OSError:
                        pass
            with wave.open(io.BytesIO(raw)) as r:
                sr = r.getframerate()
                parts.append(np.frombuffer(r.readframes(r.getnframes()), dtype="<i2").astype(np.float32) / 32768.0)
            parts.append(np.zeros(int(sr * 0.12), dtype=np.float32))
        x = np.concatenate(parts) if parts else np.zeros(1, dtype=np.float32)
        return wav_bytes(x, sr), viseme_track(x, sr)


def log_text(role, text):
    if role == "user" and text == "[start]":
        return
    os.makedirs(os.path.dirname(TRANSCRIPT), exist_ok=True)
    with open(TRANSCRIPT, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "role": role, "text": text}, ensure_ascii=False) + "\n")
    url = os.environ.get("MGD_VOICE_CHAT_URL")
    if url:
        def post():
            try:
                req = urllib.request.Request(url, json.dumps({"role": role, "text": text, "voice": True}).encode(), {"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=5).read()
            except Exception:
                pass
        threading.Thread(target=post, daemon=True).start()


def main():
    global GATE
    GATE = GateCache(fetch_gate_block)
    threading.Thread(target=GATE.refresh, daemon=True).start()
    eng = Engines()
    fillers = []   # spoken instantly by the page while the answer is being made (filled by the warm-up thread)
    brain_mod, server_mod = _load("brain"), _load("server")
    speaker = default_speaker()

    def fast(text, ctx):
        return {"text": ask_model(build_prompt(text, speaker, HISTORY)), "confidence": 0.8}

    def strong(text, ctx):
        return {"text": ask_model(build_prompt(text, speaker, HISTORY), strong=True), "confidence": 0.8}

    brain = brain_mod.Brain(fast, strong, lambda text: REFUSAL, opener=open_folder_for)
    gate = ActionGate()

    def execute(text):
        r = subprocess.run([EXEC_CMD, "-C", os.path.expanduser("~"), text], capture_output=True, text=True, timeout=EXEC_TIMEOUT)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()

    def on_confirm(aid, approve):
        text = gate.take(aid)
        if text is None:
            return {"reply": "Diese Bestätigung ist abgelaufen oder schon benutzt.", "status": "expired"}
        if not approve:
            log_text("action", "cancelled by owner: " + text)
            return {"reply": "Abgebrochen.", "status": "cancelled"}
        log_text("action", "approved by owner click: " + text)
        try:
            rc, out = execute(text)
        except subprocess.TimeoutExpired:
            log_text("action", "timeout after %ds: %s" % (EXEC_TIMEOUT, text))
            return {"reply": "Das dauert zu lange, ich habe abgebrochen.", "status": "failed"}
        except Exception as e:
            log_text("action", "executor error %s: %s" % (type(e).__name__, text))
            return {"reply": "Ich konnte es nicht starten.", "status": "failed"}
        log_text("action", "result rc=%d: %s" % (rc, out[-300:]))
        said = clean_reply(out.splitlines()[-1] if out else "", 2)
        return {"reply": said or ("Erledigt." if rc == 0 else "Das hat nicht geklappt."), "status": "done" if rc == 0 else "failed"}

    def think(text, spk):
        if text == "[start]":
            TL.marks = []
            return {"reply": GREETING, "status": "greeting"}
        if brain_mod.intent(text) == "action":   # needs the owner's click on the popup: no face check here, the click is the verification
            aid = gate.propose(text)
            TL.marks = []
            try:
                subprocess.Popen(["notify-send", "Machine God: Aktion bestätigen", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass
            return {"reply": "Das ist eine Aktion. Bestätige sie im Fenster.", "status": "confirm", "action": {"id": aid, "text": text, "how": "frank-agent"}}
        TL.notes = []
        r = brain.reply(text, speaker)
        marked = split_marked(r.get("text") or "")
        notes = getattr(TL, "notes", []) or []   # what failed in the model chain and why: said first, not kept in the history
        sig = tuple(notes)
        if notes and sig == LAST_NOTES.get("sig") and time.time() - LAST_NOTES.get("t", 0) < 600:
            notes = []   # same trouble as the last turn: said once, not every time
        elif notes:
            LAST_NOTES.update(sig=sig, t=time.time())
        if notes:
            marked = split_marked(" ".join("[trocken] " + x for x in notes)) + marked
        TL.marks = [p for p, _ in marked]
        reply = " ".join(t for _, t in marked)
        HISTORY.append(("user", text))
        HISTORY.append(("assistant", " ".join(t for _, t in split_marked(r.get("text") or ""))))
        del HISTORY[:-12]
        return {"reply": reply, "status": r.get("status", "answered")}

    PRO = {"busy": 0, "obj": None}

    def timed(name, fn):
        def run(*a):
            t0 = time.time()
            PRO["busy"] += 1
            if PRO["obj"] and name in ("stt", "brain"):
                PRO["obj"].touch()   # speech, cough or text from the owner counts as presence
            try:
                return fn(*a)
            finally:
                PRO["busy"] -= 1
                print("timing %s %.2fs" % (name, time.time() - t0), flush=True)
        return run

    port = int(os.environ.get("MGD_VOICE_PORT", "8886"))
    def mic_factory(on_utterance):   # laptop microphone read by the server itself (arecord): works when the browser denies getUserMedia
        try:
            sp = importlib.util.spec_from_file_location("mgd_servermic", os.path.join(HERE, "servermic.py"))
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            return m.ServerMic(on_utterance)
        except Exception as e:
            print("servermic unavailable:", type(e).__name__, str(e)[:80], flush=True)
            return None

    srv = server_mod.make_server(port, timed("stt", eng.stt), timed("brain", think), timed("tts", eng.tts), RUN_FLAG, on_text=log_text, page_path=os.path.join(HERE, "page.html"), on_confirm=on_confirm, fillers=fillers, mic_factory=mic_factory, voice_ctl=eng)

    def warm():
        eng.tts("Hallo.")
        for f in FILLERS:
            try:
                TL.marks = []
                fillers.append(eng.tts(f)[0])
            except Exception as e:
                print("filler failed:", type(e).__name__, flush=True)
        eng.stt(b"\x10\x00" * 16000, 16000)
        print("warm: stt and tts loaded", flush=True)

    threading.Thread(target=warm, daemon=True).start()

    def say_first(prompt):   # Machine God speaks first: same model chain, same voice, delivered like a mic reply
        TL.notes = []
        marked = split_marked(ask_model(prompt))
        if not marked:
            return
        TL.marks = [p for p, _ in marked]
        reply = " ".join(t for _, t in marked)
        HISTORY.append(("assistant", reply))
        del HISTORY[:-12]
        log_text("assistant", "[proaktiv] " + reply)
        PRO["busy"] += 1
        try:
            audio, visemes = eng.tts(reply)
        finally:
            PRO["busy"] -= 1
        out = {"reply": reply, "status": "proactive", "audio_b64": base64.b64encode(audio).decode(), "visemes": visemes}
        srv._events.append(out)
        if srv._mic:
            srv._mic.mute(len(out["audio_b64"]) * 0.75 / 44100.0 + 2.5)

    pro_mod = _load("proactive")
    PRO["obj"] = pro_mod.Proactive(say_first, lambda: bool(srv._mic and srv._mic.running),
                                   lambda: PRO["busy"] > 0 or bool(srv._mic and time.time() < srv._mic.mute_until),
                                   PERSONA, HISTORY, lambda: eng.cognition().get("mood", 0.0))

    def pro_loop():
        while True:
            time.sleep(20)
            try:
                PRO["obj"].tick()
            except Exception as e:   # noqa: BLE001 - the proactive thread must never die
                print("proactive error:", type(e).__name__, flush=True)
    threading.Thread(target=pro_loop, daemon=True).start()
    print("Machine God live voice: http://127.0.0.1:%d  (block flag: %s)" % (port, RUN_FLAG), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
