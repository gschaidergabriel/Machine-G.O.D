#!/usr/bin/env python3
"""tests for mgd_chat with a fake TUI harness (no model, no network): python3 test_mgd_chat.py
The fake behaves like the real one as far as mgd_chat can see: needs a tty, takes the prompt after "--", resumes with --resume=<id>, writes a JSONL transcript and then stays
open (the real TUI does not exit after an answer), so mgd_chat has to stop it itself."""
import json, os, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_chat

FAKE = r'''
import json, os, sys, time, uuid
a = sys.argv[1:]
text = a[a.index("--") + 1]
res = [x for x in a if x.startswith("--resume=")]
sid = res[0].split("=", 1)[1] if res else str(uuid.uuid4())
mode = "resume" if res else "new"
if not sys.stdin.isatty():
    sys.exit(9)
import select, tty
tty.setraw(0)                                  # like the real TUI: ask the terminal where the cursor is, give up when nobody answers
sys.stdout.write("\x1b[6n"); sys.stdout.flush()
if not select.select([0], [], [], 3)[0] or b"R" not in os.read(0, 64):
    sys.stdout.write("failed to read chat terminal cursor\r\n"); sys.stdout.flush()
    sys.exit(7)
if text == "boom":
    print("fatal: cannot start")
    sys.exit(3)
if text.startswith("flaky"):                   # the agent bridge misses the harness's init deadline the first N starts (a starved VM), like 0.1.3 reports it
    n = os.path.join(os.environ["FAKE_TDIR"], "..", "flaky.count")
    k = int(open(n).read()) if os.path.exists(n) else 0
    open(n, "w").write(str(k + 1))
    if k < int(text.split()[1]):
        print("message: Agent bridge did not initialize before the timeout.")
        sys.exit(22)
f = open(os.path.join(os.environ["FAKE_TDIR"], sid + ".jsonl"), "a")
def put(o):
    f.write(json.dumps(o) + "\n"); f.flush()
put({"type": "user", "message": {"role": "user", "content": text}})
if text.startswith("sleep"):
    time.sleep(60)
put({"type": "assistant", "message": {"role": "assistant", "stop_reason": "tool_use", "content": [{"type": "text", "text": "thinking " + mode}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
put({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}})
put({"type": "assistant", "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "echo:" + text + ":" + mode}]}})
time.sleep(60)
'''


def wait(c, jid, secs=15):
    t = time.time()
    while time.time() - t < secs:
        r = c.poll(jid)
        if r.get("done"):
            return r
        time.sleep(0.05)
    raise AssertionError("job did not finish: %s" % c.poll(jid))


