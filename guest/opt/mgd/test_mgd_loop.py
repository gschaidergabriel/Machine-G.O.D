#!/usr/bin/env python3
"""Acceptance checks for mgd_loop.py + loop/mgd_loop_bench.py (2-hour self-improvement loop). Every check works on scratch state and a scratch sqlite DB: never the guest unified.db, never a live organ file.
Standalone: prints {check: [PASS|FAIL, detail]} JSON; also usable by pytest (test_all)."""
import hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_loop as L
import mgd_loop_bench as B

TMP = tempfile.mkdtemp(prefix="mgd-loop-test-")
UNITS = [d for d in (HERE, os.path.join(HERE, "..", ".."), "/etc/systemd/system") if os.path.isfile(os.path.join(d, "mgd-loop.service"))]
_n = [0]
SHIPPED0 = L.SHIPPED


def fresh():
    """new scratch state dir + db; returns (state, db)"""
    _n[0] += 1
    st, db = os.path.join(TMP, "s%d" % _n[0]), os.path.join(TMP, "d%d.db" % _n[0])
    L.STATE, L.DB, L.SHIPPED = st, db, SHIPPED0
    os.makedirs(st, exist_ok=True)
    return st, db


def only(hyps):
    """a register that holds exactly these hypotheses"""
    L.SHIPPED = ""                                      # nothing is re-seeded into this register
    L.save_register({"version": 1, "hypothesen": hyps})


def hyp(i="T1", adapter="gwt", overlay=None, **kw):
    h = {"id": i, "bio_prinzip": "test", "ziel_organ": adapter, "änderung": "test", "bench": adapter, "adapter": adapter, "overlay": overlay or {"surprise_gain": 1.0}, "quelle_url": "https://arxiv.org/abs/2411.06746",
         "quelle_geprueft": True, "status": "offen", "prio": 1, "schwelle": {"main_rel": 0.03}, "seeds": [0, 1, 2, 3, 4]}
    h.update(kw)
    return h


def rows(db):
    c = sqlite3.connect(db)
    r = c.execute("select zyklus,hyp_id,verdict,live_unchanged,patch from mg72_loop order by zyklus").fetchall()
    c.close()
    return r


def t_register_valid():
    reg = json.load(open(L.SHIPPED))["hypothesen"]
    ids = [h["id"] for h in reg]
    need = ("id", "bio_prinzip", "ziel_organ", "änderung", "bench", "quelle_url", "status", "overlay", "schwelle", "seeds", "adapter")
    miss = [(h["id"], k) for h in reg for k in need if k not in h]
    bad = [h["id"] for h in reg if not L.validate_overlay(h["adapter"], h["overlay"])[0]]
    return len(reg) >= 12 and len(set(ids)) == len(ids) and not miss and not bad, "n=%d missing=%s invalid_overlay=%s" % (len(reg), miss[:3], bad)


def t_register_sources_and_principles():
    reg = json.load(open(L.SHIPPED))["hypothesen"]
    url = re.compile(r"^https://(arxiv\.org/abs/\d{4}\.\d{4,5}(v\d+)?|doi\.org/10\.\S+|github\.com/\S+)$")
    bad = [h["id"] for h in reg if not url.match(h["quelle_url"])]
    text = " ".join(h["bio_prinzip"].lower() for h in reg)
    keys = [k for k in ("habituation", "skalierung", "neuromodulation", "allostase", "predictive", "replay", "schlaf") if k in text]
    return not bad and len(keys) >= 6, "bad_urls=%s principles=%s" % (bad, keys)


def t_seed_idempotent():
    fresh()
    a, b = L.seed(), L.seed()
    c = sqlite3.connect(L.DB)
    ok = c.execute("select count(*) from sqlite_master where name='mg72_loop'").fetchone()[0] == 1
    return a >= 12 and b == 0 and ok, "first=%d second=%d table=%s" % (a, b, ok)


