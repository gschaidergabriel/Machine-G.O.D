#!/usr/bin/env python3
"""Checks for the switches of the pre-stages and the prompt hook's evaluation path (mgd_vorstufen_arm + mgd_gwt_hook): arming sets what must be set and is reversible for good, the first arming happens
by itself only in the guest and only when a model route exists, the evaluation call stays inside the hook's own timeout, a slow evaluation falls back to the plain cycle and is skipped for the next prompts,
and nothing here ever blocks a turn. Fake HTTP server, temporary HOME. pytest or standalone (JSON)."""
import http.server, json, os, shutil, sys, tempfile, threading, time, traceback
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_vorstufen_arm as AR
import mgd_gwt_hook as H

KEEP = []


def tmp():
    d = tempfile.mkdtemp(prefix="arm-")
    KEEP.append(d)
    return d


class Srv:
    def __init__(self, auswertung_delay=0.0, llm=True):
        self.seen, outer = [], self

        class Hd(http.server.BaseHTTPRequestHandler):
            def reply(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200), self.send_header("Content-Length", str(len(b))), self.end_headers(), self.wfile.write(b)

            def do_GET(self):
                outer.seen.append(("GET", self.path))
                self.reply({"llm": llm, "off": False, "lessons": 0})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.seen.append(("POST", self.path, self.headers.get("X-MGD")))
                if self.path.startswith("/api/gwt/auswertung"):
                    time.sleep(auswertung_delay)
                    return self.reply({"mode": "active", "injected": True, "line": "[LAGE] one dense evaluation", "vorstufe": {}})
                if self.path.startswith("/api/gwt/mode"):
                    return self.reply({"mode": "active"})
                self.reply({"mode": "active", "injected": True, "line": "GWT: plain cycle line", "selected": []})

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()

    def paths(self):
        return [x[1] for x in self.seen if x[0] == "POST"]


def test_arm_sets_gate_and_on_lifts_the_user_marker_and_disarm_sticks():
    h = tmp()
    modes = []
    assert not any(AR.status(h).values())
    st = AR.arm(h, set_mode=modes.append)
    assert st["gate"] and st["on"] and st["scharf"] and not st["user_aus"] and modes == ["active"], (st, modes)
    st = AR.disarm(h)
    assert not st["gate"] and not st["on"] and st["user_aus"], st
    assert AR.auto_arm(h, "http://127.0.0.1:1", None, guest=True) == "user_aus"            # automatic arming never undoes a deliberate off
    st = AR.arm(h)
    assert st["gate"] and st["on"] and not st["user_aus"]


def test_hard_off_switches_are_not_touched_by_arming():
    h = tmp()
    p = AR.paths(h)
    p["okulus_aus"].parent.mkdir(parents=True), p["okulus_aus"].write_text("")
    AR.arm(h)
    assert p["okulus_aus"].exists()                                                          # AUS wins over everything: arming never removes it


def test_auto_arm_only_in_the_guest_and_only_with_a_model_route():
    h = tmp()
    s = Srv(llm=False)
    try:
        assert AR.auto_arm(h, s.url, H._post, get=lambda u: json.loads(__import__("urllib.request").request.urlopen(u).read()), guest=False) == "not_guest"
        assert AR.auto_arm(h, s.url, H._post, guest=True) == "not_ready" and not AR.status(h)["on"]
    finally:
        s.close()
    s2 = Srv(llm=True)
    try:
        assert AR.auto_arm(h, s2.url, H._post, guest=True) == "armed"
        assert AR.status(h)["on"] and AR.status(h)["gate"] and any(p.startswith("/api/gwt/mode?set=active") for p in s2.paths()), s2.seen
        assert AR.auto_arm(h, s2.url, H._post, guest=True) == "already"
    finally:
        s2.close()
    assert AR.auto_arm(tmp(), "http://127.0.0.1:1", H._post, guest=True) == "not_ready"       # GUI not answering: no exception, ask again next prompt


def test_hook_budget_comes_from_the_guest_settings():
    h = tmp()
    assert AR.hook_budget_s(h) == 10.0
    Path(h, ".claude").mkdir()
    Path(h, ".claude", "settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 /opt/mgd/mgd_gwt_hook.py prompt", "timeout": 60}]}]}}))
    assert AR.hook_budget_s(h) == 60.0


def test_circuit_breaker_skips_a_slow_evaluation_for_the_next_prompts():
    b = AR.Breaker(tmp(), skip=2)
    assert not b.blocked()
    b.slow()
    assert b.blocked() and b.blocked() and not b.blocked()
    b.slow(), b.fast()
    assert not b.blocked()


def _hook(home, url, state):
    os.environ["HOME"] = home
    return H.run("prompt", {"session_id": "s", "prompt": "what is going on"}, url, state, lambda p: "")


def test_armed_hook_injects_the_one_evaluation_text():
    home, state = tmp(), tmp()
    AR.arm(home)
    s = Srv()
    old = os.environ.get("HOME")
    try:
        out = json.loads(_hook(home, s.url, state))
    finally:
        s.close()
        os.environ["HOME"] = old
    assert out["hookSpecificOutput"]["additionalContext"] == "[LAGE] one dense evaluation", out
    assert "/api/gwt/auswertung" in s.paths() and "/api/gwt/cycle" not in s.paths(), s.paths()


def test_slow_evaluation_falls_back_to_the_cycle_inside_the_budget_and_is_skipped_next_time():
    home, state = tmp(), tmp()
    AR.arm(home)
    Path(home, ".claude").mkdir()
    Path(home, ".claude", "settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"command": "python3 /opt/mgd/mgd_gwt_hook.py prompt", "timeout": 6}]}]}}))
    s = Srv(auswertung_delay=4.0)
    old = os.environ.get("HOME")
    try:
        t0 = time.time()
        out = json.loads(_hook(home, s.url, state))
        took = time.time() - t0
        assert out["hookSpecificOutput"]["additionalContext"] == "GWT: plain cycle line", out        # the turn gets the router's line, not nothing
        assert took < 5.5, took                                                                       # inside the hook's own 6 s
        s.seen.clear()
        out2 = json.loads(_hook(home, s.url, state))
        assert "/api/gwt/auswertung" not in s.paths() and out2["hookSpecificOutput"]["additionalContext"] == "GWT: plain cycle line", s.paths()   # breaker: no new wait
    finally:
        s.close()
        os.environ["HOME"] = old


def test_unarmed_hook_uses_the_plain_cycle_and_a_dead_server_never_raises():
    home, state = tmp(), tmp()
    s = Srv()
    old = os.environ.get("HOME")
    try:
        out = json.loads(_hook(home, s.url, state))
        assert out["hookSpecificOutput"]["additionalContext"] == "GWT: plain cycle line" and "/api/gwt/auswertung" not in s.paths()
    finally:
        s.close()
    try:
        assert _hook(home, "http://127.0.0.1:1", state) == ""                                         # nothing answers: empty output, exit 0
    finally:
        os.environ["HOME"] = old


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
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
