#!/usr/bin/env python3
"""EntityTube Store: playlists, history, subscriptions, settings (stdlib only).
All state under a dir argument, atomic JSON writes (tmp+os.replace), thread lock.
Tests: test_mgd_tube_store.py"""
import json
import os
import threading
import time
from pathlib import Path
from typing import Any


BUILTIN_PLAYLISTS = ("watch_later", "liked")
MAX_PLAYLIST_NAME_LEN = 80
MAX_PLAYLIST_ITEMS = 500
MAX_HISTORY_ITEMS = 500
MAX_LANGS = 10


class Store:
    def __init__(self, dir: str | Path):
        self.dir = Path(dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._playlists_file = self.dir / "playlists.json"
        self._history_file = self.dir / "history.json"
        self._subscriptions_file = self.dir / "subscriptions.json"
        self._settings_file = self.dir / "settings.json"
        self._init_files()

    def _init_files(self) -> None:
        if not self._playlists_file.exists():
            self._write_json(self._playlists_file, {
                "watch_later": {"id": "watch_later", "name": "Watch Later", "items": [], "ts": time.time()},
                "liked": {"id": "liked", "name": "Liked", "items": [], "ts": time.time()},
            })
        if not self._history_file.exists():
            self._write_json(self._history_file, [])
        if not self._subscriptions_file.exists():
            self._write_json(self._subscriptions_file, {})
        if not self._settings_file.exists():
            self._write_json(self._settings_file, {
                "langs": [],
                "ui_lang": "en",
                "onion_enabled": False,
                "learning": True,
            })

    def _read_json(self, path: Path) -> Any:
        try:
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    def _write_json(self, path: Path, data: Any) -> None:
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
        tmp.replace(path)

    def _atomic_update(self, path: Path, update_fn):
        with self._lock:
            data = self._read_json(path) or {}
            data = update_fn(data)
            result = None
            if isinstance(data, tuple):  # update_fn may return (new_data, result)
                data, result = data
            self._write_json(path, data)
            return data, result

    def _validate_playlist_name(self, name: str) -> str:
        name = name.strip()
        if not name or len(name) > MAX_PLAYLIST_NAME_LEN:
            raise ValueError(f"playlist name must be 1..{MAX_PLAYLIST_NAME_LEN} chars")
        return name

    def _validate_video(self, video: dict) -> dict:
        required = ("id", "title", "channel", "duration", "thumb", "source", "url")
        for k in required:
            if k not in video:
                raise ValueError(f"video missing required field: {k}")
        return {k: video[k] for k in required}

    def list_playlists(self) -> list[dict]:
        data = self._read_json(self._playlists_file) or {}
        out = []
        for pid, pl in data.items():
            out.append({
                "id": pid,
                "name": pl["name"],
                "items": list(pl["items"]),
                "ts": pl["ts"],
            })
        return out

    def create_playlist(self, name: str) -> dict:
        name = self._validate_playlist_name(name)
        def update(data):
            pid = name.lower().replace(" ", "_")
            base_pid = pid
            i = 1
            while pid in data:
                pid = f"{base_pid}_{i}"
                i += 1
            now = time.time()
            pl = {"id": pid, "name": name, "items": [], "ts": now}
            data[pid] = pl
            return data, {"id": pid, "name": name, "items": [], "ts": now}
        _, result = self._atomic_update(self._playlists_file, update)
        return result

    def rename_playlist(self, pid: str, name: str) -> None:
        if pid in BUILTIN_PLAYLISTS:
            raise KeyError(f"cannot rename built-in playlist: {pid}")
        name = self._validate_playlist_name(name)
        def update(data):
            if pid not in data:
                raise KeyError(f"playlist not found: {pid}")
            data[pid]["name"] = name
            data[pid]["ts"] = time.time()
            return data
        self._atomic_update(self._playlists_file, update)

    def add_to_playlist(self, pid: str, video: dict) -> None:
        video = self._validate_video(video)
        def update(data):
            if pid not in data:
                raise KeyError(f"playlist not found: {pid}")
            items = data[pid]["items"]
            for i, item in enumerate(items):
                if item["id"] == video["id"]:
                    items[i] = video
                    break
            else:
                items.append(video)
            if len(items) > MAX_PLAYLIST_ITEMS:
                items[:] = items[-MAX_PLAYLIST_ITEMS:]
            data[pid]["ts"] = time.time()
            return data
        self._atomic_update(self._playlists_file, update)

    def remove_from_playlist(self, pid: str, vid: str) -> None:
        def update(data):
            if pid not in data:
                raise KeyError(f"playlist not found: {pid}")
            items = data[pid]["items"]
            items[:] = [item for item in items if item["id"] != vid]
            data[pid]["ts"] = time.time()
            return data
        self._atomic_update(self._playlists_file, update)

    def delete_playlist(self, pid: str) -> None:
        if pid in BUILTIN_PLAYLISTS:
            raise KeyError(f"cannot delete built-in playlist: {pid}")
        def update(data):
            if pid not in data:
                raise KeyError(f"playlist not found: {pid}")
            del data[pid]
            return data
        self._atomic_update(self._playlists_file, update)

    def history(self) -> list[dict]:
        data = self._read_json(self._history_file) or []
        return list(reversed(data))

    def add_history(self, video: dict) -> None:
        video = self._validate_video(video)
        def update(data):
            data = [item for item in data if item["id"] != video["id"]]
            data.append(video)
            if len(data) > MAX_HISTORY_ITEMS:
                data[:] = data[-MAX_HISTORY_ITEMS:]
            return data
        self._atomic_update(self._history_file, update)

    def remove_history(self, vid: str) -> None:
        def update(data):
            data[:] = [item for item in data if item["id"] != vid]
            return data
        self._atomic_update(self._history_file, update)

    def clear_history(self) -> None:
        self._atomic_update(self._history_file, lambda _: [])

    def subs(self) -> list[dict]:
        data = self._read_json(self._subscriptions_file) or {}
        return [{"channel_id": cid, "name": name} for cid, name in data.items()]

    def subscribe(self, channel_id: str, name: str) -> None:
        if not channel_id:
            raise ValueError("channel_id required")
        name = name.strip()
        if not name:
            raise ValueError("name required")
        def update(data):
            data[channel_id] = name
            return data
        self._atomic_update(self._subscriptions_file, update)

    def unsubscribe(self, channel_id: str) -> None:
        def update(data):
            if channel_id not in data:
                raise KeyError(f"subscription not found: {channel_id}")
            del data[channel_id]
            return data
        self._atomic_update(self._subscriptions_file, update)

    def get_settings(self) -> dict:
        data = self._read_json(self._settings_file) or {}
        defaults = {"langs": [], "ui_lang": "en", "onion_enabled": False, "learning": True}
        return {**defaults, **data}

    def set_settings(self, patch: dict) -> None:
        allowed = {"langs", "ui_lang", "onion_enabled", "learning"}
        for k in patch:
            if k not in allowed:
                raise ValueError(f"invalid settings key: {k}")
        data = self._read_json(self._settings_file) or {}
        if "langs" in patch:
            langs = patch["langs"]
            if not isinstance(langs, list):
                raise ValueError("langs must be a list")
            if len(langs) > MAX_LANGS:
                raise ValueError(f"langs max {MAX_LANGS} items")
            for lang in langs:
                if not isinstance(lang, str) or len(lang) != 2:
                    raise ValueError("each lang must be a 2-letter code")
            data["langs"] = langs
        if "ui_lang" in patch:
            ui_lang = patch["ui_lang"]
            if not isinstance(ui_lang, str) or len(ui_lang) != 2:
                raise ValueError("ui_lang must be a 2-letter code")
            data["ui_lang"] = ui_lang
        if "onion_enabled" in patch:
            if not isinstance(patch["onion_enabled"], bool):
                raise ValueError("onion_enabled must be bool")
            data["onion_enabled"] = patch["onion_enabled"]
        if "learning" in patch:
            if not isinstance(patch["learning"], bool):
                raise ValueError("learning must be bool")
            data["learning"] = patch["learning"]
        self._write_json(self._settings_file, data)