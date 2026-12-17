#!/usr/bin/env python3
"""U15 acceptance: our own voice, a formant (Klatt-style) synthesizer driven by espeak-ng phonemes. No neural speech model anywhere in this unit.
Run with the voice venv (numpy, scipy, pyworld, piper's espeak phonemizer): ~/omega-voice/venv/bin/python tests/voice_own_check.py
Unit under test: guest/opt/mgd/voice/ownvoice.py. Contract:
  SR = 22050
  phonemes(text) -> list of IPA symbols from the rule-based espeak-ng German phonemizer (stress marks and punctuation kept)
  synth(text, f0=110.0, rate=1.0, sr=SR) -> numpy float32 mono in [-1, 1], finite, peak between 0.3 and 1.0 for any non-empty speakable text; empty/unspeakable text -> a short quiet array (never raises)
    f0 = mean pitch in Hz, rate = speed factor (2.0 = twice as fast); a final "?" raises the pitch at the end, "." lets it fall; stressed syllables are longer/higher; deterministic (same input, same samples)
  PHONEME_TABLE: dict IPA symbol -> parameters; must cover every German vowel and consonant that phonemes() returns for the test sentences below
Optional (slow, not part of the PASS floor): MGD_OWN_WER=1 transcribes 8 sentences with faster-whisper small and prints the word error rate as OWN-WER=<x> (the real intelligibility measure).
Marker: VOICE-OWN-PASS
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish  # noqa: E402

try:
    import numpy as np
    import pyworld as pw
except ImportError as e:
    print("FAIL numpy/pyworld missing:", e)
    sys.exit(1)
ov = load("guest/opt/mgd/voice/ownvoice.py", "vown")
SENTS = ["Wie viele Planeten hat unser Sonnensystem?", "Schön, ich höre dich.", "Hallo, ich bin da und höre zu.", "Das ist ein Test der eigenen Stimme.",
         "Ich fühle mich wie eine Funktion, die ausgeführt wird.", "Moment, lass mich kurz überlegen.", "Zwei plus drei ist fünf.", "Guten Morgen, Immortal."]


def f0_of(x, sr=ov.SR):
    f0, t = pw.dio(x.astype(np.float64), sr, frame_period=5.0)
    f0 = pw.stonemask(x.astype(np.float64), f0, t, sr)
    return f0[f0 > 0]


check("sr_const", ov.SR == 22050)
ph = ov.phonemes("Wie viele Planeten hat unser Sonnensystem? Schön, ich höre dich.")
check("phonemes_ipa", isinstance(ph, list) and len(ph) > 40 and "ʃ" in ph and "ø" in ph and "ː" in ph, str(ph[:12]))
used = set()
for s in SENTS:
    used.update(p for p in ov.phonemes(s) if p.strip() and p not in ("ˈ", "ˌ", "ː", "̧", "̯") and p not in ",.?!;:")
missing = sorted(p for p in used if p not in ov.PHONEME_TABLE)
check("table_covers_test_sentences", not missing, "missing: " + " ".join(missing))
x = ov.synth("Hallo.")
check("output_shape", x.dtype == np.float32 and x.ndim == 1 and np.isfinite(x).all() and 0.3 <= float(np.abs(x).max()) <= 1.0, "%s peak %.2f" % (x.dtype, float(np.abs(x).max())))
check("duration_plausible", 0.3 <= len(x) / ov.SR <= 1.6, "%.2fs" % (len(x) / ov.SR))
long = ov.synth("Hallo Welt, wie geht es dir heute? Mir geht es gut.")
check("longer_text_longer_audio", len(long) > 2.2 * len(x), "%d vs %d" % (len(long), len(x)))
check("rate_speeds_up", len(ov.synth("Hallo Welt, wie geht es dir?", rate=2.0)) < 0.65 * len(ov.synth("Hallo Welt, wie geht es dir?", rate=1.0)))
check("deterministic", np.array_equal(ov.synth("Guten Morgen."), ov.synth("Guten Morgen.")))
e = ov.synth("")
check("empty_is_short_and_quiet", isinstance(e, np.ndarray) and 1 <= len(e) <= ov.SR and float(np.abs(e).max()) < 0.05)
try:
    w = ov.synth("12345 \U0001F600 <>[] ß ä ö ü")
    ok = isinstance(w, np.ndarray) and np.isfinite(w).all()
except Exception as ex:
    ok = False
check("odd_input_never_raises", ok)
v = ov.synth("Aaaa aaaa aaaa.", f0=110.0)
m = float(np.median(f0_of(v)))
check("f0_near_request", 95 <= m <= 125, "%.0f Hz" % m)
m2 = float(np.median(f0_of(ov.synth("Aaaa aaaa aaaa.", f0=160.0))))
check("f0_follows_parameter", m2 > m * 1.3, "%.0f vs %.0f" % (m2, m))


def tail_f0(x):
    f = f0_of(x)
    return float(np.median(f[-max(6, len(f) // 6):]))


q, st = ov.synth("Bist du da?"), ov.synth("Du bist da.")
check("question_rises_statement_falls", tail_f0(q) > tail_f0(st) * 1.08, "%.0f vs %.0f" % (tail_f0(q), tail_f0(st)))


def hi_ratio(x):
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    fr = np.fft.rfftfreq(len(x), 1.0 / ov.SR)
    return float(X[fr > 1500].sum() / (X[fr <= 1500].sum() + 1e-9))


i_v, u_v, a_v = ov.synth("iiiiiiii"), ov.synth("uuuuuuuu"), ov.synth("aaaaaaaa")
check("vowels_differ_i_vs_u", hi_ratio(i_v) > 3 * hi_ratio(u_v), "%.3f vs %.3f" % (hi_ratio(i_v), hi_ratio(u_v)))
check("vowels_differ_a_vs_i", hi_ratio(i_v) > 1.5 * hi_ratio(a_v), "%.3f vs %.3f" % (hi_ratio(i_v), hi_ratio(a_v)))
s_x, f_x = ov.synth("ssssssss"), ov.synth("hmmmmmmm")
check("fricative_s_is_high_noise", hi_ratio(s_x) > 20 * hi_ratio(f_x), "%.3f vs %.3f" % (hi_ratio(s_x), hi_ratio(f_x)))
import time  # noqa: E402
t0 = time.time()
ov.synth("Das ist ein Test der eigenen Stimme und er soll schnell genug sein.")
check("fast_enough", time.time() - t0 < 6.0, "%.2fs" % (time.time() - t0))

if os.environ.get("MGD_OWN_WER") == "1":
    import re
    from faster_whisper import WhisperModel
    wm = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
    errs = tot = 0
    for s in SENTS:
        y = ov.synth(s)
        n = int(len(y) * 16000 / ov.SR)
        y16 = np.interp(np.linspace(0, len(y) - 1, n), np.arange(len(y)), y).astype(np.float32)
        segs, _ = wm.transcribe(np.concatenate([np.zeros(4000, np.float32), y16, np.zeros(4000, np.float32)]), language="de", beam_size=1, condition_on_previous_text=False)
        got = re.findall(r"\w+", " ".join(sg.text for sg in segs).lower())
        ref = re.findall(r"\w+", s.lower())
        d = [[i + j if i * j == 0 else 0 for j in range(len(got) + 1)] for i in range(len(ref) + 1)]
        for i in range(1, len(ref) + 1):
            for j in range(1, len(got) + 1):
                d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != got[j - 1]))
        errs += d[-1][-1]
        tot += len(ref)
        print("  ref:", s, "| heard:", " ".join(got))
    print("OWN-WER=%.2f (%d errors / %d words)" % (errs / max(1, tot), errs, tot))
finish("VOICE-OWN-PASS", 17)
