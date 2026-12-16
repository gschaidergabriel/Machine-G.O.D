#!/usr/bin/env python3
"""Acceptance checks for mgd_immun.py (core) and mgd_immun_pruefer.py (ported host checks) = the complete immune system inside Machine God.
Written BEFORE the code (spec: docs/umzug/immun-komplett.md). Standalone (prints {check: [PASS|FAIL, detail]}); fake systemctl, stub HTTP server, temp dirs; needs no VM and no network.
Ports (host -> guest): immun.py (check -> ladder -> ticket -> learn), absturzmeldung, dauerrot, puls-pruefen, klartext-pruefen, db-autoritaet, fluechtig, hook-doppel, zuglimit,
gatter, betrieb-pruefen, speicher-wache, okulus-wache, retrieval-waechter, selbsttests-waechter, regressions-waechter (report changes only)."""
import hashlib, hmac, importlib.util, json, os, sqlite3, stat, subprocess, sys, tempfile, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import mgd_immun as I          # noqa: E402
import mgd_immun_pruefer as P  # noqa: E402

TMP = tempfile.mkdtemp(prefix="immun-test-")
SECRET = "sk-" + "A1b2C3d4E5f6G7h8I9j0"          # a made-up key shape; must never show up in any output


class Clock:
    def __init__(self, t=None):
        self.t = time.time() if t is None else t

    def __call__(self):
        return self.t

    def adv(self, s):
        self.t += s


# ---------- stub HTTP server (GUI + relay) ----------
ROUTES = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n) if n else None
        r = ROUTES.get(self.path.split("?")[0])
        if r is None:
            self.send_response(404); self.end_headers(); return
        code, body = r() if callable(r) else (200, r)
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    do_GET = do_POST = _go


SRV = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % SRV.server_address[1]


def fake_systemctl(units):
    """units: {name: dict(active=, load=, enabled=, trigger_age=, result=)}; a script answering `show` (LoadState, ActiveState, UnitFileState, Result, LastTriggerUSec as @epoch) and is-active"""
    path = os.path.join(TMP, "systemctl")
    open(os.path.join(TMP, "units.json"), "w").write(json.dumps(units))
    script = """#!/usr/bin/env python3
import json, sys, time
U = json.load(open(UNITS_JSON))
a = sys.argv[1:]
open(CALLS, "a").write(" ".join(a) + "\\n")
u = a[-1]
d = U.get(u)
if a[0] == "is-active":
    print(d["active"] if d else "inactive"); sys.exit(0 if d and d["active"] == "active" else 3)
if a[0] == "show":
    if not d:
        print("LoadState=not-found\\nActiveState=inactive\\nUnitFileState=\\nResult=success\\nLastTriggerUSec=n/a"); sys.exit(0)
    lt = "n/a" if d.get("trigger_age") is None else "@" + str(int(time.time() - d["trigger_age"]))
    print("LoadState=" + d.get("load", "loaded")); print("ActiveState=" + d["active"]); print("UnitFileState=" + d.get("enabled", "enabled"))
    print("Result=" + d.get("result", "success")); print("LastTriggerUSec=" + lt)
    sys.exit(0)
if a[0] in ("restart", "reset-failed"):
    sys.exit(0)
""".replace("UNITS_JSON", repr(os.path.join(TMP, "units.json"))).replace("CALLS", repr(os.path.join(TMP, "calls")))
    open(path, "w").write(script)
    os.chmod(path, 0o755)
    open(os.path.join(TMP, "calls"), "w").close()
    return [path]


def calls():
    return [l.strip() for l in open(os.path.join(TMP, "calls"))]


def mk_home(name):
    h = os.path.join(TMP, name)
    for d in (".machine-god/immune", ".machine-god/gwt-immune", ".machine-god/immun", ".brain/agentzero", ".brain/immun", ".claude", ".claude/star", ".claude/hooks", "workspace"):
        os.makedirs(os.path.join(h, d), exist_ok=True)
    return h


def mk_im(name, pruefer=None, cfg_over=None, clock=None, restart=None):
    h = mk_home(name)
    cfg = I.default_cfg(home=h)
    if "systemctl" not in (cfg_over or {}):
        cfg["systemctl"] = fake_systemctl({})
    cfg.update(gui_base=BASE, relay_base=BASE, proc_mounts=os.path.join(h, "mounts"), meminfo=os.path.join(h, "meminfo"),
               tests=[], boot_ts=None, settle_s=0, grace_s=0)
    cfg.update(cfg_over or {})
    clock = clock or Clock()
    im = I.Immun(cfg["db_dir"], cfg["flags_dir"], cfg, pruefer=pruefer, clock=clock, restart=restart)
    return im, cfg, clock


def reg(name, fn, every_s=60, confirm=2, ladder=None, herkunft="test"):
    return dict(name=name, fn=fn, every_s=every_s, confirm=confirm, ladder=ladder or [], herkunft=herkunft)


# ---------------------------------------------------------------- core
def test_core_writes_status_file_and_own_db():
    im, cfg, clk = mk_im("core1", [reg("a", lambda c, x: (I.OK, "fein", 1))])
    im.tick(force=True)
    st = json.load(open(os.path.join(cfg["flags_dir"], "status.json")))
    assert st["schema"] == "MGD_IMMUN/v1" and st["ampel"] == "gruen" and st["mode"] == "shadow", st
    assert "a" in st["pruefer"] and st["pruefer"]["a"]["status"] == "ok", st
    assert os.path.exists(os.path.join(cfg["db_dir"], "immun.db"))


