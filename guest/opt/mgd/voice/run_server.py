#!/usr/bin/env python3
"""Machine God live voice: real-model glue (faster-whisper STT, Piper TTS, free-model brain) around voice/server.py.
Run:  ~/omega-voice/venv/bin/python guest/opt/mgd/voice/run_server.py   then open the printed URL and click the mic button once.
Importing this module loads no model and starts no server."""
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RUN_FLAG = os.path.expanduser("~/mgd/voice_blocked")
TRANSCRIPT = os.path.expanduser("~/mgd/voice/transcript.jsonl")
PIPER_MODEL = os.path.expanduser("~/entityos-stage/voice/models/piper-de_DE-thorsten_emotional-medium/de_DE-thorsten_emotional-medium.onnx")
ASK = os.path.expanduser("~/.config/frank_vault/ask.sh")
REFUSAL = "Aktionen brauchen die Gesichtsverifikation des Besitzers, die ist hier noch nicht angeschlossen."
PERSONA = "Du bist Machine God (FranKenstein), ein ehrlicher, trockener Sprachassistent. Antworte kurz, hoechstens zwei Saetze, in gesprochenem Deutsch, ohne Markdown, ohne Aufzaehlung."
HISTORY = []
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
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def clean_reply(raw, max_sentences=2):
    s = re.sub(r"[*#`_]+", "", raw or "")
    s = re.sub(r"^\s*(antwort|answer|machine god|assistant)\s*:\s*", "", s, flags=re.I)
    s = re.sub(r'["“”„]', "", s).strip()
    sents = split_sentences(s)
    return " ".join(sents[:max_sentences]) if sents else s


def build_prompt(user_text, speaker, history):
    lines = [PERSONA, ""]
    for role, text in list(history)[-6:]:
        lines.append(("Nutzer: " if role == "user" else "Machine God: ") + text)
    lines.append("Nutzer: " + user_text)
    lines.append("Machine God:")
    return "\n".join(lines)


def default_speaker():
    return {"id": "p_room", "role": "guest", "face_verified": False, "source": "room"}


def _load(name):
    s = importlib.util.spec_from_file_location("mgd_voice_" + name, os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def ask_model(prompt, strong=False):
    cmd = ["bash", ASK] + (["-s"] if strong else []) + [prompt]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=40, env=dict(os.environ, SMALLH="off"))
    return clean_reply(r.stdout)


class Engines:
    """Lazy, resident models."""

    def __init__(self):
        self._whisper = None
        self._piper = None
        self._lock = threading.Lock()

    def whisper(self):
        with self._lock:
            if self._whisper is None:
                from faster_whisper import WhisperModel
                self._whisper = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
            return self._whisper

    def piper(self):
        with self._lock:
            if self._piper is None:
                from piper import PiperVoice
                self._piper = PiperVoice.load(PIPER_MODEL)
            return self._piper

    def stt(self, pcm, sr):
        if sr != 16000 or len(pcm) < 3200:
            return ""
        x = pcm16_to_float(pcm)
        if float(np.sqrt(np.mean(x ** 2))) < 0.005:
            return ""
        segs, _ = self.whisper().transcribe(x, language="de", beam_size=1, vad_filter=False, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs).strip()

    def tts(self, text):
        from piper import SynthesisConfig
        v = self.piper()
        cfg = SynthesisConfig(speaker_id=int(os.environ.get("MGD_VOICE_SID", "0")))
        parts, sr = [], 22050
        for sent in split_sentences(text) or [text]:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                v.synthesize_wav(sent, w, syn_config=cfg)
            buf.seek(0)
            with wave.open(buf) as r:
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
    eng = Engines()
    brain_mod, server_mod = _load("brain"), _load("server")
    speaker = default_speaker()

    def fast(text, ctx):
        return {"text": ask_model(build_prompt(text, speaker, HISTORY)), "confidence": 0.8}

    def strong(text, ctx):
        return {"text": ask_model(build_prompt(text, speaker, HISTORY), strong=True), "confidence": 0.8}

    brain = brain_mod.Brain(fast, strong, lambda text: REFUSAL)

    def think(text, spk):
        if text == "[start]":
            return {"reply": GREETING, "status": "greeting"}
        r = brain.reply(text, speaker)
        reply = r.get("text") or ""
        HISTORY.append(("user", text))
        HISTORY.append(("assistant", reply))
        del HISTORY[:-12]
        return {"reply": reply, "status": r.get("status", "answered")}

    def timed(name, fn):
        def run(*a):
            t0 = time.time()
            try:
                return fn(*a)
            finally:
                print("timing %s %.2fs" % (name, time.time() - t0), flush=True)
        return run

    port = int(os.environ.get("MGD_VOICE_PORT", "8872"))
    srv = server_mod.make_server(port, timed("stt", eng.stt), timed("brain", think), timed("tts", eng.tts), RUN_FLAG, on_text=log_text, page_path=os.path.join(HERE, "page.html"))

    def warm():
        eng.tts("Hallo.")
        eng.stt(b"\x10\x00" * 16000, 16000)
        print("warm: stt and tts loaded", flush=True)

    threading.Thread(target=warm, daemon=True).start()
    print("Machine God live voice: http://127.0.0.1:%d  (block flag: %s)" % (port, RUN_FLAG), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
