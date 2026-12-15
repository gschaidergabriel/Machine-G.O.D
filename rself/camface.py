"""Opt-in camera face source for retina-self. Reads STATE/cameras.json (mode 600), opens enabled sources,
detects faces with YuNet, computes SFace embeddings, and calls persons.assign_face. Frames live only in RAM."""
import json, os, threading, time, logging
from typing import Callable, List, Tuple, Optional
import numpy as np
import cv2

from . import common, persons

log = logging.getLogger(__name__)

MODEL_DIR = os.path.expanduser("~/.local/share/retina/models/face")
YUNET_PATH = os.path.join(MODEL_DIR, "face_detection_yunet_2023mar.onnx")
SFACE_PATH = os.path.join(MODEL_DIR, "face_recognition_sface_2021dec.onnx")

FACE_MIN_SCORE = 0.85
FACE_MIN_WIDTH = 60
BACKOFF_MIN = 2.0
BACKOFF_MAX = 60.0
PAUSE_SLEEP = 5.0
NICE_VALUE = 15


def _load_cameras() -> List[dict]:
    """Load cameras.json from STATE. Returns empty list if absent or no enabled sources."""
    path = os.path.join(common.STATE, "cameras.json")
    try:
        with open(path, "r") as f:
            cams = json.load(f)
        if not isinstance(cams, list):
            return []
        enabled = [c for c in cams if c.get("enabled")]
        for c in enabled:
            if "name" not in c or "url" not in c or "fps" not in c:
                log.warning("camface: invalid camera config, skipping: %s", c.get("name", "?"))
        ok = [c for c in enabled if "name" in c and "url" in c and "fps" in c]
        for c in ok:
            if c["url"] == "auto":      # local webcam: first /dev/video* index; opened only while consent+not paused, retried with backoff if busy
                import glob
                nodes = sorted(int(p[10:]) for p in glob.glob("/dev/video*") if p[10:].isdigit())
                c["url"] = nodes[0] if nodes else "auto"
        return ok
    except FileNotFoundError:
        return []
    except Exception as e:
        log.warning("camface: failed to load cameras.json: %s", e)
        return []


def _make_yunet() -> Optional[cv2.FaceDetectorYN]:
    if not os.path.exists(YUNET_PATH):
        log.warning("camface: YuNet model not found at %s", YUNET_PATH)
        return None
    try:
        return cv2.FaceDetectorYN.create(YUNET_PATH, "", (320, 240), FACE_MIN_SCORE, 0.3, 50)
    except Exception as e:
        log.warning("camface: failed to create YuNet: %s", e)
        return None


def _make_sface() -> Optional[cv2.FaceRecognizerSF]:
    if not os.path.exists(SFACE_PATH):
        log.warning("camface: SFace model not found at %s", SFACE_PATH)
        return None
    try:
        return cv2.FaceRecognizerSF.create(SFACE_PATH, "")
    except Exception as e:
        log.warning("camface: failed to create SFace: %s", e)
        return None


def process_frame(
    name: str,
    frame: np.ndarray,
    embed_fn: Callable[[np.ndarray], List[Tuple[np.ndarray, float, int]]],
) -> None:
    """Detect faces in frame, compute embeddings via embed_fn, call persons.assign_face for each.
    embed_fn(frame) -> list of (vec128, score, width_px). Called inside try/except."""
    try:
        detections = embed_fn(frame)
        for vec, score, w in detections:
            if score < FACE_MIN_SCORE or w < FACE_MIN_WIDTH:
                continue
            try:
                persons.assign_face(vec, source=f"cam:{name}")
            except Exception:
                pass
    except Exception:
        pass


def _camera_thread(
    name: str,
    url,
    fps: float,
    stop_event: threading.Event,
    capture_factory: Callable,
    embed_fn: Callable[[np.ndarray], List[Tuple[np.ndarray, float, int]]],
) -> None:
    """Run one camera source. Opens capture, grabs at fps, processes frames."""
    os.nice(NICE_VALUE)

    backoff = BACKOFF_MIN
    interval = 1.0 / max(0.01, fps)
    cap = None
    last_processed = 0.0

    while not stop_event.is_set():
        ok, reason = common.active()
        if not ok:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
                cap = None
            time.sleep(PAUSE_SLEEP)
            backoff = BACKOFF_MIN
            continue

        if cap is None:
            try:
                cap = capture_factory(url)
                if cap is None or not cap.isOpened():
                    raise RuntimeError("capture_factory returned invalid capture")
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                backoff = BACKOFF_MIN
            except Exception as e:
                log.warning("camface[%s]: open failed: %s", name, e)
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
                    cap = None
                time.sleep(backoff)
                backoff = min(BACKOFF_MAX, backoff * 2)
                continue

        now = time.time()
        if now - last_processed < interval:
            time.sleep(0.01)
            continue

        try:
            if not cap.grab():
                raise RuntimeError("grab failed")
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                raise RuntimeError("retrieve failed")
        except Exception as e:
            log.warning("camface[%s]: read failed: %s", name, e)
            try:
                cap.release()
            except Exception:
                pass
            cap = None
            time.sleep(backoff)
            backoff = min(BACKOFF_MAX, backoff * 2)
            continue

        last_processed = now
        process_frame(name, frame, embed_fn)

    if cap is not None:
        try:
            cap.release()
        except Exception:
            pass


def run(stop_event: threading.Event,
        capture_factory: Optional[Callable] = None,
        embed_fn: Optional[Callable[[np.ndarray], List[Tuple[np.ndarray, float, int]]]] = None) -> None:
    """Entry point. Reads cameras.json, starts one thread per enabled source.
    capture_factory(url) -> cv2.VideoCapture (for testing).
    embed_fn(frame) -> list[(vec128, score, width_px)] (for testing)."""
    cams = _load_cameras()
    if not cams:
        return

    if capture_factory is None:
        def capture_factory(url):
            return cv2.VideoCapture(url, cv2.CAP_V4L2 if isinstance(url, int) else cv2.CAP_FFMPEG)

    if embed_fn is None:
        yunet = _make_yunet()
        sface = _make_sface()
        if yunet is None or sface is None:
            log.warning("camface: required models not available, exiting")
            return

        def embed_fn(frame: np.ndarray) -> List[Tuple[np.ndarray, float, int]]:
            h, w = frame.shape[:2]
            yunet.setInputSize((w, h))
            _, faces = yunet.detect(frame)
            out = []
            if faces is not None:
                for f in faces:
                    x, y, fw, fh, score = f[0], f[1], f[2], f[3], f[14]
                    if score < FACE_MIN_SCORE or fw < FACE_MIN_WIDTH:
                        continue
                    bbox = np.array([x, y, fw, fh], dtype=np.float32)
                    aligned = sface.alignCrop(frame, bbox)
                    feat = sface.feature(aligned)
                    vec = feat.ravel().astype(np.float32)
                    vec = vec / (np.linalg.norm(vec) + 1e-9)
                    out.append((vec, float(score), int(fw)))
            return out

    threads = []
    for cam in cams:
        name = cam["name"]
        url = cam["url"]
        fps = float(cam.get("fps", 1.0))
        t = threading.Thread(
            target=_camera_thread,
            args=(name, url, fps, stop_event, capture_factory, embed_fn),
            daemon=True,
            name=f"camface-{name}",
        )
        t.start()
        threads.append(t)

    for t in threads:
        t.join()