def test_core_crash_of_a_checker_becomes_unmessbar_not_a_crash():
    def boom(c, x):
        raise ValueError("kaputt " + SECRET)
    im, cfg, clk = mk_im("core2", [reg("b", boom)])
    r = im.tick(force=True)
    assert r["b"]["status"] == I.UNMESSBAR and "absturz:ValueError" in r["b"]["detail"], r
    assert SECRET not in json.dumps(im.status()), "exception text must not leak"


def test_core_unmessbar_three_times_opens_one_incident_with_one_message():
    def boom(c, x):
        raise KeyError("x")
    im, cfg, clk = mk_im("core3", [reg("b", boom)])
    for _ in range(5):
        im.tick(force=True); clk.adv(100)
    assert len(im.open_incidents()) == 1 and not im.outbox(), "unmessbar is announced only when it lasts"
    clk.adv(1900); im.tick(force=True); clk.adv(100); im.tick(force=True)
    msgs = im.outbox()
    assert len([m for m in msgs if m["key"] == "b"]) == 1, msgs


def test_core_report_only_after_confirmation_once_and_recovery_once():
    state = {"s": I.OK}
    im, cfg, clk = mk_im("core4", [reg("c", lambda c, x: (state["s"], "d", 0))])
    im.tick(force=True)
    state["s"] = I.ROT
    im.tick(force=True); clk.adv(100)
    assert not im.open_incidents() and not im.outbox(), "one bad run is not yet an incident"
    im.tick(force=True); clk.adv(100)
    assert len(im.open_incidents()) == 1 and len(im.outbox()) == 1
    im.tick(force=True); clk.adv(100); im.tick(force=True); clk.adv(100)
    assert len(im.outbox()) == 1, "no flood while it stays red"
    state["s"] = I.OK
    im.tick(force=True)
    assert not im.open_incidents() and len(im.outbox()) == 2 and "wieder" in im.outbox()[-1]["text"]


def test_yellow_incident_is_announced_only_after_half_an_hour_and_recovery_only_if_announced():
    state = {"s": I.WARN}
    im, cfg, clk = mk_im("core4b", [reg("w", lambda c, x: (state["s"], "gelb", 0))])
    for _ in range(4):
        im.tick(force=True); clk.adv(60)
    assert im.open_incidents() and not im.outbox(), "a flapping yellow organ must not reach Telegram"
    state["s"] = I.OK
    im.tick(force=True)
    assert not im.open_incidents() and not im.outbox(), "no recovery message for an incident nobody was told about"
    state["s"] = I.WARN
    for _ in range(3):
        im.tick(force=True); clk.adv(100)
    clk.adv(1800); im.tick(force=True)
    assert len(im.outbox()) == 1 and "WARN" in im.outbox()[0]["text"], im.outbox()
    state["s"] = I.OK; clk.adv(60); im.tick(force=True)
    assert len(im.outbox()) == 2 and "wieder grün" in im.outbox()[1]["text"], im.outbox()


def test_core_dauerrot_reminder_at_most_once_a_day():
    im, cfg, clk = mk_im("core5", [reg("d", lambda c, x: (I.ROT, "x", 0))])
    for _ in range(3):
        im.tick(force=True); clk.adv(60)
    n0 = len(im.outbox())
    clk.adv(25 * 3600); im.tick(force=True)
    n1 = len(im.outbox())
    assert n1 == n0 + 1 and "seit" in im.outbox()[-1]["text"], im.outbox()
    clk.adv(3600); im.tick(force=True)
    assert len(im.outbox()) == n1


def test_core_only_due_checkers_run():
    n = {"a": 0, "b": 0}
    def mk(k):
        def f(c, x):
            n[k] += 1
            return (I.OK, "", 0)
        return f
    im, cfg, clk = mk_im("core6", [reg("a", mk("a"), every_s=30), reg("b", mk("b"), every_s=600)])
    im.tick(); clk.adv(40); im.tick(); clk.adv(40); im.tick()
    assert n == {"a": 3, "b": 1}, n


def test_slow_checkers_run_in_their_own_thread_and_never_stall_the_tick():
    def slow(c, x):
        time.sleep(1.5)
        return (I.WARN, "langsam fertig", 7)
    p = reg("slow", slow, every_s=3600)
    p["async"] = True
    im, cfg, clk = mk_im("asy1", [p, reg("fast", lambda c, x: (I.OK, "", 0))])
    t0 = time.time()
    r = im.tick(force=True)
    assert time.time() - t0 < 1.0 and "fast" in r and "slow" not in r, (time.time() - t0, r)
    assert im.async_running("slow")
    im.tick(force=True)                                   # still running: no second worker, no stall
    assert len([t for t in threading.enumerate() if t.name == "immun-slow"]) == 1
    im.async_wait()
    r = im.tick()
    assert r.get("slow", {}).get("status") == I.WARN and r["slow"]["kennzahl"] == 7, r
    assert [x for x in P.REGISTRY if x["name"] == "selbsttests"][0].get("async") is True, "the acceptance tests take minutes: they must be async"


def test_core_halt_file_stops_everything():
    n = {"a": 0}
    def f(c, x):
        n["a"] += 1
        return (I.OK, "", 0)
    im, cfg, clk = mk_im("core7", [reg("a", f)])
    open(os.path.join(cfg["flags_dir"], "AUS"), "w").close()
    im.tick(force=True)
    assert n["a"] == 0 and im.status()["mode"] == "halted"


