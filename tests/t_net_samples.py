"""Real-sample check with 'someone else' samples from the net.
argv[1] = 'voice' or 'face'.
Both modes: isolated state dir under /dev/shm/rs_net/ with copied real self.db, CONSENT file, sys.path insert.
voice: read sel.wav (16 kHz mono, 25 s), cut into 6 s windows, assert verify(w)[0]=='unknown' for all,
       then assign_voice(w) for each window: first returns 'created', at least one later 'matched' to same person_id.
face:  load einstein.jpg, resize max side 640, detect with YuNet (score 0.6), compute SFace features for
       image and horizontally flipped 0.7x-scaled copy; load ~/vision/owner/emb.npy and assert cosine < 0.363;
       assign_face on both vectors: first 'created', second 'matched' to same person_id; f2_retina_obs stays empty.
"""
import os
import sys
import sqlite3
import shutil
import json
import time
import numpy as np

# Isolated state dir (fixed path under /dev/shm/rs_net/ as specified)
STATE_DIR = "/dev/shm/rs_net_test"
os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)

# Environment
os.environ["RETINA_SELF_STATE"] = STATE_DIR
UNIFIED_DB = os.path.join(STATE_DIR, "u.db")
os.environ["RETINA_SELF_UNIFIED"] = UNIFIED_DB

# Create unified.db with empty f2_retina_obs table
conn_u = sqlite3.connect(UNIFIED_DB)
conn_u.executescript("""
CREATE TABLE IF NOT EXISTS f2_retina_obs(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT
);
""")
conn_u.commit()
conn_u.close()

# Copy real self.db (profiles are read, never written)
REAL_SELF_DB = os.path.expanduser("~/.local/share/retina-self/self.db")
ISOLATED_SELF_DB = os.path.join(STATE_DIR, "self.db")
shutil.copy2(REAL_SELF_DB, ISOLATED_SELF_DB)

# Write CONSENT json
CONSENT_PATH = os.path.join(STATE_DIR, "CONSENT")
json.dump({"granted_by": "test", "ts": time.time(), "scope": "net_samples"}, open(CONSENT_PATH, "w"))

# Insert repo on sys.path
sys.path[:0] = [os.path.expanduser("~/retina-self")]

from rself import common, voiceid, persons, face

MODE = sys.argv[1] if len(sys.argv) > 1 else "voice"

if MODE == "voice":
    # Voice mode: run with ~/omega-voice/venv/bin/python -W ignore
    import soundfile as sf

    # Read sel.wav (16 kHz mono, 25 s)
    wav_path = "/dev/shm/rs_net/sel.wav"
    pcm, sr = sf.read(wav_path, dtype="float32")
    assert sr == 16000, f"Expected 16000 Hz, got {sr}"
    if pcm.ndim > 1:
        pcm = pcm[:, 0]  # take first channel if stereo

    duration = len(pcm) / sr
    print(f"Audio: {duration:.1f}s, {len(pcm)} samples")

    # Cut into 6 s windows (last window may be shorter)
    WIN_S = 6.0
    win_samples = int(WIN_S * sr)
    windows = []
    for i in range(0, len(pcm), win_samples):
        w = pcm[i:i + win_samples]
        if len(w) >= sr * 2.0:  # at least 2s for assign_voice
            windows.append(w)
    print(f"Windows: {len(windows)} (>=2s each)")

    # Verify all windows are 'unknown' (stranger is not gabriel)
    backend = voiceid.DEFAULT_BACKEND
    for idx, w in enumerate(windows):
        label, score, thr = voiceid.verify(w, who="gabriel", backend=backend)
        print(f"  win{idx}: label={label} score={score:.3f} thr={thr}")
        assert label == "unknown", f"Window {idx} should be 'unknown', got {label}"

    # Now assign_voice on each window in order
    results = []
    for idx, w in enumerate(windows):
        pid, name, score, action = persons.assign_voice(w, source="net_sample", backend=backend)
        print(f"  win{idx}: pid={pid} name={name} score={score:.3f} action={action}")
        results.append((pid, name, score, action))

    # Assertions
    # First window returns 'created'
    assert results[0][3] == "created", f"First window should be 'created', got {results[0][3]}"
    first_pid = results[0][0]
    first_name = results[0][1]
    print(f"First person created: {first_name} (pid={first_pid})")

    # At least one later window is 'matched' to the same person_id
    matched_same = any(r[3] == "matched" and r[0] == first_pid for r in results[1:])
    assert matched_same, "No later window matched to the first person_id"
    print("At least one later window matched to the same person_id")

    print("NET_VOICE_OK")

