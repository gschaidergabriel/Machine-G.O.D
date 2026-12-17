#!/usr/bin/env python3
"""Acceptance checks for bin/mgd-chatgpt-provider (ChatGPT as a free provider behind the omnipool). Written BEFORE the adapter.
Stand-in transports only: nothing here talks to ChatGPT, a browser, a codex binary or the network except loopback on an ephemeral port.
Spec: docs/umzug/chatgpt-bruecke.md. Standalone: prints {check: [PASS|FAIL, detail]} JSON and ends with CHATGPT_PROVIDER_OK when all pass."""
import importlib.machinery, importlib.util, json, os, re, shutil, stat, sys, tempfile, threading, time, traceback, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "bin", "mgd-chatgpt-provider")
loader = importlib.machinery.SourceFileLoader("mgd_chatgpt_provider", SRC)
spec = importlib.util.spec_from_loader("mgd_chatgpt_provider", loader)
P = importlib.util.module_from_spec(spec)
loader.exec_module(P)

KEEP = []
FAKE_SECRET = "sk-" + "A1b2C3d4E5f6G7h8I9j0K1l2"      # test value, built in two parts so no scanner trips on this file
T = [1000000.0]


def home():
    d = tempfile.mkdtemp(prefix="cgp-")
    KEEP.append(d)
    return d


def mk(fn=None, **cfg):
    h = home()
    seen = []

    def ask(prompt, timeout):
        seen.append(prompt)
        return fn(prompt, timeout) if fn else "OK"
    prov = P.Provider(h, P.FakeTransport(ask), clock=lambda: T[0], cfg=cfg or None)
    return prov, h, seen


def oa(text="Reply with OK", model="chatplus/chat", **extra):
    return json.dumps(dict({"model": model, "messages": [{"role": "user", "content": text}]}, **extra)).encode()


def post(prov, path, body, headers=None):
    return prov.handle("POST", path, dict(headers or {}, host="127.0.0.1:1"), body)


def test_redact_removes_secret_shapes_and_leaves_plain_text():
    t = "key %s and Bearer abcdefghijklmnopqrstuvwxyz0123 and password=hunter2hunter2 and eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop" % FAKE_SECRET
    t += "\n-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkq\n-----END PRIVATE KEY-----\nplain sentence stays"
    out, n = P.redact(t)
    assert FAKE_SECRET not in out and "hunter2hunter2" not in out and "MIIEvQ" not in out and "eyJhbGci" not in out and "abcdefghijklmnopqrstuvwxyz0123" not in out, out
    assert "plain sentence stays" in out and n >= 5, (n, out)
    assert P.redact("Wie wird das Wetter morgen in Graz?") == ("Wie wird das Wetter morgen in Graz?", 0)


def test_private_material_is_refused_not_sent():
    for bad in ("[retina:screen] 12:00 window title: Bank", "okulus frame 33 camera zufahrt cam_id=3 person erkannt",
                "From: a@b.at\nTo: c@d.at\nSubject: Rechnung\nReceived: by mx\nbody", "WhatsApp-Chat mit Max: [12.11., 10:01] Max: hallo", "kamera-clip /home/x/clips/2026.mp4 Gast"):
        why = P.private_reason(bad)
        assert why, bad
    assert P.private_reason("Erklaere mir den Unterschied zwischen TCP und UDP.") is None
    assert P.private_reason("hello", origin="retina") and P.private_reason("hello", origin="camera") and P.private_reason("hello", origin="mail") and P.private_reason("hello", origin="whatsapp")
    assert P.private_reason("hello", origin="docs") is None
    prov, h, seen = mk()
    st, d = post(prov, "/v1/chat/completions", oa("[retina:screen] was am Bildschirm steht"))
    assert st == 403 and d["error"]["type"] == "blocked_private" and not seen
    st, d = post(prov, "/v1/chat/completions", oa("hi"), {"x-mgd-origin": "camera"})
    assert st == 403 and not seen


