"""Universal sources for EntityTube (stdlib only)."""
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


from mgd_tube_media import (
    PublicHTTPHandler, PublicHTTPRedirectHandler, PublicHTTPSHandler, is_public_http_url,
)

def parse_m3u(text: str) -> list[dict[str, str]]:
    """Parse M3U playlist text into list of channel dicts."""
    channels = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#EXTINF:"):
            extinf = line[8:]
            # Split by comma: everything before last comma is duration+attrs, last part is name
            parts = extinf.split(",")
            name = parts[-1].strip() if parts else ""
            # Parse duration and attributes from the first part(s)
            attr_text = ",".join(parts[:-1]) if len(parts) > 1 else parts[0]
            attrs = {}
            # Extract key="value" pairs
            import re
            for match in re.finditer(r'([\w-]+)="([^"]*)"', attr_text):
                attrs[match.group(1).lower()] = match.group(2)
            i += 1
            while i < len(lines) and lines[i].startswith("#"):
                i += 1
            if i < len(lines):
                url = lines[i].strip()
                if url:
                    channels.append({
                        "name": attrs.get("tvg-name", name) or name,
                        "logo": attrs.get("tvg-logo", ""),
                        "lang": attrs.get("tvg-language", ""),
                        "group": attrs.get("group-title", ""),
                        "url": url,
                    })
        i += 1
    return channels


# home-page search terms per UI language: music, technology, science, gaming, news, documentary
HOME_TERMS = {
    "en": ["music", "technology", "science", "gaming", "news", "documentary"],
    "de": ["Musik", "Technik", "Wissenschaft", "Gaming deutsch", "Nachrichten", "Dokumentation"],
    "fr": ["musique", "technologie", "science", "jeux vidéo", "actualités", "documentaire"],
    "es": ["música", "tecnología", "ciencia", "videojuegos", "noticias", "documental"],
    "it": ["musica", "tecnologia", "scienza", "videogiochi", "notizie", "documentario"],
    "pt": ["música", "tecnologia", "ciência", "jogos", "notícias", "documentário"],
    "nl": ["muziek", "technologie", "wetenschap", "gaming", "nieuws", "documentaire"],
    "pl": ["muzyka", "technologia", "nauka", "gry", "wiadomości", "dokument"],
    "ru": ["музыка", "технологии", "наука", "игры", "новости", "документальный фильм"],
    "uk": ["музика", "технології", "наука", "ігри", "новини", "документальний фільм"],
    "tr": ["müzik", "teknoloji", "bilim", "oyun", "haberler", "belgesel"],
    "ar": ["موسيقى", "تكنولوجيا", "علوم", "ألعاب", "أخبار", "وثائقي"],
    "he": ["מוזיקה", "טכנולוגיה", "מדע", "משחקים", "חדשות", "דוקומנטרי"],
    "fa": ["موسیقی", "فناوری", "علم", "بازی", "اخبار", "مستند"],
    "hi": ["संगीत", "तकनीक", "विज्ञान", "गेमिंग", "समाचार", "वृत्तचित्र"],
    "ja": ["音楽", "テクノロジー", "科学", "ゲーム", "ニュース", "ドキュメンタリー"],
    "ko": ["음악", "기술", "과학", "게임", "뉴스", "다큐멘터리"],
    "zh": ["音乐", "科技", "科学", "游戏", "新闻", "纪录片"],
}


