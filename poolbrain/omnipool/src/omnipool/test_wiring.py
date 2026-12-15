"""Wiring tests: the pieces must work together, not only alone (a first build passed all unit tests and still crashed on every smallH request)."""
from unittest.mock import patch

from . import gehirn, server, smallh_router as S

CANDS = [("nvidia", "nemotron-3.5-bolt-e4b"), ("nvidia", "nemotron-3-ultra-550b-a55b")]


def _hole(txt):
    return lambda cands, body: ({"choices": [{"message": {"content": txt}}]}, "p", "m", 0)


def test_entscheide_really_calls_the_model_and_returns_difficulty():
    with patch.object(gehirn, "kandidaten", return_value=CANDS):
        r = S.entscheide(None, {"messages": [{"role": "user", "content": "plan a camera setup"}]}, _hole('{"klasse":"reason","schwer":3,"why":"plan"}'))
    assert r == ("reason", "smallh: plan", "okulus", 3)


def test_entscheide_tool_request_skips_model_and_has_no_difficulty():
    r = S.entscheide(None, {"tools": [{"type": "function"}], "messages": [{"role": "user", "content": "x"}]}, _hole("unused"))
    assert r[0] == "tool" and r[3] is None


def test_waehle_kandidaten_puts_big_model_first_for_smallh_and_plain_requests():
    with patch.object(gehirn, "kandidaten", return_value=CANDS):
        a = server.waehle_kandidaten(None, {"model": "omnipool-smallh", "messages": []}, "reason", 3)
        b = server.waehle_kandidaten(None, {"model": "omnipool-reason", "messages": []}, "reason")
        c = server.waehle_kandidaten(None, {"model": "omnipool-json", "messages": []}, "json")
    assert a[0][1] == "nemotron-3-ultra-550b-a55b" and b[0][1] == "nemotron-3-ultra-550b-a55b"
    assert c == CANDS                      # json needs no strong model: ranking untouched


def test_grounding_check_ignores_ordinary_chat():
    ob = {"messages": [{"role": "user", "content": "explain how the build works"}]}
    js = {"choices": [{"message": {"role": "assistant", "content": "The build is confirmed to run in two stages; the first stage is verified by CI."}}]}
    assert S.pruefe(ob, js) == ""