def test_work_mode_is_never_reachable():
    prov, h, seen = mk()
    for model in ("chatplus/work", "chatplus/codex", "chatplus/thinking", "chatplus/agent", "chatplus/deep-research", "chatgpt/codex", "chatgpt/chat"):
        st, d = post(prov, "/v1/chat/completions", oa("hi", model=model))
        assert st in (400, 403, 404), (model, st)
    st, d = post(prov, "/v1/chat/completions", oa("hi", metadata={"mode": "work", "gate": "g-1"}))
    assert st == 403 and d["error"]["type"] == "work_requires_gate", d
    st, d = post(prov, "/v1/chat/completions", oa("hi"), {"x-mgd-mode": "work", "x-mgd-gate": "g-1"})
    assert st == 403 and d["error"]["type"] == "work_requires_gate"
    assert not seen
    st, d = prov.handle("GET", "/v1/models", {"host": "127.0.0.1:1"}, b"")
    assert st == 200 and [m["id"] for m in d["data"]] == ["chat"], d


def test_tools_are_not_supported_so_the_omnipool_moves_on():
    prov, h, seen = mk()
    st, d = post(prov, "/v1/chat/completions", oa("hi", tools=[{"type": "function", "function": {"name": "x"}}]))
    assert st == 400 and d["error"]["type"] == "tools_unsupported" and not seen
    st, d = post(prov, "/v1/messages", json.dumps({"model": "chatplus/chat", "max_tokens": 10, "tools": [{"name": "x"}], "messages": [{"role": "user", "content": "hi"}]}).encode())
    assert st == 400 and d["type"] == "error" and d["error"]["type"] == "tools_unsupported"


def test_budget_per_hour_and_day_slides_and_persists():
    prov, h, seen = mk(per_hour=3, per_day=5, min_interval_s=0)
    T[0] = 2000000.0
    for i in range(3):
        assert post(prov, "/v1/chat/completions", oa("q%d" % i))[0] == 200
    st, d = post(prov, "/v1/chat/completions", oa("q4"))
    assert st == 429 and d["error"]["type"] == "rate_limited" and d["error"]["scope"] == "hour", d
    prov2 = P.Provider(h, P.FakeTransport(lambda p, t: "OK"), clock=lambda: T[0], cfg=dict(per_hour=3, per_day=5, min_interval_s=0))
    assert post(prov2, "/v1/chat/completions", oa("q5"))[0] == 429, "budget must survive a restart"
    T[0] += 3601
    assert post(prov2, "/v1/chat/completions", oa("q6"))[0] == 200 and post(prov2, "/v1/chat/completions", oa("q7"))[0] == 200
    st, d = post(prov2, "/v1/chat/completions", oa("q8"))
    assert st == 429 and d["error"]["scope"] == "day", d
    T[0] += 86400


def test_min_interval_and_busy():
    prov, h, seen = mk(per_hour=50, per_day=500, min_interval_s=10)
    T[0] = 3000000.0
    assert post(prov, "/v1/chat/completions", oa("a"))[0] == 200
    st, d = post(prov, "/v1/chat/completions", oa("b"))
    assert st == 429 and d["error"]["scope"] == "interval"
    gate, started, res = threading.Event(), threading.Event(), {}

    def slow(p, t):
        started.set()
        gate.wait(5)
        return "late"
    prov2, h2, _ = mk(slow, per_hour=50, per_day=500, min_interval_s=0)
    th = threading.Thread(target=lambda: res.update(first=post(prov2, "/v1/chat/completions", oa("one"))))
    th.start()
    assert started.wait(5)
    st, d = post(prov2, "/v1/chat/completions", oa("two"))
    gate.set()
    th.join(5)
    assert st == 429 and d["error"]["scope"] == "busy" and res["first"][0] == 200


def test_prompt_size_cap_and_secret_never_reaches_the_transport():
    prov, h, seen = mk(max_prompt_chars=500, min_interval_s=0)
    T[0] = 4000000.0
    st, d = post(prov, "/v1/chat/completions", oa("x" * 5000))
    assert st == 413 and d["error"]["type"] == "prompt_too_large" and not seen
    st, d = post(prov, "/v1/chat/completions", oa("my key is %s please explain" % FAKE_SECRET))
    assert st == 200 and seen and FAKE_SECRET not in seen[-1] and "please explain" in seen[-1], seen
    assert d["choices"][0]["message"]["content"] == "OK" and d["usage"]["prompt_tokens"] > 0


