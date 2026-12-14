"""Gate: multi-person voice profiles with synthetic distinct voices in an isolated state dir.
Synthetic != real: this proves the machinery only. The real-recording test is a separate manual gate."""
import os, sys, tempfile, sqlite3, time, json
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
os.environ["RETINA_SELF_STATE"] = d
os.environ["RETINA_SELF_UNIFIED"] = os.path.join(d, "unified.db")
import sqlite3 as _s; _s.connect(os.path.join(d, "unified.db")).executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
os.environ["RETINA_SELF_VOICE_BACKEND"] = "wespeaker-resnet34"
os.environ["RSELF_JOIN"], os.environ["RSELF_NEW"] = "0.70", "0.66"   # synthetic voices come from one synthesizer, so they are unnaturally close (cross 0.5-0.65): stricter than the real-world defaults 0.60/0.40
sys.path[:0] = [os.path.expanduser("~/retina-self"), os.path.expanduser("~/omega-voice")]
import numpy as np, scipy.signal as ss
from rself import persons, common
from server.engine import SpeechEngine
from server import formant

# consent file required
os.makedirs(common.STATE, mode=0o700, exist_ok=True)
json.dump({"granted_by": "test", "ts": time.time(), "scope": "test"}, open(common.CONSENT, "w"))

eng = SpeechEngine()
T = ["Das ist ein Test der Spracherkennung.", "Heute scheint die Sonne ueber der Stadt.", "Bitte speichere die Datei im Projekt."]

def clip(txt, **kw):
    p = formant.VoiceParams(**kw)
    y = eng.synth(txt, "de", p)
    return ss.resample_poly(np.asarray(y, np.float32), 16000, formant.FS).astype(np.float32)

# Three distinct synthetic speakers (using t_voiceid.py params: gab, other1, other3)
V = {
    "spk0": dict(f0_base=115.0, fscale=1.0),      # gab
    "spk1": dict(f0_base=190.0, fscale=1.15),     # other1
    "spk2": dict(f0_base=80.0, fscale=0.82, rate=0.85),   # low/slow: distinct from both spk0 and the high-pitched spk1
}

# Generate 3 clips per speaker (all >= 2s)
clips = {}
for name, kw in V.items():
    clips[name] = [clip(t, **kw) for t in T]

# Feed through assign_voice in interleaved order
results = []
order = []
for i in range(3):
    for name in ["spk0", "spk1", "spk2"]:
        order.append((name, i))

for name, idx in order:
    pid, pname, score, action = persons.assign_voice(clips[name][idx], source="test", backend="wespeaker-resnet34")
    results.append((name, idx, pid, pname, score, action))
    print(f"{name}[{idx}] -> person_id={pid} name={pname} score={score:.3f} action={action}")

# Assertions
# Exactly 3 auto persons created
auto_persons = [r for r in results if r[5] == "created"]
assert len(auto_persons) == 3, f"expected 3 created, got {len(auto_persons)}: {auto_persons}"

# The 2nd/3rd clip of each speaker is 'matched' to the same person id
for name in ["spk0", "spk1", "spk2"]:
    speaker_results = [r for r in results if r[0] == name]
    created = [r for r in speaker_results if r[5] == "created"]
    matched = [r for r in speaker_results if r[5] == "matched"]
    assert len(created) == 1, f"{name}: expected 1 created, got {len(created)}"
    assert len(matched) == 2, f"{name}: expected 2 matched, got {len(matched)}"
    pid = created[0][2]
    for m in matched:
        assert m[2] == pid, f"{name}: matched pid {m[2]} != created pid {pid}"

# Test rename
pid_to_rename = auto_persons[0][2]
ok = persons.rename(pid_to_rename, "test_renamed")
assert ok, "rename failed"
rows = persons.list_persons()
renamed_row = [r for r in rows if r[0] == pid_to_rename]
assert renamed_row and renamed_row[0][1] == "test_renamed", f"rename not persisted: {renamed_row}"

# Test delete_person
pid_to_delete = auto_persons[1][2]
ok = persons.delete_person(pid_to_delete)
assert ok, "delete_person failed"
rows = persons.list_persons()
deleted_row = [r for r in rows if r[0] == pid_to_delete]
assert not deleted_row, f"person not deleted: {deleted_row}"

# Verify staging has person_gehoert entries but f2_retina_obs is empty
c = sqlite3.connect(common.SELF_DB)
staging_count = c.execute("SELECT COUNT(*) FROM staging WHERE art='person_gehoert'").fetchone()[0]
c.close()
assert staging_count > 0, "no person_gehoert in staging"

u = sqlite3.connect(common.UNIFIED)
obs_count = u.execute("SELECT COUNT(*) FROM f2_retina_obs WHERE quelle='retina_self'").fetchone()[0]
u.close()
assert obs_count == 0, f"f2_retina_obs should be empty, got {obs_count}"

print("TEST_PERSONS_OK")
