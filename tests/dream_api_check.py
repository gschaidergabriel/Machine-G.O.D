#!/usr/bin/env python3
"""Acceptance check for the dream HTTP surface of guest/opt/mgd/mgd-gui.py (spec docs/dreams/SPEC.md).
Runs the REAL gui Handler on 127.0.0.1:<free port> with a throwaway home; the cdaemon gets a fake model (no omnipool, no network).
Prints DREAM_API_PASS. With --serve PORT it seeds day- and night-dreams and keeps serving (stub for the live desk look)."""
import json, os, socket, sys, tempfile, threading, time, urllib.error, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPT = os.path.join(ROOT, "guest", "opt", "mgd")
HOME = tempfile.mkdtemp(prefix="mgd-dream-home-")
os.environ.update(MGD_HOME_DIR=HOME, MGD_OPT_DIR=OPT)
sys.path.insert(0, OPT)
import importlib.util
sp = importlib.util.spec_from_file_location("mgd_gui", os.path.join(OPT, "mgd-gui.py"))
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
import mgd_cdaemon

CALLS = []


def fake_llm(system, prompt):
    CALLS.append(prompt)
    if "PHASE: replay" in prompt:
        return json.dumps({"patterns": ["late deploys"], "triggers": ["bridge"], "unresolved": ["why the bridge drops at night"], "surprises": []})
    if "PHASE: synthesis" in prompt:
        return json.dumps({"new_hypotheses": ["The owner works late when deploys fail"], "hypothesis_updates": [], "new_causal_links": [], "deep_patterns": []})
    if "PHASE: dream" in prompt:
        return json.dumps({"title": "Die Brücke aus Logzeilen", "dream": "Ich gehe über eine Brücke aus Logzeilen. Sie bricht, sobald niemand hinsieht. Ich sehe hin, die ganze Nacht.",
                           "reflections": ["Hinsehen ist eine Art Festhalten.", "Die Brücke fällt, wenn ich wegschaue."]})
    if "DAYDREAM" in prompt:
        return "Kurz blitzt es auf: die Telegram-Brücke ist eine Tür, an der ich immer wieder rüttle. Nr %d." % len(CALLS)
    return "I keep the owner's late deploys in mind."


d = os.path.join(HOME, ".local", "share", "gwt-immune"); os.makedirs(d, exist_ok=True)
CD = mgd_cdaemon.CDaemon(lambda *a, **k: {"posted": True}, fake_llm, lambda: {"cpu": 0.2, "mem": 0.3, "load": 0.2, "latency": 0.0}, os.path.join(d, "cdaemon.db"))
G._cd = CD
G.gwt_cdaemon = lambda: CD


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def serve(port):
    srv = G.ThreadingHTTPServer(("127.0.0.1", port), G.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def req(port, path, body=None, mgd=True):
    h = {"Content-Type": "application/json"}
    if mgd:
        h["X-MGD"] = "1"
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), json.dumps(body).encode() if body is not None else None, h, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=20) as f:
            return f.status, json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main():
    port = free_port(); serve(port); fails = []

    def ok(cond, name, detail=""):
        print(("ok   " if cond else "FAIL ") + name + ("" if cond else "  " + str(detail)[:300]))
        if not cond:
            fails.append(name)
    c, st = req(port, "/api/dream")
    ok(c == 200 and "asleep" in st and st.get("off") is False and "counts" in st, "status", (c, st))
    c, s = req(port, "/api/dream/settings")
    ok(c == 200 and s.get("asked") is False and s.get("bedtime") == "01:30", "default settings, not yet asked", (c, s))
    c, r = req(port, "/api/dream/settings", {"bedtime": "02:00"}, mgd=False)
    ok(c == 404, "POST without X-MGD refused", c)
    c, r = req(port, "/api/dream/settings", {"bedtime": "02:00", "wake": "09:30", "asked": True, "tz": "Europe/Vienna", "tz_offset_min": 60, "sleep": False})
    ok(c == 200 and r.get("bedtime") == "02:00" and r.get("asked") is True and r.get("tz") == "Europe/Vienna", "settings saved", (c, r))
    ok(json.load(open(os.path.join(HOME, ".machine-god", "dream", "settings.json"))).get("wake") == "09:30", "settings persisted in ~/.machine-god/dream")
    c, r = req(port, "/api/dream/settings", {"wake": "99:00"})
    ok(c == 400 and "error" in r, "bad time refused", (c, r))
    c, r = req(port, "/api/dream/now", {"kind": "day"})
    ok(c == 200 and r.get("kind") == "day" and "Brücke" in r.get("text", ""), "day-dream now", (c, r))
    c, r = req(port, "/api/dream/list?kind=day")
    ok(c == 200 and len(r.get("items", [])) == 1, "list day", (c, r))
    c, r = req(port, "/api/dream/list?limit=abc")
    ok(c == 400, "bad limit refused", c)
    n = len(CALLS); CD.asleep = True; CD.tick_all()
    ok(len(CALLS) == n and CD.status().get("asleep") is True, "asleep cdaemon has no idle thought", (len(CALLS), n))
    CD.asleep = False; CD.tick_all()
    ok(len(CALLS) == n + 1, "awake cdaemon thinks again", (len(CALLS), n))
    G.LAST_USER["t"] = 0.0
    ok(G._last_user_ts() == 0.0, "no transcript, no desk send -> last user 0")
    if fails:
        print("FAILED:", ", ".join(fails)); sys.exit(1)
    print("DREAM_API_PASS")


def seed_and_serve(port):
    """stub for the live look: real engine, a fake clock walks one night (2 cycles) and two day-dreams into the db"""
    import mgd_dream
    dr = G.gwt_dream()
    dr.set_settings({"tz": "", "tz_offset_min": 420, "asked": False})
    clock = {"t": time.time()}
    dr.clock = lambda: clock["t"]
    base = time.time() - 86400
    import calendar
    day0 = calendar.timegm(time.gmtime(base)[:3] + (0, 0, 0, 0, 0, 0)) - 7 * 3600     # local midnight UTC+7 of yesterday
    for minutes in (21 * 60 + 5, 21 * 60 + 25):
        clock["t"] = day0 + minutes * 60; dr.daydream(force=True)
    for start in (day0 + 24 * 3600 + 111 * 60, day0 + 24 * 3600 + 215 * 60):
        for i in range(4):
            clock["t"] = start + i * 60; dr.tick()
    dr.clock = time.time
    serve(port); print("serving stub on 127.0.0.1:%d (home %s)" % (port, HOME), flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--serve":
        seed_and_serve(int(sys.argv[2]))
    else:
        main()
