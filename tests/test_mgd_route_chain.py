"""Tests for the three-stage chain (omnipool -> codex adapter -> claude) in route/mgd_route.py. Dummies for omnipool, adapter and claude upstream; no real ChatGPT, no real key."""
import json, os, sys, threading, tempfile, urllib.request, urllib.error
import pytest
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "route"))
import mgd_route as M
from test_mgd_route import serve, msg, post, U, TOOL, SECRET

TOKEN = "ADAPTER-TOKEN-TEST-VALUE"
PROMPT = "GEHEIMER-CHAT-PROMPT-XYZ"


def cc(text="codex-antwort", via="codex"):
    return {"id": "chatcmpl-1", "object": "chat.completion", "model": "chatplus/chat", "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 7, "total_tokens": 57}, "mgd_via": via}


@pytest.fixture()
def env3():
    so, omni = serve("Omni")
    sc, cdx = serve("Cdx")
    su, up = serve("Up")
    d = tempfile.mkdtemp()
    kf, tf = os.path.join(d, "omni.key"), os.path.join(d, "token")
    open(kf, "w").write(SECRET)
    open(tf, "w").write(TOKEN)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="http://127.0.0.1:%d" % su.server_address[1], level=2, key_files=[kf], state=d,
                 codex_url="http://127.0.0.1:%d" % sc.server_address[1], codex_token_files=[tf])
    rs = M.make_server(r, 0)
    threading.Thread(target=rs.serve_forever, daemon=True).start()
    yield r, "http://127.0.0.1:%d" % rs.server_address[1], omni, cdx, up, d
    for s in (so, sc, su, rs):
        s.shutdown()


CHAT = {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("Hauptstadt von Oesterreich?")]}


def test_stage1_omnipool_ok_codex_and_claude_untouched(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("Wien")))
    st, h, raw = post(base, CHAT)
    assert "Wien" in raw and not cdx.log and not up.log
    s = r.stats()
    assert s["by_stage"]["omnipool"]["served"] == 1 and s["by_stage"]["codex"]["served"] == 0


def test_omnipool_gate_failure_goes_to_codex(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("")))
    cdx.replies.append((200, cc("Wien laut Codex")))
    st, h, raw = post(base, CHAT)
    js = json.loads(raw)
    assert js["content"][0]["text"] == "Wien laut Codex" and js["model"] == "claude-haiku-4-5" and not up.log
    sent = cdx.log[0]
    assert sent["path"] == "/v1/chat/completions" and sent["body"]["model"] == "chat" and sent["headers"]["x-api-key"] == TOKEN
    assert SECRET not in json.dumps(cdx.log) and "authorization" not in sent["headers"]
    s = r.stats()
    assert s["by_stage"]["omnipool"]["fail"] == 1 and s["by_stage"]["codex"]["served"] == 1 and s["by_stage"]["codex"]["tin"] == 50 and s["totals"]["escalated"] == 0


def test_omnipool_down_goes_to_codex_and_streaming_is_served(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((503, {"error": "x"}))
    cdx.replies.append((200, cc("streamantwort")))
    st, h, raw = post(base, CHAT, stream=True)
    assert h["Content-Type"].startswith("text/event-stream") and "streamantwort" in raw and not up.log


def test_codex_503_goes_to_claude(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("")))
    cdx.replies.append((503, {"error": {"type": "provider_unavailable"}}))
    up.replies.append((200, msg("claude rettet")))
    st, h, raw = post(base, CHAT)
    assert "claude rettet" in raw and len(cdx.log) == 1 and len(up.log) == 1
    t = r.stats()
    assert t["totals"]["escalated"] == 1 and t["by_stage"]["codex"]["fail"] == 1 and t["by_stage"]["claude"]["served"] == 1


def test_codex_budget_429_goes_to_claude_and_pauses_codex(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies += [(200, msg("")), (200, msg(""))]
    cdx.replies.append((429, {"error": {"type": "rate_limited", "scope": "hour"}}))
    up.replies += [(200, msg("c1")), (200, msg("c2"))]
    post(base, CHAT)
    post(base, {**CHAT, "messages": [U("andere Frage?")]})
    assert len(cdx.log) == 1 and len(up.log) == 2          # the second request did not even try codex (budget pause)


def test_codex_gate_failure_goes_to_claude(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("")))
    cdx.replies.append((200, cc("a <channel|> b")))
    up.replies.append((200, msg("claude")))
    assert "claude" in post(base, CHAT)[2]