def test_openai_and_anthropic_shapes_and_stream():
    prov, h, seen = mk(lambda p, t: "pong", min_interval_s=0, per_hour=99, per_day=999)
    T[0] = 5000000.0
    st, d = post(prov, "/v1/chat/completions", json.dumps({"model": "chatplus/chat", "messages": [{"role": "system", "content": "be short"}, {"role": "user", "content": "ping"}]}).encode())
    assert st == 200 and d["object"] == "chat.completion" and d["choices"][0]["message"] == {"role": "assistant", "content": "pong"} and d["choices"][0]["finish_reason"] == "stop"
    assert "be short" in seen[-1] and "ping" in seen[-1]
    st, d = post(prov, "/v1/messages", json.dumps({"model": "chatplus/chat", "max_tokens": 50, "system": [{"type": "text", "text": "sys!"}], "messages": [{"role": "user", "content": [{"type": "text", "text": "ping2"}]}]}).encode())
    assert st == 200 and d["type"] == "message" and d["role"] == "assistant" and d["content"] == [{"type": "text", "text": "pong"}] and d["stop_reason"] == "end_turn", d
    assert "sys!" in seen[-1] and "ping2" in seen[-1]
    st, d = post(prov, "/v1/chat/completions", oa("ping3", stream=True))
    assert st == 200 and isinstance(d, P.Stream), type(d)
    body = b"".join(d.chunks()).decode()
    assert body.startswith("data: ") and body.rstrip().endswith("data: [DONE]") and "pong" in body
    st, d = post(prov, "/v1/chat/completions", b"{not json")
    assert st == 400
    st, d = post(prov, "/v1/chat/completions", json.dumps({"model": "chatplus/chat", "messages": []}).encode())
    assert st == 400
    assert prov.handle("GET", "/nope", {"host": "127.0.0.1:1"}, b"")[0] == 404


def test_short_identical_requests_come_from_a_cache_so_omnipool_probes_cost_nothing():
    n = []
    prov, h, seen = mk(lambda p, t: n.append(1) or "OK", min_interval_s=0, per_hour=2, per_day=9, cache_ttl_s=600)
    T[0] = 8000000.0
    for _ in range(4):
        st, d = post(prov, "/v1/chat/completions", oa("Reply with exactly: OK"))
        assert st == 200
    assert len(n) == 1 and d["mgd_cached"] is True, (len(n), d)
    T[0] += 601
    assert post(prov, "/v1/chat/completions", oa("Reply with exactly: OK"))[0] == 200 and len(n) == 2, "expired entry asks again"
    long_q = "Erklaere ausfuehrlich " + "x" * 300
    assert post(prov, "/v1/chat/completions", oa(long_q))[0] == 429 or len(n) == 2, "long prompts never come from a cache"
    prov2, h2, _ = mk(lambda p, t: n.append(1) or "OK2", min_interval_s=0, per_hour=9, per_day=99, cache_ttl_s=600)
    n.clear()
    post(prov2, "/v1/chat/completions", oa(long_q)), post(prov2, "/v1/chat/completions", oa(long_q))
    assert len(n) == 2
    rows = [json.loads(x) for x in open(os.path.join(h, "audit.jsonl")) if x.strip()]
    assert any(r["why"] == "cache" for r in rows)
    assert not any("Reply with exactly" in open(os.path.join(dp, f), errors="replace").read() for dp, _, fs in os.walk(h) for f in fs), "the cache lives in RAM only"


