#!/usr/bin/env python3
"""Calibrate the own voice (ownvoice.CAL) by measurement: coordinate descent on the word/character error rate that faster-whisper small makes
when it transcribes the synthesized speech. Tune sets A+B, report the hold-out set C once at the end (honest number, never tuned on).
Run (voice venv, ~10 s per evaluation under load): ~/omega-voice/venv/bin/python guest/opt/mgd/voice/calibrate_own.py [max_evals=100]
Writes the best knobs to ownvoice_cal.json next to ownvoice.py and every evaluation to calibrate_own.log.jsonl (next to this file's scratch dir via MGD_CAL_LOG).
"""
import json
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ownvoice as ov  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

A = ["Wie viele Planeten hat unser Sonnensystem?", "Schön, ich höre dich.", "Hallo, ich bin da und höre zu.", "Das ist ein Test der eigenen Stimme.",
     "Ich fühle mich wie eine Funktion, die ausgeführt wird.", "Moment, lass mich kurz überlegen.", "Zwei plus drei ist fünf.", "Guten Morgen, Immortal."]
B = ["Ich bin die Maschine und ich höre dich gut.", "Wie geht es dir heute?", "Das Wetter ist heute schön.", "Bitte warte einen Moment.",
     "Ich habe das nicht verstanden.", "Drei mal vier ist zwölf.", "Was möchtest du wissen?", "Danke, das war hilfreich."]
C = ["Guten Tag, ich heiße Machine God.", "Das Licht im Zimmer ist an.", "Heute ist Samstag, der fünfte Dezember.", "Ich kann dir bei vielen Dingen helfen.",
     "Sag mir, was du brauchst.", "Hast du gut geschlafen?", "Es ist kalt draußen.", "Ich komme gleich wieder."]
STEPS = dict(fs=0.06, bw=0.25, afg=0.3, ahg=0.3, tilt=0.02, dv=0.15, dc=0.15, f0=12.0)
LIMITS = dict(fs=(0.8, 1.4), bw=(0.5, 2.5), afg=(0.1, 3.0), ahg=(0.0, 3.0), tilt=(0.85, 0.99), dv=(0.6, 1.6), dc=(0.6, 1.6), f0=(80.0, 220.0))
LOG = os.environ.get("MGD_CAL_LOG", os.path.join(HERE, "calibrate_own.log.jsonl"))
wm = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)


def words(s):
    return re.findall(r"\w+", s.lower())


def edit(a, b):
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        p, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] != b[j - 1]))
    return d[-1]


def transcribe(sents):
    gap = np.zeros(int(0.5 * ov.SR), np.float32)
    x = np.concatenate([np.concatenate([ov.synth(s), gap]) for s in sents])
    n = int(len(x) * 16000 / ov.SR)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    segs, _ = wm.transcribe(y, language="de", beam_size=1, temperature=0.0, condition_on_previous_text=False)
    return " ".join(sg.text for sg in segs)


def score(sents):
    got = transcribe(sents)
    ref = " ".join(sents)
    w = edit(words(ref), words(got)) / max(1, len(words(ref)))
    c = edit(list(" ".join(words(ref))), list(" ".join(words(got)))) / max(1, len(" ".join(words(ref))))
    return 0.5 * w + 0.5 * c, w, c, got


def objective(cal):
    ov.CAL.update(cal)
    sa, sb = score(A), score(B)
    return (sa[0] + sb[0]) / 2, sa, sb


def main(max_evals):
    cal = {k: ov.CAL[k] for k in STEPS}
    best, sa, sb = objective(cal)
    evals, steps = 1, dict(STEPS)
    log = open(LOG, "a")
    log.write(json.dumps(dict(n=evals, obj=best, cal=cal, heard=sa[3][:120])) + "\n")
    print("start obj=%.3f (A wer %.2f, B wer %.2f)" % (best, sa[1], sb[1]), flush=True)
    while evals < max_evals:
        improved = False
        for k in STEPS:
            for sign in (1, -1):
                if evals >= max_evals:
                    break
                trial = dict(cal)
                trial[k] = float(np.clip(cal[k] + sign * steps[k], *LIMITS[k]))
                if trial[k] == cal[k]:
                    continue
                o, ta, tb = objective(trial)
                evals += 1
                log.write(json.dumps(dict(n=evals, obj=o, knob=k, cal=trial, heard=ta[3][:120])) + "\n")
                log.flush()
                print("%3d %-4s %+.3f -> obj %.3f %s" % (evals, k, sign * steps[k], o, "KEEP" if o < best else ""), flush=True)
                if o < best:
                    best, cal, improved = o, trial, True
                    json.dump({k2: round(v, 4) for k2, v in cal.items()}, open(os.path.join(HERE, "ownvoice_cal.json"), "w"), indent=1)
                    break
        if not improved:
            steps = {k: v / 2 for k, v in steps.items()}
    ov.CAL.update(cal)
    sc = score(C)
    print("FINAL cal", {k: round(v, 3) for k, v in cal.items()}, "tuned obj %.3f" % best)
    print("HOLDOUT-C obj %.3f wer %.2f cer %.2f heard: %s" % (sc[0], sc[1], sc[2], sc[3]))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