def test_tools_skip_codex(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("")))
    up.replies.append((200, msg("mit werkzeug")))
    post(base, {**CHAT, "tools": TOOL})
    assert not cdx.log and len(up.log) == 1
    # also: tools + the main loop goes straight to claude, never codex
    up.replies.append((200, msg("direkt")))
    post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("mach was")]})
    assert not cdx.log and not omni.log[1:]


def test_tool_history_images_thinking_skip_codex():
    f = M.chat_only
    assert f({"messages": [U("hi")]})[0]
    assert not f({"tools": TOOL, "messages": [U("hi")]})[0]
    assert not f({"messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "Bash", "input": {}}]}, U("x")]})[0]
    assert not f({"messages": [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "ok"}]}]})[0]
    assert not f({"messages": [{"role": "user", "content": [{"type": "image", "source": {}}, {"type": "text", "text": "was?"}]}]})[0]
    assert not f({"thinking": {"type": "enabled"}, "messages": [U("hi")]})[0]


def test_hard_chat_question_skips_omnipool_but_tries_codex(env3):
    r, base, omni, cdx, up, d = env3
    cdx.replies.append((200, cc("codex macht es")))
    st, h, raw = post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "messages": [U("Bitte Architektur analysieren und Refactor planen")]})
    assert "codex macht es" in raw and not omni.log and not up.log


def test_level0_is_pure_passthrough_even_with_chain(env3):
    r, base, omni, cdx, up, d = env3
    open(os.path.join(d, "level"), "w").write("0")
    up.replies.append((200, msg("claude")))
    post(base, CHAT)
    assert not omni.log and not cdx.log and len(up.log) == 1


def test_chain_file_reorders_codex_first(env3):
    r, base, omni, cdx, up, d = env3
    json.dump(["codex", "omnipool", "claude"], open(os.path.join(d, "chain.json"), "w"))
    cdx.replies.append((200, cc("zuerst codex")))
    assert "zuerst codex" in post(base, CHAT)[2] and not omni.log
    cdx.replies.append((503, {"error": {}}))
    omni.replies.append((200, msg("dann omni")))
    assert "dann omni" in post(base, {**CHAT, "messages": [U("zweite Frage?")]})[2]


def test_chain_file_without_codex_and_garbage_file(env3):
    r, base, omni, cdx, up, d = env3
    json.dump(["omnipool", "claude"], open(os.path.join(d, "chain.json"), "w"))
    omni.replies.append((200, msg("")))
    up.replies.append((200, msg("claude")))
    post(base, CHAT)
    assert not cdx.log and len(up.log) == 1
    open(os.path.join(d, "chain.json"), "w").write("{kaputt")
    assert r.chain() == ["omnipool", "codex", "claude", "smallh"]
    json.dump(["bogus", "codex", "codex"], open(os.path.join(d, "chain.json"), "w"))
    assert r.chain() == ["codex", "claude"]


