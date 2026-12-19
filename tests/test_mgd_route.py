"""Tests for route/mgd_route.py. A dummy omnipool and a dummy upstream (real Claude) run on loopback; no real pool, no real key."""
import json, os, sys, threading, http.server, urllib.request, tempfile
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "route"))
import mgd_route as M

SECRET = "OMNI-SECRET-TEST-KEY"
CLIENT_AUTH = "Bearer CLIENT-OAUTH-TEST"


def msg(text="pong", tin=10, tout=3, **kw):
    return {"id": "msg_x", "type": "message", "role": "assistant", "model": "m", "content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": tin, "output_tokens": tout}, **kw}


class Fake(http.server.BaseHTTPRequestHandler):
    log = None
    replies = None
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        type(self).log.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        rep = type(self).replies.pop(0) if type(self).replies else (200, msg())
        code, obj = rep
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        if type(self).__name__ == "Omni":
            self.send_header("X-Omnipool-Route", "nvidia/test-model")
        self.end_headers()
        self.wfile.write(raw)


def serve(name):
    cls = type(name, (Fake,), {"log": [], "replies": []})
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), cls)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, cls


@pytest.fixture()
def env():
    so, omni = serve("Omni")
    su, up = serve("Up")
    d = tempfile.mkdtemp()
    kf = os.path.join(d, "omni.key")
    open(kf, "w").write(SECRET)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="http://127.0.0.1:%d" % su.server_address[1], level=2, key_files=[kf], state=d)
    rs = M.make_server(r, 0)
    threading.Thread(target=rs.serve_forever, daemon=True).start()
    yield r, "http://127.0.0.1:%d" % rs.server_address[1], omni, up
    for s in (so, su, rs):
        s.shutdown()


def post(base, body, stream=False):
    req = urllib.request.Request(base + "/v1/messages", json.dumps({**body, **({"stream": True} if stream else {})}).encode(),
                                 {"content-type": "application/json", "authorization": CLIENT_AUTH, "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, dict(r.headers), r.read().decode()


U = lambda t: {"role": "user", "content": t}
TOOL = [{"name": "Bash", "description": "d", "input_schema": {"type": "object"}}]


# ---- decide (pure)
def test_decide_haiku_no_tools_is_free():
    assert M.decide({"model": "claude-haiku-4-5", "messages": [U("Titel fuer diese Sitzung")]}, 1)["tier"] == "free"


def test_decide_level0_always_claude():
    assert M.decide({"model": "claude-haiku-4-5", "messages": [U("hi")]}, 0)["tier"] == "claude"


def test_decide_tools_main_loop_stays_claude_below_level3():
    b = {"model": "claude-opus-5-5", "tools": TOOL, "messages": [U("liste die Dateien")]}
    assert M.decide(b, 2)["tier"] == "claude" and M.decide(b, 3)["tier"] == "free" and M.decide(b, 3)["klass"] == "tool"


def test_decide_hard_words_never_free_even_level3():
    b = {"model": "claude-sonnet-5-5", "tools": TOOL, "messages": [U("Refactor die Architektur")]}
    assert M.decide(b, 3)["tier"] == "claude"


def test_decide_thinking_and_images_stay_claude():
    assert M.decide({"model": "claude-haiku-4-5", "thinking": {"type": "enabled"}, "messages": [U("x")]}, 3)["tier"] == "claude"
    img = {"role": "user", "content": [{"type": "image", "source": {}}, {"type": "text", "text": "was ist das"}]}
    assert M.decide({"model": "claude-haiku-4-5", "messages": [img]}, 3)["tier"] == "claude"


def test_decide_simple_sonnet_without_tools_level2_free_but_long_not():
    assert M.decide({"model": "claude-sonnet-5-5", "messages": [U("Was ist die Hauptstadt von Oesterreich?")]}, 2)["tier"] == "free"
    assert M.decide({"model": "claude-sonnet-5-5", "messages": [U("x" * 3000)]}, 2)["tier"] == "claude"


def test_decide_no_upstream_everything_free():
    assert M.decide({"model": "claude-opus-5-5", "tools": TOOL, "messages": [U("Refactor")]}, 0, has_upstream=False)["tier"] == "free"


def test_klass_rules():
    assert M.klass_of({"messages": [U("def foo(): pass")]}) == "code"
    assert M.klass_of({"messages": [U("Gib mir json")]}) == "json"
    assert M.klass_of({"messages": [U("Wie spät ist es und was machen wir")]}) == "de"
    assert M.klass_of({"tools": TOOL, "messages": [U("x")]}) == "tool"


# ---- trim (pure)
def test_trim_cuts_big_tool_results_and_old_history_only_at_human_turn():
    msgs = [U("start")]
    for i in range(30):
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": "t%d" % i, "name": "Bash", "input": {}}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": "y" * 9000, "cache_control": {"type": "ephemeral"}}]}]
    msgs.append(U("jetzt"))
    b, saved = M.trim({"messages": msgs, "model": "m"})
    assert saved > 100000 and b["messages"][0]["content"] == "jetzt"
    assert "cache_control" not in json.dumps(b)
    assert all(not isinstance(m["content"], list) or m["content"][0].get("type") != "tool_result" for m in b["messages"][:1])


