"""Gate: configurable owner name (Andreas' machine): synthetic enrol + assign_voice labels the owner with the configured name."""
import os, sys, tempfile, json, time
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
os.environ.update(RETINA_SELF_STATE=d, RETINA_SELF_UNIFIED=os.path.join(d, "u.db"), RETINA_SELF_OWNER="andreas", RETINA_SELF_VOICE_BACKEND="wespeaker-resnet34")
import sqlite3; sqlite3.connect(os.path.join(d, "u.db")).executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
sys.path[:0] = [os.path.expanduser("~/retina-self"), os.path.expanduser("~/omega-voice")]
import scipy.signal as ss, numpy as np
from rself import common, voiceid, persons
from server.engine import SpeechEngine
from server import formant
os.makedirs(common.STATE, mode=0o700, exist_ok=True); json.dump({"granted_by": "t", "ts": time.time(), "scope": "t"}, open(common.CONSENT, "w"))
assert common.OWNER == "andreas"
eng = SpeechEngine()
cl = lambda t, f: ss.resample_poly(np.asarray(eng.synth(t, "de", formant.VoiceParams(f0_base=f, fscale=1.0)), np.float32), 16000, formant.FS).astype(np.float32)
T = ["Das ist ein Test der Spracherkennung.", "Heute scheint die Sonne ueber der Stadt.", "Bitte speichere die Datei im Projekt."]
for t in T:
    for f in (115.0, 117.0): voiceid.add(common.OWNER, cl(t, f))
pid, name, sc, act = persons.assign_voice(cl(T[0], 116.0))
assert name == "andreas" and act == "matched", (name, act)
c = common.db(); assert {r[0] for r in c.execute("select distinct who from voiceprint")} == {"andreas"}
c.close(); print("OWNER_OK")
