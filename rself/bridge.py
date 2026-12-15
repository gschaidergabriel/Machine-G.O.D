"""Retina-Self bridge to Machine God GUI 'Retina'. HTTP JSON push for video/audio devices."""
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from pathlib import Path

from .common import STATE, active

_BRIDGE_FILE = Path(STATE) / "bridge.json"
_QUEUE_MAX = 50
_RATE_LIMIT_SEC = 10.0
_DUPLICATE_SUPPRESS_SEC = 60.0
_BACKOFF_403 = 30.0
_MAX_BACKOFF = 120.0

_queue: queue.Queue[tuple[str, str]] | None = None
_worker: threading.Thread | None = None
_worker_stop = threading.Event()
_config_lock = threading.Lock()
_config_cache: dict | None = None
_config_mtime: float = 0.0

# Per-modality rate limiting and duplicate suppression
_last_emit: dict[str, float] = {"video": 0.0, "audio": 0.0}
_last_text: dict[str, tuple[str, float]] = {"video": ("", 0.0), "audio": ("", 0.0)}


def _load_config() -> dict | None:
    """Load bridge.json if present and valid. Returns None if absent or invalid."""
    global _config_cache, _config_mtime
    try:
        st = _BRIDGE_FILE.stat()
        if _config_cache is not None and st.st_mtime == _config_mtime:
            return _config_cache
        with _BRIDGE_FILE.open("r") as f:
            data = json.load(f)
        _config_cache = data
        _config_mtime = st.st_mtime
        return data
    except (OSError, json.JSONDecodeError):
        _config_cache = None
        _config_mtime = 0.0
        return None


def _save_config(cfg: dict) -> None:
    """Atomically write bridge.json with mode 600."""
    _BRIDGE_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = _BRIDGE_FILE.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(cfg, f, separators=(",", ":"))
    tmp.chmod(0o600)
    tmp.replace(_BRIDGE_FILE)
    global _config_cache, _config_mtime
    _config_cache = cfg
    _config_mtime = _BRIDGE_FILE.stat().st_mtime


def _http_post(url: str, payload: dict, token: str | None = None) -> tuple[int, dict]:
    """POST JSON to url with X-MGD: 1 header. Returns (status, response_dict)."""
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "X-MGD": "1"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        return e.code, json.loads(body) if body else {}
    except Exception:
        return 0, {}


def _worker_loop() -> None:
    """Daemon thread: drains queue, rate-limits, retries on 403/connection errors."""
    backoff = 1.0
    while not _worker_stop.is_set():
        try:
            modality, text = _queue.get(timeout=0.5)
        except queue.Empty:
            continue

        ok, reason = active()
        if not ok:
            _queue.task_done()
            continue

        cfg = _load_config()
        if not cfg:
            _queue.task_done()
            continue

        dev = cfg.get("devices", {}).get(modality)
        if not dev or "id" not in dev or "token" not in dev:
            _queue.task_done()
            continue

        now = time.monotonic()
        # Rate limit: max 1 line per 10s per modality
        if now - _last_emit[modality] < _RATE_LIMIT_SEC:
            _queue.task_done()
            continue
        # Duplicate suppression: identical consecutive lines suppressed for 60s
        last, last_t = _last_text[modality]
        if text == last and now - last_t < _DUPLICATE_SUPPRESS_SEC:
            _queue.task_done()
            continue

        url = cfg.get("url", "http://127.0.0.1:8861").rstrip("/")
        push_url = f"{url}/api/retina/push"
        payload = {"id": dev["id"], "token": dev["token"], "text": text[:2000]}

        status, resp = _http_post(push_url, payload)
        if status == 200 and resp.get("ok"):
            _last_emit[modality] = now
            _last_text[modality] = (text, now)
            backoff = 1.0
        elif status == 403:
            # Not approved yet: back off 30s, re-queue
            time.sleep(_BACKOFF_403)
            _queue.put((modality, text))
        else:
            # Connection error or other: exponential backoff up to 120s
            time.sleep(min(backoff, _MAX_BACKOFF))
            backoff = min(backoff * 2, _MAX_BACKOFF)
            _queue.put((modality, text))

        _queue.task_done()


def _ensure_worker() -> None:
    """Start the daemon worker thread if not running."""
    global _queue, _worker
    if _worker is not None and _worker.is_alive():
        return
    _queue = queue.Queue(maxsize=_QUEUE_MAX)
    _worker_stop.clear()
    _worker = threading.Thread(target=_worker_loop, daemon=True)
    _worker.start()


def setup(url: str) -> dict[str, str]:
    """
    Register video and audio devices with the Machine God GUI.
    Only registers if bridge.json has no entry yet.
    Returns {'video': id, 'audio': id}.
    Never prints tokens.
    """
    cfg = _load_config()
    if cfg and "devices" in cfg and "video" in cfg["devices"] and "audio" in cfg["devices"]:
        return {"video": cfg["devices"]["video"]["id"], "audio": cfg["devices"]["audio"]["id"]}

    reg_url = url.rstrip("/") + "/api/retina/register"
    _, video_resp = _http_post(reg_url, {"name": "retina-self camera", "modality": "video"})
    _, audio_resp = _http_post(reg_url, {"name": "retina-self microphone", "modality": "audio"})

    video_id = video_resp.get("id", "") if isinstance(video_resp, dict) else ""
    video_token = video_resp.get("token", "") if isinstance(video_resp, dict) else ""
    audio_id = audio_resp.get("id", "") if isinstance(audio_resp, dict) else ""
    audio_token = audio_resp.get("token", "") if isinstance(audio_resp, dict) else ""

    if not (video_id and video_token and audio_id and audio_token):
        raise RuntimeError("register failed: GUI unreachable or answered without id/token (is the Machine God GUI up at %s?)" % url)
    new_cfg = {
        "url": url,
        "transcripts": False,
        "devices": {
            "video": {"id": video_id, "token": video_token},
            "audio": {"id": audio_id, "token": audio_token},
        },
    }
    _save_config(new_cfg)
    return {"video": video_id, "audio": audio_id}


def emit(modality: str, text: str) -> None:
    """
    Non-blocking push to the GUI. Drops if queue full (maxlen 50).
    Rate limit: max 1 line per 10s per modality.
    Duplicate suppression: identical consecutive lines suppressed for 60s.
    Honors common.active() - drops lines while paused/no consent.
    Strips control characters.
    If transcripts is false, callers must not pass speech text (not enforced).
    """
    if modality not in ("video", "audio"):
        return

    # Strip control characters (keep \n, \t, \r)
    cleaned = "".join(ch for ch in text if ch == "\n" or ch == "\t" or ch == "\r" or ord(ch) >= 32)
    if not cleaned:
        return

    _ensure_worker()
    if _queue is None:
        return
    try:
        _queue.put_nowait((modality, cleaned))
    except queue.Full:
        pass  # drop oldest implicitly by bounded queue


def format_face(name: str, conf: float) -> str:
    """Format a face detection line for video modality."""
    return f"person seen: {name} (confidence {conf:.2f})"


def format_voice(name: str, conf: float, lang: str | None = None) -> str:
    """Format a voice detection line for audio modality."""
    if lang:
        return f"voice heard: {name} (confidence {conf:.2f}, language {lang})"
    return f"voice heard: {name} (confidence {conf:.2f})"
