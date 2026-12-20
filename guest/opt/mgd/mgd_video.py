"""Video index for EntityTube (stdlib only)."""
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any


INDEX_NAME = "index.jsonl"
MAX_ENTRIES = 200
YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?v=|embed/|v/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)


def _index_dir() -> Path:
    base = os.environ.get("MGD_VIDEO_DIR")
    if base:
        return Path(base).expanduser()
    return Path.home() / ".mgd" / "video"


def _index_path() -> Path:
    return _index_dir() / INDEX_NAME


def _load_all() -> list[dict[str, Any]]:
    path = _index_path()
    if not path.exists():
        return []
    entries = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return entries


def _save_all(entries: list[dict[str, Any]]) -> None:
    path = _index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, separators=(",", ":")) + "\n")
    tmp.replace(path)


def _extract_youtube_id(url: str) -> str:
    m = YOUTUBE_ID_RE.search(url)
    return m.group(1) if m else ""


def _make_entry(url: str, title: str | None, ts: float) -> dict[str, Any]:
    vid = _extract_youtube_id(url)
    entry_id = hashlib.sha1(url.encode()).hexdigest()[:10]
    return {
        "id": entry_id,
        "ts": ts,
        "url": url,
        "title": title or "",
        "vid": vid,
    }


def add(url: str, title: str | None = None) -> dict[str, Any]:
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("URL must start with http:// or https://")
    now = time.time()
    entries = _load_all()
    for i, e in enumerate(entries):
        if e["url"] == url:
            e["ts"] = now
            if title is not None:
                e["title"] = title
            e["vid"] = _extract_youtube_id(url)
            _save_all(entries)
            return e
    entry = _make_entry(url, title, now)
    entries.append(entry)
    if len(entries) > MAX_ENTRIES:
        entries = entries[-MAX_ENTRIES:]
    _save_all(entries)
    return entry


def list_video(after_ts: float | None = None) -> list[dict[str, Any]]:
    entries = _load_all()
    if after_ts is not None:
        entries = [e for e in entries if e["ts"] > after_ts]
    return sorted(entries, key=lambda e: e["ts"])


def clear() -> int:
    entries = _load_all()
    count = len(entries)
    if count:
        _save_all([])
    return count


def handle(
    method: str,
    path: str,
    query: dict[str, str],
    body_reader,
) -> tuple[int, dict[str, Any]] | None:
    if not path.startswith("/api/video"):
        return None
    if path == "/api/video" and method == "GET":
        after = query.get("after")
        after_ts = float(after) if after else None
        return 200, {"videos": list_video(after_ts)}
    if path == "/api/video/add" and method == "POST":
        try:
            body = json.loads(body_reader().decode())
        except Exception:
            return 400, {"error": "invalid JSON"}
        url = body.get("url")
        title = body.get("title")
        if not url:
            return 400, {"error": "missing url"}
        try:
            entry = add(url, title)
        except ValueError as e:
            return 400, {"error": str(e)}
        return 200, entry
    if path == "/api/video/clear" and method == "POST":
        n = clear()
        return 200, {"cleared": n}
    return 404, {"error": "not found"}
