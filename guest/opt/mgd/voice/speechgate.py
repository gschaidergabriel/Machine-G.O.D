"""Speech gate for the live voice: a cough, a throat clearing, a breath or a chair creak is NOT something he answers.
Two stages, both measured, no model opinion:
  1. acoustic(pcm, sr): per 25 ms frame energy, zero-crossing rate, spectral flatness and pitch periodicity (normalised autocorrelation in the
     70-400 Hz lag range). Speech = enough VOICED frames (periodic and not flat); a cough/throat-clear/breath is noisy, flat, short or only
     briefly periodic. Returns {"speech": bool, "label": "sprache|husten|raeuspern|atmen|geraeusch|leise", "voiced": share, ...}.
  2. transcript_ok(text, segs): what Whisper heard must be believable: no hallucinated subtitle boilerplate, no foreign script, no repeated
     loops, and the segments' own confidence (no_speech_prob, avg_logprob, compression_ratio) must not say "this was not speech".
The Desk shows the reason as a quiet note; he stays silent instead of saying "let me think". numpy only."""
import re

import numpy as np

FRAME_MS = 25
HALLU = re.compile(r"untertitel|amara\.org|vielen dank f(ue|ü)r( das)? (zuschauen|ihre aufmerksamkeit)|thanks? for watching|thank you\.?$|subtitles? by|copyright|www\.|\.com\b|bis zum n(ae|ä)chsten mal", re.I)


def _frames(x, n):
    k = len(x) // n
    return x[:k * n].reshape(k, n)


def acoustic(pcm, sr=16000, min_voiced=0.28):
    """pcm: int16 bytes. Verdict plus the numbers behind it."""
    x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768.0
    dur = len(x) / float(sr)
    out = {"speech": False, "label": "leise", "voiced": 0.0, "flat": 1.0, "dur": round(dur, 2)}
    n = int(sr * FRAME_MS / 1000)
    if len(x) < n * 6:
        out["label"] = "geraeusch"
        return out
    fr = _frames(x, n)
    rms = np.sqrt((fr ** 2).mean(axis=1))
    peak = float(rms.max())
    if peak < 0.004:
        return out
    active = rms > max(0.25 * peak, 0.003)
    if active.sum() < 3:
        out["label"] = "geraeusch"
        return out
    win = np.hanning(n)
    spec = np.abs(np.fft.rfft(fr * win, axis=1)) + 1e-9
    flat = np.exp(np.log(spec).mean(axis=1)) / spec.mean(axis=1)          # 1 = white noise, near 0 = tonal / harmonic
    lo, hi = int(sr / 400), int(sr / 70)
    voiced = np.zeros(len(fr), bool)
    for i in np.flatnonzero(active):
        f = fr[i] - fr[i].mean()
        ac = np.correlate(f, f, "full")[len(f) - 1:]
        if ac[0] <= 0:
            continue
        per = float(ac[lo:hi].max() / ac[0])                              # periodicity of the best pitch lag
        voiced[i] = per > 0.42 and flat[i] < 0.30
    share = float(voiced.sum()) / float(active.sum())
    run, best = 0, 0
    for v in voiced:                                                      # longest unbroken voiced stretch (a vowel, not a click)
        run = run + 1 if v else 0
        best = max(best, run)
    out.update(voiced=round(share, 2), flat=round(float(flat[active].mean()), 2), longest_voiced_ms=best * FRAME_MS)
    if share >= min_voiced and best * FRAME_MS >= 75:
        out.update(speech=True, label="sprache")
        return out
    burst = float(rms.max() / (np.median(rms[active]) + 1e-9))
    if dur < 1.3 and burst > 2.2:
        out["label"] = "husten"
    elif share > 0.08 and dur < 3.0:
        out["label"] = "raeuspern"
    elif peak < 0.05:
        out["label"] = "atmen"
    else:
        out["label"] = "geraeusch"
    return out


def transcript_ok(text, segs=None):
    """(ok, reason). segs: objects with no_speech_prob / avg_logprob / compression_ratio (faster-whisper segments)."""
    t = (text or "").strip()
    if len(re.sub(r"[\W_]+", "", t)) < 2:
        return False, "leer"
    if HALLU.search(t):
        return False, "Untertitel-Floskel"
    letters = [c for c in t if c.isalpha()]
    if letters and sum(1 for c in letters if ord(c) > 0x024F) / len(letters) > 0.3:
        return False, "fremde Schrift"
    words = t.lower().split()
    if len(words) >= 6 and len(set(words)) <= max(1, len(words) // 4):
        return False, "Wiederholungsschleife"
    segs = list(segs or [])
    if segs:
        if all(getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -0.7 for s in segs):
            return False, "Whisper: keine Sprache"
        if sum(getattr(s, "avg_logprob", 0) for s in segs) / len(segs) < -1.3:
            return False, "Whisper: unsicher"
        if any(getattr(s, "compression_ratio", 0) > 2.6 for s in segs):
            return False, "Whisper: Schleife"
    return True, ""