def test_kill_switch_and_fail_open():
    prov, h, seen = mk(min_interval_s=0, per_hour=99, per_day=999)
    T[0] = 6000000.0
    open(os.path.join(h, "AUS"), "w").close()
    st, d = post(prov, "/v1/chat/completions", oa("hi"))
    assert st == 503 and d["error"]["type"] == "provider_off" and not seen
    assert prov.handle("GET", "/health", {"host": "127.0.0.1:1"}, b"")[1]["off"] is True
    os.remove(os.path.join(h, "AUS"))

    def boom(p, t):
        raise P.TransportDown("no runner")
    prov2, h2, _ = mk(boom, min_interval_s=0, per_hour=99, per_day=999)
    st, d = post(prov2, "/v1/chat/completions", oa("hi"))
    assert st == 503 and d["error"]["type"] == "provider_unavailable"

    def weird(p, t):
        raise ValueError("bug inside the transport")
    prov3, _, _ = mk(weird, min_interval_s=0, per_hour=99, per_day=999)
    assert post(prov3, "/v1/chat/completions", oa("hi"))[0] == 503, "any internal error is a clean 503, never a crash"

    def late(p, t):
        raise P.TransportTimeout("slow")
    prov4, _, _ = mk(late, min_interval_s=0, per_hour=99, per_day=999)
    assert post(prov4, "/v1/chat/completions", oa("hi"))[0] == 504
    prov5, _, _ = mk(lambda p, t: "   ", min_interval_s=0, per_hour=99, per_day=999)
    assert post(prov5, "/v1/chat/completions", oa("hi"))[0] == 502, "an empty answer is not an answer"


def test_spool_transport_needs_a_live_runner_and_carries_only_redacted_text():
    h = home()
    tr = P.SpoolTransport(h, clock=time.time, alive_s=30, poll_s=0.02)
    t0 = time.time()
    try:
        tr.ask("hi", 5)
        assert False, "must fail fast without a runner"
    except P.TransportDown:
        assert time.time() - t0 < 1.0
    P.runner_heartbeat(h)
    got = {}

    def runner():
        for _ in range(200):
            job = P.runner_next(h)
            if job:
                got["job"] = job
                P.runner_answer(h, job["id"], "Antwort vom Runner")
                return
            time.sleep(0.02)
    th = threading.Thread(target=runner)
    th.start()
    prompt, _ = P.redact("bitte %s erklaeren" % FAKE_SECRET)
    out = tr.ask(prompt, 5)
    th.join(5)
    assert out == "Antwort vom Runner" and "job" in got
    blob = json.dumps(got["job"])
    assert FAKE_SECRET not in blob and got["job"]["mode"] == "chat" and got["job"]["purpose"], blob
    assert P.runner_next(h) is None, "a job is claimed once"
    tr2 = P.SpoolTransport(h, clock=time.time, alive_s=30, poll_s=0.02)
    try:
        tr2.ask("nobody answers", 0.3)
        assert False
    except P.TransportTimeout:
        pass
    assert not os.listdir(os.path.join(h, "spool", "req")), "an abandoned request is withdrawn"


def test_codex_transport_is_off_until_the_owner_sets_the_flag():
    h = home()
    fake = os.path.join(h, "fake-codex")
    open(fake, "w").write("#!/bin/sh\ncat >/dev/null\necho 'codex says OK'\n")
    os.chmod(fake, 0o700)
    tr = P.CodexTransport(h, cmd=[fake])
    try:
        tr.ask("hi", 5)
        assert False, "must refuse without CODEX_OK"
    except P.TransportDown as e:
        assert "CODEX_OK" in str(e)
    open(os.path.join(h, "CODEX_OK"), "w").close()
    assert tr.ask("hi", 5).strip() == "codex says OK"
    os.remove(fake)
    try:
        tr.ask("hi", 5)
        assert False
    except P.TransportDown:
        pass


def test_audit_and_state_hold_no_text_and_no_secret():
    prov, h, seen = mk(lambda p, t: "antwort mit geheimem Inhalt 4711", min_interval_s=0, per_hour=99, per_day=999)
    T[0] = 7000000.0
    post(prov, "/v1/chat/completions", oa("frage mit %s und Privatem 0815" % FAKE_SECRET))
    post(prov, "/v1/chat/completions", oa("[retina:screen] x"))
    blob = ""
    for dp, _, fs in os.walk(h):
        for f in fs:
            blob += open(os.path.join(dp, f), errors="replace").read()
    assert FAKE_SECRET not in blob and "0815" not in blob and "4711" not in blob and "geheimem" not in blob, "no prompt or answer text on disk"
    rows = [json.loads(x) for x in open(os.path.join(h, "audit.jsonl")) if x.strip()]
    assert len(rows) == 2 and rows[0]["ok"] is True and rows[0]["len_in"] > 0 and re.fullmatch(r"[0-9a-f]{12}", rows[0]["h"]) and rows[1]["why"] == "blocked_private", rows


