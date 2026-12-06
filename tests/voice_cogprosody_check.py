#!/usr/bin/env python3
"""Hybrid voice gate: cognition (E-PQ) -> prosody (cogprosody.py), humanize.render honouring it, GET /voice exposing it.
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_cogprosody_check.py
Marker: VOICE-COG-PASS"""
import json
import os
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

import numpy as np  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "guest", "opt", "mgd", "voice"))
cp = load("guest/opt/mgd/voice/cogprosody.py", "vcog")
hz = load("guest/opt/mgd/voice/humanize.py", "vhum2")
sv = load("guest/opt/mgd/voice/server.py", "vsrv4")
SR = 22050
B = dict(cp.BASE)
neutral = cp.prosody(B)
check("identity_at_base", all(neutral[k] == 1.0 for k in ("rate", "pause_scale", "noise_scale", "noise_w", "breath_after")) and neutral["arousal"] == 0.0, str(neutral))
tense = cp.prosody(dict(B, vigilance=1.0, risk=0.9))
calm = cp.prosody(dict(B, vigilance=-0.5, risk=-0.4))
check("arousal_speeds_up_and_breathes_sooner", tense["rate"] < 1.0 < calm["rate"] and tense["breath_after"] < 1.0 < calm["breath_after"] and tense["arousal"] > 0 > calm["arousal"], "%s %s" % (tense, calm))
check("precision_lengthens_pauses", cp.prosody(dict(B, precision=1.0))["pause_scale"] > 1.0 > cp.prosody(dict(B, precision=-1.0))["pause_scale"])
check("empathy_adds_expressiveness", cp.prosody(dict(B, empathy=1.0))["noise_scale"] > 1.0 > cp.prosody(dict(B, empathy=-1.0))["noise_scale"])
check("sad_mood_is_slower_than_happy", cp.prosody(dict(B, mood=-1.0))["rate"] > 1.0 > cp.prosody(dict(B, mood=1.0))["rate"])
ext = [cp.prosody({k: s for k in B}) for s in (-1.0, 1.0)] + [cp.prosody(dict(B, vigilance=1, risk=1, precision=1, empathy=1, mood=1)), cp.prosody(dict(B, vigilance=-1, risk=-1, precision=-1, empathy=-1, mood=-1))]
bounds = {"rate": (0.88, 1.12), "pause_scale": (0.7, 1.3), "noise_scale": (0.8, 1.25), "noise_w": (0.8, 1.25), "breath_after": (0.8, 1.2)}
check("extremes_stay_bounded", all(lo <= p[k] <= hi for p in ext for k, (lo, hi) in bounds.items()), str(ext))
check("missing_fields_default_to_base", cp.prosody({}) == neutral)

d = tmpdir()
epq = os.path.join(d, "epq.json")
open(epq, "w").write(json.dumps({"schema": "OMEGAMOUTH_EPQ/v1", "vectors": {"precision_val": 0.9, "risk_val": 0.1, "empathy_val": 0.5, "autonomy_val": 0.7, "vigilance_val": 0.8}, "mood_buffer": -0.2}))
mt = os.path.getmtime(epq)
c = cp.read(epq, max_age=0)
check("read_real_format", abs(c["precision"] - 0.9) < 1e-9 and abs(c["mood"] + 0.2) < 1e-9 and set(c) == set(B), str(c))
check("read_is_read_only", os.path.getmtime(epq) == mt and json.load(open(epq))["mood_buffer"] == -0.2)
check("read_missing_or_broken_falls_back_to_base", cp.read(os.path.join(d, "nope.json"), max_age=0) == B and cp.read(__file__, max_age=0) == B)
open(epq, "w").write(json.dumps({"vectors": {"precision_val": 9, "risk_val": -9, "empathy_val": 0, "autonomy_val": 0, "vigilance_val": 0}, "mood_buffer": 5}))
cc = cp.read(epq, max_age=0)
check("read_clamps_to_unit_range", all(-1.0 <= v <= 1.0 for v in cc.values()), str(cc))


def synth(c, ls):
    return (0.3 * np.sin(np.arange(int(SR * 0.05 * len(c) * ls)) * 0.05)).astype(np.float32)


txt = "Das ist gut, wirklich gut. Wir machen weiter, und zwar jetzt gleich. Drei Dinge noch."
a0, _ = hz.render(txt, synth, SR, seed=4)
a1, _ = hz.render(txt, synth, SR, seed=4, rate=1.0, pause_scale=1.0, breath_after=1.0)
check("render_defaults_unchanged", np.array_equal(a0, a1))
slow, _ = hz.render(txt, synth, SR, seed=4, rate=1.1)
fast, _ = hz.render(txt, synth, SR, seed=4, rate=0.9)
check("render_rate_changes_length", len(fast) < len(a0) < len(slow), "%d %d %d" % (len(fast), len(a0), len(slow)))
lp, _ = hz.render(txt, synth, SR, seed=4, pause_scale=1.3)
sp, _ = hz.render(txt, synth, SR, seed=4, pause_scale=0.7)
check("render_pause_scale_changes_length", len(sp) < len(a0) < len(lp))
long5 = " ".join(["Das ist ein ziemlich langer Satz, der viel Zeit zum Sprechen braucht."] * 5)
nb = sum(1 for k, *_ in hz.render(long5, synth, SR, seed=3)[1] if k == "breath")
nb2 = sum(1 for k, *_ in hz.render(long5, synth, SR, seed=3, breath_after=0.8)[1] if k == "breath")
check("render_breath_after_scales_breath_count", nb2 >= nb, "%d %d" % (nb, nb2))


class Ctl:
    modes = ("monster", "human", "human_hq", "hybrid")
    mode = "hybrid"
    langs = ("de", "en")
    lang = "de"
    last_prosody = {"rate": 1.0}

    def cognition(self):
        return dict(B)


srv = sv.make_server(0, lambda p, s: "", lambda t, s: {}, lambda t: (b"", []), os.path.join(d, "blocked"), voice_ctl=Ctl())
threading.Thread(target=srv.serve_forever, daemon=True).start()
g = json.load(urllib.request.urlopen("http://127.0.0.1:%d/voice" % srv.server_address[1], timeout=10))
check("voice_get_has_cognition_and_hybrid", "hybrid" in g["modes"] and g["cognition"] == B and g["prosody"] == {"rate": 1.0}, str(g))
finish("VOICE-COG-PASS", 16)