def test_ladder_shadow_plans_armed_acts_and_rate_limits():
    restarted = []
    def chk(c, x):
        return (I.ROT, "bad", 0, {"bad_units": ["mgd-status.service"]})
    im, cfg, clk = mk_im("lad1", [reg("dienste", chk, ladder=["restart_units"])], restart=lambda u: restarted.append(u) or True)
    im.tick(force=True); clk.adv(100); im.tick(force=True); clk.adv(100); im.tick(force=True)
    assert restarted == [], "shadow must only plan"
    assert any(a["playbook"] == "restart_units" and a["verdict"] == "geplant" for a in im.actions()), im.actions()
    open(os.path.join(cfg["flags_dir"], "ARMED"), "w").close()
    for _ in range(8):
        clk.adv(100); im.tick(force=True)
    assert 1 <= len(restarted) <= 3, restarted          # max 3 per unit and hour
    clk.adv(3700); im.tick(force=True)
    assert len(restarted) <= 4


def test_ladder_learning_prefers_the_playbook_that_worked():
    order = []
    im, cfg, clk = mk_im("lad2", [reg("z", lambda c, x: (I.ROT, "bad", 0), ladder=["pb_a", "pb_b"])])
    ok_state = {"fixed": False}
    def pb_a(ctx, d):
        order.append("a"); return True
    def pb_b(ctx, d):
        order.append("b"); ok_state["fixed"] = True; return True
    im.playbooks.update(pb_a=pb_a, pb_b=pb_b)
    open(os.path.join(cfg["flags_dir"], "ARMED"), "w").close()
    im.record_action("z", "pb_b", True); im.record_action("z", "pb_b", True); im.record_action("z", "pb_a", False)
    assert im.ladder_order("z", ["pb_a", "pb_b"]) == ["pb_b", "pb_a"]


def test_ticket_is_written_when_the_ladder_does_not_help():
    im, cfg, clk = mk_im("tk1", [reg("t", lambda c, x: (I.ROT, "kaputt", 0), ladder=[])])
    for _ in range(3):
        im.tick(force=True); clk.adv(100)
    ts = os.listdir(os.path.join(cfg["db_dir"], "tickets"))
    assert len(ts) == 1, ts
    t = json.load(open(os.path.join(cfg["db_dir"], "tickets", ts[0])))
    assert t["check"] == "t" and t["detail"] == "kaputt" and "tried" in t


def test_requests_tick_and_allowlisted_restart_only():
    restarted = []
    im, cfg, clk = mk_im("rq1", [reg("a", lambda c, x: (I.OK, "", 0))], restart=lambda u: restarted.append(u) or True)
    d = cfg["anfragen_dir"]; os.makedirs(d, exist_ok=True)
    json.dump({"verb": "unit_neustart", "unit": "mgd-relay.service", "von": "doktor"}, open(os.path.join(d, "1.json"), "w"))
    json.dump({"verb": "unit_neustart", "unit": "sshd.service", "von": "doktor"}, open(os.path.join(d, "2.json"), "w"))
    json.dump({"verb": "rm_rf", "unit": "/"}, open(os.path.join(d, "3.json"), "w"))
    open(os.path.join(d, "4.json"), "w").write("x" * 70000)
    os.symlink("/etc/passwd", os.path.join(d, "5.json"))
    json.dump({"verb": "tick", "von": "doktor"}, open(os.path.join(d, "6.json"), "w"))
    res = im.process_requests()
    assert restarted == ["mgd-relay.service"], restarted
    assert os.listdir(d) == [], os.listdir(d)
    verd = {r["verb"]: r["ok"] for r in res}
    assert verd.get("unit_neustart") in (True, False) and verd.get("tick") is True and verd.get("rm_rf") is False, res
    assert os.path.exists(os.path.join("/etc/passwd")), "symlink target untouched"


def test_requests_restart_is_rate_limited_and_respects_halt_and_pause():
    restarted = []
    im, cfg, clk = mk_im("rq2", [], restart=lambda u: restarted.append(u) or True)
    d = cfg["anfragen_dir"]; os.makedirs(d, exist_ok=True)
    for i in range(6):
        json.dump({"verb": "unit_neustart", "unit": "mgd-relay.service", "von": "doktor"}, open(os.path.join(d, "%d.json" % i), "w"))
        im.process_requests(); clk.adv(10)
    assert len(restarted) == 3, restarted
    open(os.path.join(cfg["flags_dir"], "AUS"), "w").close()
    clk.adv(4000)
    json.dump({"verb": "unit_neustart", "unit": "mgd-relay.service", "von": "doktor"}, open(os.path.join(d, "x.json"), "w"))
    im.process_requests()
    assert len(restarted) == 3, "halt file blocks requests too"


def test_ruf_is_rate_limited_scrubbed_and_visible():
    im, cfg, clk = mk_im("ruf1", [])
    r1 = im.ruf("GUI haengt, key=%s bitte helfen" % SECRET)
    assert r1["ok"] and SECRET not in json.dumps(r1)
    r2 = im.ruf("nochmal")
    assert not r2["ok"] and r2["grund"] == "zu frueh", r2
    clk.adv(700)
    assert im.ruf("wieder")["ok"]
    st = im.status()
    assert st["ruf"]["nr"] == 2 and SECRET not in json.dumps(st) and len(st["ruf"]["grund"]) <= 200


