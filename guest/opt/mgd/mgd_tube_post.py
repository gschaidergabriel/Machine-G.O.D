#!/usr/bin/env python3
"""EntityTube POST/DELETE route handlers (stdlib only)."""
import json
import os
import re
import time
from pathlib import Path
from typing import Any


from mgd_tube_items import validate_video_id
MAX_NAME_LEN = 80
MAX_BODY_SIZE = 64 * 1024


def _validate_name(name: str, max_len: int = MAX_NAME_LEN) -> str:
    name = name.strip()
    if not name or len(name) > max_len:
        raise ValueError(f"name must be 1..{max_len} chars")
    return name


def _validate_channel_id(cid: str) -> str:
    cid = cid.strip()
    if not cid:
        raise ValueError("channel_id required")
    return cid


def _validate_body_size(body: bytes) -> None:
    if len(body) > MAX_BODY_SIZE:
        raise ValueError("body too large")


def _parse_json(body: bytes) -> dict:
    _validate_body_size(body)
    try:
        return json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("invalid JSON")


class PostHandler:
    def __init__(
        self,
        store,
        vlc,
        sources,
        rec,
        ranker,
        resolve_url_fn,
        settings_fn,
        event_log_fn,
        items=None,
    ):
        self.store = store
        self.vlc = vlc
        self.sources = sources
        self.rec = rec
        self.ranker = ranker
        self._resolve_url = resolve_url_fn
        self._settings = settings_fn
        self._log_event = event_log_fn
        self.items = items

    def handle_post(self, app, path: str, body: dict) -> tuple[int, dict]:
        routes = {
            "/tube/subscribe": self._subscribe,
            "/tube/unsubscribe": self._unsubscribe,
            "/tube/vlc/play": self._vlc_play,
            "/tube/vlc/ctl": self._vlc_ctl,
            "/tube/playlists": self._playlists_create,
            "/tube/playlists/rename": self._playlists_rename,
            "/tube/playlists/add": self._playlists_add,
            "/tube/playlists/remove": self._playlists_remove,
            "/tube/playlists/delete": self._playlists_delete,
            "/tube/history": self._history_add,
            "/tube/history/clear": self._history_clear,
            "/tube/event": self._record_event,
            "/tube/like": self._like,
            "/tube/settings": self._settings_set,
            "/tube/sources/add": self._sources_add,
            "/tube/sources/remove": self._sources_remove,
            "/tube/sources/enable": self._sources_enable,
            "/tube/profile/reset": self._profile_reset,
            "/tube/profile/pause": self._profile_pause,
            "/tube/nn/reset": self._nn_reset,
            "/tube/nn/train": self._nn_train,
        }
        handler = routes.get(path)
        if not handler:
            return 404, {"error": "not found"}
        try:
            return handler(body)
        except ValueError as e:
            return 400, {"error": str(e)}
        except KeyError as e:
            return 404, {"error": str(e)}
        except PermissionError as e:
            return 403, {"error": str(e)}
        except RuntimeError as e:
            return 502, {"error": str(e)}
        except Exception as e:
            return 500, {"error": "internal error"}

    def _subscribe(self, body: dict) -> tuple[int, dict]:
        channel_id = _validate_channel_id(body.get("channel_id", ""))
        name = _validate_name(body.get("name", ""))
        self.store.subscribe(channel_id, name)
        return 200, {"ok": True, "channel_id": channel_id, "name": name}

    def _unsubscribe(self, body: dict) -> tuple[int, dict]:
        channel_id = _validate_channel_id(body.get("channel_id", ""))
        try:
            self.store.unsubscribe(channel_id)
        except KeyError:
            pass  # idempotent
        return 200, {"ok": True, "channel_id": channel_id}

    def _vlc_play(self, body: dict) -> tuple[int, dict]:
        vid = body.get("id")
        url = body.get("url")
        fullscreen = bool(body.get("fullscreen", False))

        if not vid and not url:
            raise ValueError("id or url required")

        if vid:
            vid = validate_video_id(vid)
        if not url and vid and vid.startswith("youtube:"):
            url = "https://www.youtube.com/watch?v=" + vid.split(":", 1)[1]  # VLC resolves YouTube itself
        if not url:
            url = self._resolve_url(vid)
            if not url:
                raise ValueError("cannot resolve video id")

        if not (url.startswith("http://") or url.startswith("https://") or
                url.startswith("rtmp://") or url.startswith("rtsp://") or
                url.startswith("udp://") or url.startswith("tcp://")):
            raise ValueError("invalid URL scheme")

        result = self.vlc.play(url, fullscreen=fullscreen)
        return 200, {"ok": True, **result}

    def _vlc_ctl(self, body: dict) -> tuple[int, dict]:
        cmd = body.get("cmd", "").strip()
        if not cmd:
            raise ValueError("cmd required")
        valid = {"pause", "play", "stop", "fullscreen", "next", "prev"}
        if cmd.startswith("seek "):
            try:
                float(cmd.split()[1])
            except (IndexError, ValueError):
                raise ValueError("seek requires numeric argument")
        elif cmd.startswith("volume "):
            try:
                val = int(cmd.split()[1])
                if not 0 <= val <= 512:
                    raise ValueError
            except (IndexError, ValueError):
                raise ValueError("volume requires integer 0..512")
        elif cmd not in valid:
            raise ValueError(f"invalid command: {cmd}")

        result = self.vlc.ctl(cmd)
        return 200, {"ok": True, "result": result}

    def _playlists_create(self, body: dict) -> tuple[int, dict]:
        name = _validate_name(body.get("name", ""))
        pl = self.store.create_playlist(name)
        return 200, {"ok": True, "playlist": pl}

    def _playlists_rename(self, body: dict) -> tuple[int, dict]:
        pid = body.get("pid", "").strip()
        name = _validate_name(body.get("name", ""))
        if not pid:
            raise ValueError("pid required")
        self.store.rename_playlist(pid, name)
        return 200, {"ok": True, "pid": pid, "name": name}

    def _playlists_add(self, body: dict) -> tuple[int, dict]:
        pid = body.get("pid", "").strip()
        video = body.get("video")
        if not pid:
            raise ValueError("pid required")
        if not isinstance(video, dict):
            raise ValueError("video object required")
        required = ("id", "title", "channel", "duration", "thumb", "source", "url")
        for k in required:
            if k not in video:
                raise ValueError(f"video missing required field: {k}")
        validate_video_id(video["id"])
        self.store.add_to_playlist(pid, video)
        if self.items is not None:
            self.items.put_many([video])
        return 200, {"ok": True, "pid": pid, "video_id": video["id"]}

    def _playlists_remove(self, body: dict) -> tuple[int, dict]:
        pid = body.get("pid", "").strip()
        vid = body.get("id", "").strip()
        if not pid:
            raise ValueError("pid required")
        validate_video_id(vid)
        self.store.remove_from_playlist(pid, vid)
        return 200, {"ok": True, "pid": pid, "video_id": vid}

    def _playlists_delete(self, body: dict) -> tuple[int, dict]:
        pid = body.get("pid", "").strip()
        if not pid:
            raise ValueError("pid required")
        self.store.delete_playlist(pid)
        return 200, {"ok": True, "pid": pid}

    def _history_add(self, body: dict) -> tuple[int, dict]:
        video = body.get("video")
        if not isinstance(video, dict):
            raise ValueError("video object required")
        required = ("id", "title", "channel", "duration", "thumb", "source", "url")
        for k in required:
            if k not in video:
                raise ValueError(f"video missing required field: {k}")
        validate_video_id(video["id"])
        self.store.add_history(video)
        if self.items is not None:
            self.items.put_many([video])
        return 200, {"ok": True, "video_id": video["id"]}

    def _history_clear(self, body: dict) -> tuple[int, dict]:
        self.store.clear_history()
        return 200, {"ok": True}

    def _record_event(self, body: dict) -> tuple[int, dict]:
        etype = body.get("type", "").strip()
        vid = body.get("id", "").strip()
        value = body.get("value")
        if not etype:
            raise ValueError("type required")
        if not vid:
            raise ValueError("id required")
        validate_video_id(vid)

        item = {
            "id": vid,
            "title": body.get("title", ""),
            "channel": body.get("channel", ""),
            "source": body.get("source", ""),
            "lang": body.get("lang", ""),
            "tags": body.get("tags", []),
            "kind": body.get("kind", "video"),
            "duration": body.get("duration", 0),
            "upload_ts": body.get("upload_ts", 0),
        }

        event = {
            "type": etype,
            "item": item,
            "value": value,
            "ts": time.time(),
        }

        self._log_event(event)

        if self.rec:
            try:
                p = self.rec.load_profile(self.store.dir)
                self.rec.record_event(p, event)
                self.rec.save_profile(self.store.dir, p)
            except Exception:
                pass

        if self.ranker:
            try:
                self._handle_ranker_event(etype, item, value)
            except Exception:
                pass

        return 200, {"ok": True}

    def _handle_ranker_event(self, etype: str, item: dict, value: Any) -> None:
        reward_map = {
            "finish": 1.0,
            "watch>60%": 0.7,
            "like": 1.0,
            "save": 0.8,
            "subscribe": 1.2,
            "search-click": 0.3,
            "dislike": -1.0,
            "not-interested": -1.0,
            "skip<10s": -0.4,
            "play": 0.1,
        }
        reward = reward_map.get(etype, 0.0)
        if reward == 0.0:
            return

        slate = [{
            "query": "",
            "title": item.get("title", ""),
            "channel": item.get("channel", ""),
            "source": item.get("source", ""),
            "kind": item.get("kind", "video"),
            "duration": item.get("duration", 0),
            "lang": item.get("lang", ""),
            "connector_rank": 0,
            "views": 0,
            "upload_date": item.get("upload_ts", 0),
            "_nn_feats": None,
            "_nn_score": 0.0,
        }]
        self.ranker.learn(slate, [reward])

    def _like(self, body: dict) -> tuple[int, dict]:
        vid = validate_video_id(body.get("id", ""))
        self._record_event({"type": "like", "id": vid, "value": 1})
        return 200, {"ok": True, "video_id": vid}

    def _settings_set(self, body: dict) -> tuple[int, dict]:
        s = self._settings()
        if "langs" in body:
            langs = body["langs"]
            if not isinstance(langs, list):
                raise ValueError("langs must be a list")
            if len(langs) > 10:
                raise ValueError("max 10 languages")
            for lang in langs:
                if not isinstance(lang, str) or not re.match(r"^[a-z]{2,3}(-[A-Z]{2})?$", lang):
                    raise ValueError(f"invalid language code: {lang}")
            s["langs"] = langs
        if "ui_lang" in body:
            ui_lang = body["ui_lang"]
            if not isinstance(ui_lang, str) or not re.match(r"^[a-z]{2,3}(-[A-Z]{2})?$", ui_lang):
                raise ValueError("invalid ui_lang")
            s["ui_lang"] = ui_lang
        if "onion_enabled" in body:
            s["onion_enabled"] = bool(body["onion_enabled"])
        if "learning" in body:
            s["learning"] = bool(body["learning"])

        def update(data):
            data.update(s)
            return data
        self.store._atomic_update(self.store._settings_file, update)
        return 200, {"ok": True, "settings": s}

    def _sources_add(self, body: dict) -> tuple[int, dict]:
        stype = body.get("type", "").strip()
        name = _validate_name(body.get("name", ""))
        url = body.get("url", "").strip()
        if not stype:
            raise ValueError("type required")
        if not url:
            raise ValueError("url required")
        src = self.sources.add_source(stype, name, url)
        return 200, {"ok": True, "source": src}

    def _sources_remove(self, body: dict) -> tuple[int, dict]:
        name = _validate_name(body.get("name", ""))
        ok = self.sources.remove_source(name)
        if not ok:
            raise KeyError(f"source not found: {name}")
        return 200, {"ok": True, "name": name}

    def _sources_enable(self, body: dict) -> tuple[int, dict]:
        name = _validate_name(body.get("name", ""))
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be boolean")
        ok = self.sources.set_enabled(name, enabled)
        if not ok:
            raise KeyError(f"source not found: {name}")
        return 200, {"ok": True, "name": name, "enabled": enabled}

    def _profile_reset(self, body: dict) -> tuple[int, dict]:
        p = self.rec.load_profile(self.store.dir)
        self.rec.reset(p)
        self.rec.save_profile(self.store.dir, p)
        return 200, {"ok": True}

    def _profile_pause(self, body: dict) -> tuple[int, dict]:
        s = self._settings()
        s["learning"] = False
        def update(data):
            data.update(s)
            return data
        self.store._atomic_update(self.store._settings_file, update)
        return 200, {"ok": True, "learning": False}

    def _nn_reset(self, body: dict) -> tuple[int, dict]:
        if self.ranker:
            self.ranker.reset()
        return 200, {"ok": True}

    def _nn_train(self, body: dict) -> tuple[int, dict]:
        if self.ranker:
            epochs = body.get("epochs", 1)
            if not isinstance(epochs, int) or epochs < 1 or epochs > 10:
                raise ValueError("epochs must be 1..10")
            self.ranker.train(epochs)
        return 200, {"ok": True, "epochs": body.get("epochs", 1)}


def handle_post(app, path: str, body: dict) -> tuple[int, dict]:
    handler = getattr(app, "_post_handler", None)
    if not handler:
        return 500, {"error": "post handler not initialized"}
    return handler.handle_post(app, path, body)
