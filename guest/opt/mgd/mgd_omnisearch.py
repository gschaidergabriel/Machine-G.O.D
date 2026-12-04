"""OmniSearch: Google-like meta search for Machine God GUI."""
import os
import re
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional


def _strip_tracking_params(url: str) -> str:
    """Remove utm_* and fbclid query parameters."""
    parsed = urllib.parse.urlparse(url)
    query_params = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    filtered = [(k, v) for k, v in query_params if not (k.startswith("utm_") or k == "fbclid")]
    new_query = urllib.parse.urlencode(filtered)
    return urllib.parse.urlunparse(parsed._replace(query=new_query))


def _fetch_ddg(query: str, timeout: float) -> list[dict]:
    """Fetch results from DuckDuckGo HTML endpoint."""
    url = "https://html.duckduckgo.com/html/"
    data = urllib.parse.urlencode({"q": query}).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("User-Agent", "Mozilla/5.0 (compatible; OmniSearch)")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(f"ddg fetch failed: {e}")

    results = []
    for m in re.finditer(r'class="result__snippet".*?>(.*?)</a>', html, re.DOTALL):
        snippet = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        results.append({"title": "", "url": "", "snippet": snippet})
    for i, m in enumerate(re.finditer(r'class="result__url".*?>(.*?)</a>', html, re.DOTALL)):
        if i < len(results):
            results[i]["url"] = _strip_tracking_params(m.group(1).strip())
    for i, m in enumerate(re.finditer(r'class="result__title".*?>(.*?)</a>', html, re.DOTALL)):
        if i < len(results):
            results[i]["title"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    return results[:10]


def _fetch_yahoo(query: str, timeout: float) -> list[dict]:
    """Fetch results from Yahoo search."""
    url = f"https://search.yahoo.com/search?p={urllib.parse.quote(query)}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0 (compatible; OmniSearch)")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(f"yahoo fetch failed: {e}")

    results = []
    for m in re.finditer(r'<h3 class="title".*?<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', html, re.DOTALL):
        link = _strip_tracking_params(m.group(1))
        title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        results.append({"title": title, "url": link, "snippet": ""})
    for i, m in enumerate(re.finditer(r'class="compText.*?>(.*?)</div>', html, re.DOTALL)):
        if i < len(results):
            results[i]["snippet"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    return results[:10]


def _fetch_brave(query: str, timeout: float) -> list[dict]:
    """Fetch results from Brave Search (requires API key, placeholder)."""
    raise RuntimeError("brave: API key required")


def _fetch_ahmia(query: str, timeout: float) -> list[dict]:
    """Fetch results from Ahmia (darknet index)."""
    url = f"https://ahmia.fi/search/?q={urllib.parse.quote(query)}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0 (compatible; OmniSearch)")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        raise RuntimeError(f"ahmia fetch failed: {e}")

    results = []
    for m in re.finditer(r'<li class="result">.*?<cite>(.*?)</cite>.*?<p>(.*?)</p>', html, re.DOTALL):
        link = _strip_tracking_params(m.group(1).strip())
        snippet = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        results.append({"title": "", "url": link, "snippet": snippet})
    return results[:10]


def _fetch_google(query: str, timeout: float) -> list[dict]:
    """Fetch results from Google Custom Search (requires API key + CX)."""
    api_key = os.environ.get("GOOGLE_CSE_KEY")
    cx = os.environ.get("GOOGLE_CSE_CX")
    if not api_key or not cx:
        raise RuntimeError("key missing")
    url = f"https://www.googleapis.com/customsearch/v1?key={api_key}&cx={cx}&q={urllib.parse.quote(query)}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            import json
            data = json.load(resp)
    except Exception as e:
        raise RuntimeError(f"google fetch failed: {e}")

    results = []
    for item in data.get("items", [])[:10]:
        results.append({
            "title": item.get("title", ""),
            "url": _strip_tracking_params(item.get("link", "")),
            "snippet": item.get("snippet", "")
        })
    return results


