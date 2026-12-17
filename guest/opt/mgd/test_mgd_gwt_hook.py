#!/usr/bin/env python3
"""Acceptance checks for mgd_gwt_hook.py (the guest hook pair that drives the GWT port from a live turn). Written BEFORE the module.
UserPromptSubmit: prompt -> retrieval candidates (none is fine: the router's signals still get their cycle) -> POST /api/gwt/cycle (shadow: inject nothing; active: one additionalContext line).
Stop: last assistant answer + the saved candidates -> POST /api/gwt/learn. Fail open: any error = empty output, exit 0, the turn is never blocked.
pytest: `pytest test_mgd_gwt_hook.py`; standalone (used by /api/gwt/selftest): `python3 test_mgd_gwt_hook.py` prints {check: [PASS|FAIL, detail]} JSON."""
import http.server, json, os, sys, tempfile, threading, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["HOME"] = tempfile.mkdtemp(prefix="gwt-hook-home-")   # 12.12.: the hook reads ~/.machine-god/gwt-vorstufe/ON; in the real guest that flag exists since the auto-arming, which made these checks hit /api/gwt/auswertung instead of /api/gwt/cycle: the test must not depend on the machine's home
import mgd_gwt_hook as H

RL2_OUT = """gate ok
PASS #1601 p=0.97 fin=1.91 cov=1.00 n=1 inv | invariant claycode_native.ALL_CROSS_ROOM_MACHINE_MESSAGES_US | ['machine']
PASS #1539 p=0.97 fin=1.91 cov=1.00 n=1 inv | law claycode_native.MACHINE_COORDINATION | ['machine']
FAIL #77 p=0.10 something | not a hit
random noise line
"""
PROMPT = "wo liegt das verzeichnis fuer die leihmich artikel bilder"


class Srv:
    """records POSTs, answers like /api/gwt/*"""

    def __init__(self, cycle_reply=None):
        self.seen, outer = [], self
        reply = cycle_reply or {"mode": "shadow", "injected": False, "line": "", "selected": [], "excluded": {}, "scored": []}

        class Hd(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                outer.seen.append((self.path, self.headers.get("X-MGD"), json.loads(self.rfile.read(n) or b"{}")))
                body = json.dumps(reply if self.path.endswith("/cycle") else {"cited": [], "uncited": [], "words": 1}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        try:
            self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        except PermissionError:
            # Socket-restricted runners can still check the complete urllib request.
            import io
            from unittest.mock import patch
            def respond(req, timeout):
                assert req.get_method() == "POST"
                self.seen.append((req.selector, req.get_header("X-mgd"), json.loads(req.data)))
                return io.BytesIO(json.dumps(reply if req.selector.endswith("/cycle") else
                                             {"cited": [], "uncited": [], "words": 1}).encode())
            self.url = "http://127.0.0.1"
            self.transport = patch.object(H.urllib.request, "urlopen", respond)
            self.transport.start()
            return
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        if hasattr(self, "transport"):
            self.transport.stop()
        else:
            self.httpd.shutdown()
            self.httpd.server_close()


def transcript(d, texts):
    p = os.path.join(d, "t.jsonl")
    with open(p, "w") as f:
        f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n")
        for t in texts:
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "x"}, {"type": "text", "text": t}]}}) + "\n")
    return p


def rl2(_prompt):
    return RL2_OUT


def test_parse_rl2_keeps_only_pass_lines_as_retrieval_candidates():
    c = H.parse_rl2(RL2_OUT)
    assert [x["id"] for x in c] == ["rl2:1601", "rl2:1539"], c
    assert all(x["source"] == "rl2" and x["producer"] == "retrieval" for x in c)
    assert "ALL_CROSS_ROOM_MACHINE_MESSAGES_US" in c[0]["payload"] and "p=0.97" not in c[0]["payload"]
    assert H.parse_rl2("") == [] and H.parse_rl2("nothing useful") == []


