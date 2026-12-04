#!/usr/bin/env python3
"""U2 acceptance: speech out (sentence splitter, WORLD emotion profiles, visemes, block switch).
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_speak_check.py  (numpy + pyworld required; missing = FAIL)
Unit under test: guest/opt/mgd/voice/speak.py. Contract:
  VISEMES = ("rest","closed","open","wide","round","teeth","tongue","smile")           (U5 face uses the same eight names)
  PROFILES: dict with at least neutral, amused, angry, sad, whisper, shout
  split_sentences(text) -> list[str]            German aware: "z. B.", "Dr.", decimals "3.5", ellipsis do not split
  apply_profile(x, sr, name, ceiling=0.85) -> numpy float array, same sample rate, peak <= ceiling, never clipped
  viseme_track(x, sr, fps=50) -> list of {"t_ms": int, "v": one of VISEMES, "open": float 0..1}   (amplitude envelope; Piper gives no timings)
  contour_from_notes(notes, hop_ms) -> list of Hz per hop; notes = [(midi_note, ms)]; 69 = 440 Hz; pitch_error_cents(ref, out)
  Speaker(synth, player, on_text, flag_path).speak(text, emotion="neutral") -> {"played": n}; on_text(sentence) is called
      before player.play(samples, sr) for every sentence; blocked flag => nothing is synthesised, played or sent to on_text
Marker: VOICE-SPEAK-PASS
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

try:
    import numpy as np
    import pyworld as pw
except ImportError as e:
    print("FAIL numpy/pyworld missing:", e, "(run with ~/omega-voice/venv/bin/python)")
    sys.exit(1)

sp = load("guest/opt/mgd/voice/speak.py", "vspeak")
SR = 22050


def vowel(sec=1.0, f0=120.0, peak=0.5):
    t = np.arange(int(SR * sec)) / SR
    x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 25))
    env = np.minimum(1.0, np.minimum(t, sec - t) / 0.05)
    x = x * env
    return (x / np.abs(x).max() * peak).astype(np.float64)


def f0_med(x):
    f0, t = pw.dio(x.astype(np.float64), SR, f0_floor=60, f0_ceil=600, frame_period=5.0)
    f0 = pw.stonemask(x.astype(np.float64), f0, t, SR)
    v = f0[f0 > 0]
    return (float(np.median(v)) if len(v) else 0.0), len(v) / max(1, len(f0))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


# 1 sentence splitter
S = sp.split_sentences
check("split_basic", S("Hallo. Wie geht es dir? Gut!") == ["Hallo.", "Wie geht es dir?", "Gut!"], str(S("Hallo. Wie geht es dir? Gut!")))
check("split_abbrev", len(S("Das ist z. B. ein Test, Dr. Meier kommt um 3.5 Uhr.")) == 1, str(S("Das ist z. B. ein Test, Dr. Meier kommt um 3.5 Uhr.")))
check("split_ellipsis", len(S("Moment... ich schaue nach. Fertig.")) == 2, str(S("Moment... ich schaue nach. Fertig.")))
check("split_empty", S("") == [] and S("   ") == [])

# 2 profiles exist and the visemes are the agreed eight
check("profiles_present", all(k in sp.PROFILES for k in ("neutral", "amused", "angry", "sad", "whisper", "shout")))
check("visemes_eight", tuple(sp.VISEMES) == ("rest", "closed", "open", "wide", "round", "teeth", "tongue", "smile"))

# 3 profiles change F0 and energy measurably, within the ceiling, no clipping, fast enough
x = vowel()
base = {}
for name in ("neutral", "amused", "angry", "sad", "whisper", "shout"):
    t0 = time.perf_counter()
    y = sp.apply_profile(x, SR, name)
    dt = time.perf_counter() - t0
    y = np.asarray(y, dtype=np.float64)
    check("finite_" + name, bool(np.all(np.isfinite(y))) and len(y) > 0)
    check("ceiling_" + name, float(np.abs(y).max()) <= 0.85 + 1e-6, "peak=%.3f" % float(np.abs(y).max()))
    check("speed_" + name, dt < 2.5, "%.2fs for 1s audio" % dt)
    base[name] = (f0_med(y), rms(y), len(y))
n_f0, n_voiced = base["neutral"][0]
check("neutral_keeps_pitch", abs(n_f0 - 120.0) / 120.0 < 0.08, "f0=%.1f" % n_f0)
check("neutral_keeps_length", abs(base["neutral"][2] - len(x)) <= 0.02 * len(x))
check("shout_f0_up", base["shout"][0][0] >= 1.15 * n_f0, "%.1f vs %.1f" % (base["shout"][0][0], n_f0))
check("shout_louder", base["shout"][1] >= 1.3 * base["neutral"][1], "%.3f vs %.3f" % (base["shout"][1], base["neutral"][1]))
check("angry_f0_up", base["angry"][0][0] >= 1.03 * n_f0)
check("amused_f0_up", base["amused"][0][0] >= 1.03 * n_f0)
check("sad_f0_down", base["sad"][0][0] <= 0.95 * n_f0, "%.1f" % base["sad"][0][0])
check("whisper_unvoiced", base["whisper"][0][1] < 0.6 and n_voiced > 0.8, "%.2f vs %.2f" % (base["whisper"][0][1], n_voiced))
check("whisper_quieter", base["whisper"][1] <= 0.8 * base["neutral"][1])
hot = sp.apply_profile(vowel(peak=0.98), SR, "shout")
check("hot_input_no_clipping", float(np.abs(hot).max()) <= 0.85 + 1e-6)

# 4 visemes from the amplitude envelope
quiet = np.zeros(SR)
tr = sp.viseme_track(quiet, SR)
check("silence_is_rest", len(tr) >= 45 and all(e["v"] == "rest" for e in tr))
burst = np.zeros(SR)
burst[int(0.4 * SR):int(0.9 * SR)] = vowel(0.5)
tr = sp.viseme_track(burst, SR)
check("viseme_fields", all(set(e) >= {"t_ms", "v", "open"} and e["v"] in sp.VISEMES and 0 <= e["open"] <= 1 for e in tr))
inside = [e for e in tr if 480 <= e["t_ms"] <= 820]
outside = [e for e in tr if e["t_ms"] <= 320 or e["t_ms"] >= 980]
check("mouth_moves_during_speech", len(inside) > 0 and sum(e["v"] != "rest" for e in inside) >= 0.8 * len(inside))
check("mouth_rests_outside", len(outside) > 0 and all(e["v"] == "rest" for e in outside))
check("viseme_cadence_20ms", all(0 < b["t_ms"] - a["t_ms"] <= 20 for a, b in zip(tr, tr[1:])))

# 5 singing experiment helpers (pitch error is measured, singing is not claimed)
c = sp.contour_from_notes([(69, 500), (71, 500)], 10)
check("contour_length", len(c) == 100, str(len(c)))
check("contour_pitch", abs(c[0] - 440.0) < 0.5 and abs(c[-1] - 493.88) < 0.8, "%.2f %.2f" % (c[0], c[-1]))
check("cents_zero", abs(sp.pitch_error_cents(c, c)) < 1e-6)
check("cents_50", abs(sp.pitch_error_cents([440.0] * 10, [440.0 * 2 ** (50 / 1200)] * 10) - 50) < 0.5)

# 6 Speaker: transcript first, block switch silences everything
class Player:
    def __init__(self):
        self.calls = []

    def play(self, samples, sr):
        self.calls.append((len(samples), sr))


log = []
pl = Player()


def synth(sentence):
    log.append(("synth", sentence))
    return vowel(0.3), SR


flag = os.path.join(tmpdir(), "voice_blocked")
spk = sp.Speaker(synth, pl, lambda s: log.append(("text", s)), flag)
r = spk.speak("Hallo Gabriel. Wie geht es dir?", "amused")
check("speaker_plays_each_sentence", r.get("played") == 2 and len(pl.calls) == 2, str(r))
check("transcript_before_audio", [k for k, _ in log][:2] == ["text", "synth"], str(log[:2]))
open(flag, "w").close()
log.clear()
pl.calls.clear()
r = spk.speak("Das darf niemand hören.")
check("blocked_plays_nothing", r.get("played") == 0 and pl.calls == [] and log == [], str((r, log)))
os.remove(flag)
check("unblocked_plays_again", spk.speak("Wieder da.").get("played") == 1)

finish("VOICE-SPEAK-PASS", 45)
