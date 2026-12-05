"""Machine God's own voice: a Klatt-style formant synthesizer. numpy + scipy only; no neural speech model, no download.
German text -> espeak-ng rule-based IPA (piper's bundled phonemizer) -> segments (vowel/sonorant/fricative/plosive) -> 5 ms parameter frames
(formants F1-F3 interpolated across segments = coarticulation, voicing/aspiration/frication amplitudes, pitch contour) ->
glottal pulse train + aspiration noise through a cascade of formant resonators, frication as band-passed noise -> float32 mono.
Formant values: Peterson & Barney 1952 / Klatt 1980 style typical values, adjusted for German vowels; calibrated by measurement (tests/voice_own_check.py, MGD_OWN_WER=1).
"""
import json
import os

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

SR = 22050
FR = SR // 200  # 110 samples = one 5 ms frame
# calibration knobs (tuned by measurement against Whisper word errors, see calibrate_own.py; overrides live in ownvoice_cal.json next to this file):
# fs formant scale (vocal tract length), bw bandwidth scale, afg/ahg frication/aspiration level relative to the voiced RMS, tilt glottal pole, dv/dc vowel/consonant duration scale, f0 default pitch
CAL = dict(fs=1.0, bw=1.0, afg=0.9, ahg=0.9, tilt=0.95, dv=1.0, dc=1.0, f0=110.0)
try:
    CAL.update(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ownvoice_cal.json"))))
except Exception:
    pass
BV, BN = (80, 100, 160), (130, 250, 350)  # formant bandwidths: vowels / nasals
_PH = None


def _v(F, ms=80):
    return dict(k="v", F=F, ms=ms)


def _s(F, ms, av, B=BV):
    return dict(k="s", F=F, ms=ms, av=av, B=B)


def _f(fc, fb, af, ms, av=0.0):
    return dict(k="f", fc=fc, fb=fb, af=af, ms=ms, av=av)


def _p(fc, fb, voiced, asp=30):
    return dict(k="p", fc=fc, fb=fb, voiced=voiced, asp=asp)


PHONEME_TABLE = {
    "a": _v((730, 1300, 2500)), "ɑ": _v((700, 1100, 2450), 85), "ɛ": _v((580, 1800, 2500)), "e": _v((420, 2000, 2600), 85),
    "ɪ": _v((400, 1950, 2550), 65), "i": _v((290, 2250, 2950), 85), "ɔ": _v((550, 900, 2500)), "o": _v((410, 800, 2500), 85),
    "ʊ": _v((430, 1000, 2400), 65), "u": _v((300, 800, 2300), 85), "ʏ": _v((400, 1650, 2300), 65), "y": _v((285, 1700, 2150), 85),
    "œ": _v((520, 1500, 2350)), "ø": _v((400, 1550, 2250), 85), "ə": _v((500, 1450, 2450), 50), "ɐ": _v((620, 1250, 2400), 55),
    "ɜ": _v((560, 1400, 2400), 60),
    "m": _s((250, 1100, 2200), 65, 0.55, BN), "n": _s((250, 1600, 2500), 60, 0.55, BN), "ŋ": _s((250, 1500, 2300), 65, 0.55, BN),
    "l": _s((350, 1100, 2600), 60, 0.8), "ʁ": _s((450, 1300, 2200), 55, 0.6), "ɾ": _s((450, 1300, 2200), 30, 0.6), "j": _s((280, 2200, 2900), 45, 0.8),
    "s": _f(6800, 2600, 1.0, 90), "z": _f(6800, 2600, 0.6, 70, 0.4), "ʃ": _f(3000, 1800, 1.1, 95), "ʒ": _f(3000, 1800, 0.7, 75, 0.4),
    "ç": _f(4200, 2000, 0.8, 85), "x": _f(1800, 1500, 0.8, 85), "f": _f(6000, 6000, 0.35, 85), "v": _f(5000, 5000, 0.2, 60, 0.5),
    "h": dict(k="h", ms=60),
    "p": _p(900, 700, False, 35), "b": _p(900, 700, True, 8), "t": _p(4500, 2500, False, 40), "d": _p(4500, 2500, True, 8),
    "k": _p(2000, 1500, False, 40), "g": _p(2000, 1500, True, 8),
}
ALIAS = {"c": "ç", "ɡ": "g", "r": "ʁ", "ʔ": "h"}
PHONEME_TABLE.update({a: PHONEME_TABLE[b] for a, b in ALIAS.items()})
PAUSE = {",": 160, ".": 220, "?": 220, "!": 220, ";": 180, ":": 180, " ": 30}
RAMP = {",": (20, 1.08), ".": (40, 0.86), "?": (40, 1.38), "!": (20, 1.0), ";": (20, 1.04), ":": (20, 1.04)}  # frames before the pause, pitch factor reached


def phonemes(text):
    """Flat list of IPA symbols (stress marks, length marks and , . ? ! kept) from the rule-based espeak-ng German phonemizer."""
    global _PH
    if _PH is None:
        from piper.phonemize_espeak import EspeakPhonemizer
        _PH = EspeakPhonemizer()
    out = []
    for s in _PH.phonemize("de", text or ""):
        out.extend(s)
    return out


def _segments(text):
    segs, stress = [], 0
    for p in phonemes(text):
        if p in "ˈˌ":
            stress = 2 if p == "ˈ" else 1
        elif p == "ː":
            if segs and segs[-1].get("k") in ("v", "s"):
                segs[-1]["ms"] *= 1.7
        elif p in PAUSE:
            segs.append(dict(k="pause", ms=PAUSE[p], punct=p))
        else:
            e = PHONEME_TABLE.get(ALIAS.get(p, p))
            if e is None:
                continue
            if e["k"] == "v":
                segs.append(dict(e, av=1.0, B=BV, st=stress, ms=e["ms"] * (1.25 if stress == 2 else 1.0)))
                stress = 0
            elif e["k"] == "p":
                segs += [dict(k="c", ms=45, av=0.25 if e["voiced"] else 0.0), dict(k="b", ms=10, af=1.0, fc=e["fc"], fb=e["fb"]),
                         dict(k="a", ms=e["asp"], ah=0.5)]
            else:
                segs.append(dict(e))
    return segs


def _smooth(x, n):
    return np.convolve(np.pad(x, (n // 2, n // 2), mode="edge"), np.ones(n) / n, mode="valid")[: len(x)]


def _frames(segs, rate, f0):
    """Per-frame parameter arrays: voicing, aspiration, frication amplitudes, formant tracks, pitch, plus frication segment spans."""
    av, ah, af, st, anchors, spans, ramps, n = [], [], [], [], [], [], [], 0
    for s in segs:
        m = max(1, int(round(s["ms"] * CAL["dv" if s["k"] in "vs" else "dc"] / (5.0 * rate))))
        av += [s.get("av", 0.0)] * m
        ah += [s.get("ah", 0.55 if s["k"] == "h" else 0.0)] * m
        af += [s.get("af", 0.0)] * m
        st += [s.get("st", 0)] * m
        if s.get("F"):
            anchors.append((n + m // 2, s["F"], s["B"]))
        if s.get("af"):
            spans.append((n, n + m, s["fc"], s["fb"]))
        if s["k"] == "pause" and s["punct"] in RAMP:
            ramps.append((n, s["punct"]))
        n += m
    av, ah, af, st = np.array(av), np.array(ah), np.array(af), np.array(st)
    if not anchors:
        anchors = [(0, (500, 1500, 2500), BV)]
    ix = [a[0] for a in anchors]
    F = [CAL["fs"] * np.interp(np.arange(n), ix, [a[1][j] for a in anchors]) for j in range(3)]
    B = [CAL["bw"] * np.interp(np.arange(n), ix, [a[2][j] for a in anchors]) for j in range(3)]
    voiced = np.flatnonzero(av > 0.3)
    last = voiced[-1] if len(voiced) else n - 1
    p = f0 * (1.0 - 0.10 * np.arange(n) / max(1, last)) * (1.0 + 0.10 * (st == 2) + 0.04 * (st == 1))
    for at, k in ramps:  # phrase-final pitch movement just before the pause: rising for '?', falling for '.'
        length, g = RAMP[k]
        a = max(0, at - length)
        p[a:at] *= np.linspace(1.0, g, at - a)
    return n, _smooth(av, 3), _smooth(ah, 3), af, F, B, _smooth(p, 7), spans


def _res(x, f, b, zi):
    r = np.exp(-np.pi * b / SR)
    a1, a2 = -2 * r * np.cos(2 * np.pi * f / SR), r * r
    return lfilter([1 + a1 + a2], [1, a1, a2], x, zi=zi)


def _render(segs, f0, rate):
    n, av, ah, af, F, B, p, spans = _frames(segs, rate, f0)
    rng = np.random.default_rng(1234)
    N, xs, t = n * FR, (np.arange(n) + 0.5) * FR, np.arange(n * FR)
    av_s, ah_s, f0_s, af_s = (np.interp(t, xs, a) for a in (av, ah, p, af))
    pulses = np.flatnonzero(np.diff(np.floor(np.cumsum(f0_s) / SR), prepend=0) > 0)
    exc = np.zeros(N)
    exc[pulses] = av_s[pulses] * (1 + 0.04 * rng.standard_normal(len(pulses)))
    exc = lfilter([1.0], [1, -CAL["tilt"]], exc) + CAL["ahg"] * 0.12 * (ah_s + 0.04 * av_s) * rng.standard_normal(N)
    out, zi = np.zeros(N), [np.zeros(2) for _ in range(5)]
    for i in range(n):
        x = exc[i * FR:(i + 1) * FR]
        for j, (f, b) in enumerate([(F[0][i], B[0][i]), (F[1][i], B[1][i]), (F[2][i], B[2][i]), (3500, 220), (4500, 300)]):
            x, zi[j] = _res(x, f, b, zi[j])
        out[i * FR:(i + 1) * FR] = x
    out *= np.minimum(1.0, 20 * np.maximum(av_s, ah_s))  # exact silence in pauses: no resonator ring-down for a pitch tracker to latch onto
    on = av_s > 0.5
    ref = float(np.sqrt(np.mean(out[on] ** 2))) if on.any() else float(np.sqrt(np.mean(out ** 2)) + 1e-9)
    for a, b, fc, fb in spans:
        lo, hi = max(200, fc - fb / 2) / (SR / 2), min(10500, fc + fb / 2) / (SR / 2)
        z = sosfilt(butter(2, [lo, hi], "band", output="sos"), rng.standard_normal((b - a) * FR))
        out[a * FR:b * FR] += CAL["afg"] * ref * z / (z.std() + 1e-9) * af_s[a * FR:b * FR]
    return out.astype(np.float32)


def synth(text, f0=None, rate=1.0, sr=SR):
    """German text -> float32 mono in [-1, 1] at `sr`. f0 = mean pitch in Hz, rate = speed factor. Never raises."""
    try:
        segs = _segments(text)
        if not any(s["k"] != "pause" for s in segs):
            return np.zeros(int(0.1 * SR), np.float32)
        pad = [dict(k="pause", ms=40, punct=" ")]
        x = _render(pad + segs + pad, float(f0 or CAL["f0"]), max(0.3, float(rate)))
        pk = float(np.abs(x).max())
        if not np.isfinite(pk) or pk <= 0:
            return np.zeros(int(0.1 * SR), np.float32)
        x = np.nan_to_num(x * (0.85 / pk)).astype(np.float32)
        if sr != SR:
            x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * sr / SR)), np.arange(len(x)), x).astype(np.float32)
        return x
    except Exception:
        return np.zeros(int(0.1 * SR), np.float32)