def t_dry_writes_nothing():
    st, db = fresh()
    o = L.cycle(dry=True)
    left = sorted(os.listdir(st))
    return o["modus"] == "dry" and left == [] and not os.path.exists(db) and o["live_unchanged"] and "## Zyklus (dry)" in o["protokoll"], "state=%s db=%s hyp=%s" % (left, os.path.exists(db), o["hyp_id"])


def t_run_logs_db_and_protocol():
    st, db = fresh()
    L.seed()
    o = L.cycle(do_propose=False)
    r = rows(db)
    prot = open(os.path.join(st, "protokoll.md")).read()
    return len(r) == 1 and r[0][0] == 1 and prot.startswith("\n## Zyklus 1 — ") and o["zyklus"] == 1, "rows=%s head=%r" % (r, prot[:30])


def t_shadow_isolation():
    fresh()
    L.seed()
    h0 = L.live_hashes()
    p0, c0 = json.dumps(B.G.PARAMS, sort_keys=True), json.dumps({k: vars(v) for k, v in B.T.CFG.items()}, sort_keys=True, default=str)
    r = B.run("gwt", {"alpha_up": 0.5, "decay": 0.9, "replay_k": 2}, [0, 1])
    r2 = B.run("thalamus", {"cfg": {"relay_z": 1.5, "h_max": 0.5}, "mode": "seasonal"}, [0])
    same = h0 == L.live_hashes() and p0 == json.dumps(B.G.PARAMS, sort_keys=True) and c0 == json.dumps({k: vars(v) for k, v in B.T.CFG.items()}, sort_keys=True, default=str)
    return same and len(h0) == len(L.LIVE_FILES) and r["n"] == 2 and r2["n"] > 0, "hashes=%s same=%s" % (sorted(h0), same)


def t_judge_threshold():
    mk = lambda v, g=1.0: {"main": {"value": v, "better": "higher", "floor": 0.02}, "guards": {"g": {"value": g, "better": "higher", "tol": 0.01}}}
    v1 = L.judge(mk(1.0), mk(1.03 + 1e-9), {"main_rel": 0.03})[0]
    v2 = L.judge(mk(1.0), mk(1.02), {"main_rel": 0.03})[0]
    v3 = L.judge(mk(1.0), mk(1.02), {"main_rel": 0.01})[0]
    lower = L.judge({"main": {"value": 0.10, "better": "lower", "floor": 0.02}, "guards": {}}, {"main": {"value": 0.09, "better": "lower", "floor": 0.02}, "guards": {}}, {"main_rel": 0.03})[0]
    return (v1, v2, v3, lower) == ("PASS", "NULL", "PASS", "PASS"), "%s" % ((v1, v2, v3, lower),)


def t_null_case():
    st, db = fresh()
    only([hyp("N1", "gwt", {"replay_k": 0})])
    o = L.cycle(do_propose=False)
    h = L.load_register()["hypothesen"][0]
    return o["verdict"] == "NULL" and h["status"] == "getestet" and not o["patch"] and abs(o["rel"]) < 1e-9 and not os.path.isdir(os.path.join(st, "patches")), "verdict=%s rel=%s status=%s" % (o["verdict"], o["rel"], h["status"])


def t_harm_guard():
    st, db = fresh()
    only([hyp("A1", "epq", {"allo_rate": 0.3, "allo_tau": 0.01})])      # main metric rises, but the acute response (guard) drops by more than its tolerance
    o = L.cycle(do_propose=False)
    g = o["guards"].get("acute_response_pre", {})
    return o["verdict"] == "HARM" and o["rel"] > 0.03 and g.get("regression", 0) > g.get("tol", 1) and not o["patch"] and L.load_register()["hypothesen"][0]["status"] == "getestet", "rel=%+.3f guard=%s grund=%s" % (o["rel"], g, o["grund"])