def test_status_aggregates_all_parts_including_the_two_existing_immune_systems():
    im, cfg, clk = mk_im("agg1", None)          # default registry
    names = {p["name"] for p in im.pruefer}
    for need in ("immune_supervisor", "gwt_immune", "dienste", "mounts", "datenbank", "klartext", "hooks", "hook_zeit", "uhren", "speicher", "fluechtig", "okulus", "rl2", "gatter",
                 "selbsttests", "gui", "omni", "doktor"):
        assert need in names, (need, sorted(names))
    for p in im.pruefer:
        assert p["herkunft"], p


def test_doktor_token_is_derived_not_stored_and_compared_constant_time():
    t = I.doktor_token("db-token-value-1234567890abcdef1234567890")
    assert len(t) == 64 and t == hmac.new(b"db-token-value-1234567890abcdef1234567890", b"mgd-doktor-v1", hashlib.sha256).hexdigest()
    assert I.token_ok(t, t) and not I.token_ok(t, t[:-1] + "0") and not I.token_ok("", t) and not I.token_ok(None, t)


def test_http_view_routes_and_auth():
    im, cfg, clk = mk_im("http1", [reg("a", lambda c, x: (I.OK, "", 0))])
    im.tick(force=True)
    tok = I.doktor_token("t" * 40)
    code, body = I.http_view(im, "GET", "/api/immun", {}, {}, tok)
    assert code == 200 and body["ampel"] == "gruen"
    code, body = I.http_view(im, "POST", "/api/immun/ruf", {"grund": "hilfe"}, {}, tok)
    assert code == 403, "POST needs X-MGD"
    code, body = I.http_view(im, "POST", "/api/immun/ruf", {"grund": "hilfe"}, {"X-MGD": "1"}, tok)
    assert code == 200 and body["ok"]
    code, body = I.http_view(im, "POST", "/api/immun/doktor", {"verb": "tick"}, {"X-MGD": "1"}, tok)
    assert code == 403, "doktor channel needs its token"
    code, body = I.http_view(im, "POST", "/api/immun/doktor", {"verb": "tick"}, {"X-MGD-Doktor": "falsch"}, tok)
    assert code == 403
    code, body = I.http_view(im, "POST", "/api/immun/doktor", {"verb": "tick"}, {"X-MGD-Doktor": tok}, tok)
    assert code == 200 and body["queued"] is True
    assert im.doktor_seen() is not None
    code, body = I.http_view(im, "POST", "/api/immun/doktor", {"verb": "rm"}, {"X-MGD-Doktor": tok}, tok)
    assert code == 400
    code, body = I.http_view(im, "POST", "/api/immun/doktor", {"verb": "unit_neustart", "unit": "sshd.service"}, {"X-MGD-Doktor": tok}, tok)
    assert code == 400, "units outside the allowlist are refused at the door"
    code, body = I.http_view(im, "GET", "/api/immun/nix", {}, {}, tok)
    assert code == 404


def test_http_view_without_status_file_says_unknown_not_green():
    im, cfg, clk = mk_im("http2", [])
    code, body = I.http_view(im, "GET", "/api/immun", {}, {}, "x")
    assert code == 200 and body["ampel"] == "unbekannt", body


def test_no_secret_in_db_status_or_logs():
    h = mk_home("sec1")
    open(os.path.join(h, ".secret"), "w").close() if False else None
    im, cfg, clk = mk_im("sec2", [reg("a", lambda c, x: (I.OK, "alles gut", 0))])
    im.tick(force=True)
    blob = json.dumps(im.status())
    for root, _, files in os.walk(cfg["db_dir"]):
        for f in files:
            blob += open(os.path.join(root, f), "rb").read().decode("latin-1")
    assert SECRET not in blob


# ---------------------------------------------------------------- checkers
def _one(name, cfg):
    p = [x for x in P.REGISTRY if x["name"] == name][0]
    im, c2, clk = mk_im("chk_" + name, [p], cfg_over=cfg)
    r = p["fn"](im.cfg, im)
    return (r[0], r[1], r[2], r[3] if len(r) > 3 else None), im


def test_mounts_data_and_brain_must_be_real_mounts_and_rw():
    h = mk_home("mnt")
    mp = os.path.join(h, "mounts")
    ok = "/dev/vda / ext4 rw 0 0\n/dev/vdb %s ext4 rw,relatime 0 0\n/dev/vdc %s/.brain ext4 rw 0 0\n" % (h, h)
    open(mp, "w").write(ok)
    r, _ = _one("mounts", dict(home=h, brain=h + "/.brain", proc_mounts=mp))
    assert r[0] == I.OK, r
    open(mp, "w").write("/dev/vda / ext4 rw 0 0\n/dev/vdb %s ext4 rw 0 0\n" % h)
    r, _ = _one("mounts", dict(home=h, brain=h + "/.brain", proc_mounts=mp))
    assert r[0] == I.ROT and "brain" in r[1].lower(), r
    open(mp, "w").write(ok.replace("%s ext4 rw,relatime" % h, "%s ext4 ro,relatime" % h))
    r, _ = _one("mounts", dict(home=h, brain=h + "/.brain", proc_mounts=mp))
    assert r[0] == I.ROT and "ro" in r[1], r