def test_http_server_is_loopback_only_checks_host_and_token():
    try:
        P.serve_check_bind("0.0.0.0")
        assert False
    except ValueError:
        pass
    for ok in ("127.0.0.1", "::1", "localhost"):
        P.serve_check_bind(ok)
    h = home()
    prov = P.Provider(h, P.FakeTransport(lambda p, t: "pong"), cfg=dict(min_interval_s=0, per_hour=99, per_day=999))
    srv = P.make_server(prov, "127.0.0.1", 0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        def req(path, body=None, headers=None):
            r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=body, headers=headers or {})
            try:
                with urllib.request.urlopen(r, timeout=5) as x:
                    return x.status, x.read().decode()
            except urllib.error.HTTPError as e:
                return e.code, e.read().decode()
        st, b = req("/health")
        assert st == 200 and json.loads(b)["ok"] is True
        st, b = req("/v1/chat/completions", oa("ping"), {"content-type": "application/json"})
        assert st == 200 and json.loads(b)["choices"][0]["message"]["content"] == "pong"
        st, b = req("/health", headers={"Host": "evil.example:80"})
        assert st == 403, "DNS-rebinding style Host header must be refused"
        tok = os.path.join(h, "token")
        open(tok, "w").write("local-test-token-value\n")
        os.chmod(tok, 0o600)
        assert req("/v1/chat/completions", oa("ping"), {"content-type": "application/json"})[0] == 401
        assert req("/v1/chat/completions", oa("ping"), {"content-type": "application/json", "x-api-key": "local-test-token-value"})[0] == 200
        assert req("/v1/chat/completions", oa("ping"), {"content-type": "application/json", "Authorization": "Bearer local-test-token-value"})[0] == 200
        assert req("/v1/chat/completions", oa("ping"), {"content-type": "application/json", "x-api-key": "wrong"})[0] == 401
        assert req("/health")[0] == 200, "health stays open on loopback (no secret in it)"
    finally:
        srv.shutdown()
        srv.server_close()


def test_init_creates_private_token_and_state_dir_modes():
    h = os.path.join(home(), "state")
    P.init_home(h)
    assert stat.S_IMODE(os.stat(h).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(os.path.join(h, "token")).st_mode) == 0o600 and len(open(os.path.join(h, "token")).read().strip()) >= 32
    t1 = open(os.path.join(h, "token")).read()
    P.init_home(h)
    assert open(os.path.join(h, "token")).read() == t1, "init never rotates an existing token"


def test_source_has_no_key_like_string_and_no_network_beyond_loopback():
    src = open(SRC).read()
    assert not re.search(r"sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}", src)
    assert "0.0.0.0" in src and "serve_check_bind" in src
    assert not re.search(r"https?://(?!127\.0\.0\.1|localhost)[a-z]", src), "no outside URL in the adapter"
    assert "shell=True" not in src


# ---------------------------------------------------------------- chain transport (2026-12-10: B = runner first, A = codex automatically)
class Way:
    """stand-in way: name, alive flag, behaviour fn(prompt, timeout) -> text | raises"""
    def __init__(self, name, fn, alive=True):
        self.name, self.fn, self.up, self.calls, self.timeouts = name, fn, alive, 0, []

    def alive(self):
        return self.up

    def ask(self, prompt, timeout):
        self.calls += 1
        self.timeouts.append(timeout)
        return self.fn(prompt, timeout)


def _timeout(p, t):
    raise P.TransportTimeout("slow")


def _down(p, t):
    raise P.TransportDown("dead")


def chain(a, b, **cfg):
    """2026-12-10 (reversed): A = codex is PRIMARY, B = spool/runner is the FALLBACK. a, b are the stand-in ways"""
    h = home()
    pcfg = cfg.pop("pcfg", {})
    tr = P.ChainTransport([a, b], clock=lambda: T[0], **cfg)
    return P.Provider(h, tr, clock=lambda: T[0], cfg=dict({"min_interval_s": 0}, **pcfg)), tr, h


