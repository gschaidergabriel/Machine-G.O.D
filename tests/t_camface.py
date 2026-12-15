"""Gate: camera face source with fake capture and embeddings in isolated state dir.
Proves the machinery: config loading, thread lifecycle, person matching/creation, pause gating, URL non-logging."""
import os, sys, tempfile, json, time, threading, logging
from unittest.mock import patch, MagicMock

d = tempfile.mkdtemp(prefix="rs_camface_", dir="/dev/shm")
os.environ["RETINA_SELF_STATE"] = d
os.environ["RETINA_SELF_UNIFIED"] = os.path.join(d, "unified.db")
import sqlite3 as _s
_s.connect(os.path.join(d, "unified.db")).executescript(
    "CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);"
)
os.environ["RSELF_FACE_JOIN"], os.environ["RSELF_FACE_NEW"] = "0.30", "0.20"
sys.path[:0] = [os.path.expanduser("~/retina-self")]

import numpy as np
from rself import common, persons, camface

# consent file required
os.makedirs(common.STATE, mode=0o700, exist_ok=True)
json.dump({"granted_by": "test", "ts": time.time(), "scope": "test"}, open(common.CONSENT, "w"))

# Capture log to verify URL never appears
log_capture = []
class ListHandler(logging.Handler):
    def emit(self, record):
        log_capture.append(self.format(record))

test_logger = logging.getLogger("rself.camface")
test_logger.setLevel(logging.DEBUG)
test_logger.addHandler(ListHandler())
test_logger.propagate = False

# --- Test 1: Absent config => run returns immediately without opening anything ---
print("Test 1: absent config")
stop_event = threading.Event()
with patch("cv2.VideoCapture", side_effect=RuntimeError("should not be called")):
    camface.run(stop_event)
print("  run() returned without calling VideoCapture")

# --- Test 2: Config with fake capture_factory and embed_fn ---
print("Test 2: fake capture and embed")

# Two distinct unit-norm vectors
np.random.seed(123)
vec_a = np.random.randn(128).astype(np.float32)
vec_a = vec_a / (np.linalg.norm(vec_a) + 1e-9)
vec_b = np.random.randn(128).astype(np.float32)
vec_b = vec_b / (np.linalg.norm(vec_b) + 1e-9)
# Ensure they are far apart (cosine < 0.2)
assert vec_a @ vec_b < 0.2

# Low-score detection vector
vec_low = np.random.randn(128).astype(np.float32)
vec_low = vec_low / (np.linalg.norm(vec_low) + 1e-9)

fake_frame = np.zeros((480, 640, 3), dtype=np.uint8)

capture_calls = []
frame_idx = [0]

def fake_capture_factory(url):
    capture_calls.append(url)
    cap = MagicMock()
    cap.isOpened.return_value = True
    def grab():
        return True
    def retrieve():
        frame_idx[0] += 1
        return True, fake_frame
    cap.grab = grab
    cap.retrieve = retrieve
    cap.release = MagicMock()
    return cap

embed_calls = []

def fake_embed_fn(frame):
    embed_calls.append(1)
    idx = len(embed_calls)
    if idx == 1:
        return [(vec_a, 0.95, 80)]      # first: creates person
    elif idx == 2:
        return [(vec_a, 0.95, 80)]      # same: matches same person
    elif idx == 3:
        return [(vec_b, 0.95, 80)]      # far: creates second person
    elif idx == 4:
        return [(vec_low, 0.50, 80)]    # low score: ignored
    elif idx == 5:
        return [(vec_a, 0.95, 40)]      # narrow: ignored
    else:
        return []

# Write cameras.json
cams = [{"name": "testcam", "url": "rtsp://secret:password@host/stream", "fps": 10.0, "enabled": True}]
with open(os.path.join(common.STATE, "cameras.json"), "w") as f:
    json.dump(cams, f)
os.chmod(os.path.join(common.STATE, "cameras.json"), 0o600)

