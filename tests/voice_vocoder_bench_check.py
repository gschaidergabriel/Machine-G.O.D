#!/usr/bin/env python3
"""Vocoder bench gate: the stored Whisper WER/CER results (lab/wer_results.log, made by lab/run_wer.sh) must show
the trained model better than the fixed baseline in both languages, the reference recording near-clean (so the
metric is sound), and the not-yet-usable German number must stay visible in the plan. Offline, no model run.
Marker: VOICE-BENCH-PASS"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import check, finish  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
log = open(os.path.join(ROOT, "guest/opt/mgd/voice/lab/wer_results.log")).read()
plan = open(os.path.join(ROOT, "docs/VOICE-NEURAL-PLAN.md")).read()
R = {}
for m in re.finditer(r"== (\w+) (\w+)\nPOOLED wer=([\d.]+) cer=([\d.]+) n=(\d+) skipped=(\d+)", log):
    R[(m[1], m[2])] = (float(m[3]), float(m[4]), int(m[5]), int(m[6]))
check("all_six_results", len(R) == 6, str(sorted(R)))
check("all_48_sentences_none_skipped", all(v[2] == 48 and v[3] == 0 for v in R.values()), str(R))
for lg in ("de", "en"):
    ref, base, mod = (R.get((lg, c), (9, 9))[0] for c in ("reference", "baseline", "model"))
    check("%s_reference_clean" % lg, ref < 0.08, "%.3f" % ref)
    check("%s_model_beats_baseline" % lg, mod < base, "%.3f < %.3f" % (mod, base))
    check("%s_model_not_better_than_reference" % lg, mod >= ref, "%.3f >= %.3f" % (mod, ref))
check("en_model_wer_under_6pct", R.get(("en", "model"), (9,))[0] < 0.06)
check("de_not_yet_usable_is_said", R.get(("de", "model"), (0,))[0] > 0.10 and "not good enough to speak with" in plan)
finish("VOICE-BENCH-PASS", 10)