def test_dienste_tells_missing_from_stopped_and_ignores_optional():
    sc = fake_systemctl({"mgd-a.service": dict(active="active"), "mgd-b.service": dict(active="inactive"), "mgd-d.service": dict(active="active", result="success"),
                         "mgd-opt.service": dict(active="inactive")})
    units = {"mgd-a.service": "dienst", "mgd-b.service": "dienst", "mgd-c.service": "dienst", "mgd-d.service": "einmal", "mgd-opt.service": "optional"}
    r, _ = _one("dienste", dict(systemctl=sc, units=units, supervisor_units=[]))
    assert r[0] == I.ROT, r
    assert "mgd-b.service" in r[1] and "GESTOPPT" in r[1] and "mgd-c.service" in r[1] and "FEHLT" in r[1], r
    assert "mgd-opt" not in r[1]
    assert r[3]["bad_units"] == ["mgd-b.service"], "a missing unit cannot be restarted"


def test_start_grace_keeps_the_checkers_quiet_while_the_guest_boots():
    sc = fake_systemctl({})
    for name in ("dienste", "gui", "omni", "okulus", "gwt_immune"):
        r, _ = _one(name, dict(systemctl=sc, units={"mgd-a.service": "dienst"}, gui_base="http://127.0.0.1:9", relay_base="http://127.0.0.1:9", grace_s=180, boot_ts=time.time() - 20))
        assert r[0] == I.OK and "Schonfrist" in r[1], (name, r)
    r, _ = _one("gui", dict(gui_base="http://127.0.0.1:9", grace_s=180, boot_ts=time.time() - 400))
    assert r[0] == I.ROT, "after the grace the same silence is red"


def test_dienste_all_good_is_ok():
    sc = fake_systemctl({"mgd-a.service": dict(active="active"), "mgd-d.service": dict(active="active")})
    r, _ = _one("dienste", dict(systemctl=sc, units={"mgd-a.service": "dienst", "mgd-d.service": "einmal"}, supervisor_units=[]))
    assert r[0] == I.OK, r


def test_uhren_timer_must_be_active_enabled_and_beating():
    sc = fake_systemctl({"t1.timer": dict(active="active", enabled="enabled", trigger_age=100),
                         "t2.timer": dict(active="inactive", enabled="enabled", trigger_age=100),
                         "t3.timer": dict(active="active", enabled="enabled", trigger_age=99999),
                         "t4.timer": dict(active="active", enabled="masked", trigger_age=10)})
    tm = {"t1.timer": 600, "t2.timer": 600, "t3.timer": 600, "t4.timer": 600}
    r, _ = _one("uhren", dict(systemctl=sc, timers=tm))
    assert r[0] == I.ROT and "t2.timer" in r[1] and "t3.timer" in r[1] and "t4.timer" in r[1] and "t1.timer" not in r[1], r
    r, _ = _one("uhren", dict(systemctl=sc, timers={"t1.timer": 600}))
    assert r[0] == I.OK, r


def test_gui_health_and_omnibrain_flag():
    ROUTES["/health"] = {"vm": "entityos", "harness": "machine-god 0.1.3", "omnibrain": True}
    r, _ = _one("gui", dict(gui_base=BASE))
    assert r[0] == I.OK, r
    ROUTES["/health"] = {"vm": "entityos", "omnibrain": False}
    r, _ = _one("gui", dict(gui_base=BASE))
    assert r[0] == I.WARN, r
    r, _ = _one("gui", dict(gui_base="http://127.0.0.1:9"))
    assert r[0] == I.ROT, r


def test_omni_needs_a_ranked_list():
    ROUTES["/api/waehle"] = {"rang": [{"model": "a/b", "status": "ok", "p": 0.9}]}
    r, _ = _one("omni", dict(relay_base=BASE))
    assert r[0] == I.OK, r
    ROUTES["/api/waehle"] = {"rang": []}
    r, _ = _one("omni", dict(relay_base=BASE))
    assert r[0] == I.WARN, r
    r, _ = _one("omni", dict(relay_base="http://127.0.0.1:9"))
    assert r[0] == I.ROT, r


def _mkdb(path, rows=3):
    c = sqlite3.connect(path)
    c.execute("create table if not exists notes(id integer primary key, txt text)")
    c.executemany("insert into notes(txt) values(?)", [("hallo %d" % i,) for i in range(rows)])
    c.commit(); c.close()


def test_datenbank_ok_missing_broken_and_second_authority():
    h = mk_home("db1")
    db = os.path.join(h, ".brain/agentzero/unified.db")
    _mkdb(db)
    cfg = dict(home=h, brain=h + "/.brain", db=db, db_search=[h + "/.claude", h + "/.local/share", h + "/workspace"])
    r, im = _one("datenbank", cfg)
    assert r[0] == I.OK, r
    os.makedirs(h + "/.local/share", exist_ok=True)
    os.symlink(db, h + "/.local/share/unified.db")
    r, im = _one("datenbank", cfg)
    assert r[0] == I.OK, "a symlink to the one authority is fine: %s" % (r,)
    _mkdb(h + "/workspace/unified.db", 1)
    r, im = _one("datenbank", cfg)
    assert r[0] == I.WARN and "zweite" in r[1], r
    os.remove(h + "/workspace/unified.db")
    open(db, "wb").write(b"SQLite format 3\0" + os.urandom(4096))
    r, im = _one("datenbank", cfg)
    assert r[0] == I.ROT, r
    os.remove(db)
    r, im = _one("datenbank", cfg)
    assert r[0] == I.ROT and "fehlt" in r[1].lower(), r


