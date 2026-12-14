"""Gates S1-S5: staged path capture(RAM) -> features -> staging -> reflection -> world model, with rollback, delete and pause."""
import os, sys, tempfile, sqlite3, time, json, glob
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ.update(RETINA_SELF_STATE=d, RETINA_SELF_UNIFIED=d + "/u.db", RSELF_MIN_N="3", RSELF_MIN_SPAN="2", RSELF_MIN_CONF="0.55")
sqlite3.connect(d + "/u.db").executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
sys.path.insert(0, os.path.expanduser("~/retina-self"))
json.dump({"granted_by": "t", "ts": 1}, open(d + "/CONSENT", "w"))
from rself import common, reflect, prefs, voiceid
import numpy as np
W = lambda q="select count(*) from f2_retina_obs": sqlite3.connect(d + "/u.db").execute(q).fetchone()[0]
S = lambda q, *a: sqlite3.connect(d + "/self.db").execute(q, a).fetchall()
# S1 raw capture is RAM only: after feeding audio through the feature stage nothing audio-like is on disk, vectors are tiny
voiceid.add("gabriel", (0.1 * np.random.randn(48000)).astype(np.float32))
files = [f for f in glob.glob(d + "/**", recursive=True) if os.path.isfile(f)]
assert not [f for f in files if f.endswith((".wav", ".raw", ".pcm", ".mp3", ".flac"))] and max(os.path.getsize(f) for f in files) < 200_000
assert max(r[0] for r in S("select length(vec) from voiceprint")) < 1000
print("S1 ok: no audio files, vectors only")
# S2/S3 features arrive in STAGING with confidence+evidence+timestamp, the world model stays untouched
common.obs("gabriel", "aeusserung", "source=mic speaker=gabriel", 0.7, evid={"score": 0.4}, key="mic|gabriel|direct")
prefs.observe("editor_theme", "dark", 0.5, "seen on screen")
rows = S("select konf,evid,first_ts,status from staging"); assert rows and all(r[0] is not None and r[1] and r[2] and r[3] == "tentative" for r in rows), rows
assert W() == 0, "world model written before reflection"
print("S2/S3 ok: staged", len(rows), "items, world rows", W())
# S4 reflection: one observation alone is not promoted; repeated+span promotes; contradiction holds; explicit promotes
r = reflect.reflect(); assert r["promoted"] == 0 and W() == 0, r
for _ in range(3): time.sleep(1.1); common.obs("gabriel", "aeusserung", "source=mic speaker=gabriel", 0.7, evid={"score": 0.4}, key="mic|gabriel|direct")
for v in ("dark", "light"):                                    # contradicting observations in one slot, both repeated
    for _ in range(3): prefs.observe("ide", v, 0.6, "obs " + v)
time.sleep(2.2)
r = reflect.reflect(); print("reflect", r)
promoted = S("select art,key,n from staging where status='promoted'"); assert ("aeusserung", "mic|gabriel|direct", 4) in promoted, promoted
assert r["contradiction"] >= 2 and S("select count(*) from staging where flag like 'contradiction%' and status='tentative'")[0][0] >= 2
assert not [x for x in promoted if x[0] == "praeferenz_beobachtet" and x[1].startswith("ide=")], "contradicting prefs promoted"
prefs.state("editor_theme", "light")                          # explicit confirmation by Gabriel -> promoted on next reflection
reflect.reflect(); assert S("select status from staging where art='praeferenz_bestaetigt'")[0][0] == "promoted"
assert S("select count(*) from reflection where decision in ('promote','hold')")[0][0] >= 3
print("S4 ok: promoted", len(S("select 1 from staging where status='promoted'")), "held", S("select count(*) from staging where flag like 'contradiction%'")[0][0])
# S5 world model holds only promoted items; rollback returns item to staging; delete removes staged; pause stops promotion
assert W() == len(S("select 1 from staging where status='promoted'")), (W(), "world rows != promoted items")
sid = S("select id from staging where art='aeusserung'")[0][0]; before = W()
rb = reflect.rollback(sid); assert rb["world_rows_removed"] == 1 and W() == before - 1 and S("select status from staging where id=?", sid)[0][0] == "held", rb
n = reflect.delete(all_=True); assert n >= 2 and not S("select 1 from staging where status='tentative'")
prefs.observe("x", "y", 0.9, "p"); time.sleep(2.2); [prefs.observe("x", "y", 0.9, "p") for _ in range(3)]
open(d + "/PAUSE", "w").close(); w0 = W(); assert reflect.reflect().get("skipped") and W() == w0, "promoted while paused"
os.remove(d + "/PAUSE"); assert reflect.reflect()["promoted"] >= 1
print("S5 ok: world==promoted, rollback, delete, pause")
print("TEST_PIPELINE_OK")
