import os, sys, tempfile, json, time, queue, threading, traceback
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ["RETINA_SELF_STATE"] = d
sys.path.insert(0, os.path.expanduser("~/retina-self"))
json.dump({"granted_by": "t", "ts": 1}, open(d + "/CONSENT", "w"))
from rself import audio
q = queue.Queue(); c = audio.Channel("system", q)
orig = c.run
def run():
    try: orig()
    except Exception: traceback.print_exc()
c.run = run; c.start(); time.sleep(6); print("alive", c.is_alive(), "level", c.level, "floor", c.floor); c.stop_ev.set()
import glob, subprocess
W = sorted(glob.glob("/dev/shm/rs_t_*/play.wav"))[-1]
c2 = audio.Channel("system", q); o2 = c2.run
def run2():
    try: o2()
    except Exception: traceback.print_exc()
c2.run = run2; c2.start(); time.sleep(3)
pl = subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", W])
for i in range(30):
    time.sleep(0.4); print(round(c2.level,3), getattr(c2,"speech_on",None), getattr(c2,"nbuf",None), end=" | ")
    if pl.poll() is not None and i>20: break
print(); time.sleep(3)
print("q", q.qsize(), "floor", c2.floor, "level", c2.level); c2.stop_ev.set()
