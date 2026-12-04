"""Acceptance tests for the pool-brain fix (written by the controller, not by the builders). Run: python3 -m pytest -q -p no:cacheprovider omnipool/test_accept_fix.py"""
from unittest.mock import patch

from . import gehirn, smallh_router as S, web


# ---- 1. capability tier from the model name (right model, not only the most reliable one)
def test_tier_small_vs_big():
    assert gehirn.faehigkeit("nvidia/nemotron-3.5-bolt-e4b") <= 1
    assert gehirn.faehigkeit("nvidia/nemotron-3-ultra-550b-a55b") == 3
    assert gehirn.faehigkeit("glm-4.5-flash") <= 1
    assert gehirn.faehigkeit("meta/llama-3.3-70b-instruct") == 2
    assert gehirn.faehigkeit("totally-unknown-model") == 1   # unknown = middle-low, never top


def test_min_tier_by_class_and_tools():
    assert gehirn.mindest_tier("tool", {"tools": [{"x": 1}]}) >= 2
    assert gehirn.mindest_tier("reason", {}) >= 2
    assert gehirn.mindest_tier("code", {}) >= 2
    assert gehirn.mindest_tier("json", {}) <= 1
    assert gehirn.mindest_tier("de", {}) <= 1


def test_ordering_keeps_rank_but_puts_weak_models_last():
    c = [("nvidia", "nemotron-3.5-bolt-e4b", 0.9, 5, 1.0), ("nvidia", "nemotron-3-ultra-550b-a55b", 0.8, 5, 4.0), ("groq", "llama-3.3-70b", 0.7, 5, 1.0)]
    out = gehirn.nach_faehigkeit(c, 2)
    assert [x[1] for x in out] == ["nemotron-3-ultra-550b-a55b", "llama-3.3-70b", "nemotron-3.5-bolt-e4b"]
    assert gehirn.nach_faehigkeit(c, 0) == c                    # tier 0 = no change
    only_small = [c[0]]
    assert gehirn.nach_faehigkeit(only_small, 3) == only_small  # never empties the list


# ---- 2. smallH reply carries a difficulty, tool requests get a tier too
def test_parse_antwort():
    assert S.parse_antwort('{"klasse":"code","schwer":2,"why":"x"}') == ("code", 2)
    assert S.parse_antwort('noise {"klasse": "de"} noise') == ("de", None)
    assert S.parse_antwort("garbage") == ("", None)
    assert S.parse_antwort('{"klasse":"nonsense","schwer":9}') == ("", None)


def test_tool_request_sets_tier_without_model_call():
    ob = {"tools": [{"type": "function"}], "messages": [{"role": "user", "content": "find cameras"}]}
    assert S.tier_fuer(ob, "tool", None) >= 2
    assert S.tier_fuer({"messages": []}, "reason", 3) == 3     # smallH said hard -> hard wins
    assert S.tier_fuer({"messages": []}, "de", 0) <= 1


# ---- 3. grounding: "verified" claims need tool evidence in the conversation
def _js(t):
    return {"choices": [{"message": {"role": "assistant", "content": t}}]}


def test_ungrounded_verification_is_flagged():
    ob = {"messages": [{"role": "user", "content": "check the links"}]}
    assert S.pruefe(ob, _js("All links verified, HTTP 200, specs confirmed on the manufacturer page.")) == "ungrounded verification claim"


def test_grounded_verification_passes():
    ob = {"messages": [{"role": "user", "content": "x"}, {"role": "tool", "content": "200 OK"}]}
    assert S.pruefe(ob, _js("All links verified, HTTP 200.")) == ""
    assert S.pruefe({"messages": []}, _js("The capital of France is Paris.")) == ""   # no claim, no flag
    assert S.pruefe({"messages": []}, _js("I could not verify the links; UNVERIFIED.")) == ""   # honest negative is fine


# ---- 4. PDF text + mechanical link verification
def test_pdf_text_garbage_is_empty():
    assert web.pdf_text(b"not a pdf") == ""                      # garbage -> empty, no crash


def test_lesen_returns_text_for_pdf_bytes():
    fake = (200, b"%PDF-1.4 fake", {"content-type": "application/pdf"})
    with patch.object(web, "_fallback_fetch", return_value=fake), patch.object(web, "pdf_text", return_value="Dahua SD8A840 8MP 4K"), patch.object(web, "binary", return_value=None):
        r = web.lesen("https://example.com/a.pdf")
    assert "Dahua SD8A840" in str(r)


def test_pruefe_link_reports_status_and_terms():
    fake = (200, b"<html><title>Dahua SD8A840WA-HNF</title><body>8MP 4K PTZ face detection</body></html>", {"content-type": "text/html"})
    with patch.object(web, "_fallback_fetch", return_value=fake):
        r = web.pruefe_link("https://example.com/p", ["SD8A840WA-HNF", "4K", "does-not-appear"])
    assert r["status"] == 200 and r["ok"] is True
    assert r["found"] == ["SD8A840WA-HNF", "4K"] and r["missing"] == ["does-not-appear"]
    assert "Dahua" in r["title"]


def test_pruefe_link_404_and_error():
    with patch.object(web, "_fallback_fetch", return_value=(404, b"nope", {})):
        r = web.pruefe_link("https://example.com/x", ["a"])
    assert r["ok"] is False and r["status"] == 404
    with patch.object(web, "_fallback_fetch", side_effect=OSError("boom")):
        r = web.pruefe_link("https://example.com/x", [])
    assert r["ok"] is False and "boom" in r["error"]
