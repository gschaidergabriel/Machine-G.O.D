#!/usr/bin/env python3
"""Checks for mgd_omni_wahl.py: model choice by omnipool role (port of the host's vorraum/omni_wahl.py: a strength floor per role, the omnipool ranks inside it, every real outcome goes back).
Written BEFORE the module. Stub fetch, no network. pytest or standalone (JSON). No provider URL and no model name of its own in the code."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_omni_wahl as W

RANG = {"rang": [{"model": "m-slow", "provider": "p", "status": "ok", "p": 0.9, "lat": 5.0}, {"model": "m-fast", "provider": "p", "status": "ok", "p": 0.9, "lat": 1.0},
                 {"model": "m-stub", "provider": "t", "status": "ok", "p": 1.0, "lat": 0.1}, {"model": "m-down", "provider": "p", "status": "down", "p": 0.99, "lat": 0.1},
                 {"model": "m-weak", "provider": "p", "status": "ok", "p": 0.4, "lat": 0.5}]}


def fetcher(rang=RANG, boom=False):
    calls = []

    def f(path, body=None):
        calls.append((path, body))
        if boom:
            raise OSError("down")
        return rang if path == "/api/waehle" else {"ok": True}
    return f, calls


def test_klasse_is_mechanical():
    assert W.klasse("x", prompt_chars=30000) == "long"
    assert W.klasse("mach es", tools=["Read", "Bash"]) == "tool"
    assert W.klasse("fix the bug in foo.py") == "code"
    assert W.klasse("was ist das und wie geht es nicht") == "de"
    assert W.klasse("consider the tradeoffs") == "reason"


def test_ranking_is_stable_and_leaves_out_stub_and_sick_models():
    f, calls = fetcher()
    order, rec = W.Wahl(f).waehle("vorraum", "de")
    assert order == ["m-fast", "m-slow", "m-weak"], order                      # p desc, latency asc; stub provider 't' and the failed probe are out
    assert calls[0] == ("/api/waehle", {"klasse": "de"}) and rec["omni"] == "ok" and rec["pick"] == "m-fast", (calls, rec)


def test_banned_models_are_skipped():
    f, _ = fetcher()
    order, _ = W.Wahl(f, skip=lambda: {"m-fast"}).waehle("vorraum", "de")
    assert order[0] == "m-slow", order


def test_floor_limits_the_choice_and_keeps_floor_order_for_unknown_models():
    f, calls = fetcher()
    w = W.Wahl(f, floor={"vorraum": ["m-weak", "m-fast", "m-unseen"]})
    order, rec = w.waehle("vorraum", "de")
    assert order == ["m-fast", "m-weak", "m-unseen"], order                    # the pool's order inside the floor, then floor models it has no evidence for
    assert calls[0][1]["klasse"] == "de"
    assert rec["floor"] == 3 and "m-slow" not in order


def test_offline_pool_gives_the_floor_order_honestly_or_nothing():
    f, _ = fetcher(boom=True)
    order, rec = W.Wahl(f, floor={"vorraum": ["a", "b"]}).waehle("vorraum", "de")
    assert order == ["a", "b"] and rec["omni"].startswith("offline"), rec
    order, rec = W.Wahl(f).waehle("vorraum", "de")
    assert order == [] and rec["omni"].startswith("offline") and rec["pick"] is None, rec


def test_retired_models_are_never_offered():
    f, _ = fetcher()
    order, _ = W.Wahl(f, retired={"m-fast"}).waehle("vorraum", "de")
    assert "m-fast" not in order, order


def test_outcome_goes_back_and_a_failing_pool_never_raises():
    f, calls = fetcher()
    w = W.Wahl(f)
    assert w.lerne("vorraum", "de", "m-fast", True, 1.234) is True
    path, body = calls[-1]
    assert path == "/api/lerne" and body == {"app": "machine-god", "klasse": "de", "provider": "p", "model": "m-fast", "ok": True, "lat_s": 1.2}, body
    f2, _ = fetcher(boom=True)
    assert W.Wahl(f2).lerne("vorraum", "de", "m-fast", False, 3) is False


def test_picker_and_roles():
    f, _ = fetcher()
    w = W.Wahl(f)
    assert set(W.ROLLEN) >= {"vorraum", "mund", "verlauf", "kontext"} and all(k in ("code", "json", "de", "reason", "long", "tool") for k in W.ROLLEN.values())
    assert w.picker("mund")()[0] == "m-fast"
    assert w.picker("gibt-es-nicht")()[0] == "m-fast"                          # an unknown role falls back to the class 'reason', never raises


def test_floor_file_is_read(tmp=None):
    with tempfile.TemporaryDirectory() as d:
        json.dump({"vorraum": ["m-slow"], "retired": ["m-fast"]}, open(os.path.join(d, "floor.json"), "w"))
        fl, ret = W.load_floor(d)
        assert fl == {"vorraum": ["m-slow"]} and ret == {"m-fast"}, (fl, ret)
        assert W.load_floor(os.path.join(d, "nope")) == ({}, set())


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_omni_wahl.py")).read().lower()
    for bad in ("http://", "https://", "integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp", "nemotron", "kimi"):
        assert bad not in src, bad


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
