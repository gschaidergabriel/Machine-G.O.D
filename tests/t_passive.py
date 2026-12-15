"""Gate: passive owner-voice learning (face-gated, rate-limited, foreign voices rejected, claim-owner). Synthetic voices: machinery proof only."""
import os, sys, tempfile, json, time, subprocess
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
os.environ["RETINA_SELF_STATE"] = d
os.environ["RETINA_SELF_UNIFIED"] = os.path.join(d, "unified.db")
import sqlite3 as _s; _s.connect(os.path.join(d, "unified.db")).executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
os.environ["RETINA_SELF_VOICE_BACKEND"] = "wespeaker-resnet34"
sys.path[:0] = [os.path.expanduser("~/retina-self"), os.path.expanduser("~/omega-voice")]
import numpy as np, scipy.signal as ss
from rself import common, passive, voiceid, persons
from server.engine import SpeechEngine
from server import formant
os.makedirs(common.STATE, mode=0o700, exist_ok=True)
json.dump({"granted_by": "test", "ts": time.time(), "scope": "test"}, open(common.CONSENT, "w"))
eng = SpeechEngine()
T = ["Das ist ein Test der Spracherkennung.", "Heute scheint die Sonne ueber der Stadt.", "Bitte speichere die Datei im Projekt."]
def clip(txt, **kw):
    y = eng.synth(txt, "de", formant.VoiceParams(**kw))
    return ss.resample_poly(np.asarray(y, np.float32), 16000, formant.FS).astype(np.float32)
own = [clip(t, f0_base=f, fscale=1.0) for t in T for f in (115.0, 117.0)]
other = [clip(t, f0_base=190.0, fscale=1.15) for t in T]
low = [clip(t, f0_base=80.0, fscale=0.82, rate=0.85) for t in T]
passive.RATE_LIMIT = 0.0
t = time.time()
# 1) no face -> nothing learned
assert passive.learn(own[0], t)[1] == "no_recent_face"
# 2) bootstrap: face seen + 6 consistent clips -> promoted (>=5 candidates)
res = []
for i, p in enumerate(own):
    passive.note_owner_face(time.time()); res.append(passive.learn(p, time.time())[1])
assert any(r.startswith("promoted_") for r in res), res
assert voiceid.stats()["enrolled"] >= 3, voiceid.stats()
# 3) enrolled: owner voice accepted, foreign voice rejected even with face in view
passive.note_owner_face(time.time()); a = passive.learn(own[0], time.time())[1]
passive.note_owner_face(time.time()); b = passive.learn(other[0], time.time())[1]
assert a == "accepted" and b == "rejected", (a, b)
# 4) rate limit
passive.RATE_LIMIT = 60.0; passive.note_owner_face(time.time())
assert passive.learn(own[1], time.time())[1] == "rate_limited"
# 5) cap
passive.RATE_LIMIT = 0.0; c = common.db(); n = c.execute("select count(*) from passive_clip").fetchone()[0]; c.close()
passive.MAX_CLIPS = n; passive.note_owner_face(time.time())
assert passive.learn(own[1], time.time())[1] == "cap_reached"
# 6) claim-owner moves an auto person's vectors into the owner voiceprint and deletes the person
for p in low: persons.assign_voice(p)
pl = persons.list_persons(); pid = [r[0] for r in pl if r[2] == "auto"][0]
before = voiceid.stats()["enrolled"]
env = dict(os.environ); r = subprocess.run([sys.executable, "-W", "ignore", "-m", "rself.cli", "claim-owner", str(pid)], cwd=os.path.expanduser("~/retina-self"), env=env, capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-300:]
assert voiceid.stats()["enrolled"] > before and not [x for x in persons.list_persons() if x[0] == pid]
# 7) pause honored
open(common.PAUSE, "w").close(); passive.MAX_CLIPS = 999
assert passive.learn(own[0], time.time())[1] == "inactive"
print("PASSIVE_OK")