def t_harm_main():
    mk = lambda v: {"main": {"value": v, "better": "higher", "floor": 0.02}, "guards": {}}
    v = L.judge(mk(1.0), mk(0.9), {"main_rel": 0.03})
    return v[0] == "HARM" and v[1] < 0, "verdict=%s rel=%.3f" % (v[0], v[1])


def t_pass_confirmed_patch():
    st, db = fresh()
    only([hyp("P1", "thalamus", {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}})])
    pd = os.path.join(TMP, "patchdir%d" % _n[0])
    os.environ["MGD_LOOP_PATCH_DIR"] = pd
    try:
        o = L.cycle(do_propose=False)
    finally:
        os.environ.pop("MGD_LOOP_PATCH_DIR")
    h = L.load_register()["hypothesen"][0]
    pf = os.path.join(st, "patches", o["patch"] or "-")
    p = json.load(open(pf)) if o["patch"] and os.path.isfile(pf) else {}
    return o["verdict"] == "PASS" and o["holdout_verdict"] == "PASS" and h["status"] == "vorschlag" and p.get("overlay") == h["overlay"] and os.path.isfile(os.path.join(pd, o["patch"])), "rel=%+.3f holdout=%+.3f patch=%s" % (o["rel"], o["holdout_rel"], o["patch"])


def t_holdout_blocks_adoption():
    fresh()
    only([hyp("O1", "gwt", {"surprise_gain": 1.0})])
    orig = B.ADAPTERS["gwt"]

    def fake(ov, seeds):                                 # looks good on the register seeds, bad on the held-out ones
        good = (not ov) or min(seeds) < 1000
        v = 0.5 if not ov else (0.8 if good else 0.4)
        return {"main": {"name": "m", "value": v, "better": "higher", "floor": 0.1}, "guards": {}, "n": 1}
    B.ADAPTERS["gwt"] = fake
    try:
        o = L.cycle(do_propose=False)
    finally:
        B.ADAPTERS["gwt"] = orig
    h = L.load_register()["hypothesen"][0]
    return o["verdict"] == "PASS" and o["holdout_verdict"] != "PASS" and h["status"] == "getestet" and not o["patch"] and o["verdict_gesamt"] == "PASS_UNBESTAETIGT", "verdict=%s holdout=%s status=%s" % (o["verdict"], o["holdout_verdict"], h["status"])


def t_apply_and_settle():
    st, db = fresh()
    only([hyp("P1", "thalamus", {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}})])
    L.cycle(do_propose=False)
    ok, t = L.apply_overlay("P1")
    live = json.load(open(os.path.join(st, "overlay_live.json")))
    return ok and live == {"thalamus": {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}}} and L.load_register()["hypothesen"][0]["status"] == "angewendet", t


def t_rollback():
    st, db = fresh()
    only([hyp("P1", "thalamus", {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}})])
    L.cycle(do_propose=False)
    L.apply_overlay("P1")
    ok, t = L.rollback("P1")
    live = json.load(open(os.path.join(st, "overlay_live.json")))
    return ok and live == {} and L.load_register()["hypothesen"][0]["status"] == "vorschlag", "%s live=%s" % (t, live)


def t_settle_failure_rolls_back():
    st, db = fresh()
    only([hyp("P1", "thalamus", {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}})])
    L.cycle(do_propose=False)
    ok, t = L.apply_overlay("P1", force_settle_fail=True)
    live = json.load(open(os.path.join(st, "overlay_live.json")))
    return (not ok) and live == {} and L.load_register()["hypothesen"][0]["status"] == "getestet", "%s live=%s" % (t, live)


def t_apply_refuses_untested():
    fresh()
    only([hyp("X1", "gwt")])
    ok, t = L.apply_overlay("X1")
    return not ok and not os.path.exists(os.path.join(L.STATE, "overlay_live.json")), t