def test_trim_does_not_mutate_input():
    body = {"messages": [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "z" * 9000}]}]}
    M.trim(body)
    assert len(body["messages"][0]["content"][0]["content"]) == 9000


# ---- gate
def test_gate():
    b = {"tools": TOOL, "max_tokens": 100, "messages": [U("x")]}
    assert M.gate(msg("ok"), b)[0]
    assert M.gate(msg(""), b) == (False, "empty")
    assert M.gate(msg("a <channel|> b"), b)[1] == "thought-leak"
    bad = msg("", content=[{"type": "tool_use", "id": "1", "name": "Nope", "input": {}}])
    bad["content"] = [{"type": "tool_use", "id": "1", "name": "Nope", "input": {}}]
    assert M.gate(bad, b) == (False, "bad-tool-call")
    assert M.gate(msg("fertig"), {"messages": [U("antworte als JSON")]})[1] == "json-missing"


def test_sse_roundtrip_has_events():
    raw = M.sse(msg("hallo")).decode()
    assert "message_start" in raw and "hallo" in raw and raw.rstrip().endswith('{"type": "message_stop"}')


# ---- end to end with dummies
def test_free_route_uses_omni_key_not_client_auth_and_class_model(env):
    r, base, omni, up = env
    omni.replies.append((200, msg("Wien")))
    st, h, raw = post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("Hauptstadt von Oesterreich?")]})
    js = json.loads(raw)
    assert st == 200 and js["content"][0]["text"] == "Wien" and js["model"] == "claude-haiku-4-5"
    assert not up.log
    sent = omni.log[0]
    assert sent["headers"]["x-api-key"] == SECRET and "authorization" not in sent["headers"]
    assert sent["body"]["model"] == "omnipool-de" or sent["body"]["model"].startswith("omnipool-")
    assert sent["body"]["stream"] is False
    assert h.get("X-Mgd-Route") == "nvidia/test-model"


def test_claude_route_forwards_client_auth_unchanged_and_never_omni_key(env):
    r, base, omni, up = env
    up.replies.append((200, msg("antwort vom Claude", tin=100, tout=7)))
    st, h, raw = post(base, {"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("mach was")]})
    assert st == 200 and "Claude" in raw and not omni.log
    assert up.log[0]["headers"]["authorization"] == CLIENT_AUTH
    assert SECRET not in json.dumps(up.log)
    assert r.ledger.stats()["totals"]["claude"] == 1


def test_gate_failure_escalates_to_upstream(env):
    r, base, omni, up = env
    omni.replies.append((200, msg("")))
    up.replies.append((200, msg("echt")))
    st, h, raw = post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("hi")]})
    assert "echt" in raw and len(omni.log) == 1 and len(up.log) == 1
    t = r.ledger.stats()["totals"]
    assert t["escalated"] == 1 and t["gate_fail"] == 1 and h.get("X-Mgd-Escalated") == "empty"


def test_omni_down_escalates(env):
    r, base, omni, up = env
    omni.replies.append((503, {"error": "x"}))
    up.replies.append((200, msg("rettung")))
    assert "rettung" in post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("hi")]})[2]


def test_stream_request_free_returns_sse(env):
    r, base, omni, up = env
    omni.replies.append((200, msg("streamtext")))
    st, h, raw = post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("hi")]}, stream=True)
    assert h["Content-Type"].startswith("text/event-stream") and "streamtext" in raw and omni.log[0]["body"]["stream"] is False


def test_cache_identical_request_second_time_no_omni_call(env):
    r, base, omni, up = env
    omni.replies.append((200, msg("einmal")))
    b = {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("Cache bitte")]}
    post(base, b)
    st, h, raw = post(base, b)
    assert "einmal" in raw and len(omni.log) == 1 and h.get("X-Mgd-Route") == "cache"
    assert r.ledger.stats()["totals"]["cache"] == 1


def test_cache_not_used_for_tool_requests_and_expires():
    c = M.Cache(ttl=10, clock=lambda: 100.0)
    c.put("k", msg("a"))
    assert c.get("k")["content"][0]["text"] == "a"
    c.clock = lambda: 200.0
    assert c.get("k") is None


