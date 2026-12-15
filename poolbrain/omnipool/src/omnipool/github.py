"""Read-only GitHub connector for API-OMNI-BRAIN.

Token: key slot GITHUB_KEY1.. in keys-custom.env (omnipool.anbieter) or env GITHUB_TOKEN. The token only ever goes to api.github.com
(OMNIPOOL_GITHUB_API overrides the host for tests, an operator env var, never request data). There is NO write operation: call() only knows
the GET ops below, anything else is 404. Default OFF (state file github/ON). Results are trimmed and cached 60 s (only after the on/token checks).
"""
import base64
import binascii
import hashlib
import json
import os
import re
import time
import urllib.parse

from . import anbieter as AN

API = "https://api.github.com"
CACHE_TTL = 60
CACHE = {}
RATE = {"v": None, "err": None}
NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
REF = re.compile(r"^[A-Za-z0-9_./-]{1,100}$")
OPS = ("me", "repo", "search_code", "search_repos", "search_issues", "issues", "issue", "tree", "file", "rate")


class GithubError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__("%s: %s" % (code, message))


def _dir():
    return os.path.join(AN.DATA, "github")


def enabled():
    return os.path.exists(os.path.join(_dir(), "ON"))


def enable(on=True):
    f = os.path.join(_dir(), "ON")
    if on:
        os.makedirs(_dir(), mode=0o700, exist_ok=True)
        open(f, "w").close()
    elif os.path.exists(f):
        os.remove(f)
    return status()


def token():
    for _slot, t in AN.tokens("github"):
        return t
    return os.environ.get("GITHUB_TOKEN") or None


def _h8(t):
    return hashlib.sha256(t.encode()).hexdigest()[:8]


def set_token(plain):
    if not isinstance(plain, str) or not 20 <= len(plain) <= 255 or re.search(r"\s", plain):
        raise GithubError(400, "token must be 20..255 characters without whitespace")
    return {"slot": AN.key_save("github", plain), "hash8": _h8(plain)}


def remove_token(slot, hash8):
    return AN.key_remove(slot, hash8)


def status():
    t = token()
    return {"enabled": enabled(), "token": bool(t), "token_hash8": _h8(t) if t else None, "write": False,
            "api": urllib.parse.urlparse(os.environ.get("OMNIPOOL_GITHUB_API") or API).netloc, "rate": RATE["v"], "last_error": RATE["err"]}


def _s(v, n=300):
    return str(v or "")[:n]


def _name(args, key):
    v = args.get(key)
    if not isinstance(v, str) or not NAME.match(v) or not v.strip("."):
        raise GithubError(400, "%s must match %s and not be only dots" % (key, NAME.pattern))
    return urllib.parse.quote(v, safe="")


def _path(args):
    p = args.get("path") or ""
    if not isinstance(p, str) or p.startswith("/") or any(x in ("..", ".") for x in p.split("/")) or len(p) > 500 or "\x00" in p:
        raise GithubError(400, "bad path")
    return urllib.parse.quote(p, safe="/")


def _ref(args):
    r = args.get("ref")
    if r in (None, ""):
        return ""
    if not isinstance(r, str) or not REF.match(r) or ".." in r:
        raise GithubError(400, "bad ref")
    return "?ref=" + urllib.parse.quote(r, safe="/")


def _q(args):
    q = args.get("q")
    if not isinstance(q, str) or not q.strip() or len(q) > 256:
        raise GithubError(400, "q must be 1..256 characters")
    return urllib.parse.quote(q, safe="")


def _url(op, a):
    if op == "me":
        return "/user"
    if op == "rate":
        return "/rate_limit"
    if op in ("search_code", "search_repos", "search_issues"):
        return "/search/%s?per_page=30&q=%s" % ({"search_code": "code", "search_repos": "repositories", "search_issues": "issues"}[op], _q(a))
    o, r = _name(a, "owner"), _name(a, "repo")
    if op == "repo":
        return "/repos/%s/%s" % (o, r)
    if op == "issues":
        st = a.get("state", "open")
        n = a.get("per_page", 10)
        if st not in ("open", "closed", "all") or not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise GithubError(400, "bad state or per_page")
        return "/repos/%s/%s/issues?state=%s&per_page=%d" % (o, r, st, min(n, 30))
    if op == "issue":
        n = a.get("number")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 10 ** 9:
            raise GithubError(400, "number must be an int 1..10^9")
        return "/repos/%s/%s/issues/%d" % (o, r, n)
    p = _path(a)
    if op == "file" and not p:
        raise GithubError(400, "path required")
    return "/repos/%s/%s/contents/%s%s" % (o, r, p, _ref(a))