def test_chain_a_has_priority_and_b_is_not_touched():
    a, b = Way("codex", lambda p, t: "von A"), Way("spool", lambda p, t: "von B")
    prov, tr, h = chain(a, b)
    st, d = post(prov, "/v1/chat/completions", oa("Frage eins"))
    assert st == 200 and d["choices"][0]["message"]["content"] == "von A" and d["mgd_via"] == "codex", d
    assert a.calls == 1 and b.calls == 0
    s = prov.status()
    assert s["transport"] == "chain" and s["primary"] == "codex" and s["fallback_used"] == 0 and s["ways"]["codex"]["ok"] == 1, s


def test_chain_dead_slow_down_or_empty_a_falls_to_b():
    for name, afn, aalive in (("dead", lambda p, t: "x", False), ("slow", _timeout, True), ("error", _down, True), ("empty", lambda p, t: "   ", True),
                              ("boom", lambda p, t: 1 / 0, True)):
        a, b = Way("codex", afn, aalive), Way("spool", lambda p, t: "von B")
        prov, tr, h = chain(a, b)
        st, d = post(prov, "/v1/chat/completions", oa("Frage " + name))
        assert st == 200 and d["choices"][0]["message"]["content"] == "von B" and d["mgd_via"] == "spool", (name, st, d)
        assert b.calls == 1 and b.timeouts[0] >= 30, name
        assert prov.status()["fallback_used"] == 1
        ca = prov.status()["ways"]["codex"]
        assert (ca["skipped"] == 1) if name == "dead" else (ca["fail"] == 1), (name, ca)


def test_chain_b_without_live_runner_is_not_called_and_both_dead_is_503():
    a, b = Way("codex", _down), Way("spool", lambda p, t: "x", alive=False)
    prov, tr, h = chain(a, b)
    st, d = post(prov, "/v1/chat/completions", oa("beide tot"))
    assert st == 503 and d["error"]["type"] == "provider_unavailable" and b.calls == 0, (st, d)
    a, b = Way("codex", _timeout), Way("spool", _timeout)
    prov, tr, h = chain(a, b)
    assert post(prov, "/v1/chat/completions", oa("beide langsam"))[0] == 503
    a2, b2 = Way("codex", lambda p, t: "x", False), Way("spool", lambda p, t: "x", False)
    prov, tr, h = chain(a2, b2)
    st, d = post(prov, "/v1/chat/completions", oa("beide aus"))
    assert st == 503 and not a2.calls and not b2.calls and prov.status()["runner_alive"] is False


def test_chain_breaker_pauses_a_way_after_three_failures_for_ten_minutes():
    a, b = Way("codex", _down), Way("spool", lambda p, t: "von B")
    prov, tr, h = chain(a, b)
    for i in range(3):
        T[0] += 10
        assert post(prov, "/v1/chat/completions", oa("f%d" % i))[0] == 200
    assert a.calls == 3 and prov.status()["ways"]["codex"]["breaker_s"] > 0
    T[0] += 10
    post(prov, "/v1/chat/completions", oa("nach breaker"))
    assert a.calls == 3, "A is not tried while the breaker is open"
    T[0] += 700
    post(prov, "/v1/chat/completions", oa("nach pause"))
    assert a.calls == 4, "A is tried again after 10 minutes"
    a.fn = lambda p, t: "A wieder"
    T[0] += 10
    st, d = post(prov, "/v1/chat/completions", oa("a gesund"))
    assert d["mgd_via"] == "codex" and prov.status()["ways"]["codex"]["breaker_s"] == 0


