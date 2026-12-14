"""Gate: prefs (confirmed vs tentative, evidence, edit/delete), activity (repo save -> inotify, working signal start/stop, obs rows), face drift (dated refs).
Isolated state + isolated unified.db copy of the f2_retina_obs schema."""
import os, sys, tempfile, sqlite3, time, json
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ["RETINA_SELF_STATE"] = d; os.environ["RETINA_SELF_UNIFIED"] = d + "/u.db"
sqlite3.connect(d + "/u.db").executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
sys.path.insert(0, os.path.expanduser("~/retina-self"))
import numpy as np
from rself import common, prefs, activity, face
U = lambda q, *a: sqlite3.connect(d + "/self.db").execute(q.replace("f2_retina_obs", "staging"), a).fetchall()   # features land in STAGING; unified.db is only written by reflect.py
# --- prefs
prefs.observe("editor_theme", "dark", 0.4, "seen dark editor in 3 screens")
prefs.observe("editor_theme", "dark", 0.4, "seen again")
t = [r for r in prefs.listing() if r[1] == "editor_theme"][0]
assert t[3] == "tentative" and 0.6 < t[4] < 0.8 and t[7] == 2 and t[6], t
prefs.state("editor_theme", "light")                       # explicit statement overrides the guess
rows = [r for r in prefs.listing() if r[1] == "editor_theme"]
assert len(rows) == 1 and rows[0][3] == "confirmed" and rows[0][4] == 1.0 and rows[0][2] == "light", rows
assert prefs.observe("editor_theme", "dark", 0.9, "x") == "confirmed-exists"      # observation cannot override a statement
assert prefs.delete(key="editor_theme") == 1 and not prefs.listing()
print("prefs ok")
# --- activity: a real file save in a watched dir is seen; working signal flips; obs rows written
w = d + "/repo"; os.makedirs(w); s = activity.Saves([w]); tr = activity.Tracker()
open(w + "/a.py", "w").write("x=1")
time.sleep(0.3); ev = s.poll(); assert any(n == "a.py" for _, _, n in ev), ev
sm = activity.sample(s, voice_age=1e9); assert sm["saves_15m"] >= 1 and sm["score"] >= 0.5, sm
assert tr.step(sm) == ["start"]
sm2 = dict(sm, score=0.1, saves_15m=0); assert tr.step(sm2) == ["stop"]
arts = [r[0] for r in U("select art from f2_retina_obs")]; assert arts.count("gabriel_arbeitet_in_mir") == 2 and "aktivitaet_dateispeicherung" in arts, arts
content = json.dumps(U("select wert,evid from f2_retina_obs")); assert "x=1" not in content           # no file content captured
print("activity ok", sm["score"])
# --- face drift with dated references (synthetic embeddings; real camera path needs SFace model + SICHT_EIGNER=1)
rng = np.random.default_rng(1); base = rng.normal(size=128).astype(np.float32)
face.add_ref(base, note="day0"); time.sleep(0.01); face.add_ref(base + 0.3 * rng.normal(size=128).astype(np.float32), note="day30")
cur = base + 0.6 * rng.normal(size=128).astype(np.float32); out = face.drift(cur)
assert len(out) == 2 and all(-1 <= c <= 1 for _, c in out) and out[0][0] < out[1][0], out
assert U("select count(*) from f2_retina_obs where art='aussehen_drift'")[0][0] == 1 and sqlite3.connect(common.SELF_DB).execute("select count(*) from drift").fetchone()[0] == 2
print("face drift ok", [round(c, 2) for _, c in out])
print("TEST_PAD_OK")
