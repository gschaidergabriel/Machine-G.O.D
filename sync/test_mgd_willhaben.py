import json, os, stat, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="mgdwh-"))
for d in ("conf", "state", "ps", "run", "bin"):
    (T / d).mkdir()
FAKE = T / "bin"
(FAKE / "wache.py").write_text('''import sys, os, time
T = %r
open(T + "/calls.log", "a").write("wache " + " ".join(sys.argv[1:]) + "\\n")
a = sys.argv[1:]
if a[:1] == ["--modus"]:
    open(T + "/conf/modus", "w").write(a[1] + "\\n"); print("Modus: " + a[1])
elif a == ["--status"]:
    print("Modus: " + open(T + "/conf/modus").read().strip()); print("Sperrliste: Margret, Rim")
    print("Manuelle Inserate: Anhaengerverleih"); print("Chats im Zustand: 7 | Sendungen letzte 24h: 2")
    print("Letzte Logzeilen:\\n2026-12-15 18:50:09 Lauf ok (voll): gesendet=0, gemeldet=0, trocken=0, 9s\\n\\nTimer: active")
elif a == ["--dry-run"]:
    time.sleep(0.3); print("TROCKEN fertig")
elif a == ["--testfaelle"]:
    print("ERGEBNIS: 3/3 Pruefungen OK")
else:
    sys.exit(9)
''' % str(T))
(FAKE / "schalter.py").write_text('''import sys
T = %r
open(T + "/calls.log", "a").write("schalter " + " ".join(sys.argv[1:]) + "\\n")
print("Schalter: " + (sys.argv[1] if len(sys.argv) > 1 else "?"))
''' % str(T))
(FAKE / "herkunft.py").write_text('import sys\nT = %r\nopen(T + "/calls.log", "a").write("herkunft " + " ".join(sys.argv[1:]) + "\\n")\nfor i in range(30): print("30.09. 23:%%02d  -  wache  Tia  Hallo %%d" %% (i, i))\n' % str(T))
(FAKE / "termin.py").write_text('import sys, json\nT = %r\nopen(T + "/calls.log", "a").write("termin " + " ".join(sys.argv[1:]) + "\\n")\nd = json.loads(sys.stdin.read())\nprint(json.dumps({"termine": [{"uid": "u", "titel": "?Tia 1", "datum": d["datum"], "zeit": "10:00", "codes": ["123"]}] if d["datum"].endswith("-16") else []}))\n' % str(T))
(FAKE / "deakt.py").write_text('import sys\nT = %r\nopen(T + "/calls.log", "a").write("deakt " + " ".join(sys.argv[1:]) + "\\n")\nprint("PROBE ok " + sys.argv[1])\n' % str(T))
(FAKE / "systemctl").write_text('#!/bin/sh\necho "ActiveState=active"\necho "Result=success"\n')
(FAKE / "systemctl").chmod(0o755)
(T / "conf/modus").write_text("voll\n")
(T / "conf/sperrliste.txt").write_text("# Kopf\nMargret      # Gutscheine\n\nRim         # Wasserkocher\n")
(T / "conf/manuell_inserate.txt").write_text("# Inserate\nAnhängerverleih\n")
(T / "conf/abholfenster.json").write_text(json.dumps({"notiz": "n", "ort": "Puntigam", "fenster": [{"tag": "2999-01-01", "von": 8, "bis": 16}]}))
(T / "state/profil-feed.jsonl").write_text('{"a":1}\n{"a":2}\n')
(T / "state/wache.log").write_text("".join("2026-12-15 18:%02d:00 Lauf ok (voll)\n" % i for i in range(50)))
(T / "ps/wunschliste-gemeldet.json").write_text(json.dumps({"willhaben|Hartschaum|2424 Zurndorf, privat": {"g": 12.9, "t": 5}, "willhaben|Tisch|8010 Graz": {"g": 5, "t": 9}}))
(T / "ps/interessen.json").write_text(json.dumps({"1": {"titel": "Bohrer", "preis": "5", "status": "active", "link": "https://www.willhaben.at/iad/object?adId=1", "chat_zeit": "2026-12-14T10:00", "letzte_ich": True},
                                                   "2": {"titel": "Evil", "link": "http://evil.example/x", "chat_zeit": "2026-12-15T10:00"}}))