DEFAULT_FETCHERS = {
    "ddg": _fetch_ddg,
    "yahoo": _fetch_yahoo,
    "brave": _fetch_brave,
    "ahmia": _fetch_ahmia,
    "google": _fetch_google,
}


def search(
    query: str,
    engines: Optional[list[str]] = None,
    fetchers: Optional[dict[str, Callable]] = None,
    timeout: float = 6.0,
) -> dict:
    """
    Meta search across multiple engines.

    Args:
        query: Search query string.
        engines: List of engine names to use (default: all available).
        fetchers: Custom fetchers dict (engine_name -> callable(query, timeout?) -> list[dict]).
        timeout: Per-engine timeout in seconds.

    Returns:
        Dict with 'results' (list of merged results) and 'engines' (per-engine status).
    """
    fetchers = fetchers or DEFAULT_FETCHERS
    if engines is None:
        engines = list(fetchers.keys())

    engine_results: dict[str, list[dict]] = {}
    engine_status: dict[str, dict] = {}

    def run_fetcher(engine: str, fetcher: Callable, query: str, timeout: float) -> list[dict]:
        if fetcher is None:
            raise RuntimeError("key missing")
        try:
            return fetcher(query, timeout)
        except TypeError:
            return fetcher(query)

    executor = ThreadPoolExecutor(max_workers=len(engines))
    try:
        future_to_engine = {}
        for engine in engines:
            if engine not in fetchers:
                engine_results[engine] = []
                engine_status[engine] = {"ok": False, "n": 0, "error": "not configured"}
                continue
            fetcher = fetchers[engine]
            future = executor.submit(run_fetcher, engine, fetcher, query, timeout)
            future_to_engine[future] = engine

        # Wait for all futures with overall timeout
        import concurrent.futures
        done, pending = concurrent.futures.wait(future_to_engine.keys(), timeout=timeout + 0.5)
        for future in pending:
            future.cancel()
            engine = future_to_engine[future]
            engine_results[engine] = []
            engine_status[engine] = {"ok": False, "n": 0, "error": "timeout"}

        for future in done:
            engine = future_to_engine[future]
            try:
                results = future.result()
                engine_results[engine] = results
                engine_status[engine] = {"ok": True, "n": len(results), "error": None}
            except Exception as e:
                engine_results[engine] = []
                engine_status[engine] = {"ok": False, "n": 0, "error": str(e)}
    finally:
        executor.shutdown(wait=False)

    url_to_result: dict[str, dict] = {}
    url_to_engines: dict[str, set[str]] = {}

    for engine, results in engine_results.items():
        for rank, r in enumerate(results):
            url = _strip_tracking_params(r.get("url", ""))
            if not url:
                continue
            onion = url.endswith(".onion") or ".onion/" in url
            if url not in url_to_result:
                url_to_result[url] = {
                    "title": r.get("title", ""),
                    "url": url,
                    "snippet": r.get("snippet", ""),
                    "engines": [],
                    "onion": onion,
                }
                url_to_engines[url] = set()
            url_to_engines[url].add(engine)
            if not url_to_result[url]["title"] and r.get("title"):
                url_to_result[url]["title"] = r.get("title", "")
            if not url_to_result[url]["snippet"] and r.get("snippet"):
                url_to_result[url]["snippet"] = r.get("snippet", "")

    for url, engines_set in url_to_engines.items():
        url_to_result[url]["engines"] = sorted(engines_set)

    def reciprocal_rank_score(url: str) -> float:
        engines = url_to_engines[url]
        score = 0.0
        for engine in engines:
            results = engine_results.get(engine, [])
            for rank, r in enumerate(results):
                if _strip_tracking_params(r.get("url", "")) == url:
                    score += 1.0 / (rank + 1)
                    break
        return score

    merged = sorted(
        url_to_result.values(),
        key=lambda r: (-reciprocal_rank_score(r["url"]), r["url"])
    )

    return {"results": merged, "engines": engine_status}
