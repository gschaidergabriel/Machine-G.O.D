import importlib.machinery, importlib.util, json, os, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
D = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(D, ".."))
ld = importlib.machinery.SourceFileLoader("proxy", os.path.join(D, "..", "..", "..", "..", "bin", "mgd-proxy-placeholder".replace("mgd-proxy-placeholder", "mgd-mouth-proxy")))
spec = importlib.util.spec_from_loader("proxy", ld); P = importlib.util.module_from_spec(spec); ld.exec_module(P)
import mgd_mouth as M, mgd_chat

HITS = []
class Dev(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        HITS.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

class T(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.dev = HTTPServer(("127.0.0.1", 0), Dev); threading.Thread(target=c.dev.serve_forever, daemon=True).start()
        c.cfg = os.path.join(tempfile.mkdtemp(), "sh.json"); P.HOMECFG = c.cfg
        json.dump({"devices": {"ac": {"words": ["klima", "ac"], "actions": {"on": {"words": ["an", "on", "open", "auf"], "http": {"method": "POST", "url": "http://127.0.0.1:%d/ac/on" % c.dev.server_port, "body": {}}},
                   "off": {"words": ["aus", "off"], "http": {"url": "http://127.0.0.1:%d/ac/off" % c.dev.server_port, "body": {}}}}},
                   "bad": {"words": ["tv"], "actions": {"on": {"words": ["on"], "http": {"url": "http://8.8.8.8/x", "body": {}}}}}}}, open(c.cfg, "w"))
    def test_home_ac_on(self):
        HITS.clear(); r = P.home("please turn the AC on"); self.assertTrue(r["handled"]); self.assertEqual(HITS, ["/ac/on"])
        r = P.home("klima aus"); self.assertEqual(HITS[-1], "/ac/off")
    def test_home_refuses_public_address_and_ignores_other_text(self):
        self.assertIn("Refused", P.home("tv on")["text"]); self.assertFalse(P.home("what is the capital of france")["handled"])
    def test_home_unconfigured(self):
        P.HOMECFG = "/nonexistent.json"
        try: self.assertFalse(P.home("ac on")["handled"])
        finally: P.HOMECFG = self.cfg
    def test_money_never_to_mouth(self):
        self.assertIn("error", P.mouth("buy bitcoin"))
    def test_online_offline_decision(self):
        calls = []
        M._post = lambda path, text, timeout=30: ({"handled": False} if path == "/home" else {"text": "hi"})
        M.mode = lambda: "auto"
        M.online = lambda: True;  self.assertIsNone(M.answer("hello"))                       # online: normal harness
        M.online = lambda: False; self.assertEqual(M.answer("hello"), "[offline mouth] hi")   # offline: mouth
        M.mode = lambda: "off";   self.assertIsNone(M.answer("hello"))
        M.mode = lambda: "on"; M.online = lambda: True; self.assertEqual(M.answer("hello"), "[offline mouth] hi")
    def test_chat_uses_fallback_without_starting_the_harness(self):
        ch = mgd_chat.Chat(["/nonexistent-harness"], "/tmp", {}, None, [], tempfile.mkdtemp(), 5, fallback=lambda t: "mouth says " + t)
        jid = ch.send("hello")["job"]
        for _ in range(40):
            if ch.jobs[jid]["state"] in ("done", "failed"): break
            time.sleep(0.1)
        self.assertEqual(ch.jobs[jid]["state"], "done"); self.assertEqual(ch.jobs[jid]["events"][-1]["text"], "mouth says hello")
if __name__ == "__main__": unittest.main()
