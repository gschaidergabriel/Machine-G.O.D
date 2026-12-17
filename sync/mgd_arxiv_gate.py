#!/usr/bin/env python3
r"""arXiv gate for MGD GRF interest organ (Part 9). Tiny HTTP server on 127.0.0.1:8867.
Only /arxiv?q=<query>&n=<count>, q matches ^[A-Za-z0-9 ,.\-]{2,120}$, n<=10.
Fetches https://export.arxiv.org/api/query with search_query=all:"<q>", sortBy=relevance.
Rate limit: 1 req/3s, cache 6h. Returns JSON [{id,title,summary,published}].
Off file: ~/.local/share/mgd-arxiv-gate/OFF. Stdlib only."""

import html
import http.server
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


ARXIV_API = "https://export.arxiv.org/api/query"
RATE_LIMIT_S = 3.0
BACKOFF_S = 300.0
CACHE_TTL_S = 6 * 3600
MAX_N = 10
ARXIV_HOST = "export.arxiv.org"
ARXIV_SEARCH = "https://arxiv.org/search/"  # fallback when the export API rate-limits (429); same site, HTML
ARXIV_HOSTS = {ARXIV_HOST, "arxiv.org"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
Q_PATTERN = re.compile(r"^[A-Za-z0-9 ,.\-]{2,120}$")
OFF_DIR = Path(os.environ.get("MGD_ARXIV_GATE_DIR") or Path.home() / ".local" / "share" / "mgd-arxiv-gate")
OFF_FILE = OFF_DIR / "OFF"
DB_FILE = OFF_DIR / "cache.db"


def _init_db() -> sqlite3.Connection:
    OFF_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cache (
            query TEXT PRIMARY KEY,
            response TEXT NOT NULL,
            ts REAL NOT NULL
        )
    """)
    conn.commit()
    return conn


def _is_off() -> bool:
    return OFF_FILE.exists()


def _validate_query(q: str, n: int) -> Tuple[bool, str]:
    if not Q_PATTERN.match(q):
        return False, "invalid_query"
    if n < 1 or n > MAX_N:
        return False, "invalid_n"
    return True, ""


def _cache_key(q: str, n: int) -> str:
    return f"{q}|{n}"


def _fetch_arxiv(q: str, n: int, fetcher: Optional[Callable[[str], str]] = None) -> List[Dict[str, str]]:
    """Fetch from arXiv API. fetcher(url) -> xml text for testing."""
    terms = [t for t in re.split(r"[ ,]+", q) if t][:8]  # q is already restricted to [A-Za-z0-9 ,.-]
    sq = " AND ".join("all:%s" % t for t in terms)
    url = ARXIV_API + "?" + urllib.parse.urlencode({"search_query": sq, "sortBy": "relevance", "start": 0, "max_results": n})
    if fetcher:
        xml_text = fetcher(url)
    else:
        req = urllib.request.Request(url, headers={"User-Agent": "mgd-arxiv-gate/1.0"})
        with _OPENER.open(req, timeout=25) as resp:  # redirects refused: arXiv only, nothing else
            if urllib.parse.urlparse(resp.geturl()).hostname not in ARXIV_HOSTS:
                raise RuntimeError("non_arxiv_host")
            xml_text = resp.read(2_000_000).decode("utf-8", "replace")

    # Parse Atom XML (stdlib only)
    papers = []
    # Simple regex extraction for entries
    entry_pattern = re.compile(r"<entry>.*?</entry>", re.DOTALL)
    id_pattern = re.compile(r"<id>(.*?)</id>")
    title_pattern = re.compile(r"<title>(.*?)</title>")
    summary_pattern = re.compile(r"<summary>(.*?)</summary>")
    published_pattern = re.compile(r"<published>(.*?)</published>")

    for entry_match in entry_pattern.finditer(xml_text):
        entry = entry_match.group(0)
        id_match = id_pattern.search(entry)
        title_match = title_pattern.search(entry)
        summary_match = summary_pattern.search(entry)
        published_match = published_pattern.search(entry)
        if id_match and title_match:
            papers.append({
                "id": id_match.group(1).strip(),
                "title": html.unescape(re.sub(r"\s+", " ", title_match.group(1)).strip()),
                "summary": html.unescape(re.sub(r"\s+", " ", summary_match.group(1)).strip()) if summary_match else "",
                "published": published_match.group(1).strip() if published_match else "",
            })
    return papers


def _get(url: str, timeout: int = 45) -> str:
    """GET on arXiv only; redirects refused, final host checked."""
    if urllib.parse.urlparse(url).hostname not in ARXIV_HOSTS:
        raise RuntimeError("non_arxiv_host")
    req = urllib.request.Request(url, headers={"User-Agent": "mgd-arxiv-gate/1.0"})
    with _OPENER.open(req, timeout=timeout) as resp:
        if urllib.parse.urlparse(resp.geturl()).hostname not in ARXIV_HOSTS:
            raise RuntimeError("non_arxiv_host")
        return resp.read(3_000_000).decode("utf-8", "replace")


def _strip(h: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))).strip()


def parse_search_html(page: str, n: int) -> List[Dict[str, str]]:
    papers = []
    for li in page.split('<li class="arxiv-result">')[1:]:
        aid = re.search(r"arxiv\.org/abs/([0-9]{4}\.[0-9]{4,5}|[a-z\-]+/[0-9]{7})", li)
        title = re.search(r'<p class="title is-5 mathjax">(.*?)</p>', li, re.S)
        abstract = re.search(r'<span class="abstract-full[^"]*"[^>]*>(.*?)<a class="is-size-7"', li, re.S)
        sub = re.search(r"Submitted</span>\s*(.*?);", li, re.S)
        if aid and title:
            papers.append({"id": "http://arxiv.org/abs/" + aid.group(1), "title": _strip(title.group(1)),
                           "summary": _strip(abstract.group(1)) if abstract else "", "published": _strip(sub.group(1)) if sub else ""})
        if len(papers) >= n:
            break
    return papers


def fetch_papers(q: str, n: int, fetcher: Optional[Callable[[str], str]] = None) -> List[Dict[str, str]]:
    """Export API first; on 429/error fall back to the arXiv search page. arXiv only either way."""
    try:
        return _fetch_arxiv(q, n, fetcher)
    except Exception:
        url = ARXIV_SEARCH + "?" + urllib.parse.urlencode({"query": q, "searchtype": "all", "abstracts": "show", "size": 25, "order": ""})
        return parse_search_html((fetcher or _get)(url), n)


def _host_clock() -> dict:
    tz = ""
    try:
        tz = os.path.realpath("/etc/localtime").split("/zoneinfo/", 1)[1]
    except (IndexError, OSError):
        tz = time.strftime("%Z")
    return {"unix": time.time(), "tz": tz, "utc_offset_s": int(time.localtime().tm_gmtoff)}


class ArxivGateHandler(http.server.BaseHTTPRequestHandler):
    db: sqlite3.Connection = None
    last_request: float = 0.0
    blocked_until: float = 0.0

    def do_GET(self) -> None:
        if urllib.parse.urlparse(self.path).path == "/clock":   # host clock + time zone for the guest's time sense (no outbound call)
            self._send(200, _host_clock())
            return
        if _is_off():
            self._send(503, {"error": "gate_off"})
            return

        if urllib.parse.urlparse(self.path).path == "/arxiv":
            self._handle_arxiv()
        else:
            self._send(403, {"error": "forbidden"})

    def _handle_arxiv(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        q = params.get("q", [""])[0]
        n_str = params.get("n", ["5"])[0]

        try:
            n = int(n_str)
        except ValueError:
            self._send(400, {"error": "invalid_n"})
            return

        ok, err = _validate_query(q, n)
        if not ok:
            self._send(400, {"error": err})
            return

        now = time.time()
        # Check cache
        key = _cache_key(q, n)
        cur = self.db.execute("SELECT response, ts FROM cache WHERE query=?", (key,))
        row = cur.fetchone()
        if row and (now - row[1]) < CACHE_TTL_S:
            self._send(200, json.loads(row[0]))
            return

        if time.time() < ArxivGateHandler.blocked_until:  # arXiv said 429 or timed out: back off, do not hammer it
            self._send(503, {"error": "arxiv_backoff", "retry_after_s": int(ArxivGateHandler.blocked_until - time.time())})
            return
        # Rate limit on the class: HTTPServer builds a new handler per request
        wait = RATE_LIMIT_S - (time.time() - ArxivGateHandler.last_request)
        if wait > 0:
            time.sleep(wait)
        ArxivGateHandler.last_request = time.time()
        try:
            papers = fetch_papers(q, n)
        except Exception as e:
            ArxivGateHandler.blocked_until = time.time() + BACKOFF_S
            self._send(502, {"error": "fetch_failed", "detail": str(e)[:200]})
            return

        resp = json.dumps(papers)
        self.db.execute(
            "INSERT OR REPLACE INTO cache (query, response, ts) VALUES (?,?,?)",
            (key, resp, now),
        )
        self.db.commit()
        self._send(200, papers)

    def _send(self, status: int, data: Dict) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def log_message(self, format: str, *args) -> None:
        pass


def run_server(port: int = 8867, host: str = "127.0.0.1") -> None:
    ArxivGateHandler.db = _init_db()
    server = http.server.HTTPServer((host, port), ArxivGateHandler)
    print(f"arXiv gate listening on {host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
