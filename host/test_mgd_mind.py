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

FAKE_KOPF = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_KOPF_LOG"], "a") as f:
    f.write(json.dumps(a) + "\n")
if a[:1] == ["status"]:
    print(json.dumps({"ok": True, "pan": -12.0, "tilt": 8.0, "regler": "folgt", "bilder_alter_s": 0.4, "stimme": [1.0, "Andreas", 0.8, 1],
                      "gesichter": [{"person": "Andreas", "spricht": True, "abstand_cm": 95}, {"person": "unerkannt", "spricht": False, "abstand_cm": None}]}))
elif a[:1] == ["blick"]:
    print(json.dumps({"ok": True, "zeile": "schaue zu einem Gesicht: Gespraechspartner"}))
elif a[:1] == ["absicht"]:
    print(json.dumps({"ok": True, "absicht": {"text": a[1]}}))
else:
    print(json.dumps({"ok": False}))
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
        cls.kopf = Path(cls.tmp.name) / "pixy-kopf"
        cls.kopf.write_text(FAKE_KOPF)
        cls.kopf.chmod(cls.kopf.stat().st_mode | stat.S_IXUSR)
        cls.kopf_log = Path(cls.tmp.name) / "kopf.jsonl"
        os.environ["FAKE_KOPF_LOG"] = str(cls.kopf_log)
        mm.PIXY_KOPF = str(cls.kopf)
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
        self.kopf_log.write_text("")
        mm._kopf_zuletzt.clear()
        self.dir = Path(tempfile.mkdtemp(dir=self.tmp.name))
        self.mind = mm.Mind(directory=self.dir, upstream=self.vm.server_address[1], timeout=20)

    def kopf_calls(self):
        return [json.loads(l) for l in self.kopf_log.read_text().splitlines()]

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
        self.assertEqual(a[-2], "--")
        self.assertTrue(a[-1].endswith("\n\nping"), "the turn text ends with what Andreas wrote; the head perception comes first")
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

    # ---- the head: perception in, intent out ---------------------------------------------------------------------------------
    def test_kopf_zeile_objekte_und_persona(self):
        z = mm.kopf_zeile({"ok": True, "gesichter": [], "pan": 3.0, "tilt": 8.0, "regler": "halten",
                           "objekte": {"aktiv": True, "ziel": "Tasse", "treffer": {"klasse": "cup"}, "gesehen": ["Tasse", "Tastatur", "Laptop", "Maus"]}}, blick={})
        self.assertIn("Objekte im Bild: Tasse, Tastatur, Laptop", z)
        self.assertNotIn("Maus", z, "at most 3 objects in the line")
        self.assertIn("schaut auf: Tasse", z)
        self.assertLessEqual(len(z), 300)
        z = mm.kopf_zeile({"ok": True, "gesichter": [], "objekte": {"aktiv": True, "ziel": "Buch", "treffer": None, "gesehen": ["Tastatur"]}}, blick={})
        self.assertIn("schaut auf: Buch (noch nicht im Bild)", z)
        self.assertNotIn("Objekte", mm.kopf_zeile({"ok": True, "gesichter": [], "objekte": {"aktiv": False, "ziel": None, "gesehen": []}}, blick={}), "idle: no object line")
        self.assertIn("[kopf: schau auf die Tasse]", mm.PERSONA)
        self.assertIn("nicht im Bild", mm.PERSONA)
        self.assertNotIn("sees faces only, not objects", mm.PERSONA)
        self.assertIn("schau auf die Tasse", mm.INNER_PROMPT)
        self.assertEqual(mm.KOPF_RX.search("Ja, ich schau nach.\n[kopf: schau auf die Tasse]").group(1).strip(), "schau auf die Tasse")

    def test_kopf_zeile_aus_dem_kopfdienst(self):
        z = mm.kopf_zeile()
        self.assertIn("Andreas (spricht) 95 cm", z)
        self.assertIn("unerkannt", z)
        self.assertIn("Blick: schaue zu einem Gesicht", z)
        self.assertIn("Stimme zuletzt: Andreas", z)
        self.assertIn("Pan -12 Tilt 8", z)
        self.assertLessEqual(len(z), 300)
        self.assertEqual([c[0] for c in self.kopf_calls()], ["status", "blick"])
        self.assertIn("niemanden", mm.kopf_zeile({"ok": True, "gesichter": [], "pan": 3.0, "tilt": 8.0, "regler": "ruhe", "bilder_alter_s": 9}, blick={}))
        self.assertIn("kein frisches Bild seit 9 s", mm.kopf_zeile({"ok": True, "gesichter": [], "bilder_alter_s": 9}, blick={}))
        z = mm.kopf_zeile({"ok": True, "gesichter": [], "gespraech": {"stimme_zeile": "Stimme: hoerbar, verstaendlich (Wortfehler 8 %)", "partner_s": 12}}, blick={})
        self.assertIn("Stimme: hoerbar, verstaendlich (Wortfehler 8 %)", z)
        self.assertIn("im gesprochenen Gespräch", z)
        self.assertNotIn("Stimme:", mm.kopf_zeile({"ok": True, "gesichter": [], "gespraech": {"stimme_zeile": "Stimme: ungeprueft", "partner_s": 0}}, blick={}))
        old, mm.PIXY_KOPF = mm.PIXY_KOPF, str(Path(self.tmp.name) / "gibt-es-nicht")
        try:
            self.assertEqual(mm.kopf_zeile(), "", "no head installed: silent")
            self.assertEqual(mm.mit_kopf("hallo"), "hallo")
            self.assertFalse(mm.kopf_absicht("schau nach links"))
        finally:
            mm.PIXY_KOPF = old
        self.assertTrue(mm.mit_kopf("hallo").startswith("(Kopf (PIXY"))
        self.assertTrue(mm.mit_kopf("hallo").endswith("\n\nhallo"))

    def test_kopf_direktive_wird_ausgefuehrt_und_entfernt(self):
        t = mm.clean("Ich schaue zu dir.\n\n[kopf: schau zu Andreas]\n\nLäuft im Hintergrund: nichts")
        self.assertEqual(t, "Ich schaue zu dir.")
        self.assertEqual(self.kopf_calls(), [["absicht", "schau zu Andreas"]])
        self.assertEqual(mm.clean("Ich schaue zu dir.\n[kopf: schau zu Andreas]"), "Ich schaue zu dir.", "same directive again within 20 s")
        self.assertEqual(len(self.kopf_calls()), 1, "streamed block + final result carry the same directive: executed once")
        self.assertEqual(mm.clean("Nur Text ohne Kopf."), "Nur Text ohne Kopf.")
        self.assertEqual(mm.clean("[KOPF: ruh dich aus] Gute Nacht."), "Gute Nacht.")
        self.assertEqual(self.kopf_calls()[-1], ["absicht", "ruh dich aus"])

    def test_kopf_im_chat_wahrnehmung_rein_absicht_raus(self):
        os.environ["FAKE_TEXT"] = "Ja, ich sehe dich.\n[kopf: hör zum Sprecher]"
        r = self.mind.send("siehst du mich?", "c9")
        p = wait_done(self.mind, r["job"])
        self.assertEqual([e["text"] for e in p["events"] if e["kind"] == "text"], ["Ja, ich sehe dich."])
        a = self.argvs()[0]
        self.assertTrue(a[-1].startswith("(Kopf (PIXY, deine Augen/Ohren) sieht gerade: Andreas (spricht)"), a[-1])
        self.assertTrue(a[-1].endswith("\n\nsiehst du mich?"))
        self.assertIn("HEAD is the PIXY camera", a[a.index("--append-system-prompt") + 1])
        self.assertEqual([c for c in self.kopf_calls() if c[0] == "absicht"], [["absicht", "hör zum Sprecher"]])
        self.assertEqual(self.mind.history("c9")["jobs"][-1]["answer"], "Ja, ich sehe dich.")

    def test_kopf_initiative_look(self):
        os.environ["FAKE_DECISION"] = json.dumps({"say": None, "note": "schaue mal nach links", "look": "schau nach links"})
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: True)
        self.assertEqual(d["look"], "schau nach links")
        self.assertNotIn("looked", d, "dry: the head is not moved")
        self.assertIn("Kopf (PIXY, deine Augen/Ohren) sieht gerade", self.argvs()[0][-1], "the inner tick sees what the head sees")
        self.assertIn('"look"', self.argvs()[0][-1])
        self.assertEqual([c for c in self.kopf_calls() if c[0] == "absicht"], [])
        old_quiet, mm.quiet_now = mm.quiet_now, lambda now=None: False
        try:
            d = mm.initiative(dry=False, mind=self.mind, send=lambda t: True)
            self.assertTrue(d["looked"])
            self.assertFalse(d["say"])
            self.assertEqual([c for c in self.kopf_calls() if c[0] == "absicht"], [["absicht", "schau nach links"]])
        finally:
            mm.quiet_now = old_quiet
        self.assertEqual(mm.parse_decision('{"say": null, "note": "x"}')["look"], None)
        self.assertEqual(mm.parse_decision("kein json")["look"], None)

    def test_kopf_digest_im_takt(self):
        os.environ["FAKE_DECISION"] = json.dumps({"say": None, "note": "x"})
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: True)
        self.assertIn("Kopf-Digest: noch keiner geschrieben", d["kopf_digest"])
        self.assertIn("Kopf-Digest: noch keiner geschrieben", self.argvs()[0][-1], "no digest yet: the tick is told so")
        kurz = "Andreas 312 min (08:10-17:22, 2 Sitzungen), sprach 41 min; Person unbekannt 3 12 min, sprach 3 min. Ohne Namen: Person unbekannt 3 - frag Andreas, wer das ist."
        (self.dir / "kopf_digest.jsonl").write_text(json.dumps({"tag": "2026-12-21", "stunden": 24, "bis": "2026-12-21T21:30", "kurz": "alt"}) + "\n"
                                                    + json.dumps({"tag": "2026-12-22", "stunden": 24, "bis": "2026-12-22T21:30", "kurz": kurz}) + "\n")
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: True)
        self.assertTrue(d["kopf_digest"].startswith("Kopf-Digest (deine eigene Erinnerung des Kopfes, 2026-12-22, 24 h bis 21:30): Andreas 312 min"), d["kopf_digest"])
        self.assertIn(kurz, self.argvs()[1][-1], "the inner tick reads the latest digest")
        self.assertNotIn("alt", d["kopf_digest"])
        self.assertLessEqual(len(d["kopf_digest"]), 600)
        (self.dir / "kopf_digest.jsonl").write_text(json.dumps({"tag": "2026-12-23", "stunden": 24, "bis": "2026-12-23T21:30", "kurz": "x" * 2000}) + "\n")
        self.assertLessEqual(len(mm.kopf_digest_zeile(self.mind)), 600)
        self.assertIn("Kopf-Digest", mm.gather_signals(self.mind))
        old_quiet, mm.quiet_now = mm.quiet_now, lambda now=None: False
        try:
            self.assertNotIn("kopf_digest", mm.initiative(dry=False, mind=self.mind, send=lambda t: True), "only a dry run exposes the line (the log stays small)")
        finally:
            mm.quiet_now = old_quiet
        self.assertIn("kopf_digest.md", mm.PERSONA)
        self.assertIn("Kopf-Digest", mm.INNER_PROMPT)

    # ---- never silent: the VM answers when claude cannot ----------------------------------------------------------------------
    def test_lage_im_chat_und_im_takt(self):
        self.assertIsNone(mm.lage_zeile(self.dir), "no lage.json: nothing is invented")
        self.assertTrue(mm.mit_kopf("x", self.dir).endswith("\n\nx"))
        self.assertNotIn("Lage", mm.mit_kopf("x", self.dir))
        zeile = ("Lage zuhause 15:19, 6 Kameras (6 frisch), Schirm gesperrt: Einfahrt: Tor ruhig; Zufahrt 1 Fahrzeug. Hof: Garten 3 Tiere "
                 "| letzte Stunde (1): 15:02 Person erscheint Werkstatt | Cortex: nicht freigegeben")
        (self.dir / "lage.json").write_text(json.dumps({"schema": "MGD_LAGE/v1", "ts": time.time(), "zeile": zeile}))
        self.assertNotIn("Lage zuhause", mm.mit_kopf("x"), "without a directory mit_kopf adds no Lage: a test never reads the real ~/mgd/mind")
        os.environ["FAKE_TEXT"] = "Zuhause ist es ruhig."
        r = self.mind.send("was ist zuhause los?", "c12")
        wait_done(self.mind, r["job"])
        a = self.argvs()[0][-1]
        self.assertTrue(a.startswith("(Kopf (PIXY, deine Augen/Ohren) sieht gerade:"), a)
        self.assertIn("\n(" + zeile + ")\n", a, "the overview follows the head as its own paragraph")
        self.assertLess(a.index("(Lage zuhause"), a.index("was ist zuhause los?"), "the overview comes before Andreas's words")
        self.assertTrue(a.endswith("\n\nwas ist zuhause los?"), a)
        self.assertIn(zeile, mm.gather_signals(self.mind), "the inner tick sees the place")
        os.environ["FAKE_DECISION"] = json.dumps({"say": None, "note": "x"})
        d = mm.initiative(dry=True, mind=self.mind, send=lambda t: True)
        self.assertEqual(d["lage"], zeile)
        self.assertIn("Lage zuhause", mm.PERSONA)
        self.assertIn("Lage zuhause", mm.INNER_PROMPT)
        self.assertLessEqual(abs(self.mind.mind_status()["lage_alter_s"]), 5)
        self.assertIsNone(mm.Mind(directory=Path(tempfile.mkdtemp(dir=self.tmp.name)), upstream=self.vm.server_address[1]).mind_status()["lage_alter_s"])

    def test_lage_veraltet_wird_markiert_nie_versteckt(self):
        (self.dir / "lage.json").write_text(json.dumps({"ts": time.time() - 1800, "zeile": "Lage zuhause 14:49: " + "x" * 700}))
        z = mm.lage_zeile(self.dir)
        self.assertTrue(z.startswith("Lage veraltet (30 min, Timer mgd-lage prüfen): Lage zuhause 14:49"), z)
        self.assertLessEqual(len(z), 560)
        self.assertIn("Lage veraltet", mm.gather_signals(self.mind))
        (self.dir / "lage.json").write_text("kaputt")
        self.assertIsNone(mm.lage_zeile(self.dir))
        self.assertIn("Lage zuhause: kein Überblick", mm.gather_signals(self.mind))
        (self.dir / "lage.json").write_text(json.dumps({"ts": time.time(), "zeile": "   "}))
        self.assertIsNone(mm.lage_zeile(self.dir), "an empty line is no overview")

    def test_kopf_zeile_wahrnehmung(self):
        s = {"ok": True, "pan": 20.0, "tilt": 0.0, "regler": "zentriert",
             "gesichter": [{"person": "Andreas", "person_id": 1, "score": 0.9, "abstand_cm": 80, "gier": 2, "nick": 1, "spricht": False,
                            "blick": "zu mir", "geste": "nickt", "ort": {"azimut_grad": 30, "richtung": "rechts von mir", "entfernung": "normal"}, "seit_s": 740}],
             "wahrnehmung": {"rate_hz": 2.0, "koerpersprache_lesbar": False, "gesten_gezaehlt": {"nickt": 1},
                             "anwesend": [{"person_id": 1, "person": "Andreas", "seit_s": 740}],
                             "abwesend": [{"person_id": 2, "person": "Gast", "vor_s": 190, "dauer_s": 1500}],
                             "ereignisse": [{"vor_s": 190, "art": "geht", "person": "Gast"}, {"vor_s": 40, "art": "kommt", "person": "Lena"}]}}
        z = mm.kopf_zeile(s, blick={})
        for w in ("Andreas rechts von mir 80 cm", "schaut mich an", "nickt gerade", "seit 12 min da", "Lena kam gerade", "Gast ging vor 3 min (war 25 min da)", "sehe nur 2 Bilder/s"):
            self.assertIn(w, z)
        self.assertLessEqual(len(z), 420)
        s["gesichter"][0].update({"blick": "weg seitlich", "geste": "schuettelt den Kopf", "seit_s": 30})
        s["wahrnehmung"].update({"rate_hz": 6.2, "koerpersprache_lesbar": True, "abwesend": [{"person_id": 2, "person": "Gast", "vor_s": 20, "dauer_s": 100}]})
        z = mm.kopf_zeile(s, blick={})
        self.assertIn("schaut weg", z)
        self.assertIn("schüttelt gerade den Kopf", z)
        self.assertIn("Gast ging gerade (war 1 min da)", z)
        self.assertNotIn("seit 0 min", z)
        self.assertNotIn("Bilder/s", z)
        for w in ("nod or shake", "look at you", "came or left"):
            self.assertIn(w, mm.PERSONA)

    def test_kopf_zeile_bleibt_kurz_bei_vielen_gesichtern(self):
        g = [{"person": "Person %d" % i, "person_id": i, "score": 0.8, "abstand_cm": 90 + i, "gier": 0, "nick": 0, "spricht": i == 2,
              "blick": "zu mir", "geste": "nickt", "ort": {"azimut_grad": 5 * i, "richtung": "vor mir", "entfernung": "normal"}, "seit_s": 3600 * i} for i in range(1, 6)]
        w = {"rate_hz": 6.0, "koerpersprache_lesbar": True, "gesten_gezaehlt": {"nickt": 5}, "anwesend": [], "ereignisse": [{"vor_s": 10, "art": "kommt", "person": "Person %d" % i} for i in range(1, 6)],
             "abwesend": [{"person_id": 9, "person": "Gast", "vor_s": 100, "dauer_s": 900}]}
        z = mm.kopf_zeile({"ok": True, "pan": 0.0, "tilt": 0.0, "regler": "ruhe", "gesichter": g, "wahrnehmung": w, "gespraech": {"stimme_zeile": "Stimme: hoerbar", "partner_s": 3}}, blick={"zeile": "schaue zu Person 2"})
        self.assertLessEqual(len(z), 423, "420 chars + the ... marker of _short")
        self.assertTrue(z.endswith("..."))
        self.assertTrue(z.startswith("Kopf (PIXY, deine Augen/Ohren) sieht gerade: Person 1 vor mir 91 cm"))
        self.assertIn("Person 4", z, "four faces at most")
        self.assertNotIn("Person 5", z)

    def test_stimme_persona_und_gehoert_nachricht(self):
        for s in ("Gehört über deinen Kopf", "[kopf: nicke]", "[kopf: schüttle den Kopf]", "[kopf: mach <Bewegung>]", "[kopf: lerne Bewegung <Name>:", "[kopf: sag: <Text>]", "[kopf: prüf deine Stimme]", "NICHT hörbar", "[kopf: schau auf die Tasse]"):
            self.assertIn(s, mm.PERSONA, s)
        os.environ["FAKE_TEXT"] = "Ja, ich höre dich gut.\n[kopf: nicke]"
        r = self.mind.send("Gehört über deinen Kopf (Andreas sagt): hörst du mich?\n(Antworte gesprochen, kurz.)", "stimme")
        p = wait_done(self.mind, r["job"])
        self.assertEqual([e["text"] for e in p["events"] if e["kind"] == "text"], ["Ja, ich höre dich gut."])
        self.assertEqual([c for c in self.kopf_calls() if c[0] == "absicht"], [["absicht", "nicke"]])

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
        self.assertEqual(mm.parse_decision('{"say": "  ", "note": 1}'), {"say": None, "note": "1", "look": None})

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
