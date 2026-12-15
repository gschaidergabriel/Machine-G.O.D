"""Gate: bridge registers devices, pushes name-only lines with token, drops while paused/no consent, never raises when GUI is down."""
import os, sys, tempfile, json, time, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
os.environ.update(RETINA_SELF_STATE=d, RETINA_SELF_UNIFIED=os.path.join(d, "u.db"))
sys.path[:0] = [os.path.expanduser("~/retina-self")]
from rself import common, bridge
os.makedirs(common.STATE, mode=0o700, exist_ok=True)
got = []
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers.get("X-MGD") == "1"
        if self.path.endswith("register"): r = {"id": "dev_" + b["modality"], "token": "T" * 32}
        else: got.append(b); r = {"ok": True}
        o = json.dumps(r).encode(); self.send_response(200); self.send_header("Content-Length", str(len(o))); self.end_headers(); self.wfile.write(o)
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = "http://127.0.0.1:%d" % srv.server_port
ids = bridge.setup(url); assert ids == {"video": "dev_video", "audio": "dev_audio"}, ids
assert oct(os.stat(os.path.join(common.STATE, "bridge.json")).st_mode)[-3:] == "600"
bridge.emit("audio", "voice heard: x\x07y (confidence 0.9)")          # no consent -> dropped
time.sleep(1.5); assert not got, "pushed without consent"
json.dump({"granted_by": "t", "ts": time.time(), "scope": "t"}, open(common.CONSENT, "w"))
bridge.emit("video", "person seen: anna (confidence 0.80)"); time.sleep(2)
assert len(got) == 1 and got[0]["id"] == "dev_video" and got[0]["token"] == "T" * 32 and "anna" in got[0]["text"], got
bridge.emit("video", "person seen: anna (confidence 0.80)"); time.sleep(1.5)
assert len(got) == 1, "duplicate/rate limit failed"
open(common.PAUSE, "w").close(); bridge.emit("audio", "voice heard: bob (confidence 0.7)"); time.sleep(1.5)
assert len(got) == 1, "pushed while paused"
srv.shutdown(); os.remove(common.PAUSE); bridge.emit("audio", "voice heard: bob (confidence 0.7)")   # GUI down: must not raise
print("BRIDGE_OK")