def test_klartext_counts_new_secrets_without_printing_values_and_sticks():
    h = mk_home("kt1")
    db = os.path.join(h, ".brain/agentzero/unified.db")
    c = sqlite3.connect(db)
    c.execute("create table durable(id integer primary key, txt text)")
    c.execute("insert into durable(txt) values('harmlos')")
    c.commit()
    cfg = dict(home=h, db=db)
    p = [x for x in P.REGISTRY if x["name"] == "klartext"][0]
    im, c2, clk = mk_im("kt1b", [p], cfg_over=cfg)
    r = p["fn"](im.cfg, im)
    assert r[0] == I.OK, r
    c.execute("insert into durable(txt) values(?)", ("export OPENAI=%s" % SECRET,))
    c.execute("insert into durable(txt) values('password=Hunter2Hunter2')")
    c.execute("insert into durable(txt) values('platzhalter ⟦TRESOR:abc123⟧ und password=***')")
    c.commit()
    r = p["fn"](im.cfg, im)
    assert r[0] == I.WARN and r[2] == 2, r
    assert SECRET not in r[1] and "Hunter2" not in r[1] and "durable.txt" in r[1], r
    r = p["fn"](im.cfg, im)
    assert r[0] == I.WARN, "findings stay until acknowledged (sticky)"
    im.ack_klartext()
    r = p["fn"](im.cfg, im)
    assert r[0] == I.OK, r


def test_hooks_duplicates_missing_scripts_and_broken_json():
    h = mk_home("hk1")
    s = h + "/.claude/settings.json"
    open(h + "/.claude/hooks/a.py", "w").write("#")
    good = {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 %s/.claude/hooks/a.py" % h}]}]}}
    json.dump(good, open(s, "w"))
    r, _ = _one("hooks", dict(home=h, settings=s))
    assert r[0] == I.OK, r
    dup = json.loads(json.dumps(good)); dup["hooks"]["UserPromptSubmit"].append(good["hooks"]["UserPromptSubmit"][0])
    json.dump(dup, open(s, "w"))
    r, _ = _one("hooks", dict(home=h, settings=s))
    assert r[0] == I.WARN and "doppelt" in r[1], r
    miss = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 %s/.claude/hooks/weg.py" % h}]}]}}
    json.dump(miss, open(s, "w"))
    r, _ = _one("hooks", dict(home=h, settings=s))
    assert r[0] == I.WARN and "weg.py" in r[1], r
    open(s, "w").write("{kaputt")
    r, _ = _one("hooks", dict(home=h, settings=s))
    assert r[0] == I.ROT, r
    os.remove(s)
    r, _ = _one("hooks", dict(home=h, settings=s))
    assert r[0] == I.ROT, r


def test_hook_zeit_counts_recent_timeouts_only():
    h = mk_home("hz1")
    log = h + "/hook.log"
    clk_now = time.time()
    def ts(dt):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(clk_now - dt)) + ".000000+00:00"
    lines = [ts(100) + " hook timeout (alarm) -- fail-silent", ts(200) + " UserPromptSubmit: time limit reached, delivering the 0 part(s)", ts(300) + " harmlos",
             ts(3 * 86400) + " hook timeout (alarm) -- fail-silent"]
    open(log, "w").write("\n".join(lines) + "\n")
    r, _ = _one("hook_zeit", dict(hook_log=log, hook_zeit_warn_24h=50))
    assert r[0] == I.OK and r[2] == 2, r
    r, _ = _one("hook_zeit", dict(hook_log=log, hook_zeit_warn_24h=1))
    assert r[0] == I.WARN, r
    r, _ = _one("hook_zeit", dict(hook_log=h + "/gibtsnicht.log"))
    assert r[0] == I.OK and "kein" in r[1].lower(), r