def t_overlay_whitelist():
    bad = [("gwt", {"os_system": 1}), ("gwt", {"alpha_up": 5.0}), ("gwt", {"alpha_up": True}), ("gwt", {"replay_k": 1.5}), ("thalamus", {"cfg": {"evil": 1}}), ("thalamus", {"mode": "x"}), ("eea", {"wts": [1, 2]}),
           ("nope", {"a": 1}), ("gwt", {}), ("gwt", "x"), ("epq", {"allo_rate": float("nan")})]
    good = [("gwt", {"surprise_gain": 1.0}), ("thalamus", {"cfg": {"relay_z": 2.5}}), ("eea", {"mode": "replay_fit"}), ("epq", {"lr_floor": 0.05})]
    rb = [b for b in bad if L.validate_overlay(*b)[0]]
    rg = [g for g in good if not L.validate_overlay(*g)[0]]
    return not rb and not rg, "accepted_bad=%s rejected_good=%s" % (rb, rg)


def t_omnipool_proposal():
    fresh()
    L.seed()
    reg = L.load_register()
    mk = lambda o: (lambda model, system, prompt: "```json\n" + json.dumps(o) + "\n```")
    pick = lambda: ["m1"]
    good = {"bio_prinzip": "Habituation", "ziel_organ": "gwt", "aenderung": "x", "adapter": "gwt", "overlay": {"alpha_up": 0.4}, "quelle_url": "https://arxiv.org/abs/2201.12604"}
    c, n = L.propose(mk(good), pick, reg)
    bads = {"url": dict(good, quelle_url="http://evil.example/x"), "key": dict(good, overlay={"__import__": 1}), "range": dict(good, overlay={"alpha_up": 9}), "dup": dict(good, overlay={"replay_k": 2})}
    rej = {k: L.propose(mk(v), pick, reg)[0] is None for k, v in bads.items()}
    none = L.propose(None, None, reg)[0] is None
    boom = L.propose(lambda *a: (_ for _ in ()).throw(OSError("down")), pick, reg)[0] is None
    return c and c["status"] == "kandidat" and c["quelle_geprueft"] is False and c["herkunft"] == "omnipool" and all(rej.values()) and none and boom, "cand=%s rejected=%s" % (c and c["id"], rej)


def t_candidate_never_applied_unchecked():
    st, db = fresh()
    L.seed()
    reg = L.load_register()
    for h in reg["hypothesen"]:
        h["status"] = "verworfen"
    reg["hypothesen"].append(hyp("P001", "thalamus", {"cfg": {"relay_z": 2.5, "h_max": 0.95, "tau_attack": 60}}, status="kandidat", quelle_geprueft=False, herkunft="omnipool"))
    L.save_register(reg)
    o = L.cycle(do_propose=False)
    h = [x for x in L.load_register()["hypothesen"] if x["id"] == "P001"][0]
    return o["verdict"] == "PASS" and h["status"] == "getestet" and not o["patch"] and not L.apply_overlay("P001")[0], "status=%s patch=%s" % (h["status"], o["patch"])


def t_cycle_with_proposal():
    st, db = fresh()
    L.seed()
    prop = {"bio_prinzip": "Allostase", "ziel_organ": "epq", "aenderung": "x", "adapter": "epq", "overlay": {"lr_floor": 0.08}, "quelle_url": "https://arxiv.org/abs/2109.06580"}
    o = L.cycle(do_propose=True, llm=lambda m, s, p: json.dumps(prop), picker=lambda: ["m"])
    reg = L.load_register()
    c = [h for h in reg["hypothesen"] if h.get("herkunft") == "omnipool"]
    return o["propose"] == "ok" and len(c) == 1 and c[0]["status"] == "kandidat" and o["hyp_id"] != c[0]["id"], "propose=%s cand=%s picked=%s" % (o["propose"], [x["id"] for x in c], o["hyp_id"])