def _trim(op, d):
    if op == "me":
        return {"login": _s(d.get("login")), "name": _s(d.get("name")), "public_repos": d.get("public_repos", 0)}
    if op == "repo":
        out = {k: _s(d.get(k)) for k in ("name", "full_name", "description", "default_branch")}
        out.update(private=bool(d.get("private")), stars=d.get("stargazers_count", 0), forks=d.get("forks_count", 0))
        return out
    if op in ("search_code", "search_repos", "search_issues"):
        return {"total": d.get("total_count", 0), "items": [{"name": _s(i.get("full_name") or i.get("name") or i.get("title")), "path": _s(i.get("path")), "url": _s(i.get("html_url"))}
                                                           for i in (d.get("items") or [])[:30]]}
    if op == "issues":
        return [{"number": i.get("number", 0), "title": _s(i.get("title")), "state": _s(i.get("state")), "pull_request": "pull_request" in i} for i in d[:30]]
    if op == "issue":
        return {"number": d.get("number", 0), "title": _s(d.get("title")), "state": _s(d.get("state")), "body": _s(d.get("body"), 4000), "pull_request": "pull_request" in d, "comments": d.get("comments", 0)}
    if op == "tree":
        if not isinstance(d, list):
            raise GithubError(400, "path is a file, use op file")
        return [{"name": _s(i.get("name")), "type": _s(i.get("type")), "size": i.get("size", 0)} for i in d[:100]]
    if op == "file":
        if isinstance(d, list) or d.get("type") not in (None, "file") or "content" not in d:
            raise GithubError(400, "not a file")
        if d.get("size", 0) > 200000:
            raise GithubError(400, "file larger than 200000 bytes")
        try:
            text = base64.b64decode(d["content"]).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            raise GithubError(400, "binary file")
        if "\x00" in text:
            raise GithubError(400, "binary file")
        return {"path": _s(d.get("path")), "sha": _s(d.get("sha")), "size": d.get("size", 0), "text": text}
    r = d.get("rate") or {}
    return {"limit": r.get("limit", 0), "remaining": r.get("remaining", 0), "reset": r.get("reset", 0)}


def call(op, args=None):
    if op not in OPS:
        raise GithubError(404, "unknown op")
    args = args if args is not None else {}
    if not isinstance(args, dict):
        raise GithubError(400, "args must be an object")
    if not enabled():
        raise GithubError(403, "GitHub connector is off")
    tok = token()
    if not tok:
        raise GithubError(403, "no GitHub token")
    path = _url(op, args)
    key = op + path
    hit = CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    status_, body, hdr = AN.http("GET", (os.environ.get("OMNIPOOL_GITHUB_API") or API) + path,
                                 {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "Authorization": "Bearer " + tok})
    h = {k.lower(): v for k, v in (hdr or {}).items()}
    try:
        RATE["v"] = {"limit": int(h["x-ratelimit-limit"]), "remaining": int(h["x-ratelimit-remaining"]), "reset": int(h["x-ratelimit-reset"])}
    except (KeyError, ValueError):
        pass
    if status_ == 0:
        RATE["err"] = "no answer"
        raise GithubError(502, "no answer from GitHub")
    if status_ in (401, 403, 429):
        RATE["err"] = "rejected (%d)" % status_
        raise GithubError(502, "github rejected the token or rate limit")
    if status_ == 404:
        raise GithubError(404, "not found")
    if status_ >= 400:
        RATE["err"] = "http %d" % status_
        raise GithubError(502, "github error %d" % status_)
    try:
        out = _trim(op, json.loads(body.decode("utf-8")))
    except (ValueError, AttributeError, TypeError):
        raise GithubError(502, "unexpected answer from GitHub")
    RATE["err"] = None
    CACHE[key] = (time.time(), out)
    if len(CACHE) > 200:
        CACHE.pop(next(iter(CACHE)))
    return out