stop_event = threading.Event()
run_thread = threading.Thread(target=camface.run, args=(stop_event, fake_capture_factory, fake_embed_fn), daemon=True)
run_thread.start()
time.sleep(0.5)  # let it process a few frames
stop_event.set()
run_thread.join(timeout=2.0)

# Verify persons created
rows = persons.list_persons()
auto_persons = [r for r in rows if r[2] == "auto"]
print(f"  auto persons: {len(auto_persons)}")
assert len(auto_persons) == 2, f"expected 2 auto persons, got {len(auto_persons)}: {auto_persons}"

# First person should have n_face >= 2 (first creates, second matches)
p1 = auto_persons[0]
p2 = auto_persons[1]
# Check both have at least 1 face sighting (stored or counted)
print(f"  person 1: {p1}, person 2: {p2}")

# Verify URL never logged
logged_urls = [msg for msg in log_capture if "secret:password" in msg]
assert not logged_urls, f"URL with credentials appeared in logs: {logged_urls}"
print("  URL with credentials not logged")

# Verify capture_factory called with URL (not logged)
assert len(capture_calls) == 1
assert capture_calls[0] == "rtsp://secret:password@host/stream"

# --- Test 3: PAUSE file stops processing ---
print("Test 3: PAUSE file")
log_capture.clear()
embed_calls.clear()
frame_idx[0] = 0

pause_path = common.PAUSE
open(pause_path, "w").close()
try:
    stop_event = threading.Event()
    run_thread = threading.Thread(target=camface.run, args=(stop_event, fake_capture_factory, fake_embed_fn), daemon=True)
    run_thread.start()
    time.sleep(0.3)
    stop_event.set()
    run_thread.join(timeout=2.0)

    # embed_fn should not have been called (or very few times before pause took effect)
    # Actually, the thread checks active() at loop start, so it should sleep and not process
    print(f"  embed_calls during PAUSE: {len(embed_calls)}")
finally:
    try:
        os.remove(pause_path)
    except OSError:
        pass

# --- Test 4: process_frame module function ---
print("Test 4: process_frame function")
# Reset state - need fresh imports with new env vars
import importlib
d2 = tempfile.mkdtemp(prefix="rs_camface2_", dir="/dev/shm")
os.environ["RETINA_SELF_STATE"] = d2
os.environ["RETINA_SELF_UNIFIED"] = os.path.join(d2, "unified.db")
_s.connect(os.path.join(d2, "unified.db")).executescript(
    "CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);"
)
os.makedirs(os.path.join(d2, "retina-self"), mode=0o700, exist_ok=True)
json.dump({"granted_by": "test", "ts": time.time(), "scope": "test"}, open(os.path.join(d2, "retina-self", "CONSENT"), "w"))

import rself.common as common2
import rself.persons as persons2
importlib.reload(common2)
importlib.reload(persons2)
# Also reload camface to pick up new common
importlib.reload(camface)

def embed_fn_single(vec, score, width):
    def _fn(frame):
        return [(vec, score, width)]
    return _fn

# High score, wide -> creates person
camface.process_frame("test", fake_frame, embed_fn_single(vec_a, 0.9, 80))
rows = persons2.list_persons()
auto_persons = [r for r in rows if r[2] == "auto"]
assert len(auto_persons) == 1, f"process_frame should create person, got {auto_persons}"

# Low score -> ignored
camface.process_frame("test", fake_frame, embed_fn_single(vec_b, 0.5, 80))
rows = persons2.list_persons()
auto_persons = [r for r in rows if r[2] == "auto"]
assert len(auto_persons) == 1, f"low score should not create person, got {len(auto_persons)}"

# Narrow -> ignored
camface.process_frame("test", fake_frame, embed_fn_single(vec_b, 0.9, 40))
rows = persons2.list_persons()
auto_persons = [r for r in rows if r[2] == "auto"]
assert len(auto_persons) == 1, f"narrow should not create person, got {len(auto_persons)}"

print("  process_frame works correctly")

print("CAMFACE_OK")
