#!/usr/bin/env python3
"""End-to-end check of the channel chain on this host WITHOUT the VM, WITHOUT a real model and WITHOUT reading any real channel: the real mgd-gui.py (vorstufen-gui.patch + kanaele-gui.patch applied to a COPY)
runs in a temp HOME, the host feeder's KanalQuelle reads STAND-INS (temp state files), pushes Z|kanal-* lines through the real /api/retina/* endpoints, the guest producer posts router signals, Okulus thinks
(fake pool), an outage interrupts the main layer once and becomes an immune alert. Proves the wiring, not model quality. pytest or standalone (JSON)."""
import json, os, subprocess, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import okulus_feed as F
import okulus_geraete as G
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




def put(p, text, mtime=None):
    open(p, "w").write(text)
    if mtime:
        os.utime(p, (mtime, mtime))


def test_the_whole_channel_chain():
    g = E.Gui()
    try:
        r = _apply_patch(g.d, os.path.join(ROOT, "docs", "umzug", "kanaele-gui.patch"))
        assert r.returncode == 0, r.stdout + r.stderr                                          # the second patch applies after the first
        g.opt_env = {"MGD_KANAELE": "0", "MGD_KANAELE_ENTPRELL_S": "0"}
        os.environ.update(g.opt_env)
        g.start()
        st, conf, mg = (os.path.join(g.d, x) for x in ("state", "conf", "mgd"))
        os.makedirs(os.path.join(st, "wa-web")), os.makedirs(os.path.join(mg, "wachat"))
        now = time.time()
        put(os.path.join(st, "mail-monitor-buchung-letzte-uid.txt"), "100", now - 30)
        put(os.path.join(st, "mail-monitor-buchung-fehlerlaeufe.txt"), "0")
        put(os.path.join(st, "mail-monitor-buchung.log"), "SECRET SUBJECT Max Mustermann max@example.org\n", now - 3000)
        F.BASE = g.url
        F.register(F.__dict__["_req"], conf)
        T = [time.time()]
        q = F.KanalQuelle(state=st, mgd=mg, conf=conf, run=lambda argv: (0, "active\n"), adb_status=lambda: {"adb": True, "geraete": [{"serial": "S1", "zustand": "device", "modell": "X"}], "schritt": "verbunden"})
        feeder = F.Feeder([q], F.real_push(conf, lambda p, b, **k: F._req(p, b, **{kk: vv for kk, vv in k.items() if kk == "timeout"}), vm=False), clock=lambda: T[0], static=G.STATIC_FEED)
        assert sorted(feeder.beat()["denied"]) == ["kanal-mail", "kanal-phone", "kanal-wa"], "nothing arrives before Andreas approves each channel device"
        for d in g.get("/api/retina/devices")["devices"]:
            if d["name"].startswith("Kanal "):
                g.post("/api/retina/device", {"id": d["id"], "approved": True})                 # Andreas' gate (the test plays him)
        feeder.last.clear()
        T[0] += 40
        assert feeder.beat()["zeilen"] == 3
        t = g.post("/api/kanaele/tick")
        assert sorted(t["kanaele"]) == ["mail", "phone", "wa"] and t["posted"] == [], t         # a quiet start posts nothing
        v = g.get("/api/kanaele")
        assert v["kanaele"]["mail"]["z"] == "ok" and v["kanaele"]["phone"]["z"] == "ok" and v["ausfaelle"] == [], v
        for bad in ("SECRET", "Mustermann", "@", "S1"):
            assert bad not in json.dumps(v) and bad not in json.dumps(g.get("/api/retina/devices")), bad
        # Okulus gets the lines through the thalamus (the only way: Sehen text)
        assert g.post("/api/gwt/okulus/tick")["result"] == "gedacht"
        # the mail monitor stops running: the host feed says "getrennt", the guest alarms
        put(os.path.join(st, "mail-monitor-buchung-letzte-uid.txt"), "100", now - 4000)
        T[0] += 40
        assert feeder.beat()["zeilen"] >= 1
        t = g.post("/api/kanaele/tick")
        assert [(x["kind"], x["key"]) for x in t["posted"]] == [("kanal.ausfall", "mail")], t
        assert g.get("/api/kanaele")["ausfaelle"] == ["mail"]
        g.post("/api/gwt/mode?set=active")
        c = g.post("/api/gwt/cycle", {"prompt": "hello", "cands": []})
        assert any(i.startswith(("sig:kanal.ausfall", "sig:amygdala.alarm:kanal.ausfall")) for i in c["interrupts"]) and "mail" in c["line"], c        # the main layer is told once (since the Amygdala is active the interrupt travels as its alarm: sig:amygdala.alarm:kanal.ausfall~mail)
        assert "z=" not in c["line"] and "kanal-mail" not in c["line"], c["line"]                                    # classes in words, never the feed line
        inbox = g.get("/api/gwt/inbox?consumer=okulus")["items"]
        assert any(i["kind"] == "kanal.ausfall" for i in inbox) and all("Mustermann" not in json.dumps(i) for i in inbox), inbox   # Okulus' ears hear the outage
        im = g.get("/api/gwt/immune")
        assert any(a["knob"] == "alert:kanal-mail" for a in im["actions_recent"]), im["actions_recent"]              # immune got the alarm
        w = g.post("/api/gwt/auswertung", {"prompt": "what is up", "cands": [], "collect": True})
        assert "kanal-mail" not in w["line"] and "SECRET" not in w["line"] and "Mustermann" not in w["line"], w["line"]
    finally:
        g.stop()
        for k in ("MGD_KANAELE", "MGD_KANAELE_ENTPRELL_S"):
            os.environ.pop(k, None)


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
