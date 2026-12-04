#!/usr/bin/env python3
"""U11 acceptance: human non-speech sounds (breath, hmm, sigh, cough, laugh, sniff, throat clear) synthesised locally.
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_nonverbal_check.py  (numpy + pyworld; missing = FAIL)
Unit under test: guest/opt/mgd/voice/nonverbal.py. Contract:
  KINDS = ("breath_in","breath_out","hmm","sigh","cough","laugh","sniff","throat_clear")
  render(kind, sr, seed, intensity=0.5) -> numpy float64 mono array, peak <= 0.85, finite; never identical for two different seeds (human variation),
      identical for the same seed
  plan_for(sentence, state, params, seed) -> list of {"kind": one of KINDS, "where": "before"|"after"|"inside", "at_char": int|None}
      params = {"breath_prob": 0..1, "hmm_prob": 0..1, "laugh_prob": 0..1}; state = {"valence": -1..1, "arousal": 0..1, "emotion": str}
      probabilities of 0 give an empty plan; emotion "shout" never gets hmm or sigh; long sentences breathe more often than short ones
  mix_in(speech, sr, plan, seed) -> numpy array: the sounds placed per plan into the speech, same sample rate, peak <= 0.85
Marker: VOICE-NONVERBAL-PASS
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

nv = load("guest/opt/mgd/voice/nonverbal.py", "vnonverbal")
SR = 22050


def centroid(x):
    s = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    return float((s * f).sum() / max(1e-12, s.sum()))


def voiced_frac(x):
    f0, t = pw.dio(x.astype(np.float64), SR, f0_floor=60, f0_ceil=400, frame_period=5.0)
    f0 = pw.stonemask(x.astype(np.float64), f0, t, SR)
    return float(np.mean(f0 > 0)), (float(np.median(f0[f0 > 0])) if np.any(f0 > 0) else 0.0)


def env(x, ms=10):
    n = int(SR * ms / 1000)
    return np.array([np.sqrt(np.mean(x[i:i + n] ** 2)) for i in range(0, len(x) - n, n)])


check("kinds_complete", tuple(nv.KINDS) == ("breath_in", "breath_out", "hmm", "sigh", "cough", "laugh", "sniff", "throat_clear"))
R = {k: nv.render(k, SR, 1) for k in nv.KINDS}
for k, x in R.items():
    check("sane_" + k, isinstance(x, np.ndarray) and x.ndim == 1 and np.all(np.isfinite(x)) and 0.1 < len(x) / SR < 3.0 and 0 < np.abs(x).max() <= 0.85 + 1e-6, "%s len=%.2fs" % (k, len(x) / SR))
    check("seed_same_" + k, np.array_equal(x, nv.render(k, SR, 1)))
    check("seed_differs_" + k, not np.array_equal(x, nv.render(k, SR, 2)) or len(x) != len(nv.render(k, SR, 2)))
    lo, hi = nv.render(k, SR, 1, intensity=0.2), nv.render(k, SR, 1, intensity=0.9)
    check("intensity_monotonic_" + k, np.sqrt(np.mean(hi ** 2)) > np.sqrt(np.mean(lo ** 2)))

# hmm: voiced, low pitch, dark
vf, f0 = voiced_frac(R["hmm"])
check("hmm_voiced_low", vf > 0.6 and 80 <= f0 <= 250 and centroid(R["hmm"]) < 1500, "vf=%.2f f0=%.0f c=%.0f" % (vf, f0, centroid(R["hmm"])))
# breaths and sniff: unvoiced noise, bright, slow attack (breath)
for k in ("breath_in", "breath_out"):
    vf, _ = voiced_frac(R[k])
    e = env(R[k])
    check("%s_unvoiced_noise" % k, vf < 0.3 and 1000 < centroid(R[k]) < 6000, "vf=%.2f c=%.0f" % (vf, centroid(R[k])))
    check("%s_soft_attack" % k, int(np.argmax(e > 0.5 * e.max())) >= 3 and 0.3 <= len(R[k]) / SR <= 1.6)
check("sniff_short_bright", len(R["sniff"]) / SR < 0.6 and centroid(R["sniff"]) > 1500)
# cough: sharp onset, wideband, short decay
e = env(R["cough"])
check("cough_sharp_onset", int(np.argmax(e > 0.5 * e.max())) <= 6 and np.argmax(e) <= 20, str(np.argmax(e)))
check("cough_wideband", centroid(R["cough"]) > 800)
check("cough_decays", e[-1] < 0.2 * e.max())
# laugh: at least 3 voiced pulses 100-400 ms apart
e = env(R["laugh"], 10)
pk = [i for i in range(2, len(e) - 2) if e[i] == e[i - 2:i + 3].max() and e[i] > 0.4 * e.max()]
gaps = np.diff(pk) * 10
check("laugh_pulses", len(pk) >= 3 and np.all((gaps >= 100) & (gaps <= 400)), str((pk, gaps)))
# sigh: brightness or pitch falls over the sound
h = len(R["sigh"]) // 2
check("sigh_falls", centroid(R["sigh"][h:]) < centroid(R["sigh"][:h]) or voiced_frac(R["sigh"][h:])[1] < voiced_frac(R["sigh"][:h])[1])

# plan_for
P = {"breath_prob": 0.5, "hmm_prob": 0.3, "laugh_prob": 0.1}
ST = {"valence": 0.0, "arousal": 0.3, "emotion": "neutral"}
short, long_ = "Ja klar.", "Das ist eine lange Antwort mit vielen Teilen, die ich dir jetzt in Ruhe erklären möchte, weil sie wichtig ist."
zero = {"breath_prob": 0.0, "hmm_prob": 0.0, "laugh_prob": 0.0}
check("zero_prob_no_sounds", all(nv.plan_for(long_, ST, zero, s) == [] for s in range(30)))
n_short = sum(any(p["kind"].startswith("breath") for p in nv.plan_for(short, ST, P, s)) for s in range(300))
n_long = sum(any(p["kind"].startswith("breath") for p in nv.plan_for(long_, ST, P, s)) for s in range(300))
check("long_sentences_breathe_more", n_long > n_short + 30 and 0.25 * 300 < n_long < 0.95 * 300, "%d vs %d" % (n_long, n_short))
check("plan_deterministic", nv.plan_for(long_, ST, P, 7) == nv.plan_for(long_, ST, P, 7))
shout = dict(ST, emotion="shout", arousal=0.95)
bad = [p for s in range(200) for p in nv.plan_for(long_, shout, dict(P, hmm_prob=1.0), s) if p["kind"] in ("hmm", "sigh")]
check("shout_has_no_hmm_or_sigh", bad == [])
allp = [p for s in range(200) for p in nv.plan_for(long_, ST, dict(P, hmm_prob=1.0), s)]
check("plan_fields", all(p["kind"] in nv.KINDS and p["where"] in ("before", "after", "inside") for p in allp) and any(p["kind"] == "hmm" for p in allp))

# mix_in
sp = (0.5 * np.sin(2 * np.pi * 120 * np.arange(SR * 2) / SR)).astype(np.float64)
m = nv.mix_in(sp, SR, [{"kind": "breath_in", "where": "before", "at_char": None}, {"kind": "hmm", "where": "after", "at_char": None}], 3)
check("mix_longer_and_safe", len(m) > len(sp) and np.abs(m).max() <= 0.85 + 1e-6 and np.all(np.isfinite(m)))
check("mix_without_plan_is_identity", np.allclose(nv.mix_in(sp, SR, [], 3), sp))

finish("VOICE-NONVERBAL-PASS", 60)