def test_level_file_overrides_and_level0_passes_everything(env):
    r, base, omni, up = env
    open(os.path.join(r.state, "level"), "w").write("0")
    up.replies.append((200, msg("claude")))
    post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("hi")]})
    assert not omni.log and len(up.log) == 1


def test_non_messages_paths_are_passed_through(env):
    r, base, omni, up = env
    req = urllib.request.Request(base + "/v1/messages/count_tokens", json.dumps({"messages": []}).encode(), {"content-type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
    assert up.log[0]["path"] == "/v1/messages/count_tokens" and not omni.log


def test_stats_endpoint_and_ledger_has_no_prompt_text_or_key(env):
    r, base, omni, up = env
    omni.replies.append((200, msg("Wien", tin=1000, tout=100)))
    post(base, {"model": "claude-haiku-4-5", "max_tokens": 50, "messages": [U("GEHEIMER-PROMPT-TEXT")]})
    s = json.load(urllib.request.urlopen(base + "/route/stats"))
    assert s["totals"]["free"] == 1 and s["totals"]["saved_usd_est"] > 0 and "nvidia/test-model" in s["by_route"]
    led = open(os.path.join(r.state, "ledger.jsonl")).read()
    assert "GEHEIMER" not in led and SECRET not in led and "CLIENT-OAUTH" not in led


def test_no_upstream_mode_retries_other_class_then_returns_best(tmp_path):
    so, omni = serve("Omni")
    kf = tmp_path / "k"
    kf.write_text(SECRET)
    r = M.Router(omni_url="http://127.0.0.1:%d" % so.server_address[1], upstream="none", key_files=[str(kf)], state=str(tmp_path))
    omni.replies += [(200, msg("")), (200, msg("zweiter Versuch"))]
    kind, val, h = r.handle({"model": "claude-opus-5-5", "max_tokens": 50, "tools": TOOL, "messages": [U("mach")]})
    assert kind == "json" and val["content"][0]["text"] == "zweiter Versuch" and len(omni.log) == 2
    assert omni.log[0]["body"]["model"] == "omnipool-tool" and omni.log[1]["body"]["model"] != "omnipool-tool"
    so.shutdown()


def test_non_local_host_header_refused(env):
    r, base, omni, up = env
    req = urllib.request.Request(base + "/route/stats", headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    assert e.value.code == 403


# ---- bin/mgd-route-host on a COPY of a settings file (never the real one)
def test_host_switch_an_aus_roundtrip_touches_only_its_key(tmp_path, monkeypatch):
    import importlib.machinery, importlib.util
    set_p = tmp_path / "settings.json"
    set_p.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:8317", "X": "1"}, "model": "m", "hooks": {"a": [1]}}))
    monkeypatch.setenv("MGD_SETTINGS", str(set_p))
    monkeypatch.setenv("MGD_ROUTE_STATE", str(tmp_path / "st"))
    r = M.Router(upstream="none", state=str(tmp_path / "st2"))
    rs = M.make_server(r, 0)
    threading.Thread(target=rs.serve_forever, daemon=True).start()
    monkeypatch.setenv("MGD_ROUTE_PORT", str(rs.server_address[1]))
    path = os.path.join(os.path.dirname(__file__), "..", "bin", "mgd-route-host")
    loader = importlib.machinery.SourceFileLoader("mgd_route_host", path)
    spec = importlib.util.spec_from_loader("mgd_route_host", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    before = json.loads(set_p.read_text())
    assert mod.main(["an"]) == 0
    mid = json.loads(set_p.read_text())
    assert mid["env"]["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:%d" % rs.server_address[1] and mid["hooks"] == before["hooks"] and mid["env"]["X"] == "1"
    assert open(tmp_path / "st" / "upstream").read() == "http://127.0.0.1:8317"
    assert any(p.name.startswith("settings.json.mgd-route-bak-") for p in tmp_path.iterdir())
    assert mod.main(["aus"]) == 0
    assert json.loads(set_p.read_text()) == before
    rs.shutdown()


def test_host_switch_refuses_when_router_is_down(tmp_path, monkeypatch):
    import importlib.machinery, importlib.util
    set_p = tmp_path / "settings.json"
    set_p.write_text(json.dumps({"env": {}}))
    monkeypatch.setenv("MGD_SETTINGS", str(set_p))
    monkeypatch.setenv("MGD_ROUTE_STATE", str(tmp_path / "st"))
    monkeypatch.setenv("MGD_ROUTE_PORT", "1")
    path = os.path.join(os.path.dirname(__file__), "..", "bin", "mgd-route-host")
    loader = importlib.machinery.SourceFileLoader("mgd_route_host2", path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("mgd_route_host2", loader))
    loader.exec_module(mod)
    assert mod.main(["an"]) == 3 and json.loads(set_p.read_text()) == {"env": {}}