def test_private_or_too_large_never_sent_to_codex_secrets_redacted(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies += [(200, msg("")), (200, msg("")), (200, msg(""))]
    up.replies += [(200, msg("c")), (200, msg("c")), (200, msg("c"))]
    post(base, {**CHAT, "messages": [U("[Retina: screen] was steht da")]})
    post(base, {**CHAT, "messages": [U("x" * 100) , {"role": "assistant", "content": "y" * 13000}, U("weiter")]})
    assert not cdx.log
    cdx.replies.append((200, cc("ok")))
    omni.replies.append((200, msg("")))
    post(base, {**CHAT, "messages": [U("mein password=hunter2hunter2 und key sk-abcdefghijklmnopqrstuv?")]})
    sent = json.dumps(cdx.log[0]["body"])
    assert "hunter2" not in sent and "sk-abcdefghij" not in sent and "[redacted" in sent


def test_ledger_and_stats_leak_nothing(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies.append((200, msg("")))
    cdx.replies.append((200, cc("antwort")))
    post(base, {**CHAT, "messages": [U(PROMPT)]})
    led = open(os.path.join(d, "ledger.jsonl")).read()
    stats = json.dumps(urllib.request.urlopen(base + "/route/stats").read().decode())
    for blob in (led, stats):
        assert PROMPT not in blob and TOKEN not in blob and SECRET not in blob and "CLIENT-OAUTH" not in blob
    assert "codex" in led and json.loads(led.splitlines()[-1])["stage"] == "codex"


def test_codex_not_configured_is_skipped(tmp_path):
    so, omni = serve("Omni")
    su, up = serve("Up")
    kf = tmp_path / "k"
    kf.write_text(SECRET)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="http://127.0.0.1:%d" % su.server_address[1], key_files=[str(kf)], state=str(tmp_path))
    omni.replies.append((200, msg("")))
    up.replies.append((200, msg("claude")))
    rs = M.make_server(r, 0)
    threading.Thread(target=rs.serve_forever, daemon=True).start()
    assert "claude" in post("http://127.0.0.1:%d" % rs.server_address[1], CHAT)[2]
    for s in (so, su, rs):
        s.shutdown()


def test_breaker_opens_after_three_codex_failures(env3):
    r, base, omni, cdx, up, d = env3
    for i in range(5):
        omni.replies.append((200, msg("")))
        cdx.replies.append((503, {"error": {}}))
        up.replies.append((200, msg("c")))
        post(base, {**CHAT, "messages": [U("frage %d?" % i)]})
    assert len(cdx.log) == 3 and r.stats()["breakers"]["codex"]["open"] is True


def test_no_upstream_codex_before_giving_up(tmp_path):
    so, omni = serve("Omni")
    sc, cdx = serve("Cdx")
    kf, tf = tmp_path / "k", tmp_path / "t"
    kf.write_text(SECRET)
    tf.write_text(TOKEN)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="none", key_files=[str(kf)], state=str(tmp_path),
                 codex_url="http://127.0.0.1:%d" % sc.server_address[1], codex_token_files=[str(tf)])
    omni.replies += [(200, msg("")), (200, msg(""))]
    cdx.replies.append((200, cc("rettung")))
    kind, val, h = r.handle(CHAT)
    assert val["content"][0]["text"] == "rettung"
    so.shutdown(); sc.shutdown()


def test_against_the_real_adapter_with_fake_transport(tmp_path):
    """router -> REAL adapter code (Provider, fake transport, own temp home + token) -> answer; proves the wire format and the token header fit"""
    pm = M.provider_mod()
    assert pm is not None
    home = str(tmp_path / "home")
    pm.init_home(home)
    prov = pm.Provider(home, pm.FakeTransport(lambda p, t: "Antwort vom Attrappen-ChatGPT"), cfg={"min_interval_s": 0})
    srv = pm.make_server(prov, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    so, omni = serve("Omni")
    kf = tmp_path / "k"
    kf.write_text(SECRET)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="none", key_files=[str(kf)], state=str(tmp_path / "st"),
                 codex_url="http://127.0.0.1:%d" % srv.server_address[1], codex_token_files=[os.path.join(home, "token")])
    omni.replies += [(200, msg("")), (200, msg(""))]      # no upstream: omnipool retries once with another class
    kind, val, h = r.handle({**CHAT, "system": "Sei kurz.", "messages": [U("Frage eins?"), {"role": "assistant", "content": "ok"}, U("Frage zwei?")]})
    assert val["content"][0]["text"] == "Antwort vom Attrappen-ChatGPT" and h["X-Mgd-Stage"] == "codex"
    r.codex_token_files = [str(tmp_path / "gibtsnicht")]            # wrong/missing token -> 401 -> a clean failure, not an exception
    omni.replies += [(200, msg("")), (200, msg(""))]
    kind, val, h = r.handle({**CHAT, "messages": [U("noch eine?")]})
    assert h.get("X-Mgd-Stage") != "codex" and h.get("X-Mgd-Gate") and r.stats()["by_stage"]["codex"]["fail"] == 1
    srv.shutdown(); so.shutdown()