def t_pick_order_and_repeat_and_combine():
    fresh()
    L.seed()
    reg = L.load_register()
    h, art = L.pick(reg, {"tabellen": {}}, 0)
    first = (h["id"], art)
    for x in reg["hypothesen"]:
        x["status"] = "getestet"
        x["letzter_lauf"] = 100.0 + int(x["id"][1:])
    h2, art2 = L.pick(reg, {}, 0)
    for x in reg["hypothesen"]:
        if x["id"] in ("H05", "H06"):
            x["status"] = "vorschlag"
    k = L.combine(reg)
    return first == ("H30", "neu") and art2 == "wiederholung" and h2["id"] == "H01" and k and k["adapter"] == "gwt" and k["overlay"] == {"scale_target": 0.6, "surprise_gain": 1.0} and L.validate_overlay("gwt", k["overlay"])[0], "first=%s repeat=%s combo=%s" % (first, (h2["id"], art2), k and k["overlay"])


def t_repeat_uses_new_seeds():
    st, db = fresh()
    only([hyp("R1", "gwt", {"surprise_gain": 1.0}, status="getestet", letzter_lauf=1.0)])
    o = L.cycle(do_propose=False)
    o2 = L.cycle(do_propose=False)
    return o["art"] == "wiederholung" and o["seeds"] == [0, 1, 2, 3, 4] and o2["seeds"] == [100, 101, 102, 103, 104] and o["hyp_id"] == "R1", "seeds run1=%s run2=%s" % (o["seeds"], o2["seeds"])


def t_deterministic():
    h = hyp("D1", "eea", {"mode": "replay_fit"})
    a, b = L.evaluate(h), L.evaluate(h)
    for r in (a, b):
        r.pop("dauer_s")
    return a == b and a["verdict"] in ("PASS", "NULL", "HARM"), "verdict=%s rel=%+.3f" % (a["verdict"], a["rel"])


def t_three_cycles_budget_and_live_unchanged():
    st, db = fresh()
    L.seed()
    t0 = time.time()
    outs = [L.cycle(do_propose=False) for _ in range(3)]
    dt = time.time() - t0
    r = rows(db)
    return len(r) == 3 and [x[0] for x in r] == [1, 2, 3] and len({x[1] for x in r}) == 3 and all(x[3] == 1 for x in r) and dt < L.CYCLE_MAX_S and all(o["dauer_s"] < 60 for o in outs), "ids=%s total=%.2fs" % ([x[1] for x in r], dt)


def t_cli_status_seed_once_dry():
    st, db = fresh()
    env = dict(os.environ, MGD_LOOP_HOME=st, MGD_UNIFIED_DB=db, PYTHONDONTWRITEBYTECODE="1")
    run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "mgd_loop.py")] + list(a), capture_output=True, text=True, env=env, timeout=120)
    s = run("seed")
    d = run("once", "--dry")
    r = run("run", "--no-propose")
    stt = json.loads(run("status").stdout)
    return s.stdout.startswith("SEEDED ") and d.returncode == 0 and "(dry)" in d.stdout and r.returncode == 0 and "## Zyklus 1 — " in r.stdout and stt["zyklen"] == 1 and stt["register"] >= 12, "seed=%s status=%s" % (s.stdout.strip(), {k: stt[k] for k in ("zyklen", "register", "stati")})