elif MODE == "face":
    # Face mode: run with ~/.local/share/retina-venv/bin/python3
    import cv2

    # Load einstein.jpg and resize so max side is 640
    img_path = "/dev/shm/rs_net/einstein.jpg"
    img = cv2.imread(img_path)
    assert img is not None, f"Failed to load {img_path}"
    h, w = img.shape[:2]
    scale = 640.0 / max(h, w)
    if scale < 1.0:
        new_w, new_h = int(w * scale), int(h * scale)
        img = cv2.resize(img, (new_w, new_h))
    print(f"Image resized to {img.shape[1]}x{img.shape[0]}")

    # YuNet face detector
    yunet_model = os.path.expanduser("~/.local/share/retina/models/face/face_detection_yunet_2023mar.onnx")
    detector = cv2.FaceDetectorYN_create(yunet_model, "", (img.shape[1], img.shape[0]), 0.6)
    _, faces_det = detector.detect(img)
    assert faces_det is not None and len(faces_det) > 0, "No face detected"
    face_box = faces_det[0]  # take first face
    print(f"Detected face: {face_box}")

    # SFace feature extractor
    sface_model = os.path.expanduser("~/.local/share/retina/models/face/face_recognition_sface_2021dec.onnx")
    recognizer = cv2.FaceRecognizerSF_create(sface_model, "")

    # Align and crop, then extract feature
    aligned = recognizer.alignCrop(img, face_box)
    feat1 = recognizer.feature(aligned)[0]
    feat1 = feat1.astype(np.float32)
    feat1 = feat1 / (np.linalg.norm(feat1) + 1e-9)
    print(f"Feature 1 (original): shape={feat1.shape}, norm={np.linalg.norm(feat1):.6f}")

    # Horizontally flipped 0.7x-scaled copy
    img_flip = cv2.flip(img, 1)
    h2, w2 = img_flip.shape[:2]
    img_flip_small = cv2.resize(img_flip, (int(w2 * 0.7), int(h2 * 0.7)))
    detector.setInputSize((img_flip_small.shape[1], img_flip_small.shape[0]))
    _, faces_flip = detector.detect(img_flip_small)
    assert faces_flip is not None and len(faces_flip) > 0, "No face detected in flipped image"
    face_box_flip = faces_flip[0]
    aligned_flip = recognizer.alignCrop(img_flip_small, face_box_flip)
    feat2 = recognizer.feature(aligned_flip)[0]
    feat2 = feat2.astype(np.float32)
    feat2 = feat2 / (np.linalg.norm(feat2) + 1e-9)
    print(f"Feature 2 (flipped 0.7x): shape={feat2.shape}, norm={np.linalg.norm(feat2):.6f}")

    # Cosine between the two einstein features
    cos_einstein = float(feat1 @ feat2)
    print(f"Cosine(einstein_orig, einstein_flip0.7) = {cos_einstein:.6f}")

    # Load owner embedding
    owner_emb_path = os.path.expanduser("~/vision/owner/emb.npy")
    owner_emb = np.load(owner_emb_path).astype(np.float32).ravel()
    owner_emb = owner_emb / (np.linalg.norm(owner_emb) + 1e-9)
    print(f"Owner embedding: shape={owner_emb.shape}, norm={np.linalg.norm(owner_emb):.6f}")

    # Cosine with owner
    cos_orig_owner = float(feat1 @ owner_emb)
    cos_flip_owner = float(feat2 @ owner_emb)
    print(f"Cosine(einstein_orig, owner) = {cos_orig_owner:.6f}")
    print(f"Cosine(einstein_flip0.7, owner) = {cos_flip_owner:.6f}")

    # Assert cosine(einstein, owner) < 0.363 (FACE_JOIN threshold)
    assert cos_orig_owner < 0.363, f"cos_orig_owner {cos_orig_owner:.6f} >= 0.363"
    assert cos_flip_owner < 0.363, f"cos_flip_owner {cos_flip_owner:.6f} >= 0.363"

    # assign_face on both vectors
    backend = "sface-2021dec"
    pid1, name1, score1, action1 = persons.assign_face(feat1, source="net_sample", backend=backend)
    print(f"  assign_face(orig): pid={pid1} name={name1} score={score1:.3f} action={action1}")
    pid2, name2, score2, action2 = persons.assign_face(feat2, source="net_sample", backend=backend)
    print(f"  assign_face(flip): pid={pid2} name={name2} score={score2:.3f} action={action2}")

    # Assertions
    assert action1 == "created", f"First assign_face should be 'created', got {action1}"
    assert action2 == "matched", f"Second assign_face should be 'matched', got {action2}"
    assert pid1 == pid2, f"Person IDs differ: {pid1} vs {pid2}"
    print(f"Same person_id: {pid1} ({name1})")

    # Assert isolated f2_retina_obs table is still empty
    conn_u = sqlite3.connect(UNIFIED_DB)
    obs_count = conn_u.execute("SELECT COUNT(*) FROM f2_retina_obs WHERE quelle='retina_self'").fetchone()[0]
    conn_u.close()
    assert obs_count == 0, f"f2_retina_obs should be empty, got {obs_count}"
    print("f2_retina_obs is empty")

    print("NET_FACE_OK")

else:
    print(f"Unknown mode: {MODE}. Use 'voice' or 'face'.")
    sys.exit(1)