# ---- stage 4: smallh (omnipool model omnipool-smallh, last fallback, always answers)
def test_claude_429_goes_to_smallh_which_answers(env3):
    r, base, omni, cdx, up, d = env3
    up.replies.append((429, {"type": "error", "error": {"type": "rate_limit_error", "message": "limit"}}))
    omni.replies.append((200, msg("kleine Antwort")))
    st, h, raw = post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("mach was " + PROMPT)]})
    assert st == 200 and "kleine Antwort" in raw and h.get("X-Mgd-Stage") == "smallh"
    assert omni.log[0]["body"]["model"] == "omnipool-smallh" and omni.log[0]["body"]["tools"] == TOOL and not cdx.log
    s = r.stats()
    assert s["by_stage"]["smallh"]["served"] == 1 and s["by_stage"]["claude"]["fail"] == 1
    led = [json.loads(x) for x in open(os.path.join(d, "ledger.jsonl"))]
    assert led[-1]["stage"] == "smallh" and led[-1]["fallback"] is True and "claude:http429" in led[-1]["trail"]
    assert PROMPT not in open(os.path.join(d, "ledger.jsonl")).read()


def test_claude_500_and_streaming_and_unreachable_go_to_smallh(env3):
    r, base, omni, cdx, up, d = env3
    up.replies.append((529, {"type": "error", "error": {"type": "overloaded_error"}}))
    omni.replies.append((200, msg("stream von klein")))
    st, h, raw = post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]}, stream=True)
    assert h["Content-Type"].startswith("text/event-stream") and "stream von klein" in raw
    r.upstream = "http://127.0.0.1:1"                                  # nobody listens: connection refused before any byte
    omni.replies.append((200, msg("auch offline")))
    assert "auch offline" in post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("y")]})[2]


def test_claude_client_error_is_relayed_not_replaced(env3):
    r, base, omni, cdx, up, d = env3
    up.replies.append((400, {"type": "error", "error": {"type": "invalid_request_error", "message": "kaputt"}}))
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]})
    assert e.value.code == 400 and not omni.log


def test_all_four_dead_gives_clean_503(env3):
    r, base, omni, cdx, up, d = env3
    up.replies.append((429, {"error": {}}))
    omni.replies += [(503, {"error": "x"}), (503, {"error": "x"})]
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]})
    assert e.value.code == 503 and json.loads(e.value.read())["type"] == "error"
    t = r.stats()
    assert t["by_stage"]["smallh"]["fail"] == 1 and t["by_stage"]["smallh"]["served"] == 0


def test_chat_all_stages_walk_in_order_codex_budget_empty_then_smallh(env3):
    r, base, omni, cdx, up, d = env3
    omni.replies += [(200, msg("")), (200, msg("letzte Rettung"))]
    cdx.replies.append((429, {"error": {"type": "rate_limited", "scope": "day"}}))
    up.replies.append((429, {"error": {}}))
    assert "letzte Rettung" in post(base, CHAT)[2]
    assert [x["body"]["model"] for x in omni.log][-1] == "omnipool-smallh" and len(cdx.log) == 1 and len(up.log) == 1


def test_smallh_empty_answer_is_a_failure_only_nonempty_is_checked(env3):
    r, base, omni, cdx, up, d = env3
    up.replies.append((429, {"error": {}}))
    omni.replies.append((200, msg("")))
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]})
    assert e.value.code == 503
    up.replies.append((429, {"error": {}}))
    omni.replies.append((200, msg("kurz")))                              # even a weak/short answer passes (no quality gate)
    assert "kurz" in post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]})[2]


def test_level0_never_substitutes_smallh(env3):
    r, base, omni, cdx, up, d = env3
    open(os.path.join(d, "level"), "w").write("0")
    up.replies.append((429, {"error": {"type": "rate_limit_error"}}))
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, CHAT)
    assert e.value.code == 503 and not omni.log


def test_chain_file_order_for_smallh(env3):
    r, base, omni, cdx, up, d = env3
    json.dump(["omnipool", "claude"], open(os.path.join(d, "chain.json"), "w"))     # no smallh: Claude 429 is relayed to the client as is
    up.replies.append((429, {"error": {"type": "rate_limit_error"}}))
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("x")]})
    assert e.value.code == 429 and not omni.log
    json.dump(["smallh", "claude"], open(os.path.join(d, "chain.json"), "w"))       # smallh first: it simply answers first
    omni.replies.append((200, msg("klein zuerst")))
    assert "klein zuerst" in post(base, CHAT)[2] and len(up.log) == 1
    assert r.chain() == ["smallh", "claude"]
    json.dump(["claude", "smallh", "omnipool"], open(os.path.join(d, "chain.json"), "w"))
    up.replies.append((429, {"error": {}}))
    omni.replies.append((200, msg("danach klein")))
    assert "danach klein" in post(base, CHAT)[2]
