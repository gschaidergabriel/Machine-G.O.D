"""Omnisearchy start page server: page, icon, search proxy, Host check."""
import json, os, sys, threading, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_omnihome as O
from http.server import ThreadingHTTPServer


def _srv(monkeypatch):
    monkeypatch.setattr(O, "search", lambda q: {"results": [{"title": "t", "url": "https://x.org/", "q": q}], "engines": {}})
    s = ThreadingHTTPServer(("127.0.0.1", 0), O.H)
    port = s.server_address[1]
    monkeypatch.setattr(O, "HOSTS", {"127.0.0.1:%d" % port})
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, "http://127.0.0.1:%d" % port


def test_page_icon_js_and_search(monkeypatch):
    s, b = _srv(monkeypatch)
    try:
        page = urllib.request.urlopen(b + "/").read().decode()
        assert "MGOmni.mount" in page and "/icon.svg" in page and 'theme:"light"' in page
        assert 'href="http://127.0.0.1:8799/"' in page and 'href="http://entitytube.localhost:8872/"' in page   # Omni Brain + EntityTube tiles
        assert "top:62vh" in page and "body:has(.gs-res) #bm{display:none}" in page                           # lower half, hidden on results
        assert b"<svg" in urllib.request.urlopen(b + "/icon.svg").read()
        assert b"MGOmni" in urllib.request.urlopen(b + "/omni.js").read()
        r = json.loads(urllib.request.urlopen(b + "/api/search?q=hallo%20welt").read())
        assert r["results"][0]["q"] == "hallo welt"
    finally:
        s.shutdown()


def test_foreign_host_header_is_refused(monkeypatch):
    s, b = _srv(monkeypatch)
    try:
        req = urllib.request.Request(b + "/api/search?q=x", headers={"Host": "evil.example:8873"})
        try:
            urllib.request.urlopen(req)
            assert False, "must be refused"
        except urllib.error.HTTPError as e:
            assert e.code == 403
    finally:
        s.shutdown()
