"""Gate: system-output sound lands on source=system, not (unflagged) on source=mic. Plays ~4 s of synthetic speech through the default sink."""
import os, sys, tempfile, queue, time, subprocess, json
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ["RETINA_SELF_STATE"] = d
sys.path[:0] = [os.path.expanduser("~/retina-self"), os.path.expanduser("~/omega-voice")]
json.dump({"granted_by": "test", "ts": time.time()}, open(d + "/CONSENT", "w"))
import numpy as np, scipy.signal as ss, soundfile as sf
from rself import audio, daemon
from server.engine import SpeechEngine
from server import formant
y = SpeechEngine().synth("Das ist ein Test. Der Ton kommt aus dem Lautsprecher des Rechners und nicht aus dem Mikrofon.", "de", formant.VoiceParams())
wav = d + "/play.wav"; sf.write(wav, 0.5 * np.asarray(y, np.float32), formant.FS)
q = queue.Queue(); chs = [audio.Channel("mic", q), audio.Channel("system", q)]
for c in chs: c.start()
time.sleep(4)                                   # floor settles
base = {c.source: round(c.level, 4) for c in chs}
p = subprocess.Popen(["nice", "-n", "19", "ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", wav])
peak = {"mic": 0, "system": 0}
t0 = time.time()
while p.poll() is None and time.time() - t0 < 30:
    for c in chs: peak[c.source] = max(peak[c.source], c.level)
    time.sleep(0.05)
time.sleep(2.0)
for c in chs: c.stop_ev.set()
got = []
while not q.empty(): got.append(q.get())
print("baseline level", base, "peak during playback", {k: round(v, 4) for k, v in peak.items()})
print("utterances", [(s, round(len(p_) / 16000, 1)) for s, _, p_ in got])
sysu = [g for g in got if g[0] == "system"]; micu = [g for g in got if g[0] == "mic"]
assert sysu, "system channel got nothing"
sys_env = {}
for s, t, pcm in sysu:
    n = len(pcm) // 480
    for i, e in enumerate(np.sqrt((pcm[:n * 480].reshape(n, 480) ** 2).mean(1))): sys_env[int(t / 0.03) + i] = float(e)
flags = [daemon.echo_flag(pcm, t, sys_env) for s, t, pcm in micu]
print("mic utterances during playback:", len(micu), "flagged echo:", sum(flags))
assert peak["system"] > 5 * max(base["system"], 0.001), "system did not rise"
assert all(flags), "unflagged mic utterance during system playback"
print("TEST_SEPARATION_OK")
