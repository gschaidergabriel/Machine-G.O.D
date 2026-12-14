"""Gate: speaker embedding enrol/verify/unknown with synthetic distinct voices (formant synth, 3 param sets) in an isolated state dir.
Synthetic != real: this proves the machinery only. The real-recording test is a separate manual gate."""
import os, sys, tempfile, sqlite3
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ["RETINA_SELF_STATE"] = d
sys.path[:0] = [os.path.expanduser("~/retina-self"), os.path.expanduser("~/omega-voice")]
import numpy as np, scipy.signal as ss
from rself import voiceid, common
from server.engine import SpeechEngine
from server import formant
eng = SpeechEngine()
T = ["Das ist ein Test der Spracherkennung.", "Heute scheint die Sonne ueber der Stadt.", "Bitte speichere die Datei im Projekt.", "Der Zug faehrt um acht Uhr ab.",
     "Wir bauen ein System das lernt.", "Wie spaet ist es gerade bei dir.", "Ich moechte einen Kaffee trinken gehen.", "Die Ergebnisse sehen sehr gut aus."]
def clip(txt, **kw):
    p = formant.VoiceParams(**kw); y = eng.synth(txt, "de", p)
    return ss.resample_poly(np.asarray(y, np.float32), 16000, formant.FS).astype(np.float32)

V = {"gab": dict(f0_base=115.0, fscale=1.0), "other1": dict(f0_base=190.0, fscale=1.15), "other2": dict(f0_base=140.0, fscale=0.92), "other3": dict(f0_base=210.0, fscale=1.2)}
# enrol 'gab' on 5 clips; impostor calibration from other1/other2 (stand-in for system-channel voices); test on unseen sentences
for t in T[:5]: assert voiceid.add("gabriel", clip(t, **V["gab"])), "enrol failed"
for t in T[:3]:
    voiceid.add("gabriel", clip(t, **V["other1"]), kind="impostor"); voiceid.add("gabriel", clip(t, **V["other2"]), kind="impostor")
print("stats", voiceid.stats())
res = {}
for name, kw in V.items():
    res[name] = [voiceid.verify(clip(t, **kw)) for t in T[5:]]
    print(name, [(l, s) for l, s, _ in res[name]])
ok_gab = sum(l == "gabriel" for l, _, _ in res["gab"]); bad = sum(l == "gabriel" for n in ("other1", "other3") for l, _, _ in res[n]); close_fa = sum(l == "gabriel" for l, _, _ in res["other2"])
silence = voiceid.verify(np.zeros(16000, np.float32) + 1e-4 * np.random.randn(16000).astype(np.float32))
print("genuine accepted", ok_gab, "/", len(T[5:]), "distinct-impostor accepted", bad, "/", 2 * len(T[5:]), "| KNOWN LIMIT close-voice(other2, 25 Hz apart) false accepts:", close_fa, "/", len(T[5:]), "silence", silence[0])
assert ok_gab >= 2 and bad == 0 and silence[0] == "unknown"
# store holds only vectors, no audio
c = sqlite3.connect(common.SELF_DB); assert max(r[0] for r in c.execute("select length(vec) from voiceprint")) < 1000
import glob; assert not glob.glob(d + "/*.wav") and not glob.glob(d + "/*.raw")
print("TEST_VOICEID_OK")
