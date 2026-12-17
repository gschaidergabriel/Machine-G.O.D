#!/usr/bin/env python3
"""Acceptance checks for mgd_roles.py: see the free API models working in their roles, and respawn a role (new model, live proof).
Written BEFORE the module. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, used by /api/gwt/selftest).
The module talks to the omnipool only through injected `fetch(path, body)` and `llm(model, system, prompt)`; it holds no provider URL and never sees a key value."""
import json, os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_roles as M

RANK = {
    "code": [("nvidia", "m-code-1", "ok"), ("nvidia", "m-code-2", "ok"), ("t", "stub", "ok"), ("openrouter", "m-code-3", "ok")],
    "json": [("nvidia", "m-json-1", "ok")],
    "reason": [("nvidia", "m-r-1", "ok"), ("nvidia", "m-r-2", "fehler"), ("nvidia", "m-r-3", "ok")],
}


def fetch_for(rank=RANK):
    def fetch(path, body=None):
        if path == "/api/status":
            return {"keys": [{"status": "ok"}, {"status": "ok"}, {"status": "invalid"}], "modelle": 120, "geprobt": 31, "aus": False, "lauf": {"laeuft": False}}
        if path == "/api/waehle":
            k = body["klasse"]
            return {"klasse": k, "rang": [{"provider": p, "model": m, "p": 0.9 - i * 0.1, "n": 10, "lat": 1.5 + i, "status": s} for i, (p, m, s) in enumerate(rank.get(k, []))], "ruhend": []}
        if path == "/api/lauf":
            return {"gestartet": True}
        raise AssertionError(path)
    return fetch


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def mk(rank=RANK, replies=None):
    calls, q = [], list(replies or [])

    def llm(model, system, prompt):
        calls.append(model)
        r = q.pop(0) if q else "OK"
        if isinstance(r, Exception):
            raise r
        return r
    clock = Clock()
    return M.Roles(fetch_for(rank), llm, clock=clock), calls, clock


def role(v, rid):
    return next(r for r in v["roles"] if r["id"] == rid)


def test_view_shows_every_role_with_its_current_model():
    r, _, _ = mk()
    v = r.view()
    ids = {x["id"] for x in v["roles"]}
    assert {"head", "vorstufe", "okulus"} <= ids, ids
    h = role(v, "head")
    assert h["klasse"] == "code" and h["current"]["model"] == "m-code-1" and h["current"]["provider"] == "nvidia", h
    assert [a["model"] for a in h["alternatives"]] == ["m-code-2", "m-code-3"], h["alternatives"]   # stub provider 't' is never offered
    assert role(v, "okulus")["current"]["model"] == "m-r-1"
    assert v["pool"]["keys_ok"] == 2 and v["pool"]["keys"] == 3 and v["pool"]["models"] == 120, v["pool"]


def test_current_is_stable_best_by_p_even_when_the_pool_shuffles_its_order():
    """measured live: the omnipool's /api/waehle order is exploratory (the same call returns a different first model), so the view and a respawn
    must not trust the order: current = best p (then latency, then name), and a respawn's `from` is exactly what the view showed"""
    shuf = [("nvidia", "m-b", 0.90, 2.0), ("nvidia", "m-a", 0.99, 3.0), ("nvidia", "m-c", 0.99, 1.0), ("nvidia", "m-d", 0.50, 1.0)]
    state = {"i": 0}

    def fetch(path, body=None):
        if path == "/api/status":
            return {"keys": [], "modelle": 1, "geprobt": 1}
        k = state["i"] % len(shuf)
        state["i"] += 1
        rot = shuf[k:] + shuf[:k]
        return {"rang": [{"provider": p, "model": m, "p": q, "n": 5, "lat": l, "status": "ok"} for p, m, q, l in rot]}
    r = M.Roles(fetch, lambda m, s, p: "OK", clock=Clock())
    seen = {role(r.view(), "head")["current"]["model"] for _ in range(6)}
    assert seen == {"m-c"}, seen
    shown = role(r.view(), "head")["current"]["model"]
    assert r.respawn("head")["from"] == shown == "m-c"
    assert [a["model"] for a in role(r.view(), "head")["alternatives"]] == ["m-b", "m-d"] or role(r.view(), "head")["current"]["model"] == "m-a"


