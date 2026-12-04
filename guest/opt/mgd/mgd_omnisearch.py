#!/usr/bin/env python3
"""mgd_omnisearch: meta search for the OmniSearch tab. Engines run in parallel with a hard per-call deadline; results are merged by canonical URL
(tracking params stripped), ranked by how many engines found them (then reciprocal rank), .onion hits are flagged and never fetched.
search(q, fetchers=None, timeout=3.0) -> {"results":[{title,url,snippet,engines,onion}], "engines":{name:{ok,error,n}}}. Stdlib only."""
import html, json, os, re, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

TRACK = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|ref_src$|igshid$|yclid$|msclkid$)", re.I)
ENGINES = ("ddg", "wikipedia", "ahmia", "brave", "google")


def canon(url):
    try:
        u = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if not TRACK.match(k)]
    path = u.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), path, urllib.parse.urlencode(q), ""))


def is_onion(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").endswith(".onion")
    except ValueError:
        return False


def _get(url, headers=None, timeout=3.0):
    import mgd_minibrowser as mb
    if headers:  # key-bearing API calls: plain urllib, public hosts only
        import urllib.request
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(2_000_000).decode("utf-8", "replace")
    r = mb.fetch_page(url, timeout=timeout)
    if not r.get("ok"):
        raise RuntimeError("fetch failed: %s (HTTP %s)" % (r.get("error") or "no response", r.get("status") or "-"))
    return r.get("raw", "")


def _ddg(q):
    import mgd_minibrowser as mb
    return mb.parse_ddg(_get("https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote_plus(q)))


def _wiki(q):
    import mgd_minibrowser as mb
    return mb.parse_wiki(_get("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=8&srsearch=" + urllib.parse.quote_plus(q)), "en")


def _ahmia(q):
    t = _get("https://ahmia.fi/search/?q=" + urllib.parse.quote_plus(q))
    out = []
    for m in re.finditer(r"<li class=\"result\">(.*?)</li>", t, re.S):
        b = m.group(1)
        h = re.search(r"redirect_url=([^\"&]+)", b)
        ti = re.search(r"<a[^>]*>(.*?)</a>", b, re.S)
        sn = re.search(r"<p>(.*?)</p>", b, re.S)
        if h:
            out.append({"title": _p(ti.group(1) if ti else h.group(1)), "url": urllib.parse.unquote(h.group(1)), "snippet": _p(sn.group(1) if sn else "")})
    return out[:8]


def _p(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())[:300]


def _brave(q):
    k = os.environ.get("BRAVE_API_KEY") or _keyfile("brave")
    if not k:
        raise RuntimeError("API key missing (BRAVE_API_KEY)")
    j = json.loads(_get("https://api.search.brave.com/res/v1/web/search?q=" + urllib.parse.quote_plus(q), {"X-Subscription-Token": k, "Accept": "application/json"}))
    return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": _p(r.get("description", ""))} for r in j.get("web", {}).get("results", [])[:10]]


def _google(q):
    k, cx = os.environ.get("GOOGLE_CSE_KEY") or _keyfile("google"), os.environ.get("GOOGLE_CSE_CX")
    if not k or not cx:
        raise RuntimeError("API key missing (GOOGLE_CSE_KEY + GOOGLE_CSE_CX)")
    j = json.loads(_get("https://www.googleapis.com/customsearch/v1?key=%s&cx=%s&q=%s" % (k, cx, urllib.parse.quote_plus(q))))
    return [{"title": r.get("title", ""), "url": r.get("link", ""), "snippet": _p(r.get("snippet", ""))} for r in j.get("items", [])[:10]]


def _keyfile(name):
    try:
        with open(os.path.expanduser("~/.machine-god/search-keys.json"), encoding="utf-8") as f:
            return json.load(f).get(name)
    except (OSError, ValueError):
        return None


DEFAULT = {"ddg": _ddg, "wikipedia": _wiki, "ahmia": _ahmia, "brave": _brave, "google": _google}


def search(q, fetchers=None, timeout=3.0):
    q = (q or "").strip()[:300]
    F = DEFAULT if fetchers is None else fetchers
    eng, hits = {}, {}
    if not q:
        return {"results": [], "engines": {}}
    ex = ThreadPoolExecutor(max_workers=max(1, len(F)))
    futs = {}
    for n, fn in F.items():
        if fn is None:
            eng[n] = {"ok": False, "error": "API key missing or engine not configured", "n": 0}
        else:
            futs[ex.submit(fn, q)] = n
    done, late = wait(futs, timeout=timeout)
    ex.shutdown(wait=False, cancel_futures=True)  # slow engines are abandoned, never awaited
    for f in late:
        eng[futs[f]] = {"ok": False, "error": "timeout after %.1fs" % timeout, "n": 0}
    for f in done:
        n = futs[f]
        try:
            rows = f.result() or []
        except Exception as e:
            eng[n] = {"ok": False, "error": (str(e) or type(e).__name__)[:160], "n": 0}
            continue
        eng[n] = {"ok": True, "error": "", "n": len(rows)}
        for i, r in enumerate(rows):
            u = (r.get("url") or "").strip()
            if not u.startswith(("http://", "https://")):
                continue
            h = hits.setdefault(canon(u), {"title": "", "url": canon(u), "snippet": "", "engines": [], "score": 0.0})
            if n not in h["engines"]:
                h["engines"].append(n)
                h["score"] += 1.0 / (i + 3)
            if len(r.get("title") or "") > len(h["title"]):
                h["title"] = (r.get("title") or "")[:200]
            if len(r.get("snippet") or "") > len(h["snippet"]):
                h["snippet"] = (r.get("snippet") or "")[:300]
    out = sorted(hits.values(), key=lambda h: (-len(h["engines"]), -h["score"]))
    for h in out:
        h["onion"] = is_onion(h["url"])
        h["title"] = h["title"] or h["url"]
        del h["score"]
    return {"results": out[:40], "engines": eng, "q": q}


if __name__ == "__main__":
    print(json.dumps(search(" ".join(sys.argv[1:])), indent=1, ensure_ascii=False))