py = "python3 " + str(FAKE) + "/"
os.environ.update(MGD_WH_CONF=str(T / "conf"), MGD_WH_STATE=str(T / "state"), MGD_WH_PS_STATE=str(T / "ps"), MGD_WH_RUN=str(T / "run"),
                  MGD_WH_CMD_WACHE=py + "wache.py", MGD_WH_CMD_ALTCHATS=py + "schalter.py", MGD_WH_CMD_KOMB=py + "schalter.py", MGD_WH_CMD_HERKUNFT=py + "herkunft.py",
                  MGD_WH_CMD_TERMIN=py + "termin.py", MGD_WH_CMD_DEAKT=py + "deakt.py", MGD_WH_SYSTEMCTL=str(FAKE / "systemctl"))
import mgd_willhaben as W  # noqa: E402

ORG = "http://127.0.0.1:8867"
srv = W.ThreadingHTTPServer(("127.0.0.1", 0), W.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % srv.server_port


def call(path, data=None, headers=None):
    h = dict(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(BASE + path, data=body, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=20) as x:
            return x.status, json.loads(x.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


def post(path, data, org=ORG, mgd="1"):
    h = {"Origin": org} if org else {}
    if mgd:
        h["X-MGD"] = mgd
    return call(path, data, h)


def calls():
    p = T / "calls.log"
    return p.read_text().splitlines() if p.exists() else []


def baks(prefix):
    return sorted(x.name for x in (T / "conf").iterdir() if x.name.startswith(prefix + ".bak-"))


class T_(unittest.TestCase):
    def test_get_status_aggregates(self):
        (T / "calls.log").write_text("")
        W._cache.clear()
        code, d = call("/willhaben/status")                   # plain GET (curl) works: read only, loopback host
        self.assertEqual(code, 200)
        self.assertIn("Modus: voll", d["wache"]["text"])
        self.assertEqual([x["eintrag"] for x in d["listen"]["sperr"]], ["Margret", "Rim"])
        self.assertEqual(d["listen"]["sperr"][0]["kommentar"], "Gutscheine")
        self.assertEqual(d["listen"]["manuell"][0]["eintrag"], "Anhängerverleih")
        self.assertTrue(d["abholfenster"]["aktiv"] and d["abholfenster"]["ort"] == "Puntigam")
        self.assertEqual(d["profilfeed"]["zeilen"], 2)
        self.assertEqual(len(d["herkunft"]["zeilen"]), 12)    # only the tail of the archive
        self.assertEqual(d["timer"]["wache"]["t_ActiveState"], "active")
        self.assertEqual(d["treffer"]["wunschliste"][0]["titel"], "Tisch")      # newest first
        self.assertEqual([x["link"] for x in d["treffer"]["interessen"]], ["", "https://www.willhaben.at/iad/object?adId=1"])   # foreign link dropped
        self.assertFalse(d["lauf_laeuft"])
        self.assertEqual(sorted(calls()), ["herkunft --datei", "schalter status", "schalter status", "wache --status"])   # only the reading commands

    def test_origin_and_host_guards(self):
        self.assertEqual(call("/willhaben/status", None, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(call("/willhaben/status", None, {"Origin": ORG})[0], 200)
        self.assertEqual(call("/willhaben/nope")[0], 404)
        self.assertEqual(call("/willhaben/log?name=../../etc/passwd")[1].get("error"), "Unbekanntes Protokoll.")

    def test_post_without_xmgd_or_origin_rejected(self):
        before = (T / "conf/modus").read_text()
        self.assertEqual(post("/willhaben/modus", {"modus": "aus"}, mgd=None)[0], 403)
        self.assertEqual(post("/willhaben/modus", {"modus": "aus"}, org=None)[0], 403)
        self.assertEqual(post("/willhaben/modus", {"modus": "aus"}, org="http://evil.example")[0], 403)
        self.assertEqual(post("/willhaben/modus", {"modus": "aus"}, mgd="0")[0], 403)
        self.assertEqual((T / "conf/modus").read_text(), before)

    def test_mode_calls_the_right_command_and_rejects_others(self):
        n = len(calls())
        for bad in ("an", "AUS", "voll; rm -rf /", "", None, 5, ["voll"]):
            self.assertIn("error", post("/willhaben/modus", {"modus": bad})[1])
        self.assertEqual(len(calls()), n)                      # nothing was executed for a bad mode
        for m in ("nur-melden", "erstanfragen", "aus", "voll"):
            c, r = post("/willhaben/modus", {"modus": m})
            self.assertTrue(r["ok"])
            self.assertEqual(calls()[-1], "wache --modus " + m)
            self.assertEqual((T / "conf/modus").read_text().strip(), m)

    def test_switch_whitelist(self):
        n = len(calls())
        self.assertIn("error", post("/willhaben/schalter", {"was": "wache", "an": True})[1])
        self.assertIn("error", post("/willhaben/schalter", {"was": "altchats", "an": "ja"})[1])
        self.assertEqual(len(calls()), n)
        self.assertTrue(post("/willhaben/schalter", {"was": "altchats", "an": False})[1]["ok"])
        self.assertEqual(calls()[-1], "schalter aus")
        self.assertTrue(post("/willhaben/schalter", {"was": "kombinieren", "an": True})[1]["ok"])
        self.assertEqual(calls()[-1], "schalter an")

    def test_list_add_del_makes_backup_and_keeps_comments(self):
        p = T / "conf/sperrliste.txt"
        orig = p.read_text()
        c, r = post("/willhaben/liste", {"liste": "sperr", "aktion": "add", "eintrag": "  Neuer Name "})
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(baks("sperrliste.txt")), 1)
        self.assertEqual((T / "conf" / r["backup"]).read_text(), orig)          # backup = state before the write
        new = p.read_text()
        self.assertTrue(new.startswith(orig) and "Neuer Name  # Desk " in new)   # comments + blank line kept, entry appended
        self.assertIn("# Kopf", new)
        self.assertIn("error", post("/willhaben/liste", {"liste": "sperr", "aktion": "add", "eintrag": "neuer name"})[1])   # duplicate
        c, r = post("/willhaben/liste", {"liste": "sperr", "aktion": "del", "eintrag": "Margret"})
        self.assertTrue(r["ok"])
        self.assertNotIn("Margret", p.read_text())
        self.assertIn("Rim         # Wasserkocher", p.read_text())             # untouched line stays byte for byte
        self.assertIn("error", post("/willhaben/liste", {"liste": "sperr", "aktion": "del", "eintrag": "Gibtesnicht"})[1])
        c, r = post("/willhaben/liste", {"liste": "manuell", "aktion": "add", "eintrag": "Wohnwagen"})
        self.assertTrue(r["ok"] and "Wohnwagen" in (T / "conf/manuell_inserate.txt").read_text())
        self.assertEqual(len(baks("manuell_inserate.txt")), 1)

    def test_list_rejects_bad_input_without_writing(self):
        before = {x.name: x.read_bytes() for x in (T / "conf").iterdir() if x.is_file()}
        for e in ("", "   ", "a\nb", "a\rb", "x" * 81, "mit # Kommentar", None, 5, "a\u2028b", "a\x00b"):
            self.assertIn("error", post("/willhaben/liste", {"liste": "sperr", "aktion": "add", "eintrag": e})[1], repr(e))
        self.assertIn("error", post("/willhaben/liste", {"liste": "modus", "aktion": "add", "eintrag": "x"})[1])
        self.assertIn("error", post("/willhaben/liste", {"liste": "sperr", "aktion": "drop", "eintrag": "x"})[1])
        self.assertEqual({x.name: x.read_bytes() for x in (T / "conf").iterdir() if x.is_file()}, before)
        self.assertEqual(len(post("/willhaben/liste", {"liste": "sperr", "aktion": "add", "eintrag": "x" * 80})[1].get("liste", [])) > 0, True)   # exactly 80 is fine

    def test_pickup_window_off_with_backup(self):
        p = T / "conf/abholfenster.json"
        c, r = post("/willhaben/abholfenster/aus", {})
        self.assertTrue(r["ok"] and r["fenster"]["aus"] and not r["fenster"]["aktiv"])
        self.assertTrue(json.loads(p.read_text())["aus"])
        self.assertEqual(json.loads(p.read_text())["ort"], "Puntigam")
        self.assertEqual(len(baks("abholfenster.json")), 1)
        self.assertNotIn("aus", json.loads((T / "conf" / r["backup"]).read_text()))
        self.assertTrue(post("/willhaben/abholfenster/aus", {})[1]["schon"])     # second call: nothing to do, no new backup
        self.assertEqual(len(baks("abholfenster.json")), 1)

    def test_deactivate_probe_only_digits_and_never_ja(self):
        n = len(calls())
        for bad in ("abc", "12345", "1234567890123", "123456 --ja", "123456\n--ja", "", None, True, "--ja", "../1234567"):
            self.assertIn("error", post("/willhaben/deaktivieren-probe", {"id": bad})[1], repr(bad))
        self.assertEqual(len(calls()), n)
        c, r = post("/willhaben/deaktivieren-probe", {"id": "1234567890"})
        self.assertTrue(r["ok"] and "PROBE ok" in r["ausgabe"])
        self.assertEqual(calls()[-1], "deakt 1234567890")                        # exactly the id, no --ja
        self.assertFalse(any("--ja" in c for c in calls()))

    def test_job_dry_run_in_background(self):
        c, r = post("/willhaben/job", {"name": "trockenlauf"})
        self.assertTrue(r["ok"])
        self.assertIn("error", post("/willhaben/job", {"name": "trockenlauf"})[1])   # one at a time
        for _ in range(50):
            s = call("/willhaben/job?name=trockenlauf")[1]
            if not s["laeuft"]:
                break
            time.sleep(0.1)
        self.assertEqual((s["laeuft"], s["rc"]), (False, 0))
        self.assertIn("TROCKEN fertig", s["ausgabe"])
        self.assertEqual(calls()[-1], "wache --dry-run")
        self.assertIn("error", post("/willhaben/job", {"name": "senden"})[1])
        self.assertTrue(post("/willhaben/job", {"name": "testfaelle"})[1]["ok"])
        time.sleep(0.5)
        self.assertIn("3/3", call("/willhaben/job?name=testfaelle")[1]["ausgabe"])

    def test_combine_preview_job_runs_even_while_wache_runs(self):
        import fcntl
        time.sleep(0.6)
        (T / "state/lauf.lock").write_text("")
        with open(T / "state/lauf.lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            self.assertTrue(post("/willhaben/job", {"name": "kombtrocken"})[1]["ok"])      # reads contacts only, no browser
        time.sleep(0.6)
        self.assertEqual(calls()[-1], "schalter trocken")                                 # exactly the preview, never "lauf"

    def test_job_refused_while_wache_runs(self):
        import fcntl
        time.sleep(0.6)
        (T / "state/lauf.lock").write_text("")
        with open(T / "state/lauf.lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            self.assertTrue(call("/willhaben/status")[1].get("lauf_laeuft") or W.lauf_laeuft())
            W._cache.clear()
            self.assertIn("läuft gerade", post("/willhaben/job", {"name": "trockenlauf"})[1]["error"])
            self.assertIn("läuft gerade", post("/willhaben/deaktivieren-probe", {"id": "123456"})[1]["error"])
        self.assertFalse(W.lauf_laeuft())

    def test_log_and_termine(self):
        r = call("/willhaben/log?name=wache")[1]
        self.assertEqual(len(r["zeilen"]), 40)
        self.assertFalse(call("/willhaben/log?name=altchats")[1]["vorhanden"])      # missing file is fine
        t = call("/willhaben/termine")[1]
        self.assertTrue(t["tage"] == 7 and t["fehler"] == "")
        self.assertTrue(all(x["datum"].endswith("-16") for x in t["termine"]))

    def test_pure_helpers(self):
        self.assertEqual(W.parse_list("# c\nA  # x\n\nB\n"), [{"eintrag": "A", "kommentar": "x"}, {"eintrag": "B", "kommentar": ""}])
        self.assertEqual(W.check_entry(" ok ")[0], "ok")


if __name__ == "__main__":
    unittest.main()