def test_failed_probe_models_are_not_current():
    r, _, _ = mk({"reason": [("nvidia", "bad", "fehler"), ("nvidia", "good", "ok")]})
    assert role(r.view(), "okulus")["current"]["model"] == "good"


def test_respawn_bans_current_picks_next_and_proves_it_works():
    r, calls, _ = mk()
    out = r.respawn("head")
    assert out["ok"] and out["from"] == "m-code-1" and out["to"] == "m-code-2", out
    assert calls == ["m-code-2"] and out["probe"]["ok"] and out["probe"]["ms"] >= 0, (calls, out)
    h = role(r.view(), "head")
    assert h["current"]["model"] == "m-code-2" and h["banned"][0]["model"] == "m-code-1" and h["banned"][0]["left_s"] > 0, h
    assert h["probe"]["ok"] and h["probe"]["model"] == "m-code-2", h
    assert "m-code-1" in r.banned_models(), r.banned_models()


def test_ban_expires():
    r, _, clock = mk()
    r.respawn("head")
    clock.t += M.BAN_S + 1
    assert r.banned_models() == set() and role(r.view(), "head")["current"]["model"] == "m-code-1"


def test_respawn_skips_models_whose_probe_fails():
    r, calls, _ = mk(replies=[RuntimeError("429"), "OK"])
    out = r.respawn("head")
    assert out["ok"] and out["to"] == "m-code-3" and calls == ["m-code-2", "m-code-3"], (out, calls)
    assert {"m-code-1", "m-code-2"} <= r.banned_models()


def test_respawn_without_alternative_changes_nothing():
    r, calls, _ = mk()
    out = r.respawn("vorstufe")
    assert out["ok"] is False and out["error"] == "no_alternative" and calls == [] and r.banned_models() == set(), out
    assert role(r.view(), "vorstufe")["current"]["model"] == "m-json-1"


def test_respawn_gives_up_after_max_attempts_and_unbans_nothing_good():
    r, calls, _ = mk(replies=[RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
    out = r.respawn("head")
    assert out["ok"] is False and out["error"] == "probes_failed" and len(calls) <= M.MAX_ATTEMPTS, (out, calls)


def test_unknown_role_and_probe_without_respawn():
    r, calls, _ = mk()
    assert r.respawn("nope")["error"] == "unknown_role"
    p = r.probe("okulus")
    assert p["ok"] and p["model"] == "m-r-1" and calls == ["m-r-1"] and r.banned_models() == set(), p


def test_wrong_reply_is_a_failed_probe_and_no_exception_escapes():
    r, _, _ = mk(replies=["I cannot do that"])
    p = r.probe("okulus")
    assert p["ok"] is False and p["error"], p
    r2, _, _ = mk(replies=[RuntimeError("boom")])
    assert r2.probe("okulus")["ok"] is False


def test_omnipool_down_never_raises():
    def dead(path, body=None):
        raise OSError("down")
    r = M.Roles(dead, lambda m, s, p: "OK")
    v = r.view()
    assert v["pool"]["ok"] is False and all(x["current"] is None for x in v["roles"]), v
    assert r.respawn("head")["ok"] is False


def test_rescan_asks_the_pool_to_run_again():
    r, _, _ = mk()
    assert r.rescan() == {"ok": True}


def test_no_provider_url_and_no_key_in_output():
    src = open(os.path.join(HERE, "mgd_roles.py")).read().lower()
    for bad in ("integrate.api.nvidia", "api.openai", "api.anthropic", "groq.com", "openrouter.ai", "ollama", "x-api-key", "keys.env"):
        assert bad not in src, bad
    r, _, _ = mk()
    r.respawn("head")
    assert "sk-" not in json.dumps(r.view())


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