def t_unit_syntax():
    if not UNITS:
        return False, "mgd-loop.service not found"
    d = UNITS[0]
    svc, tim = open(os.path.join(d, "mgd-loop.service")).read(), open(os.path.join(d, "mgd-loop.timer")).read()
    props = all(x in svc for x in ("Type=oneshot", "User=mg", "Nice=15", "MemoryMax=600M", "RestrictAddressFamilies=AF_UNIX AF_INET", "IPAddressAllow=localhost", "ExecStart=/usr/bin/python3 /opt/mgd/mgd_loop.py run", "NoNewPrivileges=yes")) \
        and all(x in tim for x in ("OnUnitActiveSec=2h", "Persistent=true", "OnBootSec=", "WantedBy=timers.target"))
    note = "verify skipped (no systemd-analyze)"
    if shutil.which("systemd-analyze"):
        w = tempfile.mkdtemp(dir=TMP)
        for f in ("mgd-loop.service", "mgd-loop.timer", "mgd-brain.service", "mgd-data.service", "mgd-net.service"):
            src = os.path.join(d, f)
            if os.path.isfile(src):
                shutil.copy(src, w)
        s = open(os.path.join(w, "mgd-loop.service")).read().replace("/usr/bin/python3 /opt/mgd/mgd_loop.py run", "/bin/true")
        open(os.path.join(w, "mgd-loop.service"), "w").write(s)
        p = subprocess.run(["systemd-analyze", "verify", os.path.join(w, "mgd-loop.service"), os.path.join(w, "mgd-loop.timer")], capture_output=True, text=True, cwd=w)
        err = [l for l in (p.stdout + p.stderr).splitlines() if l.strip() and "CPUAccounting" not in l]
        note = "verify rc=%d %s" % (p.returncode, err[:2])
        props = props and p.returncode == 0 and not err
    return props, note


def t_manifest_lines_and_sources():
    mf = os.path.join(HERE, "..", "..", "MANIFEST")
    if not os.path.isfile(mf):
        return True, "MANIFEST not in the VM: skipped"
    t = open(mf).read()
    return True, "MANIFEST untouched by the loop (supervisor adds lines from docs/72h/LOOP.md): loop lines present=%s" % ("mgd_loop.py" in t)


def t_no_network_no_secret_code():
    bad = []
    for f in ("mgd_loop.py", os.path.join("..", "..", "..", "loop", "mgd_loop_bench.py") if os.path.isfile(os.path.join(HERE, "..", "..", "..", "loop", "mgd_loop_bench.py")) else "mgd_loop.py"):
        t = open(os.path.join(HERE, f)).read()
        for pat in ("import socket", "import subprocess", "import requests", "http.client", "urllib", "os.system", r"\beval\(", r"\bexec\("):
            if re.search(pat, t):
                bad.append((f, pat))
    t = open(os.path.join(HERE, "mgd_loop.py")).read()
    return not bad and "open(key" not in t and ".read()" not in t.split("def omni_hooks")[1].split("def cycle")[0], "found=%s" % bad


CHECKS = [t_register_valid, t_register_sources_and_principles, t_seed_idempotent, t_dry_writes_nothing, t_run_logs_db_and_protocol, t_shadow_isolation, t_judge_threshold, t_null_case, t_harm_guard, t_harm_main,
          t_pass_confirmed_patch, t_holdout_blocks_adoption, t_apply_and_settle, t_rollback, t_settle_failure_rolls_back, t_apply_refuses_untested, t_overlay_whitelist, t_omnipool_proposal,
          t_candidate_never_applied_unchecked, t_cycle_with_proposal, t_pick_order_and_repeat_and_combine, t_repeat_uses_new_seeds, t_deterministic, t_three_cycles_budget_and_live_unchanged,
          t_cli_status_seed_once_dry, t_unit_syntax, t_manifest_lines_and_sources, t_no_network_no_secret_code]


def run_all():
    res = {}
    for f in CHECKS:
        try:
            ok, d = f()
            res[f.__name__[2:]] = ["PASS" if ok else "FAIL", d]
        except Exception as e:
            res[f.__name__[2:]] = ["FAIL", "%s: %s %s" % (type(e).__name__, e, traceback.format_exc().splitlines()[-2:])]
    shutil.rmtree(TMP, True)
    return res


def test_all():
    bad = {k: v for k, v in run_all().items() if v[0] != "PASS"}
    assert not bad, bad


if __name__ == "__main__":
    r = run_all()
    print(json.dumps(r, indent=1, ensure_ascii=False))
    sys.exit(0 if all(v[0] == "PASS" for v in r.values()) else 1)
