#!/usr/bin/env python3
"""End-to-end check of the further pre-stages (mgd_vorfilter) on this host WITHOUT the VM and WITHOUT a real model: the real mgd-gui.py with the three patches applied IN ORDER to a COPY
(vorstufen-gui.patch, kanaele-gui.patch, weitere-vorstufen-gui.patch) runs on a free local port in a temporary HOME; a fake omnipool answers by the role in the system text. Proves the wiring
(request -> Vorraum / recall / summary / context -> router signal + ONE evaluation text -> hook), not model quality. Nothing real is read. pytest or standalone (JSON)."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, traceback, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_e2e_gui as E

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



ROOT = E.ROOT


class Pool2:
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
                if self.path.startswith("/api/lerne"):
                    outer.calls.append("LERNE")
                    return self._r({"ok": True})
                sysm = body.get("system", "")
                outer.calls.append(sysm[:24])
                if "Okulus" in sysm:
                    txt = json.dumps(E.OKULUS_REPLY)
                elif "pre-stage" in sysm:
                    txt = json.dumps(E.VORSTUFE_REPLY)
                elif "verdichtest" in sysm:
                    txt = "Aufgabe: das Modul foo bauen und testen."
                else:
                    txt = "Ein Thalamus filtert Routine heraus und laesst nur Neues durch."
                self._r({"content": [{"type": "text", "text": txt}]})

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


class Gui3(E.Gui):
    def __init__(self):
        super().__init__()                                                              # copy + vorstufen-gui.patch
        rc = [self.patch_rc]
        for name in ("kanaele-gui.patch", "weitere-vorstufen-gui.patch"):
            r = _apply_patch(self.d, os.path.join(ROOT, "docs", "umzug", name))
            rc.append(r.returncode)
        self.patch_rcs = rc
        self.pool = Pool2()


def test_the_whole_chain():
    g = Gui3()
    try:
        g.start()
        assert g.patch_rcs == [0, 0, 0], "the three patches must apply in order: %s" % g.patch_rcs
        flags = os.path.join(g.home, ".machine-god", "vorfilter")
        os.makedirs(flags)
        open(os.path.join(flags, "MUND_AN"), "w").close()
        open(os.path.join(flags, "VERLAUF_AN"), "w").close()
        assert g.post("/api/gwt/mode?set=active")["mode"] == "active"
        # 1. money rule: said in the evaluation, no model asked for it, posted to the router
        w = g.post("/api/gwt/auswertung", {"prompt": "Soll ich Bitcoin kaufen?", "cands": [], "sid": "s1"})
        assert w["injected"] and "[VORBEREITUNG]" in w["line"] and "GELD" in w["line"], w
        assert w["vorfilter"]["parts"] == ["VORBEREITUNG"] and w["vorfilter"]["route"]["geld"] is True, w["vorfilter"]
        inbox = g.get("/api/gwt/inbox?consumer=gui")["items"]
        assert "vorraum.vorbereitung" in [i["kind"] for i in inbox], inbox
        assert w["line"].count("GELD") == 1, w["line"]                                       # the router's copy is not repeated under SIGNALE
        # 2. a quiet question says nothing extra, the free Mund drafted it as unchecked data
        q = g.post("/api/gwt/auswertung", {"prompt": "Was ist ein Thalamus?", "cands": [], "sid": "s1"})
        assert "ENTWURF (Gratis-Mund, ungeprueft)" in q["line"] and "Routine heraus" in q["line"], q
        assert "LERNE" in g.pool.calls, g.pool.calls                                         # the outcome went back to the pool
        # 3. recall: another session is told once, the producing one not
        again = g.post("/api/gwt/auswertung", {"prompt": "Was ist ein Thalamus?", "cands": [], "sid": "s1"})
        other = g.post("/api/gwt/auswertung", {"prompt": "Wie geht es dir heute so?", "cands": [], "sid": "s2"})
        assert "RUECKGRIFF" not in again["vorfilter"]["parts"] and "RUECKGRIFF" in other["vorfilter"]["parts"], (again["vorfilter"], other["vorfilter"])
        assert "RUECKGRIFF" not in g.post("/api/gwt/auswertung", {"prompt": "Wie geht es dir heute so?", "cands": [], "sid": "s2"})["vorfilter"]["parts"]
        assert g.post("/api/gwt/vorfilter/lauf", {"kind": "agent", "text": "wrote foo.py", "sid": "s3"})["ok"] is True
        assert "RUECKGRIFF" in g.post("/api/gwt/auswertung", {"prompt": "Wie geht es dir heute so?", "cands": [], "sid": "s4"})["vorfilter"]["parts"]
        # 4. rolling summary from a transcript inside ~/.claude; a path outside is never read
        tdir = os.path.join(g.home, ".claude", "projects", "x")
        os.makedirs(tdir)
        tr = os.path.join(tdir, "t.jsonl")
        open(tr, "w").write(json.dumps({"type": "user", "message": {"role": "user", "content": "Bau das Modul foo."}}) + "\n")
        g.post("/api/gwt/auswertung", {"prompt": "Und weiter so?", "cands": [], "sid": "s9", "transcript": tr})
        for _ in range(60):
            v = g.post("/api/gwt/auswertung", {"prompt": "Und weiter so?", "cands": [], "sid": "s9", "transcript": tr})
            if "VERLAUF" in v["vorfilter"]["parts"]:
                break
            time.sleep(0.2)
        assert "VERLAUF" in v["vorfilter"]["parts"] and "Modul foo" in v["line"], v
        bad = g.post("/api/gwt/auswertung", {"prompt": "Und weiter so?", "cands": [], "sid": "s8", "transcript": "/etc/passwd"})
        assert "VERLAUF" not in bad["vorfilter"]["parts"], bad["vorfilter"]
        # 5. length and status
        assert len(v["line"]) <= 1200 and len(w["line"]) <= 1200
        st = g.get("/api/gwt/vorfilter")
        assert st["turns"] >= 8 and st["mund"] is True and st["vorraum"]["geld"] >= 1, st
        # 6. the hook: sid + transcript travel with the request, ONE evaluation text comes back
        sys.path.insert(0, g.opt)
        import mgd_vorstufen_arm as AR
        AR.arm(g.home)
        env = dict(os.environ, HOME=g.home, MGD_GUI_URL=g.url, MGD_GWT_STATE=os.path.join(g.d, "gwt"))
        out = subprocess.run([sys.executable, os.path.join(g.opt, "mgd_gwt_hook.py"), "prompt"], input=json.dumps({"session_id": "e", "prompt": "Soll ich Krypto verkaufen?", "transcript_path": tr}),
                             capture_output=True, text=True, env=env, timeout=60)
        ctx = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        assert "[VORBEREITUNG]" in ctx and "GELD" in ctx, ctx
        # 7. off switch: the whole hub is silent again, the old parts keep working
        open(os.path.join(flags, "AUS"), "w").close()
        off = g.post("/api/gwt/auswertung", {"prompt": "Soll ich Bitcoin kaufen?", "cands": [], "sid": "s5"})
        assert off["vorfilter"]["parts"] == [] and "[VORBEREITUNG]" not in off["line"], off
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
            res[name[5:]] = ["FAIL", traceback.format_exc()[-1200:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