def test_parse_rl2_real_output_kinds_and_pipes_in_titles():
    real = "PASS #2290 p=0.74 fin=0.54 cov=0.41 n=2 paket | LeihMich: alle Bilder (leere Kacheln f | ['bilder', 'leihmich']\\ngate #349 p=0.55 fin=0.00 cov=0.00 n=0 projekt | x | []\\nPASS #10 p=0.8 fin=1 cov=1 n=1 thema | a | b inside | ['a']"
    c = H.parse_rl2(real.replace("\\n", "\n"))
    assert [x["id"] for x in c] == ["rl2:2290", "rl2:10"], c
    assert c[0]["payload"] == "LeihMich: alle Bilder (leere Kacheln f" and c[1]["payload"] == "a | b inside", c


def test_last_answer_is_the_text_of_the_last_assistant_message():
    with tempfile.TemporaryDirectory() as d:
        assert H.last_answer(transcript(d, ["first answer", "second answer about leihmich"])) == "second answer about leihmich"
        assert H.last_answer(os.path.join(d, "missing.jsonl")) == ""
        open(os.path.join(d, "bad.jsonl"), "w").write("not json\n{\n")
        assert H.last_answer(os.path.join(d, "bad.jsonl")) == ""


def test_prompt_shadow_posts_cycle_saves_pending_injects_nothing():
    s = Srv()
    try:
        with tempfile.TemporaryDirectory() as d:
            out = H.run("prompt", {"session_id": "s1", "prompt": PROMPT}, s.url, d, rl2)
            assert out == "", out
            path, hdr, body = s.seen[0]
            assert path == "/api/gwt/cycle" and hdr == "1" and body["prompt"] == PROMPT and [c["id"] for c in body["cands"]] == ["rl2:1601", "rl2:1539"]
            pend = H.load_pending(d, "s1", pop=False)
            assert pend["prompt"] == PROMPT and len(pend["cands"]) == 2
    finally:
        s.close()


def test_prompt_active_injects_exactly_the_cycle_line():
    s = Srv({"mode": "active", "injected": True, "line": "GWT: [rl2:1601] invariant x", "selected": ["rl2:1601"], "excluded": {}, "scored": []})
    try:
        with tempfile.TemporaryDirectory() as d:
            out = json.loads(H.run("prompt", {"session_id": "s1", "prompt": PROMPT}, s.url, d, rl2))
            assert out == {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "GWT: [rl2:1601] invariant x"}}, out
    finally:
        s.close()


def test_stop_posts_learn_with_saved_candidates_and_answer_then_forgets():
    s = Srv()
    try:
        with tempfile.TemporaryDirectory() as d:
            H.run("prompt", {"session_id": "s2", "prompt": PROMPT}, s.url, d, rl2)
            tp = transcript(d, ["older", "Die Antwort steht bei rl2:1601 im verzeichnis."])
            assert H.run("stop", {"session_id": "s2", "transcript_path": tp}, s.url, d, rl2) == ""
            path, hdr, body = s.seen[-1]
            assert path == "/api/gwt/learn" and hdr == "1" and body["prompt"] == PROMPT and body["answer"].startswith("Die Antwort")
            assert [c["id"] for c in body["cands"]] == ["rl2:1601", "rl2:1539"]
            n = len(s.seen)
            H.run("stop", {"session_id": "s2", "transcript_path": tp}, s.url, d, rl2)
            assert len(s.seen) == n and H.load_pending(d, "s2", pop=False) is None  # learn fires once per turn
    finally:
        s.close()