def alive(c):
    for _ in range(100):
        if not c.status()["running"]:
            return False
        time.sleep(0.05)
    return True


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.t = os.path.join(self.d, "transcripts")
        os.mkdir(self.t)
        p = os.path.join(self.d, "fake.py")
        open(p, "w").write(FAKE)
        self.env = dict(os.environ, FAKE_TDIR=self.t)
        self.mk = lambda **k: mgd_chat.Chat([sys.executable, p], self.d, self.env, log_path=os.path.join(self.d, "chat.jsonl"), tdir=self.t, quiet=0.3, **k)
        self.c = self.mk()

    def test_parse_line(self):
        self.assertEqual(mgd_chat.parse_line("junk"), ([], False))
        self.assertEqual(mgd_chat.parse_line("[1]"), ([], False))
        self.assertEqual(mgd_chat.parse_line(json.dumps({"type": "user", "message": {"content": "x"}})), ([], False))
        ev, end = mgd_chat.parse_line(json.dumps({"type": "assistant", "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": "hi"}, {"type": "tool_use", "name": "X", "input": {}}]}}))
        self.assertEqual([e["kind"] for e in ev], ["text", "tool"])
        self.assertTrue(end)
        self.assertEqual(mgd_chat.parse_line(json.dumps({"type": "assistant", "message": {"content": "plain"}}))[0][0]["text"], "plain")
        self.assertEqual(mgd_chat.user_text({"type": "user", "message": {"content": [{"type": "text", "text": "a"}, {"type": "tool_result"}]}}), "a")

    def test_send_reuses_request_id(self):
        key = "a" * 32
        first = self.c.send("hello", request_id=key)
        self.assertEqual(self.c.send("hello", request_id=key)["job"], first["job"])
        self.assertIn("error", self.c.send("different", request_id=key))
        wait(self.c, key)
        self.assertEqual(len(self.c.history()["jobs"]), 1)

    def test_send_poll_and_resume(self):
        r = self.c.send("hello")
        self.assertFalse(r["queued"])
        a = wait(self.c, r["job"])
        self.assertEqual(a["state"], "done")
        self.assertEqual([e["kind"] for e in a["events"]], ["text", "tool", "text", "result"])
        self.assertEqual(a["events"][-1]["text"], "echo:hello:new")
        self.assertFalse(alive(self.c))                                   # the TUI that stays open was stopped by mgd_chat
        b = wait(self.c, self.c.send("again")["job"])
        self.assertEqual(b["events"][-1]["text"], "echo:again:resume")    # same session, and no event of the first answer leaked in
        self.assertNotIn("echo:hello:new", [e["text"] for e in b["events"]])
        self.assertEqual(len(os.listdir(self.t)), 1)
        self.assertTrue(os.path.getsize(os.path.join(self.d, "chat.jsonl")) > 0)

    def test_queue_keeps_order(self):
        r1 = self.c.send("one")
        r2 = self.c.send("two")
        self.assertTrue(r2["queued"])
        wait(self.c, r1["job"])
        self.assertEqual(wait(self.c, r2["job"])["events"][-1]["text"], "echo:two:resume")

    def test_harness_exit_is_reported_with_the_screen(self):
        a = wait(self.c, self.c.send("boom")["job"])
        self.assertEqual(a["state"], "failed")
        self.assertTrue(a["events"][-1]["error"])
        self.assertIn("fatal: cannot start", a["events"][-1]["text"])
        b = wait(self.c, self.c.send("fine")["job"])                      # the conversation recovers; the failed run never created a session
        self.assertEqual((b["state"], b["events"][-1]["text"]), ("done", "echo:fine:new"))

    def test_bridge_init_timeout_is_retried(self):
        a = wait(self.c, self.c.send("flaky 2")["job"], 30)               # two missed bridge starts, the third answers
        self.assertEqual((a["state"], a["events"][-1]["text"]), ("done", "echo:flaky 2:new"))
        self.assertEqual(open(os.path.join(self.d, "flaky.count")).read(), "3")
        self.assertIn("bridge_retry", open(os.path.join(self.d, "chat.jsonl")).read())

    def test_bridge_init_timeout_gives_up_after_the_tries(self):
        c = self.mk(boot_tries=2)
        a = wait(c, c.send("flaky 5")["job"], 30)
        self.assertEqual(a["state"], "failed")
        self.assertIn("Agent bridge did not initialize", a["events"][-1]["text"])
        self.assertEqual(open(os.path.join(self.d, "flaky.count")).read(), "2")

    def test_timeout_reports_and_frees_the_slot(self):
        c = self.mk(timeout=2)
        a = wait(c, c.send("sleep")["job"])
        self.assertEqual(a["state"], "failed")
        self.assertIn("timed out", a["events"][-1]["text"])
        self.assertFalse(alive(c))

    def test_cancel_running_and_queued(self):
        r1 = self.c.send("sleep")
        r2 = self.c.send("later")
        time.sleep(0.5)
        self.assertEqual(self.c.cancel(r2["job"])["state"], "cancelled")
        self.assertEqual(self.c.cancel(r1["job"])["state"], "cancelled")
        self.assertEqual(wait(self.c, r1["job"])["state"], "cancelled")
        self.assertFalse(alive(self.c))                                   # the slot frees when the TUI is stopped

    def test_missing_binary_and_bad_input(self):
        c = mgd_chat.Chat(["/nonexistent/harness"], self.d, tdir=self.t)
        a = wait(c, c.send("x")["job"])
        self.assertEqual(a["state"], "failed")
        self.assertIn("could not start", a["events"][-1]["text"])
        self.assertIn("error", c.send("   "))
        self.assertIn("error", c.send("x" * 9000))
        self.assertIn("error", c.poll("nope"))

    def test_argv_and_env_may_be_callables(self):
        # the GUI passes callables so the profile and the model are read fresh for every run (this broke the first image: list(callable))
        calls = []
        c = mgd_chat.Chat(lambda: calls.append("argv") or [sys.executable, os.path.join(self.d, "fake.py")], self.d, lambda: calls.append("env") or self.env, tdir=self.t, quiet=0.3)
        a = wait(c, c.send("cb")["job"])
        self.assertEqual(a["events"][-1]["text"], "echo:cb:new")
        self.assertEqual(calls, ["argv", "env"])

    def test_history(self):
        wait(self.c, self.c.send("q1")["job"])
        h = self.c.history()
        self.assertEqual((h["jobs"][0]["text"], h["jobs"][0]["answer"]), ("q1", "echo:q1:new"))


if __name__ == "__main__":
    unittest.main(verbosity=1)


def test_strom_vorab_appends_fresh_host_numbers_only_for_electricity_questions():
    import mgd_chat as C
    calls = []
    run = lambda args: (calls.append(args), "ZAHLEN %s" % " ".join(args))[1]
    assert C.strom_vorab("wie wird das Wetter morgen", run) == "" and calls == []
    b = C.strom_vorab("Was zahl ich fuer Strom, und wieviel bekomme ich?", run)
    assert "ECHTE DATEN" in b and "ZAHLEN tarif" in b and calls == [["tarif"]]
    calls.clear()
    b = C.strom_vorab("Mach den Ertragsvergleich mit der Kopie /home/andreas/mgd/daten/test/tage-testkopie.csv", run)
    assert ["ertrag-vergleich"] in calls and ["ertrag-vergleich", "--csv", "/home/andreas/mgd/daten/test/tage-testkopie.csv"] in calls
    calls.clear()
    assert "ersparnis --tag gestern" in C.strom_vorab("und die Ersparnis gestern durch PV?", lambda a: " ".join(a))
    assert len(C.strom_vorab_anhaengen("Was kostet der Strom je kWh?")) <= C.MAX_TEXT
