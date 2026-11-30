#!/usr/bin/env python3
"""Acceptance checks for mgd_collectors.py (EPQ mood and Retina percept collectors for the GWT router). Written BEFORE the module.
The collectors are thin: they read cheap local state, build one typed signal each and post it through the router under their own producer name;
the router already deduplicates (same value = drop), rate-limits and redacts. Standalone: prints {check: [PASS|FAIL, detail]}."""
import json, os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_collectors as C


class FakeRouter:
    def __init__(self):
        self.posts = []

    def post(self, system, kind, key, text, severity=0.0, value=None):
        self.posts.append(dict(system=system, kind=kind, key=key, text=text, severity=severity, value=value))
        return {"posted": True}


EPQ_OK = {"ok": True, "stimmung": "heiter", "gefuehle": "Gefuehl: heiter (v+0.4 a0.2)\nFreude 0.38 (Erfolg)"}


def test_epq_mood_is_posted_under_its_own_producer_with_the_mood_as_value():
    r = FakeRouter()
    out = C.collect(r, epq=lambda: EPQ_OK, retina=lambda: None)
    p = [x for x in r.posts if x["kind"] == "epq.mood"]
    assert len(p) == 1 and p[0]["system"] == "epq" and p[0]["key"] == "mood" and p[0]["value"] == "heiter" and "heiter" in p[0]["text"], r.posts
    assert 0.5 <= p[0]["severity"] <= 1.0, p[0]            # >= 0.5: the router treats a first post below 0.5 as a silent baseline
    assert out["epq"] == "posted", out


def test_epq_unavailable_posts_nothing_and_never_raises():
    r = FakeRouter()
    out = C.collect(r, epq=lambda: {"ok": False, "error": "gefuehl layer not present"}, retina=lambda: None)
    assert r.posts == [] and out["epq"].startswith("skip"), (r.posts, out)
    def boom():
        raise RuntimeError("x")
    out = C.collect(FakeRouter(), epq=boom, retina=boom)
    assert out["epq"].startswith("error") and out["retina"].startswith("error"), out


def test_retina_percept_is_posted_with_the_content_hash_as_value_and_text_only():
    r = FakeRouter()
    C.collect(r, epq=lambda: {"ok": False}, retina=lambda: {"text": "window: terminal\nbuild finished ok", "hash": "abc123def456"})
    p = [x for x in r.posts if x["kind"] == "retina.percept"]
    assert len(p) == 1 and p[0]["system"] == "retina" and p[0]["value"] == "abc123def456" and "build finished" in p[0]["text"] and "\n" not in p[0]["text"], r.posts
    assert p[0]["severity"] >= 0.5


def test_retina_with_nothing_to_see_posts_nothing():
    r = FakeRouter()
    out = C.collect(r, epq=lambda: {"ok": False}, retina=lambda: None)
    assert r.posts == [] and out["retina"] == "skip: nothing seen", (r.posts, out)


def test_long_retina_text_is_cut_and_secret_like_text_is_not_forwarded():
    r = FakeRouter()
    C.collect(r, epq=lambda: {"ok": False}, retina=lambda: {"text": "token=sk-abcdefghijklmnopqrstuvwxyz0123 " + "x" * 500, "hash": "h1"})
    t = r.posts[0]["text"]
    assert len(t) <= 160 and "sk-" not in t, t


def test_posting_through_the_real_router_dedups_an_unchanged_mood_and_accepts_the_producers():
    import tempfile
    import mgd_gwt as G, mgd_gwt_router as R
    store = G.Store(os.path.join(tempfile.mkdtemp(), "g.db")) if hasattr(G, "Store") else None
    if store is None:
        return
    store.set_mode("shadow") if hasattr(store, "set_mode") else None
    router = R.Router(store)
    C.collect(router, epq=lambda: EPQ_OK, retina=lambda: None)
    a = router.inbox("gui", 0, 50)
    C.collect(router, epq=lambda: EPQ_OK, retina=lambda: None)          # same mood again: the router drops it as unchanged
    b = router.inbox("gui", 0, 50)
    kinds = [i["kind"] for i in a.get("items", [])]
    assert "epq.mood" in kinds and len(b.get("items", [])) == len(a.get("items", [])), (a, b)


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-500:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
