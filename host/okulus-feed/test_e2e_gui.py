#!/usr/bin/env python3
"""End-to-end check of the whole pre-stage chain on this host WITHOUT the VM and WITHOUT a real model: the real mgd-gui.py (with docs/umzug/vorstufen-gui.patch applied to a COPY) runs on a free local port
in a temporary HOME, a fake omnipool answers /v1/models, /api/waehle and /v1/messages with canned JSON, the host feeder pushes text lines through the real /api/retina/* endpoints, Okulus thinks,
and the prompt hook receives ONE evaluation text. Proves the wiring (feed -> Retina -> Okulus -> router/Auswertung -> hook), not model quality. Nothing real is read: the feeder sources are fakes.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, traceback, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import okulus_feed as F
import okulus_geraete as G

def _already_in(d, p):
    """True when (nearly) every substantial line a patch adds is already in the patched file: the code evolved after the patch was written (hunks no longer fit, so even
    `patch -R` fails), but the feature is part of mgd-gui.py / mgd_sync.py"""
    added, tot, have = {}, 0, 0
    cur = None
    for l in open(p, errors="replace").read().split("\n"):
        if l.startswith("+++ "):
            cur = l[4:].split("\t")[0].split(" ")[0][2:]
            if cur not in added:
                added[cur] = open(os.path.join(d, cur), errors="replace").read() if os.path.exists(os.path.join(d, cur)) else ""
        elif l.startswith("+") and len(l.strip()) > 41 and cur:
            tot += 1
            have += l[1:].strip() in added[cur]
    return tot > 0 and have >= 0.9 * tot


def _apply_patch(d, p):
    """apply a docs/umzug/*.patch to the COPY in d. Since the image waves of 9-11.12. these patches are ALREADY part of guest/opt/mgd/mgd-gui.py: if the reverse patch fits
    (content check) the code is there and nothing is applied (before: 'Reversed or previously applied' = rc 1 = false red)"""
    if _already_in(d, p):
        return subprocess.CompletedProcess([], 0, "", "already applied")
    return subprocess.run(["patch", "-p1", "-d", d, "--quiet", "-i", p], capture_output=True, text=True)



OKULUS_REPLY = {"bewertung": [], "moeglichkeiten": [{"text": "a person is at the gate", "p": 0.7, "erwartet": "motion", "widerlegt_wenn": "empty"}],
                "urteil": {"relevanz": 0.9, "konfidenz": 0.8, "kurz": "A person stands at the gate and a knock is audible.", "lage": "mehrere_personen"}, "lehre": None,
                "zusammenschau": {"verhaeltnis": "bestaetigt", "text": "Camera sees a person, microphone hears a knock.", "folgerung": "Someone arrived."}}
VORSTUFE_REPLY = {"user_intent": "learn what is going on", "hypotheses": [{"text": "a visitor arrived", "refs": []}], "counter_hypotheses": [{"text": "a delivery", "refs": []}], "broadcast_ids": [],
                  "tool_selection": ["Read"], "epistemik": {"known": ["gate camera active"], "unknown": ["who it is"]}, "self_queries": [], "watch_out": "", "directive": "Answer from the situation line first.",
                  "world_facts": [{"text": "gate camera sees a person", "domain": "OBSERVATION", "refs": []}], "self_state": "calm", "impact": {"touches": "gate", "changes": "nothing", "for_me": "low", "meaning": "arrival"}}


class FakePool:
    def __init__(self):
        self.calls, outer = [], self

        class Hd(http.server.BaseHTTPRequestHandler):
            def _r(self, obj, code=200):
                b = json.dumps(obj).encode()
                self.send_response(code), self.send_header("Content-Length", str(len(b))), self.end_headers(), self.wfile.write(b)

            def do_GET(self):
                self._r({"data": [{"id": "fake/model"}]})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path.startswith("/api/waehle"):
                    return self._r({"rang": [{"model": "fake/model", "status": "ok", "provider": "f", "p": 0.9, "lat": 0.1}]})
                outer.calls.append(body.get("system", "")[:30])
                reply = OKULUS_REPLY if "Okulus" in body.get("system", "") else VORSTUFE_REPLY
                self._r({"content": [{"type": "text", "text": json.dumps(reply)}]})

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Gui:
    def __init__(self):
        self.d = tempfile.mkdtemp(prefix="okue2e-")
        self.opt = os.path.join(self.d, "guest", "opt", "mgd")
        shutil.copytree(os.path.join(ROOT, "guest", "opt", "mgd"), self.opt, ignore=shutil.ignore_patterns("__pycache__", "assets", "knowledge", "voice", "ext"))
        os.makedirs(os.path.join(self.d, "sync"))
        shutil.copy(os.path.join(ROOT, "sync", "mgd_sync.py"), os.path.join(self.d, "sync", "mgd_sync.py"))
        r = _apply_patch(self.d, os.path.join(ROOT, "docs", "umzug", "vorstufen-gui.patch"))
        self.patch_rc = r.returncode
        r2 = _apply_patch(self.d, os.path.join(ROOT, "docs", "umzug", "einzelgeraete-gast.patch"))      # the guest source lists name the per-device names (2026-12-15); applied to the COPY only, the real guest is untouched until `mgd sync`
        assert r2.returncode == 0, r2.stdout + r2.stderr
        self.home = os.path.join(self.d, "home")
        os.makedirs(os.path.join(self.home, ".secret"))
        open(os.path.join(self.home, ".secret", "omni.key"), "w").write("fake-key-for-the-fake-pool")
        self.pool, self.port = FakePool(), free_port()
        self.url = "http://127.0.0.1:%d" % self.port

    def start(self):
        gui = os.path.join(self.opt, "mgd-gui.py")
        env = dict(os.environ, HOME=self.home, MGD_HOME_DIR=self.home, MGD_OPT_DIR=os.path.dirname(gui), MGD_GUI_PORT=str(self.port), MGD_GUI_BIND="127.0.0.1", ANTHROPIC_BASE_URL=self.pool.url,
                   MGD_GWT_IMMUNE="0", MGD_OKULUS="0", MGD_CDAEMON="0", MGD_COLLECTORS="0", MGD_GWT_DB=os.path.join(self.home, "u.db"))
        self.p = subprocess.Popen([sys.executable, gui], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=self.d)
        for _ in range(60):
            try:
                self.get("/health")
                return
            except Exception:                            # noqa: BLE001
                time.sleep(0.25)
        raise RuntimeError("gui did not start")

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=10) as r:
            return json.loads(r.read().decode())

    def post(self, path, body=None, timeout=60):
        rq = urllib.request.Request(self.url + path, json.dumps(body or {}).encode(), {"Content-Type": "application/json", "X-MGD": "1"})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def stop(self):
        try:
            self.p.terminate()
            self.p.wait(timeout=5)
        except Exception:                                # noqa: BLE001
            pass
        shutil.rmtree(self.d, ignore_errors=True)


def test_the_whole_chain():
    g = Gui()
    try:
        g.start()
        assert g.patch_rc == 0, "the gui patch must apply"
        conf = os.path.join(g.d, "conf")
        F.BASE = g.url
        F.register(F.__dict__["_req"], conf)                                                # the always-present devices exist, NOT approved
        T = [time.time()]
        feeder = F.Feeder([lambda: [("S", "schirm-1", "Terminal, dunkel; Themen: build"), ("K", "tor", "Person nah, 4 s"), ("Z", "foto-lerner", "87 Fotos")],
                           lambda: [("H", "kamera-54", "abw=5.20;db=-40.1;n30=1;aktiv=knall;lernt=0;tz=tag;ev=knall@%d" % int(time.time() - 20))]],
                          F.real_push(conf, lambda p, b, **k: F._req(p, b, **{kk: vv for kk, vv in k.items() if kk in ("timeout",)}), vm=False), clock=lambda: T[0], static=G.STATIC_FEED)
        assert sorted(feeder.beat()["denied"]) == ["kamera-tor", "lernzahlen", "mikrofon-kamera-54", "schirm-1"], "nothing may arrive before Andreas approves (each device on its own)"
        assert g.post("/api/gwt/okulus/tick")["result"] == "keine_sicht"                  # nothing seen yet
        byname = {d["name"]: d["id"] for d in g.get("/api/retina/devices")["devices"]}
        assert {"Bildschirm 1", "Kamera Tor", "Mikrofon Kamera 54", "Lernzahlen", "Kanal Mail"} <= set(byname) and not any(d["approved"] for d in g.get("/api/retina/devices")["devices"]), byname
        for n in ("Bildschirm 1", "Kamera Tor", "Mikrofon Kamera 54"):                      # Andreas' gate (here: the test plays him); Lernzahlen stays BLOCKED
            g.post("/api/retina/device", {"id": byname[n], "approved": True})
        T[0] += 40
        r = feeder.beat()
        assert r["zeilen"] == 3 and set(r["geraete"]) == {"schirm-1", "kamera-tor", "mikrofon-kamera-54"} and r["denied"] == ["lernzahlen"], r
        g.post("/api/retina/device", {"id": byname["Lernzahlen"], "approved": True})
        T[0] += 40
        r = feeder.beat()
        assert r["zeilen"] == 1 and not r["denied"], r
        assert g.post("/api/gwt/okulus/tick")["result"] == "gedacht"
        ok = g.get("/api/gwt/okulus")
        assert ok["organs"]["sehen"]["status"] == "ok" and ok["organs"]["gehoer"]["status"] == "ok", ok["organs"]          # both senses reached Okulus
        assert "knock is audible" in ok["line"] and "Zusammenschau Sehen+Hoeren [bestaetigt]" in ok["line"], ok["line"]
        inbox = g.get("/api/gwt/inbox?consumer=gui")["items"]
        assert inbox and {i["kind"] for i in inbox} <= {"okulus.kopf", "okulus.aussen"} and "Person nah" not in json.dumps(inbox), inbox   # only the verdicts of the three stages (head vs outdoor eyes) reached the router, never the feed
        a = g.post("/api/gwt/mode?set=active")
        assert a["mode"] == "active"
        w = g.post("/api/gwt/auswertung", {"prompt": "what is going on at the gate", "cands": [], "collect": True})
        assert w["injected"] and w["line"].count("[LAGE]") == 1 and w["line"].count("[DENKEN]") == 1 and "knock is audible" in w["line"], w
        assert w["line"].count("knock is audible") == ok["line"].count("knock is audible"), w["line"]      # the router's copy of the verdicts is not repeated under SIGNALE (one per stage line, the stub answers alike)
        assert "Person nah" not in w["line"] and "Terminal, dunkel" not in w["line"], w["line"]   # the raw feed never reaches the main layer
        # the hook: armed -> ONE evaluation text as additionalContext
        sys.path.insert(0, g.opt)
        import mgd_vorstufen_arm as AR
        AR.arm(g.home)
        env = dict(os.environ, HOME=g.home, MGD_GUI_URL=g.url, MGD_GWT_STATE=os.path.join(g.d, "gwt"))
        out = subprocess.run([sys.executable, os.path.join(g.opt, "mgd_gwt_hook.py"), "prompt"], input=json.dumps({"session_id": "e", "prompt": "what is going on at the gate"}), capture_output=True, text=True, env=env, timeout=60)
        ctx = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        assert "[LAGE]" in ctx and "[DENKEN]" in ctx and "Person nah" not in ctx, ctx
        v = g.get("/api/gwt/vorstufe")
        assert v["llm"] is True and "stats" in v, v                                           # the patch's status addition
        assert any("Okulus" in c for c in g.pool.calls) and any("pre-stage" in c for c in g.pool.calls), g.pool.calls
    finally:
        g.stop()


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
