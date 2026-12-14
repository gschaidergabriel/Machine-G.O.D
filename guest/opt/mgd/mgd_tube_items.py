"""Persistent registry for items returned by EntityTube."""
import re
import threading
from copy import deepcopy
from pathlib import Path

from mgd_tube_media import atomic_read_json, atomic_write_json


VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_:.\-]{3,80}$")
YOUTUBE_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}")
MAX_ITEMS = 3000


def validate_video_id(vid: str) -> str:
    if not isinstance(vid, str) or not VIDEO_ID_RE.fullmatch(vid):
        raise ValueError("invalid video id")
    return vid


def youtube_id(vid: str) -> str | None:
    raw = vid.removeprefix("youtube:")
    return raw if YOUTUBE_ID_RE.fullmatch(raw) else None


class ItemRegistry:
    def __init__(self, dir: str | Path):
        self.path = Path(dir) / "items.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        saved = atomic_read_json(self.path)
        self._items = dict(list(saved.items())[-MAX_ITEMS:]) if isinstance(saved, dict) else {}

    def put_many(self, items) -> None:
        with self._lock:
            updated = self._items.copy()
            for item in items:
                vid = item.get("id")
                if isinstance(vid, str) and VIDEO_ID_RE.fullmatch(vid):
                    updated.pop(vid, None)
                    updated[vid] = deepcopy(item)
            if list(updated.items()) != list(self._items.items()):
                updated = dict(list(updated.items())[-MAX_ITEMS:])
                atomic_write_json(self.path, updated)
                self._items = updated

    def get(self, id: str) -> dict | None:
        with self._lock:
            return deepcopy(self._items.get(id))
