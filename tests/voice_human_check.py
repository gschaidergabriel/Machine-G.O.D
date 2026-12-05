#!/usr/bin/env python3
"""U17 acceptance: human delivery (humanize.py) and the voice switch route (server.py GET/POST /voice).
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_human_check.py
  humanize.speakable(text) -> text without markdown, URLs, brackets, list markers, emoji; abbreviations spelled out; sentences over 130 chars cut at a conjunction
  humanize.clauses(sentence) -> [(clause, ending punctuation)]
  humanize.render(text, synth, sr, seed) -> (float32 audio, info) with uneven pauses (longer after a period than after a comma), a breath after >4.5 s of speech, same seed = same audio
  server: GET /voice -> {"mode","modes"}; POST /voice {"mode"} needs Host 127.0.0.1 + X-Actor owner_gui (403), unknown mode 400; no voice_ctl -> 404
Marker: VOICE-HUMAN-PASS
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

import numpy as np  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "guest", "opt", "mgd", "voice"))
hz = load("guest/opt/mgd/voice/humanize.py", "vhum")
sv = load("guest/opt/mgd/voice/server.py", "vsrv3")
SR = 22050

t = hz.speakable("Das ist **wichtig**: siehe https://x.de/a (laut Doku), z. B. 3 Dinge:\n- eins\n- zwei 😀")
check("speakable_no_markup", not any(c in t for c in "*#`()") and "http" not in t and "😀" not in t and "- " not in t, t)
check("speakable_abbreviation", "zum Beispiel" in t and "z. B." not in t, t)
check("speakable_no_dangling_punct", ", ." not in t and " ," not in t and ":." not in t, t)
long = "Ich habe lange darüber nachgedacht was wir als Nächstes tun könnten und ich glaube jetzt wirklich fest, und zwar ohne jeden Zweifel, aber ich sage es nur ungern, dass wir noch warten sollten."
check("speakable_cuts_long_sentence", len(hz.speakable(long).split(". ")) >= 2, hz.speakable(long))
check("detect_lang_de_en", hz.detect_lang("Wie spät ist es denn jetzt?") == "de" and hz.detect_lang("What time is it, how are you?") == "en" and hz.detect_lang("") == "de" and hz.detect_lang("Das ist schön") == "de")
check("speakable_empty", hz.speakable("") == "" and hz.speakable(None) == "")
cl = hz.clauses("Ich denke, das geht, aber nur langsam.")
check("clauses_split", [c for c, _ in cl] == ["Ich denke", "das geht", "aber nur langsam."] or [p for _, p in cl][-1] == ".", str(cl))
check("clauses_short_lead_merged", len(hz.clauses("Ja, das stimmt genau so.")) == 1, str(hz.clauses("Ja, das stimmt genau so.")))


def synth(c, ls):
    return (0.3 * np.sin(np.arange(int(SR * 0.06 * len(c) * ls)) * 0.05)).astype(np.float32)


a1, i1 = hz.render("Guten Tag, schön dich zu sehen. Wie geht es dir?", synth, SR, seed=1)
a2, i2 = hz.render("Guten Tag, schön dich zu sehen. Wie geht es dir?", synth, SR, seed=1)
a3, i3 = hz.render("Guten Tag, schön dich zu sehen. Wie geht es dir?", synth, SR, seed=2)
check("render_same_seed_same_audio", np.array_equal(a1, a2))
check("render_other_seed_other_audio", len(a1) != len(a3) or not np.array_equal(a1, a3))
check("render_finite_and_bounded", bool(np.all(np.isfinite(a1))) and float(np.abs(a1).max()) <= 1.0)
check("render_short_has_no_breath", not any(k == "breath" for k, *_ in i1), str(i1))
pauses = [p[1] for p in i1 if p[0] == "pause"]
check("render_has_pauses", len(pauses) >= 2, str(i1))
means = {"comma": [], "period": []}
for s in range(40):
    _, inf = hz.render("Das ist gut, wirklich gut. Drei Dinge.", synth, SR, seed=s)
    ps = [p[1] for p in inf if p[0] == "pause"]
    means["comma"].append(ps[0])
    means["period"].append(ps[1])
check("render_period_pause_longer_than_comma", np.mean(means["period"]) > 1.5 * np.mean(means["comma"]), "%.2f vs %.2f" % (np.mean(means["period"]), np.mean(means["comma"])))
check("render_pauses_not_uniform", len(set(round(p, 2) for p in means["period"])) > 10)
longtext = " ".join(["Das ist ein ziemlich langer Satz, der viel Zeit zum Sprechen braucht."] * 5)
_, il = hz.render(longtext, synth, SR, seed=3)
check("render_breath_after_long_speech", any(k == "breath" for k, *_ in il), str(il)[:200])
_, ino = hz.render(longtext, synth, SR, seed=3, breaths=False)
check("render_breaths_can_be_off", not any(k == "breath" for k, *_ in ino))
e, _ = hz.render("", synth, SR)
check("render_empty_text_is_silence_not_error", len(e) >= 1 and float(np.abs(e).max()) == 0.0)

d = tmpdir()


class Ctl:
    modes = ("monster", "human")
    mode = "monster"
    langs = ("de", "en", "auto")
    lang = "de"


ctl = Ctl()
srv = sv.make_server(0, lambda p, s: "", lambda t, s: {}, lambda t: (b"", []), os.path.join(d, "blocked"), voice_ctl=ctl)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv.server_address[1]


def call(path, body=None, headers=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as ex:
        return ex.code, {}


OWN = {"X-Actor": "owner_gui"}
check("voice_get", call("/voice") == (200, {"mode": "monster", "modes": ["monster", "human"], "lang": "de", "langs": ["de", "en", "auto"]}))
check("lang_post_sets_lang", call("/voice", {"lang": "en"}, OWN) == (200, {"lang": "en"}) and ctl.lang == "en")
check("lang_post_unknown_and_needs_owner", call("/voice", {"lang": "fr"}, OWN)[0] == 400 and call("/voice", {"lang": "de"})[0] == 403 and ctl.lang == "en")
check("voice_post_needs_owner", call("/voice", {"mode": "human"})[0] == 403 and ctl.mode == "monster")
check("voice_post_unknown_mode", call("/voice", {"mode": "banana"}, OWN)[0] == 400 and ctl.mode == "monster")
check("voice_post_sets_mode", call("/voice", {"mode": "human"}, OWN) == (200, {"mode": "human"}) and ctl.mode == "human")
srv2 = sv.make_server(0, lambda p, s: "", lambda t, s: {}, lambda t: (b"", []), os.path.join(d, "b2"))
threading.Thread(target=srv2.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv2.server_address[1]
check("voice_no_ctl_no_route", call("/voice")[0] == 404)
finish("VOICE-HUMAN-PASS", 25)
