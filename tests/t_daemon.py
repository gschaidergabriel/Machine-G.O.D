"""Gate: daemon end to end on the real mic+system channels (isolated state): consent gate, PAUSE gate, rows with source labels, obs rows."""
import os, sys, tempfile, sqlite3, time, json, subprocess
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
env = dict(os.environ, RETINA_SELF_STATE=d, RETINA_SELF_UNIFIED=d + "/u.db", RETINA_SELF_ROOTS=d, RETINA_SELF_IMPOSTORS="0", PYTHONPATH=os.path.expanduser("~/retina-self") + ":" + os.path.expanduser("~/omega-voice"))
sqlite3.connect(d + "/u.db").executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
sys.path[:0] = [os.path.expanduser("~/omega-voice")]
import numpy as np, soundfile as sf
from server.engine import SpeechEngine
from server import formant
y = SpeechEngine().synth("Dies ist die Ausgabe des Rechners. Sie darf nicht dem Mikrofon zugeordnet werden.", "de", formant.VoiceParams())
sf.write(d + "/p.wav", 0.5 * np.asarray(y, np.float32), formant.FS)
cnt = lambda q: sqlite3.connect(d + "/self.db").execute(q).fetchall() if os.path.exists(d + "/self.db") else []
P = subprocess.Popen([os.path.expanduser("~/omega-voice/venv/bin/python"), "-W", "ignore", "-m", "rself.daemon"], env=env, cwd=os.path.expanduser("~/retina-self"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    time.sleep(8)
    play = lambda: subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", d + "/p.wav"])
    play(); time.sleep(4)
    assert not cnt("select 1 from utterance"), "daemon captured WITHOUT consent"
    print("no consent -> no capture: ok")
    json.dump({"granted_by": "test", "ts": time.time()}, open(d + "/CONSENT", "w")); time.sleep(3)
    open(d + "/PAUSE", "w").close(); time.sleep(3); play(); time.sleep(4)
    assert not cnt("select 1 from utterance"), "daemon captured while PAUSED"
    print("PAUSE -> no capture: ok")
    os.remove(d + "/PAUSE"); time.sleep(3); play(); time.sleep(5)
    rows = cnt("select source,speaker,dur_ms,flags from utterance")
    print("rows", rows)
    assert any(r[0] == "system" and r[1] == "system" for r in rows), "no system row"
    assert all("echo_of_system" in r[3] for r in rows if r[0] == "mic"), "mic row during playback not flagged echo"
    assert all(r[1] == "unknown" or r[1] is None or r[0] == "system" for r in rows), "mic row attributed to a person without enrolment"
    o = sqlite3.connect(d + "/self.db").execute("select ent_id,art,wert from staging where art='aeusserung'").fetchall()
    assert sqlite3.connect(d + "/u.db").execute("select count(*) from f2_retina_obs").fetchone()[0] == 0, "daemon wrote straight into the world model"
    print("obs", o); assert any("source=system" in w for _, _, w in o)
    import glob; assert not [f for f in glob.glob(d + "/**", recursive=True) if f.endswith((".wav.raw", ".raw", ".pcm")) or (f.endswith(".wav") and not f.endswith("p.wav"))]
    print("TEST_DAEMON_OK")
finally:
    P.kill()
