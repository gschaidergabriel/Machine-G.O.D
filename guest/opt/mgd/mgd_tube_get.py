#!/usr/bin/env python3
"""EntityTube GET route handlers (stdlib only)."""
import json
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any


VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


def _validate_video_id(vid: str) -> str:
    if not vid or not VIDEO_ID_RE.match(vid):
        raise ValueError("invalid video id")
    return vid


def _parse_query(query_string: str) -> dict[str, list[str]]:
    return urllib.parse.parse_qs(query_string, keep_blank_values=True)


class GetHandler:
    def __init__(
        self,
        store,
        sources,
        rec,
        ranker,
        media,
        vlc,
    ):
        self.store = store
        self.sources = sources
        self.rec = rec
        self.ranker = ranker
        self.media = media
        self.vlc = vlc

    def handle_get(self, path: str, query: str) -> tuple[int, str, Any]:
        q = _parse_query(query)
        routes = {
            "/tube/health": self._health,
            "/tube/search": self._search,
            "/tube/home": self._home,
            "/tube/video": self._video,
            "/tube/thumb": self._thumb,
            "/tube/stream": self._stream,
            "/tube/channel": self._channel,
            "/tube/channels": self._channels,
            "/tube/playlists": self._playlists,
            "/tube/history": self._history,
            "/tube/subs": self._subs,
            "/tube/settings": self._settings,
            "/tube/langs": self._langs,
            "/tube/sources": self._sources,
            "/tube/recs": self._recs,
            "/tube/taste/status": self._taste_status,
            "/tube/nn/status": self._nn_status,
        }
        handler = routes.get(path)
        if not handler:
            return 404, "application/json", {"error": "not found"}
        try:
            return handler(q)
        except ValueError as e:
            return 400, "application/json", {"error": str(e)}
        except KeyError as e:
            return 404, "application/json", {"error": str(e)}
        except PermissionError as e:
            return 403, "application/json", {"error": str(e)}
        except RuntimeError as e:
            return 502, "application/json", {"error": str(e)}
        except Exception as e:
            return 500, "application/json", {"error": "internal error"}

    def _health(self, q: dict) -> tuple[int, str, dict]:
        vlc_ok = hasattr(self.vlc, "play") and callable(self.vlc.play)
        ytdlp_ok = hasattr(self.sources, "run") and callable(self.sources.run)
        return 200, "application/json", {
            "ok": True,
            "vlc": vlc_ok,
            "ytdlp": ytdlp_ok,
            "versions": {
                "python": "3.x",
                "spec": "2026-12-15",
            },
        }

    def _search(self, q: dict) -> tuple[int, str, dict]:
        query = q.get("q", [""])[0].strip()
        if not query:
            return 400, "application/json", {"error": "q required"}
        langs = tuple(q.get("lang", []))
        only = q.get("only", [None])[0]
        only_list = only.split(",") if only else None
        items = self.sources.search_all(query, langs=langs, only=only_list)
        return 200, "application/json", {"items": items}

    def _home(self, q: dict) -> tuple[int, str, dict]:
        langs = tuple(q.get("lang", []))
        items = self.sources.home_seed(langs=langs)
        history = self.store.history()
        if history:
            history_titles = [h.get("title", "") for h in history[:20]]
            for item in items:
                item["personalized"] = any(
                    t.lower() in item.get("title", "").lower() for t in history_titles
                )
        return 200, "application/json", {"items": items}

    def _video(self, q: dict) -> tuple[int, str, dict]:
        vid = q.get("id", [""])[0].strip()
        if not vid:
            return 400, "application/json", {"error": "id required"}
        _validate_video_id(vid)
        item = self.sources.item_for_url(f"https://youtube.com/watch?v={vid}")
        if not item:
            item = self.sources.item_for_url(f"https://youtu.be/{vid}")
        if not item:
            return 404, "application/json", {"error": "video not found"}
        related = self._related(item)
        return 200, "application/json", {"video": item, "related": related}

    def _related(self, item: dict) -> list[dict]:
        title = item.get("title", "")
        words = title.split()[:5]
        if not words:
            return []
        query = " ".join(words)
        langs = tuple()
        results = self.sources.search_all(query, langs=langs)
        out = []
        for r in results:
            if r.get("id") != item.get("id"):
                out.append(r)
            if len(out) >= 12:
                break
        return out

    def _thumb(self, q: dict) -> tuple[int, str, Any]:
        vid = q.get("id", [""])[0].strip()
        if not vid:
            return 400, "application/json", {"error": "id required"}
        _validate_video_id(vid)
        thumb_dir = Path(self.store.dir) / "thumbs"
        thumb_dir.mkdir(parents=True, exist_ok=True)
        cache_file = thumb_dir / f"{vid}.jpg"
        if cache_file.exists() and cache_file.stat().st_size > 200:
            with open(cache_file, "rb") as f:
                data = f.read()
            return 200, "image/jpeg", data
        urls = [
            f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
            f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        ]
        for url in urls:
            try:
                data = self.sources.http_get(url, timeout=10.0)
                if len(data) > 200:
                    with open(cache_file, "wb") as f:
                        f.write(data)
                    return 200, "image/jpeg", data
            except Exception:
                continue
        return 404, "application/json", {"error": "thumb not found"}

    def _stream(self, q: dict) -> tuple[int, str, Any]:
        vid = q.get("id", [""])[0].strip()
        if not vid:
            return 400, "application/json", {"error": "id required"}
        _validate_video_id(vid)
        try:
            url = self.media.resolve(vid)
        except Exception:
            url = None
        if not url:
            return 502, "application/json", {"error": "resolve failed"}
        return 200, "application/json", {"url": url}

    def _channel(self, q: dict) -> tuple[int, str, dict]:
        cid = q.get("id", [""])[0].strip()
        query = q.get("q", [""])[0].strip()
        if cid:
            items = self.sources.search_all(f"channel:{cid}", timeout=5.0)
        elif query:
            items = self.sources.search_all(query, timeout=5.0)
        else:
            return 400, "application/json", {"error": "id or q required"}
        return 200, "application/json", {"items": items}

    def _channels(self, q: dict) -> tuple[int, str, dict]:
        subs = self.store.subs()
        history = self.store.history()
        channels = {}
        for s in subs:
            channels[s["channel_id"]] = {"channel_id": s["channel_id"], "name": s["name"], "source": "subscribed"}
        for h in history:
            cid = h.get("channel_id") or h.get("channel", "")
            if cid and cid not in channels:
                channels[cid] = {"channel_id": cid, "name": h.get("channel", cid), "source": "history"}
        return 200, "application/json", {"channels": list(channels.values())}

    def _playlists(self, q: dict) -> tuple[int, str, dict]:
        pls = self.store.list_playlists()
        return 200, "application/json", {"playlists": pls}

    def _history(self, q: dict) -> tuple[int, str, dict]:
        items = self.store.history()
        return 200, "application/json", {"items": items}

    def _subs(self, q: dict) -> tuple[int, str, dict]:
        subs = self.store.subs()
        return 200, "application/json", {"subscriptions": subs}

    def _settings(self, q: dict) -> tuple[int, str, dict]:
        settings = self.store.get_settings()
        return 200, "application/json", settings

    def _langs(self, q: dict) -> tuple[int, str, dict]:
        langs_list = [
            {"code": "en", "name": "English", "native": "English"},
            {"code": "de", "name": "German", "native": "Deutsch"},
            {"code": "fr", "name": "French", "native": "Français"},
            {"code": "es", "name": "Spanish", "native": "Español"},
            {"code": "it", "name": "Italian", "native": "Italiano"},
            {"code": "pt", "name": "Portuguese", "native": "Português"},
            {"code": "ru", "name": "Russian", "native": "Русский"},
            {"code": "ja", "name": "Japanese", "native": "日本語"},
            {"code": "ko", "name": "Korean", "native": "한국어"},
            {"code": "zh", "name": "Chinese", "native": "中文"},
            {"code": "ar", "name": "Arabic", "native": "العربية"},
            {"code": "hi", "name": "Hindi", "native": "हिन्दी"},
            {"code": "tr", "name": "Turkish", "native": "Türkçe"},
            {"code": "pl", "name": "Polish", "native": "Polski"},
            {"code": "nl", "name": "Dutch", "native": "Nederlands"},
            {"code": "vi", "name": "Vietnamese", "native": "Tiếng Việt"},
            {"code": "th", "name": "Thai", "native": "ไทย"},
            {"code": "id", "name": "Indonesian", "native": "Bahasa Indonesia"},
            {"code": "km", "name": "Khmer", "native": "ខ្មែរ"},
            {"code": "he", "name": "Hebrew", "native": "עברית"},
            {"code": "fa", "name": "Persian", "native": "فارسی"},
            {"code": "ur", "name": "Urdu", "native": "اردو"},
        ]
        return 200, "application/json", {"languages": langs_list}

    def _sources(self, q: dict) -> tuple[int, str, dict]:
        sources_list = self.sources.list_sources()
        health = getattr(self.sources, "_health", {})
        for s in sources_list:
            s["health"] = health.get(s["name"], {"ok": None, "latency": None, "error": None})
        return 200, "application/json", {"sources": sources_list}

    def _recs(self, q: dict) -> tuple[int, str, dict]:
        n = int(q.get("n", ["24"])[0])
        kind = q.get("kind", [""])[0]
        langs = tuple(q.get("lang", []))
        profile = self.rec.load_profile(self.store.dir)
        candidates = self.sources.home_seed(langs=langs)
        if kind:
            candidates = [c for c in candidates if c.get("kind") == kind]
        now = time.time()
        results = self.rec.recommend(profile, candidates, n=n, langs=langs, now=now, nn=self.ranker)
        items = []
        for r in results:
            item = next((c for c in candidates if c["id"] == r["id"]), None)
            if item:
                item = dict(item)
                item["score"] = r["score"]
                item["why"] = r["why"]
                items.append(item)
        return 200, "application/json", {"items": items}

    def _taste_status(self, q: dict) -> tuple[int, str, dict]:
        profile = self.rec.load_profile(self.store.dir)
        term_weights = profile.get("term_weights", {})
        top_terms = sorted(term_weights.items(), key=lambda x: x[1], reverse=True)[:20]
        return 200, "application/json", {
            "top_interests": [{"term": t, "weight": w} for t, w in top_terms],
            "preferred_langs": profile.get("preferred_langs", []),
            "preferred_duration_band": profile.get("preferred_duration_band"),
            "excluded_channels": profile.get("excluded_channels", []),
            "excluded_sources": profile.get("excluded_sources", []),
            "events_count": profile.get("events_count", 0),
            "learning": profile.get("learning", True),
        }

    def _nn_status(self, q: dict) -> tuple[int, str, dict]:
        if hasattr(self.ranker, "status"):
            return 200, "application/json", self.ranker.status()
        return 200, "application/json", {"samples": 0, "blend": 0.0, "version": 1}


def handle_get(app, path: str, query: str) -> tuple[int, str, Any]:
    handler = GetHandler(app.store, app.sources, app.rec, app.ranker, app.media, app.vlc)
    return handler.handle_get(path, query)


if __name__ == "__main__":
    import sys
    print("mgd_tube_get.py - use via handle_get(app, path, query)", file=sys.stderr)
    sys.exit(1)