def test_chain_budget_counts_one_per_request_even_with_fallback_and_work_stays_refused():
    a, b = Way("codex", _down), Way("spool", lambda p, t: "von B")
    prov, tr, h = chain(a, b, pcfg={"per_hour": 2, "per_day": 5})
    T[0] += 100
    assert post(prov, "/v1/chat/completions", oa("budget 1"))[0] == 200
    T[0] += 10
    assert post(prov, "/v1/chat/completions", oa("budget 2"))[0] == 200
    T[0] += 10
    st, d = post(prov, "/v1/chat/completions", oa("budget 3"))
    assert st == 429 and d["error"]["scope"] == "hour", d
    n = b.calls
    st, d = post(prov, "/v1/chat/completions", oa("hi", model="chatplus/codex"))
    assert st in (403, 404) and b.calls == n and a.calls == 2, "work/agent models never reach a way"
    st, d = post(prov, "/v1/chat/completions", oa("hi", tools=[{"type": "function"}]))
    assert st == 400 and b.calls == n


def test_chain_secrets_are_redacted_before_either_way_sees_them():
    seen = []
    a, b = Way("codex", lambda p, t: seen.append(p) or "ok"), Way("spool", lambda p, t: "ok")
    prov, tr, h = chain(a, b)
    st, d = post(prov, "/v1/chat/completions", oa("erklaere %s bitte" % FAKE_SECRET))
    assert st == 200 and seen and FAKE_SECRET not in seen[0]
    st, d = post(prov, "/v1/chat/completions", oa("[retina:screen] x"))
    assert st == 403 and len(seen) == 1


def test_chain_optional_hourly_cap_per_way_exhausted_primary_falls_to_fallback():
    a, b = Way("codex", lambda p, t: "von A"), Way("spool", lambda p, t: "von B")
    h = home()
    tr = P.ChainTransport([a, b], clock=lambda: T[0], caps={"codex": 2}, state_dir=h)
    prov = P.Provider(h, tr, clock=lambda: T[0], cfg={"min_interval_s": 0, "per_hour": 20})
    T[0] += 5000
    vias = []
    for i in range(3):
        T[0] += 10
        vias.append(post(prov, "/v1/chat/completions", oa("cap %d" % i))[1]["mgd_via"])
    assert vias == ["codex", "codex", "spool"], vias
    w = prov.status()["ways"]["codex"]
    assert w["cap_per_hour"] == 2 and w["used_last_hour"] == 2 and prov.status()["fallback_used"] == 1, w


def test_codex_way_is_tool_free_read_only_and_refuses_a_stream_with_tool_items():
    argv = P.codex_argv("codex")
    j = " ".join(argv)
    assert "--sandbox read-only" in j and "workspace-write" not in j and "danger" not in j and "--full-auto" not in j
    for f in ("shell_tool", "unified_exec", "view_image", "apps", "plugins", "browser_use", "computer_use"):
        assert "--disable %s" % f in j, f
    assert "--ephemeral" in argv and "--ignore-user-config" in argv and argv[-1] == "-"
    ok = '{"type":"item.completed","item":{"id":"i0","type":"agent_message","text":"OK"}}\n{"type":"turn.completed","usage":{}}'
    assert P.codex_parse(ok) == ("OK", None)
    bad = '{"type":"item.started","item":{"id":"i1","type":"command_execution","command":"ls"}}\n' + ok
    text, err = P.codex_parse(bad)
    assert text is None and "tool item" in err
    assert P.codex_parse('{"type":"turn.failed","error":{"message":"x"}}')[1]
    assert "Werkzeug" in P.CODEX_PREFIX


def test_default_transport_is_chain_with_codex_primary_then_spool_and_no_extra_cap():
    h = home()
    prov = P.build(h, "chain")
    assert prov.transport.name == "chain" and [w.name for w in prov.transport.ways] == ["codex", "spool"]
    assert prov.transport.fails == 3 and prov.transport.pause == 600 and not prov.transport.caps, "A may use the whole 20/h, 120/day budget"
    assert not prov.transport.alive(), "nothing alive without CODEX_OK and runner"
    assert prov.status()["primary"] == "codex"
    open(os.path.join(h, "CODEX_OK"), "w").close()
    assert P.build(h, "chain").transport.ways[0].alive() or os.path.exists(os.path.expanduser("~/omega/state/codex/OFF"))


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, indent=1))
    if rc == 0:
        print("CHATGPT_PROVIDER_OK")
    return rc


if __name__ == "__main__":
    sys.exit(main())
