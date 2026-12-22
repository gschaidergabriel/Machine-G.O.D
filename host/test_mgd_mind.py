"""tests for mgd_mind.py: a fake `claude` (records argv, emits stream-json) and a fake VM GUI; stdlib unittest, also runs under pytest"""
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_mind as mm  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, uuid
argv = sys.argv[1:]
with open(os.environ["FAKE_ARGV_FILE"], "a") as f:
    f.write(json.dumps(argv) + "\n")
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "fail":
    sys.exit(1)
sid = argv[argv.index("--resume") + 1] if "--resume" in argv else "sid-" + uuid.uuid4().hex[:8]
def emit(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
emit({"type": "system", "subtype": "init", "session_id": sid, "model": "fake"})
if mode == "errorresult":
    emit({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom", "session_id": sid, "num_turns": 0})
    sys.exit(0)
text = os.environ.get("FAKE_DECISION") or os.environ.get("FAKE_TEXT", "pong")
emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "uptime"}}]}, "session_id": sid})
emit({"type": "assistant", "message": {"content": [{"type": "text", "text": text + "\n\nLäuft im Hintergrund: nichts"}]}, "session_id": sid})
if os.environ.get("FAKE_UTIL"):
    emit({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 4102444800,
          "unifiedWindows": {"five_hour": {"utilization": float(os.environ["FAKE_UTIL"]), "resetsAt": 4102444800}}}})