class Sources:
    def __init__(
        self,
        dir: str | Path,
        ytdlp: str = "yt-dlp",
        http_get: Any = None,
        run: Any = None,
        settings: Any = None,
    ):
        self.dir = Path(dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ytdlp = ytdlp
        self._http_get = http_get
        self._run = run
        self._settings = settings
        self._health: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._iptv_cache: dict[str, Any] = {"ts": 0, "channels": [], "streams": {}}
        self._lang_map = self._build_lang_map()
        self._sources_file = self.dir / "sources.json"
        self._load_sources()

    def _build_lang_map(self) -> dict[str, str]:
        return {
            "en": "eng", "de": "deu", "fr": "fra", "es": "spa", "it": "ita",
            "pt": "por", "ru": "rus", "ja": "jpn", "ko": "kor", "zh": "zho",
            "ar": "ara", "hi": "hin", "tr": "tur", "pl": "pol", "nl": "nld",
            "vi": "vie", "th": "tha", "id": "ind", "km": "khm", "he": "heb",
            "fa": "fas", "ur": "urd", "bn": "ben", "ta": "tam", "te": "tel",
            "mr": "mar", "gu": "guj", "pa": "pan", "kn": "kan", "ml": "mal",
            "sv": "swe", "da": "dan", "no": "nor", "fi": "fin", "cs": "ces",
            "hu": "hun", "ro": "ron", "bg": "bul", "hr": "hrv", "sk": "slk",
            "sl": "slv", "et": "est", "lv": "lav", "lt": "lit", "el": "ell",
            "uk": "ukr", "be": "bel", "ka": "kat", "hy": "hye", "az": "aze",
            "kk": "kaz", "ky": "kir", "uz": "uzb", "tk": "tuk", "mn": "mon",
        }

    def _load_sources(self) -> None:
        if self._sources_file.exists():
            try:
                with self._sources_file.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                self._user_sources = data.get("sources", [])
            except Exception:
                self._user_sources = []
        else:
            self._user_sources = []

    def _save_sources(self) -> None:
        tmp = self._sources_file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump({"sources": self._user_sources}, f, separators=(",", ":"))
        tmp.replace(self._sources_file)

    def list_sources(self) -> list[dict[str, Any]]:
        return [dict(s) for s in self._user_sources]

    def add_source(self, type: str, name: str, url: str) -> dict[str, Any]:
        src = {"type": type, "name": name, "url": url, "enabled": True}
        self._user_sources.append(src)
        self._save_sources()
        return src

    def remove_source(self, name: str) -> bool:
        for i, s in enumerate(self._user_sources):
            if s["name"] == name:
                self._user_sources.pop(i)
                self._save_sources()
                return True
        return False

    def set_enabled(self, name: str, enabled: bool) -> bool:
        for s in self._user_sources:
            if s["name"] == name:
                s["enabled"] = enabled
                self._save_sources()
                return True
        return False

    def settings(self) -> dict[str, Any]:
        if self._settings:
            return self._settings()
        return {}

    def http_get_public(self, url: str, timeout: float = 10.0) -> bytes:
        return self.http_get(url, timeout=timeout, public_only=True)

    def http_get(
        self, url: str, timeout: float = 10.0, proxy: str | None = None,
        *, public_only: bool = False,
    ) -> bytes:
        parsed = urllib.parse.urlparse(url)
        if parsed.hostname and parsed.hostname.endswith(".onion"):
            s = self.settings()
            if not s.get("onion_enabled"):
                raise PermissionError("Onion access disabled")
            proxy = "socks5h://127.0.0.1:9050"
        if public_only and not is_public_http_url(url):
            raise PermissionError("thumbnail requires a public HTTP URL")
        if self._http_get:
            return self._http_get(url, timeout, proxy)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        if public_only:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), PublicHTTPRedirectHandler(),
                PublicHTTPHandler(), PublicHTTPSHandler(),
            )
        elif proxy:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        else:
            opener = urllib.request.build_opener()
        with opener.open(req, timeout=timeout) as resp:
            return resp.read()

    def run(self, args: list[str], timeout: float = 30.0) -> str:
        if self._run:
            return self._run(args, timeout)
        env = os.environ.copy()
        if self.settings().get("onion_enabled"):
            env["http_proxy"] = "socks5h://127.0.0.1:9050"
            env["https_proxy"] = "socks5h://127.0.0.1:9050"
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed: {args} -> {proc.stderr}")
        return proc.stdout

    def _record_health(self, name: str, ok: bool, latency: float, error: str | None = None) -> None:
        with self._lock:
            self._health[name] = {
                "ok": ok,
                "latency": latency,
                "last_check": time.time(),
                "error": error,
            }

    def _search_youtube(self, q: str, timeout: float) -> list[dict]:
        try:
            out = self.run([self.ytdlp, "--flat-playlist", "-J", f"ytsearch20:{q}"], timeout)
            data = json.loads(out)
            items = []
            for e in data.get("entries", []):
                if e.get("id"):
                    items.append({
                        "id": e["id"],
                        "source": "youtube",
                        "title": e.get("title", ""),
                        "channel": e.get("uploader", ""),
                        "duration": e.get("duration", 0),
                        "thumb": f"https://i.ytimg.com/vi/{e['id']}/mqdefault.jpg",
                        "lang": "",
                        "tags": [],
                        "kind": "video",
                        "url": f"https://youtube.com/watch?v={e['id']}",
                    })
            return items
        except Exception as e:
            raise RuntimeError(f"youtube search failed: {e}")

    def _search_bilibili(self, q: str, timeout: float) -> list[dict]:
        try:
            out = self.run([self.ytdlp, "--flat-playlist", "-J", f"bilisearch8:{q}"], timeout)
            data = json.loads(out)
            items = []
            for e in data.get("entries", []):
                if e.get("id"):
                    items.append({
                        "id": f"bilibili:{e['id']}",
                        "source": "bilibili",
                        "title": e.get("title", ""),
                        "channel": e.get("uploader", ""),
                        "duration": e.get("duration", 0),
                        "thumb": e.get("thumbnail", ""),
                        "lang": "zh",
                        "tags": [],
                        "kind": "video",
                        "url": f"https://www.bilibili.com/video/{e['id']}",
                    })
            return items
        except Exception as e:
            raise RuntimeError(f"bilibili search failed: {e}")

    def _search_niconico(self, q: str, timeout: float) -> list[dict]:
        try:
            out = self.run([self.ytdlp, "--flat-playlist", "-J", f"nicosearch8:{q}"], timeout)
            data = json.loads(out)
            items = []
            for e in data.get("entries", []):
                if e.get("id"):
                    items.append({
                        "id": f"niconico:{e['id']}",
                        "source": "niconico",
                        "title": e.get("title", ""),
                        "channel": e.get("uploader", ""),
                        "duration": e.get("duration", 0),
                        "thumb": e.get("thumbnail", ""),
                        "lang": "ja",
                        "tags": [],
                        "kind": "video",
                        "url": f"https://www.nicovideo.jp/watch/{e['id']}",
                    })
            return items
        except Exception as e:
            raise RuntimeError(f"niconico search failed: {e}")

    def _search_dailymotion(self, q: str, timeout: float) -> list[dict]:
        try:
            url = f"https://api.dailymotion.com/videos?search={urllib.parse.quote(q)}&limit=8&fields=id,title,owner,created_time,duration,thumbnail_url"
            data = json.loads(self.http_get(url, timeout).decode())
            items = []
            for e in data.get("list", []):
                items.append({
                    "id": f"dailymotion:{e['id']}",
                    "source": "dailymotion",
                    "title": e.get("title", ""),
                    "channel": e.get("owner", ""),
                    "duration": e.get("duration", 0),
                    "thumb": e.get("thumbnail_url", ""),
                    "lang": "",
                    "tags": [],
                    "kind": "video",
                    "url": f"https://www.dailymotion.com/video/{e['id']}",
                })
            return items
        except Exception as e:
            raise RuntimeError(f"dailymotion search failed: {e}")

    def _search_peertube(self, q: str, timeout: float) -> list[dict]:
        try:
            url = f"https://sepiasearch.org/api/v1/search/videos?search={urllib.parse.quote(q)}&count=8"
            data = json.loads(self.http_get(url, timeout).decode())
            items = []
            for e in data.get("data", []):
                vid = e.get("uuid", "")
                if vid:
                    items.append({
                        "id": f"peertube:{vid}",
                        "source": "peertube",
                        "title": e.get("name", ""),
                        "channel": e.get("channel", {}).get("displayName", ""),
                        "duration": e.get("duration", 0),
                        "thumb": e.get("thumbnailUrl", ""),
                        "lang": e.get("language", ""),
                        "tags": e.get("tags", []),
                        "kind": "video",
                        "url": e.get("url", ""),
                    })
            return items
        except Exception as e:
            raise RuntimeError(f"peertube search failed: {e}")

    def _search_archive(self, q: str, timeout: float) -> list[dict]:
        try:
            url = f"https://archive.org/advancedsearch.php?q={urllib.parse.quote(q)}&fl[]=identifier,title,creator,mediatype,description&rows=8&output=json&mediatype=movies"
            data = json.loads(self.http_get(url, timeout).decode())
            items = []
            for doc in data.get("response", {}).get("docs", []):
                ident = doc.get("identifier", "")
                if ident:
                    items.append({
                        "id": f"archive:{ident}",
                        "source": "archive",
                        "title": doc.get("title", ""),
                        "channel": doc.get("creator", [""])[0] if isinstance(doc.get("creator"), list) else doc.get("creator", ""),
                        "duration": 0,
                        "thumb": f"https://archive.org/services/img/{ident}",
                        "lang": "",
                        "tags": [],
                        "kind": "film",
                        "url": f"https://archive.org/details/{ident}",
                    })
            return items
        except Exception as e:
            raise RuntimeError(f"archive search failed: {e}")

    def _search_templates(self, q: str, timeout: float) -> list[dict]:
        items = []
        for src in self._user_sources:
            if not src.get("enabled") or src.get("type") != "template":
                continue
            try:
                url = src["url"].replace("{q}", urllib.parse.quote(q))
                html = self.http_get(url, timeout).decode()
                links = re.findall(r'href=["\']([^"\']+)["\']', html)
                for link in links[:8]:
                    if link.startswith("http"):
                        items.append({
                            "id": f"template:{src['name']}:{hash(link) & 0xffffffff}",
                            "source": f"template:{src['name']}",
                            "title": link,
                            "channel": src["name"],
                            "duration": 0,
                            "thumb": "",
                            "lang": "",
                            "tags": [],
                            "kind": "video",
                            "url": link,
                        })
            except Exception:
                pass
        return items

    def _search_tv(self, q: str, timeout: float) -> list[dict]:
        items = []
        for src in self._user_sources:
            if not src.get("enabled") or src.get("type") != "site":
                continue
            try:
                out = self.run([self.ytdlp, "--flat-playlist", "-J", src["url"]], timeout)
                data = json.loads(out)
                for e in data.get("entries", [])[:8]:
                    if e.get("id"):
                        items.append({
                            "id": f"{src['name']}:{e['id']}",
                            "source": src["name"],
                            "title": e.get("title", ""),
                            "channel": e.get("uploader", ""),
                            "duration": e.get("duration", 0),
                            "thumb": e.get("thumbnail", ""),
                            "lang": "",
                            "tags": [],
                            "kind": "tv",
                            "url": e.get("webpage_url", ""),
                        })
            except Exception:
                pass
        return items

    def search_all(
        self,
        q: str,
        langs: tuple[str, ...] = (),
        timeout: float = 4.0,
        only: list[str] | None = None,
    ) -> list[dict]:
        connectors = [
            ("youtube", self._search_youtube),
            ("bilibili", self._search_bilibili),
            ("niconico", self._search_niconico),
            ("dailymotion", self._search_dailymotion),
            ("peertube", self._search_peertube),
            ("archive", self._search_archive),
            ("templates", self._search_templates),
            ("tv", self._search_tv),
        ]
        if only:
            connectors = [(n, f) for n, f in connectors if n in only]

        results: list[dict] = []
        seen_urls = set()
        seen_titles = set()

        with ThreadPoolExecutor(max_workers=len(connectors)) as ex:
            futures = {ex.submit(f, q, timeout): n for n, f in connectors}
            for fut in as_completed(futures):
                name = futures[fut]
                start = time.time()
                try:
                    items = fut.result(timeout=timeout)
                    latency = time.time() - start
                    self._record_health(name, True, latency)
                    for item in items:
                        if langs and item.get("lang") and item["lang"] not in langs:
                            continue
                        url = item.get("url", "")
                        title = item.get("title", "").lower()
                        if url in seen_urls or title in seen_titles:
                            continue
                        seen_urls.add(url)
                        seen_titles.add(title)
                        results.append(item)
                except Exception as e:
                    latency = time.time() - start
                    self._record_health(name, False, latency, str(e))
        return results

    def home_seed(self, langs: tuple[str, ...] = ()) -> list[dict]:
        queries = HOME_TERMS.get(langs[0] if langs else "en") or HOME_TERMS["en"]
        all_items = []
        for q in queries:
            all_items.extend(self.search_all(q, langs, timeout=3.0))
        return all_items[:48]

    def _fetch_iptv(self) -> tuple[list[dict], dict[str, dict]]:
        now = time.time()
        if now - self._iptv_cache["ts"] < 86400 and self._iptv_cache["channels"]:
            return self._iptv_cache["channels"], self._iptv_cache["streams"]
        try:
            ch_data = json.loads(self.http_get("https://iptv-org.github.io/api/channels.json", 30).decode())
            st_data = json.loads(self.http_get("https://iptv-org.github.io/api/streams.json", 30).decode())
        except Exception:
            return self._iptv_cache["channels"], self._iptv_cache["streams"]
        streams_by_ch = defaultdict(list)
        for s in st_data:
            if not s.get("is_nsfw") and not s.get("closed"):
                streams_by_ch[s["channel"]].append(s)
        channels = []
        for c in ch_data:
            if c.get("is_nsfw") or c.get("closed"):
                continue
            lang = c.get("languages", [""])[0] if c.get("languages") else ""
            lang3 = self._lang_map.get(lang, lang)
            for st in streams_by_ch.get(c["id"], []):
                channels.append({
                    "id": f"iptv:{c['id']}:{st['id']}",
                    "source": "iptv",
                    "title": c.get("name", ""),
                    "channel": c.get("name", ""),
                    "duration": 0,
                    "thumb": c.get("logo", ""),
                    "lang": lang,
                    "tags": c.get("categories", []),
                    "kind": "tv",
                    "url": st.get("url", ""),
                    "country": c.get("country", ""),
                    "category": c.get("categories", [""])[0] if c.get("categories") else "",
                })
        self._iptv_cache = {"ts": now, "channels": channels, "streams": streams_by_ch}
        return channels, streams_by_ch

    def iptv(
        self,
        lang: str | None = None,
        country: str | None = None,
        category: str | None = None,
        q: str | None = None,
    ) -> list[dict]:
        channels, _ = self._fetch_iptv()
        result = []
        for ch in channels:
            if lang and ch.get("lang") != lang:
                continue
            if country and ch.get("country") != country:
                continue
            if category and category not in ch.get("tags", []):
                continue
            if q and q.lower() not in ch.get("title", "").lower():
                continue
            result.append(ch)
        for src in self._user_sources:
            if not src.get("enabled") or src.get("type") != "m3u":
                continue
            try:
                text = self.http_get(src["url"], 10).decode()
                for ch in parse_m3u(text):
                    if lang and ch.get("lang") != lang:
                        continue
                    result.append({
                        "id": f"m3u:{src['name']}:{hash(ch['url']) & 0xffffffff}",
                        "source": f"m3u:{src['name']}",
                        "title": ch["name"],
                        "channel": ch["name"],
                        "duration": 0,
                        "thumb": ch["logo"],
                        "lang": ch["lang"],
                        "tags": [ch["group"]] if ch["group"] else [],
                        "kind": "tv",
                        "url": ch["url"],
                    })
            except Exception:
                pass
        return result

    def item_for_url(self, url: str) -> dict | None:
        try:
            out = self.run([self.ytdlp, "-J", "--no-playlist", url], 30)
            data = json.loads(out)
            return {
                "id": f"{data.get('extractor_key', 'generic').lower()}:{data.get('id', '')}",
                "source": data.get("extractor_key", "generic").lower(),
                "title": data.get("title", ""),
                "channel": data.get("uploader", ""),
                "duration": data.get("duration", 0),
                "thumb": data.get("thumbnail", ""),
                "lang": data.get("language", ""),
                "tags": data.get("tags", []),
                "kind": "video" if not data.get("is_live") else "live",
                "url": data.get("webpage_url", url),
            }
        except Exception:
            pass
        try:
            html = self.http_get(url, 15).decode()
            og_video = re.search(r'property="og:video" content="([^"]+)"', html)
            og_title = re.search(r'property="og:title" content="([^"]+)"', html)
            if og_video:
                src = urllib.parse.urlparse(og_video.group(1)).hostname or "scraped"
                return {
                    "id": f"{src}:{hash(og_video.group(1)) & 0xffffffff}",
                    "source": src,
                    "title": og_title.group(1) if og_title else url,
                    "channel": "",
                    "duration": 0,
                    "thumb": "",
                    "lang": "",
                    "tags": [],
                    "kind": "video",
                    "url": og_video.group(1),
                }
            m3u8 = re.search(r'(https?://[^"\']+\.m3u8[^"\']*)', html)
            mp4 = re.search(r'(https?://[^"\']+\.mp4[^"\']*)', html)
            if m3u8:
                src = urllib.parse.urlparse(m3u8.group(1)).hostname or "scraped"
                return {
                    "id": f"{src}:{hash(m3u8.group(1)) & 0xffffffff}",
                    "source": src,
                    "title": og_title.group(1) if og_title else url,
                    "channel": "",
                    "duration": 0,
                    "thumb": "",
                    "lang": "",
                    "tags": [],
                    "kind": "live" if m3u8 else "video",
                    "url": m3u8.group(1),
                }
            if mp4:
                src = urllib.parse.urlparse(mp4.group(1)).hostname or "scraped"
                return {
                    "id": f"{src}:{hash(mp4.group(1)) & 0xffffffff}",
                    "source": src,
                    "title": og_title.group(1) if og_title else url,
                    "channel": "",
                    "duration": 0,
                    "thumb": "",
                    "lang": "",
                    "tags": [],
                    "kind": "video",
                    "url": mp4.group(1),
                }
        except Exception:
            pass
        return None

    def plan(self, item: dict) -> list[dict[str, str]]:
        url = item.get("url", "")
        kind = item.get("kind", "")
        source = item.get("source", "")
        engines = []

        is_hls = ".m3u8" in url or "m3u8" in url
        is_tv = kind in ("tv", "live")

        engines.append({"engine": "vlc", "url": url})

        if not is_hls and not is_tv:
            engines.append({"engine": "stream", "url": url})

        if is_hls or is_tv:
            engines.append({"engine": "transcode", "url": url})

        embed_sources = {"youtube", "dailymotion", "peertube"}
        if any(s in source for s in embed_sources):
            if "youtube" in source:
                vid = item.get("id", "").split(":")[-1]
                if len(vid) == 11:
                    engines.append({"engine": "embed", "url": f"https://www.youtube-nocookie.com/embed/{vid}"})
            elif "dailymotion" in source:
                vid = item.get("id", "").split(":")[-1]
                engines.append({"engine": "embed", "url": f"https://www.dailymotion.com/embed/video/{vid}"})
            elif "peertube" in source:
                engines.append({"engine": "embed", "url": url})

        return engines

    def health(self) -> dict[str, dict]:
        with self._lock:
            return dict(self._health)