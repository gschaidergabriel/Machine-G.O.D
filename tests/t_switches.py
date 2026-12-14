"""Gate: the existing switches still work and stop us: retina-frei on -> common.active() false; retina-frei off -> true again; own PAUSE too."""
import os, sys, tempfile, json, subprocess, time
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm"); os.environ["RETINA_SELF_STATE"] = d
sys.path.insert(0, os.path.expanduser("~/retina-self"))
from rself import common
json.dump({"granted_by": "t", "ts": 1}, open(d + "/CONSENT", "w"))
assert common.active()[0], common.active()
try:
    subprocess.run(["retina-frei", "on"], check=True, capture_output=True); time.sleep(1)
    a = common.active(); print("after retina-frei on:", a); assert not a[0] and "PAUSE" in a[1]
finally:
    subprocess.run(["retina-frei", "off"], capture_output=True); time.sleep(2)
b = common.active(); print("after retina-frei off:", b); assert b[0]
open(d + "/PAUSE", "w").close(); assert not common.active()[0]; os.remove(d + "/PAUSE")
os.remove(d + "/CONSENT"); assert not common.active()[0]
print("TEST_SWITCHES_OK")