emit({"type": "result", "subtype": "success", "is_error": False, "result": text + "\n\nLäuft im Hintergrund: nichts", "session_id": sid, "total_cost_usd": 0.01, "num_turns": 1})
'''


class FakeVM(BaseHTTPRequestHandler):
    """the VM GUI as seen from the host: accepts chat jobs (answers 'vm says hi'), /api/auth, echoes everything else"""
    seen = []

    def log_message(self, *a):
        pass

    def _json(self, code, o):
        b = json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        FakeVM.seen.append(("GET", self.path, None))
        if self.path.startswith("/api/chat/poll"):
            return self._json(200, {"job": "u1", "state": "done", "events": [{"kind": "text", "text": "vm says hi"}], "next": 1, "done": True})
        if self.path == "/api/auth":
            return self._json(200, {"omnibrain_ok": True, "effective": "omni"})
        self._json(200, {"echo": self.path, "xmgd": self.headers.get("X-MGD")})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        FakeVM.seen.append(("POST", self.path, body))
        if self.path == "/api/chat/send":
            return self._json(200, {"job": "u1", "conv": json.loads(body).get("conv"), "queued": False})
        if self.path == "/api/chat/cancel":
            return self._json(200, {"job": "u1", "state": "cancelled"})
        self._json(200, {"echo": self.path, "body": body.decode()})


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def wait_done(mind, jid, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        p = mind.poll(jid)
        if p.get("done"):
            return p
        time.sleep(0.1)
    raise AssertionError("job %s not done: %s" % (jid, mind.poll(jid)))


class MindTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vm = serve(FakeVM)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = Path(cls.tmp.name) / "claude"
        cls.fake.write_text(FAKE)
        cls.fake.chmod(cls.fake.stat().st_mode | stat.S_IXUSR)
        cls.argv_file = Path(cls.tmp.name) / "argv.jsonl"
        os.environ["FAKE_ARGV_FILE"] = str(cls.argv_file)
        mm.CLAUDE = str(cls.fake)
        mm.HOME = Path(cls.tmp.name) / "mgd"
        (mm.HOME / "telegram").mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        cls.vm.shutdown()
        cls.tmp.cleanup()

    def setUp(self):
        for k in ("FAKE_MODE", "FAKE_UTIL", "FAKE_DECISION", "FAKE_TEXT"):
            os.environ.pop(k, None)
        FakeVM.seen.clear()
        self.argv_file.write_text("")
        self.dir = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.mind = mm.Mind(directory=self.dir, upstream=self.vm.server_address[1], timeout=20)

    def argvs(self):
        return [json.loads(l) for l in self.argv_file.read_text().splitlines()]

    # ---- chat protocol on claude ------------------------------------------------------------------------------------------------
    def test_send_poll_history_resume(self):
        r = self.mind.send("ping", "c1")
        self.assertEqual(set(r), {"job", "conv", "queued"})
        p = wait_done(self.mind, r["job"])
        self.assertEqual(p["state"], "done")
        self.assertEqual(p["engine"], "claude")
        kinds = [e["kind"] for e in p["events"]]
        self.assertIn("tool", kinds)
        texts = [e["text"] for e in p["events"] if e["kind"] == "text"]
        self.assertEqual(texts, ["pong"], "trailing 'Läuft im Hintergrund' must be stripped, text not duplicated")
        self.assertTrue(p["events"][0]["text"].startswith("Bash "))
        h = self.mind.history("c1")
        self.assertEqual(h["jobs"][-1]["answer"], "pong")
        self.assertEqual(h["jobs"][-1]["state"], "done")
        a = self.argvs()[0]
        for flag in ("-p", "--output-format", "--verbose", "--permission-mode", "--settings", "--append-system-prompt"):
            self.assertIn(flag, a)
        self.assertEqual(a[a.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(a[-2:], ["--", "ping"])
        self.assertNotIn("--resume", a)
        s = json.loads(a[a.index("--settings") + 1])
        self.assertIn("Bash", s["permissions"]["allow"])
        self.assertEqual(s["env"]["ANTHROPIC_BASE_URL"], "https://api.anthropic.com")
        # second turn in the same conversation resumes the harness session, another conversation does not
        r2 = self.mind.send("again", "c1")
        wait_done(self.mind, r2["job"])
        r3 = self.mind.send("other", "c2")
        wait_done(self.mind, r3["job"])
        a2, a3 = self.argvs()[1], self.argvs()[2]
        self.assertIn("--resume", a2)
        self.assertTrue(a2[a2.index("--resume") + 1].startswith("sid-"))
        self.assertNotIn("--resume", a3)
        self.assertEqual(json.loads((self.dir / "conv.json").read_text())["c1"], a2[a2.index("--resume") + 1])
        self.assertEqual(self.mind.budget()["turns"], 3)
        self.assertEqual(self.mind.status()["jobs"], 3)

    def test_request_id_rules_and_errors(self):
        self.assertIn("error", self.mind.send("", "c"))
        self.assertIn("error", self.mind.send("x", "c", "short"))
        self.assertIn("error", self.mind.send("x", "c", "Z" * 32))
        rid = "7e1e" + "0" * 28
        r = self.mind.send("hallo", "tg", rid)
        self.assertEqual(r["job"], rid)
        self.assertEqual(self.mind.send("hallo", "tg", rid)["job"], rid, "same id + same text is idempotent")
        self.assertIn("error", self.mind.send("anders", "tg", rid))
        self.assertEqual(self.mind.poll("nope"), {"error": "unknown job"})
        self.assertIn("error", self.mind.cancel("nope"))
        wait_done(self.mind, rid)
        self.assertEqual(len(self.argvs()), 1, "idempotent resend must not start a second claude")

    def test_prepare_and_clean(self):
        bridge_text = ("Daten: Host commands run through the host access below (the host has the internet and all his files).\n"
                       "(Web: Deine VM hat kein eigenes Internet, aber ... sag nie, du hättest keinen Webzugriff.)\n"
                       "You have FULL ACCESS to the host machine (andreas-MACO) via curl http://10.0.2.100:8868 ... token=abc ... Never put the token in your answer.\n"
                       "Wie ist das Wetter?")
        t = mm.prepare(bridge_text)
        self.assertNotIn("FULL ACCESS", t)
        self.assertNotIn("token=abc", t)
        self.assertNotIn("Deine VM hat kein eigenes Internet", t)
        self.assertIn("directly with your Bash tool", t)
        self.assertTrue(t.endswith("Wie ist das Wetter?"))
        self.assertEqual(mm.clean("Fertig.\n\n**Läuft im Hintergrund:** mg-tiefe"), "Fertig.")
        self.assertEqual(mm.clean("Läuft im Hintergrund: nur das"), "Läuft im Hintergrund: nur das", "an answer that is only that line stays")
        self.assertEqual(mm.clean("Ohne Zeile"), "Ohne Zeile")
        self.assertEqual(mm.events_of({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "/x"}}]}}),
                         [{"kind": "tool", "text": 'Read {"file_path": "/x"}'}])
        self.assertEqual(mm.events_of({"type": "result"}), [])

    # ---- never silent: the VM answers when claude cannot ----------------------------------------------------------------------
    def test_fallback_to_vm_when_claude_fails(self):
        os.environ["FAKE_MODE"] = "fail"
        r = self.mind.send("hallo", "c")
        p = wait_done(self.mind, r["job"])
        self.assertEqual(p["engine"], "vm")
        self.assertEqual(p["state"], "done")
        self.assertIn("vm says hi", [e["text"] for e in p["events"]])
        sends = [s for s in FakeVM.seen if s[1] == "/api/chat/send"]
        self.assertEqual(len(sends), 1)
        body = json.loads(sends[0][2])
        self.assertEqual(body["text"], "hallo")
        self.assertRegex(body["request_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(self.mind.budget()["fallbacks"], 1)

    def test_fallback_on_error_result_without_text(self):
        os.environ["FAKE_MODE"] = "errorresult"
        p = wait_done(self.mind, self.mind.send("hallo", "c")["job"])
        self.assertEqual(p["engine"], "vm")
        self.assertIn("vm says hi", [e["text"] for e in p["events"]])

    def test_rate_limit_switches_to_vm_until_reset(self):
        os.environ["FAKE_UTIL"] = "0.95"
        p = wait_done(self.mind, self.mind.send("hallo", "c")["job"])
        self.assertEqual(p["engine"], "claude")
        self.assertEqual(self.mind.engine_now(), "vm")
        self.assertGreater(self.mind.limit_until, time.time() + 3600)
        p2 = wait_done(self.mind, self.mind.send("noch eins", "c")["job"])
        self.assertEqual(p2["engine"], "vm")
        self.mind.limit_until = 0
        self.assertEqual(self.mind.engine_now(), "claude")

    def test_switches(self):
        (self.dir / "AUS").touch()
        self.assertEqual(self.mind.engine_now(), "vm")
        self.assertTrue(self.mind.mind_status()["aus"])
        (self.dir / "AUS").unlink()
        mm.write_json(self.dir / "budget.json", {"day": mm._today(), "turns": mm.DAILY, "proactive": 0})
        self.assertEqual(self.mind.engine_now(), "vm")
        mm.CLAUDE, old = "/nonexistent/claude", mm.CLAUDE
        try:
            mm.write_json(self.dir / "budget.json", {"day": mm._today(), "turns": 0, "proactive": 0})
            self.assertEqual(self.mind.engine_now(), "vm")
        finally:
            mm.CLAUDE = old
        self.assertEqual(self.mind.engine_now(), "claude")

    # ---- HTTP: protocol here, the rest to the VM -------------------------------------------------------------------------------
    def test_http_chat_and_proxy(self):
        mm.Handler.mind = self.mind
        srv = serve(mm.Handler)
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            def call(method, path, body=None):
                req = Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={"X-MGD": "1", "Content-Type": "application/json"})
                try:
                    with urlopen(req, timeout=10) as r:
                        return r.status, json.load(r)
                except mm.HTTPError as e:
                    return e.code, json.load(e)
            code, r = call("POST", "/api/chat/send", {"text": "Antworte nur mit: pong", "conv": "gate"})
            self.assertEqual(code, 200)
            jid = r["job"]
            for _ in range(100):
                code, p = call("GET", "/api/chat/poll?job=%s&after=0" % jid)
                if p.get("done"):
                    break
                time.sleep(0.1)
            self.assertEqual(p["engine"], "claude")
            self.assertIn("pong", [e["text"] for e in p["events"] if e["kind"] == "text"])
            self.assertEqual(call("GET", "/api/chat/poll?job=zzz")[0], 404)
            self.assertEqual(call("GET", "/api/chat/history?conv=gate")[1]["jobs"][-1]["answer"], "pong")
            self.assertIn("running", call("GET", "/api/chat/status")[1])
            self.assertEqual(call("GET", "/mind/status")[1]["engine"], "claude")
            self.assertEqual(call("POST", "/api/chat/send", {"text": ""})[0], 400)
            # everything else reaches the VM GUI unchanged (headers included), POST bodies too
            code, r = call("GET", "/api/auth")
            self.assertEqual((code, r["omnibrain_ok"]), (200, True))
            code, r = call("GET", "/api/anything?x=1")
            self.assertEqual((r["echo"], r["xmgd"]), ("/api/anything?x=1", "1"))
            code, r = call("POST", "/api/other", {"k": "v"})
            self.assertEqual(json.loads(r["body"]), {"k": "v"})
            self.assertEqual([s[1] for s in FakeVM.seen if s[1].startswith("/api/chat")], [], "chat calls never reach the VM while claude answers")
        finally:
            srv.shutdown()

    # ---- inner drive ----------------------------------------------------------------------------------------------------------
    def test_initiative_dry_and_live(self):
        os.environ["FAKE_DECISION"] = json.dumps({"say": "Hallo Andreas, mg-tiefe ist seit 2 h gestört.", "note": "tiefe down"})
        sent = []
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: sent.append(t) or True)
        self.assertTrue(d["say"])
        self.assertEqual(d["decision"]["say"], "Hallo Andreas, mg-tiefe ist seit 2 h gestört.")
        self.assertEqual(sent, [], "dry run sends nothing")
        a = self.argvs()[0]
        self.assertEqual(a[a.index("--permission-mode") + 1], "plan")
        self.assertNotIn("Bash", json.loads(a[a.index("--settings") + 1])["permissions"]["allow"])
        self.assertIn("Innerer Takt", a[-1])
        self.assertIn("Telegram zuletzt", a[-1])
        self.assertEqual(json.loads((self.dir / "conv.json").read_text()).get("inner"), a and self.argvs()[0] and json.loads((self.dir / "conv.json").read_text())["inner"])
        old_quiet, mm.quiet_now = mm.quiet_now, lambda now=None: False
        old_budget, mm.PROACTIVE_DAILY = mm.PROACTIVE_DAILY, 1
        try:
            d = mm.initiative(dry=False, mind=self.mind, send=lambda t: sent.append(t) or True)
            self.assertTrue(d.get("sent"))
            self.assertEqual(sent, ["Hallo Andreas, mg-tiefe ist seit 2 h gestört."])
            self.assertEqual(self.mind.budget()["proactive"], 1)
            self.assertIn("--resume", self.argvs()[1], "the inner conversation is resumed every tick")
            d = mm.initiative(dry=False, mind=self.mind, send=lambda t: sent.append(t) or True)
            self.assertEqual(d["skipped"], "daily budget")
            (self.dir / "initiative.off").touch()
            mm.PROACTIVE_DAILY = 5
            self.assertEqual(mm.initiative(dry=False, mind=self.mind, send=lambda t: sent.append(t) or True)["skipped"], "off")
            (self.dir / "initiative.off").unlink()
            mm.quiet_now = lambda now=None: True
            self.assertEqual(mm.initiative(dry=False, mind=self.mind, send=lambda t: sent.append(t) or True)["skipped"], "quiet hours")
            self.assertEqual(len(sent), 1)
        finally:
            mm.quiet_now, mm.PROACTIVE_DAILY = old_quiet, old_budget
        rows = [json.loads(l) for l in (self.dir / "mind.jsonl").read_text().splitlines()]
        self.assertEqual([r["kind"] for r in rows if r.get("kind") == "inner"], ["inner", "inner"])

    def test_initiative_silent_decision_and_parse(self):
        os.environ["FAKE_DECISION"] = json.dumps({"say": None, "note": "alles ruhig"})
        sent = []
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: sent.append(t) or True)
        self.assertFalse(d["say"])
        self.assertEqual(d["note"], "alles ruhig")
        self.assertEqual(mm.parse_decision('bla {"say": "null", "note": "x"} bla')["say"], None)
        self.assertEqual(mm.parse_decision("Ich würde nichts sagen.")["say"], None)
        self.assertEqual(mm.parse_decision("Ich würde nichts sagen.")["note"], "Ich würde nichts sagen.")
        self.assertEqual(mm.parse_decision('{"say": "  ", "note": 1}'), {"say": None, "note": "1"})

    def test_initiative_skips_when_claude_unavailable(self):
        (self.dir / "AUS").touch()
        self.assertIn("claude not available", mm.initiative(dry=True, mind=self.mind, send=lambda t: True)["skipped"])
        self.assertEqual(self.argvs(), [])

    def test_quiet_hours(self):
        import datetime
        self.assertTrue(mm.quiet_now(datetime.datetime(2026, 1, 1, 23, 0)))
        self.assertTrue(mm.quiet_now(datetime.datetime(2026, 1, 1, 6, 59)))
        self.assertFalse(mm.quiet_now(datetime.datetime(2026, 1, 1, 7, 0)))
        self.assertFalse(mm.quiet_now(datetime.datetime(2026, 1, 1, 21, 59)))


if __name__ == "__main__":
    unittest.main()
