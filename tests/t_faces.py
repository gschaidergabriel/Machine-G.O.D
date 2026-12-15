"""Gate: multi-person face profiles with synthetic distinct faces in an isolated state dir.
Synthetic != real: this proves the machinery only. The real-camera test is a separate manual gate."""
import os, sys, tempfile, sqlite3, time, json, threading, socket, struct
d = tempfile.mkdtemp(prefix="rs_t_", dir="/dev/shm")
os.environ["RETINA_SELF_STATE"] = d
os.environ["RETINA_SELF_UNIFIED"] = os.path.join(d, "unified.db")
import sqlite3 as _s
_s.connect(os.path.join(d, "unified.db")).executescript("CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);")
os.environ["RSELF_FACE_JOIN"], os.environ["RSELF_FACE_NEW"] = "0.30", "0.20"
sys.path[:0] = [os.path.expanduser("~/retina-self")]
SOCK = "\0rs-test-" + str(os.getpid())
os.environ["RETINA_SELF_FACE_SOCK"] = SOCK[1:]
import numpy as np
from rself import persons, common, faces

# consent file required
os.makedirs(common.STATE, mode=0o700, exist_ok=True)
json.dump({"granted_by": "test", "ts": time.time(), "scope": "test"}, open(common.CONSENT, "w"))

# Three distinct random unit 128-d vectors (seeded for reproducibility)
np.random.seed(42)
identities = {}
for name in ["id0", "id1", "id2"]:
    v = np.random.randn(128).astype(np.float32)
    v = v / (np.linalg.norm(v) + 1e-9)
    identities[name] = v

# Generate 4 observations per identity = identity + noise (noise norm = 0.25), normalised
observations = {}
for name, vec in identities.items():
    observations[name] = []
    for _ in range(4):
        noise = np.random.randn(128).astype(np.float32)
        noise = noise / (np.linalg.norm(noise) + 1e-9) * 0.25
        obs = vec + noise
        obs = obs / (np.linalg.norm(obs) + 1e-9)
        observations[name].append(obs)

def start_listener():
    stop_event = threading.Event()
    listener_thread = threading.Thread(target=faces.listener, args=(stop_event,), daemon=True)
    listener_thread.start()
    time.sleep(0.2)  # give time to bind
    return stop_event, listener_thread

def send_observations(obs_dict, delay=0.3):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        order = []
        for i in range(4):
            for name in ["id0", "id1", "id2"]:
                order.append((name, i))
        for name, idx in order:
            vec = obs_dict[name][idx]
            data = struct.pack("f" * 128, *vec)
            sock.sendto(data, SOCK)
            time.sleep(delay)
        time.sleep(1.0)  # wait for processing
    finally:
        sock.close()

# --- Test 1: Basic matching ---
stop_event, listener_thread = start_listener()
try:
    send_observations(observations)
finally:
    stop_event.set()
    listener_thread.join(timeout=2.0)

# Assertions
rows = persons.list_persons()
auto_persons = [r for r in rows if r[2] == "auto"]
assert len(auto_persons) == 3, f"expected 3 auto persons, got {len(auto_persons)}: {auto_persons}"

# Each auto person has n_face >= 3 (counts sightings, not just stored vectors)
for pid, name, kind, created, last_seen, n_voice, n_face in auto_persons:
    assert n_face >= 3, f"{name}: expected n_face >= 3, got {n_face}"

# World model table (f2_retina_obs) stays empty
u = sqlite3.connect(common.UNIFIED)
obs_count = u.execute("SELECT COUNT(*) FROM f2_retina_obs WHERE quelle='retina_self'").fetchone()[0]
u.close()
assert obs_count == 0, f"f2_retina_obs should be empty, got {obs_count}"

# --- Test 2: Malformed datagram is ignored ---
stop_event2, listener_thread2 = start_listener()
try:
    sock2 = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        sock2.sendto(b"not a valid vector", SOCK)
        time.sleep(0.2)
        # Should not crash or create new persons
        rows2 = persons.list_persons()
        auto_persons2 = [r for r in rows2 if r[2] == "auto"]
        assert len(auto_persons2) == 3, f"malformed datagram created extra persons: {len(auto_persons2)}"
    finally:
        sock2.close()
finally:
    stop_event2.set()
    listener_thread2.join(timeout=2.0)

# --- Test 3: PAUSE file prevents storage ---
stop_event3, listener_thread3 = start_listener()
try:
    pause_path = common.PAUSE
    open(pause_path, "w").close()
    try:
        sock3 = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            vec = identities["id0"]
            data = struct.pack("f" * 128, *vec)
            for _ in range(3):
                sock3.sendto(data, SOCK)
                time.sleep(0.1)
            time.sleep(0.5)
            # n_face should not have increased
            rows3 = persons.list_persons()
            for pid, name, kind, created, last_seen, n_voice, n_face in rows3:
                if kind == "auto":
                    # find original n_face
                    orig = next(r for r in auto_persons if r[0] == pid)
                    assert n_face == orig[6], f"{name}: n_face changed during PAUSE ({orig[6]} -> {n_face})"
        finally:
            sock3.close()
    finally:
        try:
            os.remove(pause_path)
        except OSError:
            pass
finally:
    stop_event3.set()
    listener_thread3.join(timeout=2.0)

print("TEST_FACES_OK")