def test_no_candidates_still_cycles_for_the_signals_and_a_trivial_prompt_means_no_request():
    s = Srv({"mode": "active", "injected": True, "line": "GWT: [sig:immune.unit_down:mgd-brain] mgd-brain is down", "selected": [], "excluded": {}, "scored": []})
    try:
        with tempfile.TemporaryDirectory() as d:
            assert H.run("prompt", {"session_id": "s3", "prompt": "  "}, s.url, d, rl2) == ""
            assert H.run("stop", {"session_id": "s3", "transcript_path": transcript(d, ["x"])}, s.url, d, rl2) == ""  # nothing pending
            assert s.seen == []
            out = json.loads(H.run("prompt", {"session_id": "s3", "prompt": PROMPT}, s.url, d, lambda p: ""))  # no retrieval hit, as in a guest without RL2
            assert out["hookSpecificOutput"]["additionalContext"] == "GWT: [sig:immune.unit_down:mgd-brain] mgd-brain is down", out
            path, hdr, body = s.seen[0]
            assert path == "/api/gwt/cycle" and hdr == "1" and body["prompt"] == PROMPT and body["cands"] == [] and body["collect"] is True, body
            assert H.run("stop", {"session_id": "s3", "transcript_path": transcript(d, ["answer"])}, s.url, d, rl2) == ""
            assert s.seen[-1][0] == "/api/gwt/learn" and s.seen[-1][2]["cands"] == [] and len(s.seen) == 2, s.seen   # the turn is learned once, the router adds its own delivered signals
    finally:
        s.close()


def test_fails_open_when_the_server_is_down_or_the_input_is_garbage():
    with tempfile.TemporaryDirectory() as d:
        dead = "http://127.0.0.1:9"  # discard port, nothing listens
        assert H.run("prompt", {"session_id": "s4", "prompt": PROMPT}, dead, d, rl2) == ""
        H.save_pending(d, "s4", PROMPT, H.parse_rl2(RL2_OUT))
        assert H.run("stop", {"session_id": "s4", "transcript_path": transcript(d, ["a"])}, dead, d, rl2) == ""
        assert H.run("prompt", {}, dead, d, rl2) == "" and H.run("bogus", {"prompt": PROMPT}, dead, d, rl2) == ""

        def boom(_p):
            raise RuntimeError("rl2 exploded")
        assert H.run("prompt", {"session_id": "s4", "prompt": PROMPT}, dead, d, boom) == ""


def test_session_id_cannot_escape_the_state_dir():
    with tempfile.TemporaryDirectory() as d:
        H.save_pending(d, "../../evil", PROMPT, H.parse_rl2(RL2_OUT))
        files = [os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs]
        assert files and all(os.path.realpath(f).startswith(os.path.realpath(d) + os.sep) for f in files), files
        assert H.load_pending(d, "../../evil")["prompt"] == PROMPT


def test_real_rl2_runner_never_raises_and_returns_text():
    out = H.run_rl2("what is Machine God", cmd=[sys.executable, "-c", "print('PASS #5 p=0.9 | hello world')"])
    assert "PASS #5" in out
    assert H.run_rl2("x", cmd=["/nonexistent/binary"]) == "" and H.run_rl2("x", cmd=[sys.executable, "-c", "import time; time.sleep(30)"], timeout=1) == ""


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


def test_auswertung_timeout_subtracts_elapsed(tmp_path, monkeypatch):
    """andreas 2026-12-15: the evaluation got the whole harness limit (60 s) although RL2/startup had used seconds of it; the hook was killed before br.slow(). Its timeout must leave room."""
    import sys as _s, types, time as _t
    import mgd_gwt_hook as H
    ar = types.SimpleNamespace(in_guest=lambda: False, hook_budget_s=lambda h: 60.0,
                               Breaker=lambda sd: types.SimpleNamespace(blocked=lambda: False, fast=lambda: None, slow=lambda: None))
    monkeypatch.setitem(_s.modules, "mgd_vorstufen_arm", ar)
    (tmp_path / ".machine-god" / "gwt-vorstufe").mkdir(parents=True)
    (tmp_path / ".machine-god" / "gwt-vorstufe" / "ON").write_text("")
    monkeypatch.setattr(H.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(H, "_T0", _t.time() - 10)          # 10 s already spent (RL2, startup)
    seen = []
    monkeypatch.setattr(H, "_post", lambda url, body, timeout=3: seen.append(timeout) or {"mode": "active"})
    H._prompt_cycle("http://x", {}, str(tmp_path))
    assert seen and seen[0] <= 60 - 10 - 6.5 + 0.5