def test_speicher_ram_and_disk_levels():
    h = mk_home("sp1")
    mi = h + "/meminfo"
    open(mi, "w").write("MemTotal: 3000000 kB\nMemAvailable: 800000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
    r, _ = _one("speicher", dict(meminfo=mi, df=lambda p: (100.0, 40.0), home=h, brain=h))
    assert r[0] == I.OK, r
    open(mi, "w").write("MemTotal: 3000000 kB\nMemAvailable: 120000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
    r, _ = _one("speicher", dict(meminfo=mi, df=lambda p: (100.0, 40.0), home=h, brain=h))
    assert r[0] == I.WARN, r
    open(mi, "w").write("MemTotal: 3000000 kB\nMemAvailable: 40000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
    r, _ = _one("speicher", dict(meminfo=mi, df=lambda p: (100.0, 40.0), home=h, brain=h))
    assert r[0] == I.ROT, r
    open(mi, "w").write("MemTotal: 3000000 kB\nMemAvailable: 900000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
    r, _ = _one("speicher", dict(meminfo=mi, df=lambda p: (100.0, 96.0), home=h, brain=h))
    assert r[0] == I.WARN and "voll" in r[1], r
    r, _ = _one("speicher", dict(meminfo=mi, df=lambda p: (100.0, 99.0), home=h, brain=h))
    assert r[0] == I.ROT, r


def test_fluechtig_finds_state_databases_in_volatile_places():
    h = mk_home("fl1")
    root = h + "/fsroot"
    os.makedirs(root + "/root/.local/share/x", exist_ok=True)
    os.makedirs(root + "/var/lib/dpkg", exist_ok=True)
    cfg = dict(fs_root_prefix=root, fl_dirs=["/root", "/var/lib", "/var/tmp"], fl_ignore=["/var/lib/dpkg"], boot_ts=time.time() - 3600)
    r, _ = _one("fluechtig", cfg)
    assert r[0] == I.OK, r
    c = sqlite3.connect(root + "/root/.local/share/x/state.db"); c.execute("create table t(a)"); c.execute("insert into t values(1)"); c.commit(); c.close()
    c = sqlite3.connect(root + "/var/lib/dpkg/status.db"); c.execute("create table t(a)"); c.commit(); c.close()
    r, _ = _one("fluechtig", cfg)
    assert r[0] == I.WARN and "state.db" in r[1] and "dpkg" not in r[1], r


def test_okulus_organs_in_error_warn():
    ROUTES["/api/gwt/okulus"] = {"organs": {"sehen": {"status": "ok"}, "hoeren": {"status": "ok"}}}
    r, _ = _one("okulus", dict(gui_base=BASE))
    assert r[0] == I.OK, r
    ROUTES["/api/gwt/okulus"] = {"organs": {"sehen": {"status": "fehler", "detail": "TimeoutError"}, "hoeren": {"status": "ok"}}}
    r, _ = _one("okulus", dict(gui_base=BASE))
    assert r[0] == I.WARN and "sehen" in r[1], r
    r, _ = _one("okulus", dict(gui_base="http://127.0.0.1:9"))
    assert r[0] == I.UNMESSBAR, r


def test_rl2_index_must_exist_and_be_fresh():
    h = mk_home("rl1")
    d = h + "/.brain/rl2"
    r, _ = _one("rl2", dict(rl2_dir=d))
    assert r[0] == I.WARN, r
    os.makedirs(d); open(d + "/index.bin", "w").write("x")
    r, _ = _one("rl2", dict(rl2_dir=d))
    assert r[0] == I.OK, r
    old = time.time() - 20 * 86400
    os.utime(d + "/index.bin", (old, old)); os.utime(d, (old, old))
    r, _ = _one("rl2", dict(rl2_dir=d, rl2_max_age_s=7 * 86400))
    assert r[0] == I.WARN, r


def test_gatter_lists_open_gates_and_warns_for_code_arming():
    h = mk_home("gt1")
    cfg = dict(home=h, gwt_flags=h + "/.machine-god/gwt-immune", immune_state=h + "/.machine-god/immune")
    r, _ = _one("gatter", cfg)
    assert r[0] == I.OK and "alle zu" in r[1], r
    open(h + "/.machine-god/gwt-immune/ARMED", "w").close()
    r, _ = _one("gatter", cfg)
    assert r[0] == I.OK and "gwt-immune/ARMED" in r[1], r
    open(h + "/.machine-god/gwt-immune/ARMED_CODE", "w").close()
    r, _ = _one("gatter", cfg)
    assert r[0] == I.WARN and "ARMED_CODE" in r[1], r


def test_selbsttests_run_when_due_and_report_failures():
    h = mk_home("st1")
    ok = h + "/test_ok.py"; bad = h + "/test_bad.py"
    open(ok, "w").write("import sys; print('{}'); sys.exit(0)")
    open(bad, "w").write("import sys; print('{\"x\": [\"FAIL\", \"nope\"]}'); sys.exit(1)")
    p = [x for x in P.REGISTRY if x["name"] == "selbsttests"][0]
    im, cfg, clk = mk_im("st1b", [p], cfg_over=dict(tests=[ok]))
    r = p["fn"](im.cfg, im)
    assert r[0] == I.OK and r[2] == 1, r
    im.cfg["tests"] = [ok, bad]
    r = p["fn"](im.cfg, im)
    assert r[0] == I.WARN and "test_bad.py" in r[1], r
    assert p["every_s"] >= 3600, "heavy: not more often than hourly"


def test_immune_supervisor_part_reads_the_old_status_and_notices_a_dead_one():
    h = mk_home("is1")
    d = h + "/.machine-god/immune"
    now = time.time()
    st = {"ts": now, "mode": "shadow", "dienste": {"mgd-gui.service": "gruen", "mgd-relay.service": "gruen"}, "open": {"mgd-gui.service": 0}, "incidents": []}
    json.dump(st, open(d + "/status.json", "w"))
    cfg = dict(immune_state=d)
    r, _ = _one("immune_supervisor", cfg)
    assert r[0] == I.OK, r
    st["ts"] = now - 600
    json.dump(st, open(d + "/status.json", "w"))
    r, _ = _one("immune_supervisor", cfg)
    assert r[0] == I.ROT and "alt" in r[1], r
    st["ts"] = now; st["dienste"]["mgd-gui.service"] = "rot"
    json.dump(st, open(d + "/status.json", "w"))
    r, _ = _one("immune_supervisor", cfg)
    assert r[0] == I.ROT and "mgd-gui" in r[1], r
    st["dienste"]["mgd-gui.service"] = "gruen"
    st["incidents"] = [{"ts": now - 60 * i, "service": "mgd-gui.service", "event": "restart", "detail": "erfolg=True"} for i in range(8)]
    json.dump(st, open(d + "/status.json", "w"))
    r, _ = _one("immune_supervisor", cfg)
    assert r[0] == I.WARN and "Neustart" in r[1], r
    os.remove(d + "/status.json")
    r, _ = _one("immune_supervisor", cfg)
    assert r[0] == I.ROT, r


def test_gwt_immune_part_detects_dead_thread_and_persona_change():
    now = time.time()
    ROUTES["/api/gwt/immune"] = {"mode": "active", "armed": False, "halted": False, "persona_changed": False, "equilibrium": {"t": now, "queue_fill": 0.1}}
    r, _ = _one("gwt_immune", dict(gui_base=BASE))
    assert r[0] == I.OK, r
    ROUTES["/api/gwt/immune"] = {"mode": "active", "equilibrium": {"t": now - 1200}}
    r, _ = _one("gwt_immune", dict(gui_base=BASE))
    assert r[0] == I.ROT and "Thread" in r[1], r
    ROUTES["/api/gwt/immune"] = {"mode": "active", "persona_changed": True, "equilibrium": {"t": now}}
    r, _ = _one("gwt_immune", dict(gui_base=BASE))
    assert r[0] == I.WARN and "Persona" in r[1], r
    ROUTES["/api/gwt/immune"] = {"mode": "active", "halted": True, "equilibrium": {"t": now}}
    r, _ = _one("gwt_immune", dict(gui_base=BASE))
    assert r[0] == I.WARN and "AUS" in r[1], r
    ROUTES["/api/gwt/immune"] = {"mode": "active", "equilibrium": {"t": now, "queue_fill": 1.0, "inbox_fill": 1.0}}
    r, _ = _one("gwt_immune", dict(gui_base=BASE))
    assert r[0] == I.WARN and "voll" in r[1], r
    r, _ = _one("gwt_immune", dict(gui_base="http://127.0.0.1:9"))
    assert r[0] == I.ROT, r


def test_doktor_part_is_quiet_before_first_contact_and_warns_after_silence():
    p = [x for x in P.REGISTRY if x["name"] == "doktor"][0]
    im, cfg, clk = mk_im("dk1", [p])
    r = p["fn"](im.cfg, im)
    assert r[0] == I.OK and "noch nie" in r[1], r
    im.note_doktor()
    clk.adv(600)
    assert p["fn"](im.cfg, im)[0] == I.OK
    clk.adv(3600)
    r = p["fn"](im.cfg, im)
    assert r[0] == I.WARN and "Doktor" in r[1], r


# ---------------------------------------------------------------- integration into the supervisor
def _load_supervisor(tag):
    fake = fake_systemctl({"mgd-gui.service": dict(active="active"), "mgd-relay.service": dict(active="active")})
    env_dir = os.path.join(TMP, "sup-" + tag)
    os.environ.update(MGD_IMMUNE_DIR=env_dir, MGD_IMMUNE_SYSTEMCTL=fake[0], MGD_IMMUN_HOME=os.path.join(TMP, "suphome-" + tag), MGD_IMMUNE_FAST="1")
    spec = importlib.util.spec_from_file_location("mgd_immune_for_immun_" + tag, os.path.join(HERE, "mgd-immune.py"))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    return M


def test_supervisor_has_the_immun_thread_and_it_can_be_switched_off():
    M = _load_supervisor("a")
    assert hasattr(M, "immun_start") and hasattr(M, "immun_once")
    os.environ["MGD_IMMUN"] = "0"
    try:
        assert M.immun_start() is None, "MGD_IMMUN=0 starts nothing"
    finally:
        os.environ.pop("MGD_IMMUN", None)


def test_supervisor_immun_once_produces_the_common_status_with_the_old_parts():
    M = _load_supervisor("b")
    ROUTES["/health"] = {"vm": "entityos", "omnibrain": True}
    ROUTES["/api/gwt/immune"] = {"mode": "active", "equilibrium": {"t": time.time()}}
    M.Supervisor().tick()                                  # writes the old status.json (the one the new immune part reads)
    out = M.immun_once(cfg_over=dict(gui_base=BASE, relay_base=BASE, units={}, timers={}, tests=[]))
    assert out and "immune_supervisor" in out["pruefer"] and out["pruefer"]["immune_supervisor"]["status"] in ("ok", "warn", "rot"), out


def test_gui_serves_the_immun_endpoints_through_the_file_side():
    h = os.path.join(TMP, "guihome")
    os.makedirs(os.path.join(h, ".secret"), exist_ok=True)
    open(os.path.join(h, ".secret", "db.token"), "w").write("t" * 44)
    env = dict(os.environ, MGD_HOME_DIR=h, MGD_OPT_DIR=HERE, PYTHONDONTWRITEBYTECODE="1")
    code = ("import importlib.util, json, sys, hashlib, hmac; sys.path.insert(0, %r); spec = importlib.util.spec_from_file_location('gui', %r); g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g);"
            "tok = hmac.new(b't'*44, b'mgd-doktor-v1', hashlib.sha256).hexdigest();"
            "print(json.dumps([g.immun_view('GET', '/api/immun', {}, {}), g.immun_view('POST', '/api/immun/ruf', {'grund': 'x'}, {'X-MGD': '1'}),"
            "g.immun_view('POST', '/api/immun/doktor', {'verb': 'status'}, {'X-MGD-Doktor': tok}), g.immun_view('POST', '/api/immun/doktor', {'verb': 'status'}, {'X-MGD-Doktor': 'falsch'})]))") % (HERE, os.path.join(HERE, "mgd-gui.py"))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
    a, b, c, d = json.loads(r.stdout.strip().splitlines()[-1])
    assert a[0] == 200 and a[1]["ampel"] == "unbekannt" and b[1]["ok"] is True and c[0] == 200 and d[0] == 403, (a, b, c, d)


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
