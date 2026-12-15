#!/usr/bin/env python3
"""koerper_zwilling/zwilling.py -- digital twin of the machine FranKenstein runs on: sync, fidelity, gates.

  discover | sync [--force] | state | fidelity [--series F] | rollback | gate-<name>
Read-only toward the machine. Writes only to unified.db (twz_* tables) and to this directory.
"""
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from koerper_zwilling import pipeline, sense, sim, twin  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SERIES = os.path.join(HERE, "runs", "series.jsonl")
MATHLAB = os.path.expanduser("~/omega-phone/bin-amd64/omega-mathlab-amd64")


def nice():
    try:
        os.nice(10)
    except Exception:
        pass


# ------------------------------------------------------------------ sync: static (what the body IS)
def sync_static(c, inv=None, note="sync"):
    inv = inv or sense.static_inventory()
    raw = pipeline.observe(c, inv)
    st = pipeline.stage(c, raw, inv)
    out = {"raw_id": raw, "stage": st["status"], "stage_id": st["stage_id"], "reason": st["reason"], "version": None}
    if st["status"] == "passed":
        out["version"] = pipeline.promote(c, st["stage_id"], inv, twin.build(inv), note)
    elif st["status"] == "rejected":
        kind = "new_body_suspected" if "same_body_lineage" in (st["reason"] or "") else "stage_rejected"
        pipeline.event(c, kind, "inventory", st["reason"])
    elif st["status"] == "pending_confirm":
        pipeline.event(c, "change_seen_unconfirmed", "inventory", [[p, o, n] for p, o, n in pipeline.diff(
            pipeline.active_model(c)["model"]["inventory"], inv)][:20])
    else:
        am = pipeline.active_model(c)
        out["version"] = am and am["version"]
    return out


# ------------------------------------------------------------------ sync: dynamic (what the body is DOING)
def read_state(model, dt=3.0):
    """Two process-table reads dt apart -> per-class CPU; plus sensors/memory. Nice'd by the caller."""
    p1 = sense.procs()
    f1 = sense.fast_sample()
    time.sleep(dt)
    p2 = sense.procs()
    f2 = sense.fast_sample()
    t = f2["ts"] - f1["ts"]
    so = twin.selfother_report(p2, {p["pid"]: p["ticks"] for p in p1}, t)
    a, b = f1["cpu"]["stat"], f2["cpu"]["stat"]
    util = (b["busy"] - a["busy"]) / max(1, b["all"] - a["all"])
    cpu = model["derived"]["components"]["cpu"]["props"]
    fs = f2["cpu"]["freq_khz"]
    pkg, slow = sim.pick_channels([f2])
    m = f2["mem"]
    return {"ts": f2["ts"], "util": round(util, 4), "f_ratio": round(sum(fs) / len(fs) / cpu["fmax_khz"], 4) if fs else None,
            "T1": f2["temps"].get(pkg), "T2": f2["temps"].get(slow), "load1": f2["cpu"]["load1"], "psi": f2["cpu"]["psi"],
            "mem_used_mb": round((m["MemTotal"] - m["MemAvailable"]) / 1024.0, 1), "swap_used_mb": round((m["SwapTotal"] - m["SwapFree"]) / 1024.0, 1),
            "selfother": so["classes"], "n_procs": so["n"],
            "failed_units": sense.services()["system_failed"] + sense.services()["user_failed"]}


def state_events(prev, cur):
    ev = []
    if not prev:
        return ev
    for k, thr in (("T1", 5.0), ("T2", 5.0), ("mem_used_mb", 300.0)):
        if prev.get(k) is not None and cur.get(k) is not None and abs(cur[k] - prev[k]) >= thr:
            ev.append((k, "%s %.1f -> %.1f" % (k, prev[k], cur[k])))
    for cls in set(prev["selfother"]) | set(cur["selfother"]):
        a = prev["selfother"].get(cls, {"procs": 0, "anon_mb": 0.0})
        b = cur["selfother"].get(cls, {"procs": 0, "anon_mb": 0.0})
        if abs(b["procs"] - a["procs"]) >= 2 or abs(b["anon_mb"] - a["anon_mb"]) >= max(100.0, 0.2 * a["anon_mb"]):
            ev.append(("proc:" + cls, "procs %s -> %s, anon_mb %.0f -> %.0f" % (a["procs"], b["procs"], a["anon_mb"], b["anon_mb"])))
    return ev


def last_state(c):
    r = c.execute("SELECT state,model_version FROM twz_state ORDER BY id DESC LIMIT 1").fetchone()
    return (json.loads(r[0]), r[1]) if r else (None, None)


def sync_dynamic(c, force=False):
    am = pipeline.active_model(c)
    if not am:
        raise RuntimeError("no active model; run sync first")
    cur = read_state(am["model"])
    prev, _ = last_state(c)
    ev = state_events(prev, cur)
    for sub, d in ev:
        pipeline.event(c, "state_change", sub, d, am["version"])
    if force or ev or not prev or cur["ts"] - prev["ts"] > 600:
        c.execute("INSERT INTO twz_state(ts,model_version,state) VALUES(?,?,?)", (cur["ts"], am["version"], pipeline.canon(cur)))
        c.commit()
    return cur, ev


# ------------------------------------------------------------------ fidelity
def split_series(series, frac=0.6):
    rows = sim.load_series(series)
    am = None
    return rows, int(len(rows) * frac)


def run_fidelity(c, series=SERIES, frac=0.6, write=True):
    am = pipeline.active_model(c)
    cpu = am["model"]["derived"]["components"]["cpu"]["props"]
    rows = sim.load_series(series)
    k = int(len(rows) * frac)
    train, _, _ = (*sim.signals(rows[:k], cpu["fmax_khz"], cpu["logical"]),)
    test, pkg, slow = sim.signals(rows[k - 1:], cpu["fmax_khz"], cpu["logical"])
    train_sig = sim.signals(rows[:k], cpu["fmax_khz"], cpu["logical"])[0]
    params = sim.fit_all(train_sig)
    res = sim.eval_all(test, train_sig, params)
    span = {"train_s": rows[k - 1]["ts"] - rows[0]["ts"], "test_s": rows[-1]["ts"] - rows[k - 1]["ts"], "n_rows": len(rows),
            "channels": {"pkg": pkg, "slow": slow}}
    if write:
        c.execute("INSERT INTO twz_sim(ts,model_version,params,fit) VALUES(?,?,?,?)",
                  (time.time(), am["version"], pipeline.canon(params), pipeline.canon(span)))
        for r in res:
            c.execute("INSERT INTO twz_fidelity(ts,model_version,subsystem,metric,n,twin_mae,baseline_mae,unit,detail) VALUES(?,?,?,?,?,?,?,?,?)",
                      (time.time(), am["version"], r["subsystem"], r["metric"], r["n"], r["twin_mae"], r["baseline_mae"], r["unit"],
                       pipeline.canon({"skill": r["skill"], "signal_sd": r["signal_sd"], **span})))
        c.commit()
    return params, res, span


def fidelity_md(res, span, params):
    L = ["# FIDELITY.md -- twin vs. measured (held-out time)", "",
         "Fit on the first %.0f s, evaluated on the following %.0f s (%d samples). Skill = 1 - twin_MAE / baseline_MAE "
         "(baseline: persistence or training mean). skill <= 0 means the twin is **not** better than the naive guess." % (
             span["train_s"], span["test_s"], span["n_rows"]), "",
         "| subsystem | metric | n | twin MAE | baseline MAE | unit | signal sd | skill |", "|---|---|---|---|---|---|---|---|"]
    for r in res:
        L.append("| %s | %s | %d | %.3f | %.3f | %s | %.3f | %s |" % (r["subsystem"], r["metric"], r["n"], r["twin_mae"], r["baseline_mae"],
                                                                      r["unit"], r["signal_sd"], "n/a" if r["skill"] is None else "%+.2f" % r["skill"]))
    th = params["thermal"]
    L += ["", "Thermal fit: alpha=%.0f, one-step MAE %.4f degC/s, n=%d. Frequency fit n=%d, latency fit n=%d." % (
        th["alpha"], th["err"], th["n"], params["freq"]["n"], params["latency"]["n"]),
          "", "Signals with low sd (little movement in the window) cannot show skill either way; read twin MAE against signal sd.", ""]
    return "\n".join(L)


# ------------------------------------------------------------------ hardcode scan (gate control)
def hardcode_hits(paths, needles):
    hits = []
    for p in paths:
        txt = open(p, errors="replace").read().lower()
        for n in needles:
            if n and len(n) >= 4 and n.lower() in txt:
                hits.append((os.path.basename(p), n))
    return hits


def identity_needles(inv):
    idn, cpu = inv["identity"], inv["cpu"]
    ns = [idn.get("product_name"), idn.get("product_version"), idn.get("product_family"), idn.get("board_name"), idn.get("bios_version")]
    m = re.search(r"i[3579]-\w+", cpu.get("model") or "")
    ns += [m.group(0) if m else None, (cpu.get("model") or "")[:20]]
    for u in inv["usb"]:
        ns.append(u.get("product"))
    return [n for n in ns if n]


# ------------------------------------------------------------------ gates
def _ok(tag):
    print(tag)
    return 0


def _tmpdb():
    import tempfile
    d = tempfile.mkdtemp(prefix="zw_")
    return os.path.join(d, "t.db")


def gate_discover():
    inv = sense.static_inventory()
    assert inv["identity"]["device_class"] != "unknown", inv["identity"]
    assert inv["cpu"]["logical"] == os.cpu_count(), (inv["cpu"]["logical"], os.cpu_count())
    need = {"caches": len(inv["cpu"]["caches"]) >= 3, "disks": len(inv["storage"]["disks"]) >= 1, "gpu": len(inv["gpu"]) >= 1,
            "net": len(inv["net"]) >= 1, "pci": len(inv["pci"]) >= 5, "usb": len(inv["usb"]) >= 1,
            "sensors": sum(len(h["channels"]) for h in inv["sensor_layout"]["hwmon"]) >= 3, "power": len(inv["power"]["supplies"]) >= 1}
    assert all(need.values()), need
    paths = [os.path.join(HERE, f) for f in os.listdir(HERE) if f.endswith(".py")]
    needles = identity_needles(inv)
    assert len(needles) >= 4, needles
    hits = hardcode_hits(paths, needles)
    assert not hits, "hardcoded identity in source: %s" % hits
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write("X = %r\n" % needles[0])
    ctrl = hardcode_hits([f.name], needles)
    os.unlink(f.name)
    assert ctrl, "scanner control failed: planted identity not detected"
    idn = inv["identity"]
    print("class=%s product=%s cpu=%s logical=%d caches=%s hybrid=%s disks=%d gpu=%d net=%d pci=%d usb=%d sensorch=%d needles_scanned=%d control_hit=%d" % (
        idn["device_class"], idn.get("product_version"), inv["cpu"]["model"], inv["cpu"]["logical"], sorted(inv["cpu"]["caches"]),
        inv["cpu"]["hybrid"], len(inv["storage"]["disks"]), len(inv["gpu"]), len(inv["net"]), len(inv["pci"]), len(inv["usb"]),
        sum(len(h["channels"]) for h in inv["sensor_layout"]["hwmon"]), len(needles), len(ctrl)))
    return _ok("GATE_DISCOVER_OK")


def _mutate_usb_pci(inv):
    import copy
    m = copy.deepcopy(inv)
    gone = m["usb"].pop()
    m["pci"].append({"slot": "0000:ff:1f.7", "id": "dead:beef", "class": "0x020000", "driver": None, "name": "synthetic test device"})
    return m, gone


def gate_staging():
    import copy
    c = pipeline.conn(_tmpdb())
    inv = sense.static_inventory()
    r1 = sync_static(c, inv, "gate")
    assert r1["stage"] == "passed" and r1["version"] == 1, r1
    r1b = sync_static(c, inv, "gate")
    assert r1b["stage"] == "unchanged", r1b
    m, gone = _mutate_usb_pci(inv)
    a = sync_static(c, m, "gate")
    assert a["stage"] == "pending_confirm" and pipeline.active_model(c)["version"] == 1, a   # debounce: not promoted on first sight
    b = sync_static(c, m, "gate")
    assert b["stage"] == "passed" and b["version"] == 2, b
    # inconsistent observation: cpu list shorter than logical count -> rejected, promotion refuses
    bad = copy.deepcopy(m)
    bad["cpu"]["cpus"] = bad["cpu"]["cpus"][:-3]
    rb = sync_static(c, bad, "gate")
    assert rb["stage"] == "rejected" and "cpu_count_consistent" in rb["reason"], rb
    try:
        pipeline.promote(c, rb["stage_id"], bad, {})
        raise AssertionError("promotion of rejected stage was allowed")
    except ValueError:
        pass
    assert pipeline.active_model(c)["version"] == 2
    restored = pipeline.rollback(c, "gate rollback test")
    am = pipeline.active_model(c)
    assert restored == 1 and am["version"] == 1 and am["fingerprint"] == pipeline.fingerprint(inv), (restored, am["version"])
    n_ev = c.execute("SELECT COUNT(*) FROM twz_event").fetchone()[0]
    print("v1 passed, unchanged, pending->v2 (2 obs), rejected inconsistent, rollback->v1 fingerprint equal, events=%d" % n_ev)
    return _ok("GATE_STAGING_OK")


def gate_selfother():
    ch = subprocess.Popen(["sleep", "30"])
    try:
        ps = sense.procs()
        cls = twin.classify(ps)
        assert len(cls) == len(ps) and all(p["pid"] in cls for p in ps)
        assert cls[os.getpid()] == "self_process_tree"
        assert cls[ch.pid] == "self_process_tree", cls[ch.pid]
        assert cls[1] == "system_root", cls[1]
        kt = [p for p in ps if p["kthread"]]
        assert kt and all(cls[p["pid"]] == "kernel" for p in kt if p["pid"] not in (os.getpid(),))
        p1 = {p["pid"]: p["ticks"] for p in ps}
        t = time.time()
        time.sleep(3)
        rep = twin.selfother_report(sense.procs(), p1, time.time() - t)
        c = rep["classes"]
        assert "self_process_tree" in c and "system_root" in c and "kernel" in c
        assert sum(v["procs"] for v in c.values()) == rep["n"] and rep["unclassified"] == 0
        # sanity against the cgroup-regex bug class: the session class must not swallow the system, own services must be found
        assert c["self_session"]["procs"] < 0.5 * rep["n"], c["self_session"]
        running = set(sense.services()["user_running"]) & twin.own_service_units()
        assert not running or c.get("own_services", {}).get("procs", 0) > 0, "running own units %s but no own_services procs" % sorted(running)[:3]
        # synthetic positive control: user unit file name makes a process 'own_services'
        fake = [{"pid": 10, "ppid": 1, "uid": os.getuid(), "comm": "x", "unit": "demo.service", "kthread": False, "rss_kb": 1, "anon_kb": 1, "ticks": 0},
                {"pid": 11, "ppid": 1, "uid": os.getuid(), "comm": "y", "unit": "other.scope", "kthread": False, "rss_kb": 1, "anon_kb": 1, "ticks": 0}]
        fc = twin.classify(fake, my_pid=999999, units={"demo.service"})
        assert fc[10] == "own_services" and fc[11] == "user_other", fc
        print(json.dumps({k: {"procs": v["procs"], "rss_mb": v["rss_mb"], "cpu_cores": v["cpu_cores"]} for k, v in c.items()}))
        print("own_service_unit_files=%d n=%d" % (len(twin.own_service_units()), rep["n"]))
    finally:
        ch.kill()
    return _ok("GATE_SELFOTHER_OK")


def gate_twin():
    c = pipeline.conn()
    r = sync_static(c, None, "gate-twin")
    am = pipeline.active_model(c)
    assert am and am["model"]["derived"]["n_components"] > 20, r
    k = am["model"]["derived"]["kinds"]
    for need, mn in (("machine", 1), ("firmware", 1), ("cpu", 1), ("core", 4), ("cache", 3), ("memory", 1), ("storage", 1), ("gpu", 1),
                     ("network", 1), ("usb", 1), ("pci", 5), ("power", 1)):
        assert k.get(need, 0) >= mn, (need, k)
    assert am["model"]["derived"]["sensed_channels"] >= 3
    inv = am["model"]["inventory"]
    assert inv["services_system_running"], "services not sensed"
    n = c.execute("SELECT COUNT(*) FROM twz_model WHERE status='active'").fetchone()[0]
    assert n == 1, n
    print("version=%s components=%d kinds=%s sensed_channels=%d blind=%s" % (am["version"], am["model"]["derived"]["n_components"], k,
                                                                            am["model"]["derived"]["sensed_channels"], [b for b in am["model"]["derived"]["blind_spots"] if b]))
    return _ok("GATE_TWIN_OK")


def gate_specs():
    c = pipeline.conn()
    am = pipeline.active_model(c)
    assert am, "no model"
    specs = twin.load_specs()
    assert specs, "public_specs.json missing"
    n_src = sum(1 for comp in specs.values() if isinstance(comp, dict) for v in comp.values() if isinstance(v, dict) and str(v.get("source_url", "")).startswith("http"))
    assert n_src >= 8, "need >=8 values with source_url, have %d" % n_src
    rows = twin.crosscheck_specs(am["model"], specs)
    checked = [r for r in rows if r["match"] is not None]
    assert len(checked) >= 3, rows
    mism = [r for r in checked if not r["match"]]
    for r in rows:
        print("%-24s sensed=%-10s spec=%-10s match=%s %s" % (r["item"], r["sensed"], r["public_spec"], r["match"], r["source"] or ""))
    pipeline.event(c, "spec_crosscheck", "inventory", {"checked": len(checked), "mismatches": [r["item"] for r in mism], "source_values": n_src}, am["version"])
    print("source_values=%d checked=%d mismatches=%d (listed above, not hidden)" % (n_src, len(checked), len(mism)))
    return _ok("GATE_SPECS_OK")


def _mathlab(q):
    p = subprocess.run([MATHLAB], input=json.dumps({"tasks": [{"q": q}]}), capture_output=True, text=True, timeout=20)
    r = json.loads(p.stdout)["results"][0]
    return r


def gate_sim():
    c = pipeline.conn()
    am = pipeline.active_model(c)
    cpu = am["model"]["derived"]["components"]["cpu"]["props"]
    rows = sim.load_series(SERIES)
    assert len(rows) >= 60, "series too short: %d" % len(rows)
    sig, pkg, slow = sim.signals(rows, cpu["fmax_khz"], cpu["logical"])
    k = int(len(sig) * 0.6)
    p = sim.fit_all(sig[:k])
    th = p["thermal"]
    allv = th["c"] + th["d"] + p["freq"]["w"] + p["latency"]["w"]
    assert all(isinstance(v, float) and v == v and abs(v) < 1e6 for v in allv), allv
    mean_x = sum(sim._x(s, th["alpha"]) for s in sig) / len(sig)
    ss = sim.steady_state(th, mean_x)
    assert ss and -20 < ss[0] < 130 and -20 < ss[1] < 130, ss
    # stability: dT/dt eigen structure -> trace<0 and det>0 for the 2x2 homogeneous part
    a11, a12, a21, a22 = th["c"][1], th["c"][2], th["d"][1], th["d"][2]
    assert a11 + a22 < 0 and a11 * a22 - a12 * a21 > 0, "fitted thermal model is unstable"
    # forward run: one rollout from the first test sample, true load known
    j, T1, T2 = sim.thermal_rollout(sig, k, 300, th)
    assert 0 < T1 < 130
    # math-lab station as independent exact checker of the closed-form steady state
    c0 = th["c"][0] + th["c"][3] * mean_x
    num = "(%r*%r - %r*%r)/(%r*%r - %r*%r)" % (-c0, th["d"][2], th["c"][2], -th["d"][0], th["c"][1], th["d"][2], th["c"][2], th["d"][1])
    ml = _mathlab(num)
    from fractions import Fraction
    exact = float(Fraction(ml["value"]))
    assert ml.get("exact") and abs(exact - ss[0]) < 1e-6 * max(1, abs(ss[0])), (ml, ss)
    tau = -1.0 / ((a11 + a22) / 2)
    print("n=%d train=%d alpha=%.0f steady(mean load) T1=%.2f T2=%.2f mathlab_exact=%s tau_scale~%.0fs rollout300s T1=%.2f" % (
        len(sig), k, th["alpha"], ss[0], ss[1], "%.4f" % exact, tau, T1))
    return _ok("GATE_SIM_OK")


def gate_fidelity():
    c = pipeline.conn()
    params, res, span = run_fidelity(c)
    assert len({r["subsystem"] for r in res}) >= 5, {r["subsystem"] for r in res}
    assert all(r["twin_mae"] == r["twin_mae"] and r["n"] >= 5 for r in res)
    md = fidelity_md(res, span, params)
    open(os.path.join(HERE, "FIDELITY.md"), "w").write(md)
    n = c.execute("SELECT COUNT(*) FROM twz_fidelity WHERE ts>?", (time.time() - 600,)).fetchone()[0]
    assert n >= len(res)
    for r in res:
        print("%-18s %-44s n=%-4d twin=%.3f base=%.3f %s skill=%s" % (r["subsystem"], r["metric"], r["n"], r["twin_mae"], r["baseline_mae"], r["unit"],
                                                                      "n/a" if r["skill"] is None else "%+.2f" % r["skill"]))
    return _ok("GATE_FIDELITY_OK")


def gate_change():
    c = pipeline.conn()
    if not pipeline.active_model(c):
        sync_static(c)
    base, _ = sync_dynamic(c, force=True)
    code = "import sys,time\nb=bytearray(300*1024*1024)\nfor i in range(0,len(b),4096): b[i]=1\nx=0\nt=time.time()\nwhile time.time()-t<60:\n  x+=1\n"
    burners = [subprocess.Popen(["nice", "-n", "19", sys.executable, "-c", code]) for _ in range(2)]
    try:
        time.sleep(6)
        during, ev = sync_dynamic(c, force=True)
        so_b, so_d = base["selfother"].get("self_process_tree", {"procs": 0, "anon_mb": 0, "cpu_cores": 0}), during["selfother"]["self_process_tree"]
        d_anon = so_d["anon_mb"] - so_b["anon_mb"]
        d_procs = so_d["procs"] - so_b["procs"]
        assert d_procs >= 2, (so_b, so_d)
        assert d_anon >= 500, "expected >=500 MB anon growth (2 x 300 MB ballast), got %.0f" % d_anon
        kinds = {e[0] for e in ev}
        assert "proc:self_process_tree" in kinds, ev
        n_ev_during = c.execute("SELECT COUNT(*) FROM twz_event WHERE kind='state_change' AND ts>?", (base["ts"],)).fetchone()[0]
        assert n_ev_during >= 1
    finally:
        for b in burners:
            b.kill()
            b.wait()
    time.sleep(3)
    after, ev2 = sync_dynamic(c, force=True)
    so_a = after["selfother"]["self_process_tree"]
    assert abs(so_a["anon_mb"] - so_b["anon_mb"]) < 100 and abs(so_a["procs"] - so_b["procs"]) <= 1, (so_b, so_a)
    assert any(e[0] == "proc:self_process_tree" for e in ev2), "return to baseline not registered as change"
    print("baseline self tree: procs=%d anon=%.0fMB | during: procs=%d anon=%.0fMB cpu_cores=%s (+%.0fMB) | after: procs=%d anon=%.0fMB" % (
        so_b["procs"], so_b["anon_mb"], so_d["procs"], so_d["anon_mb"], so_d["cpu_cores"], d_anon, so_a["procs"], so_a["anon_mb"]))
    print("events during=%s after=%s" % ([e[1] for e in ev], [e[1] for e in ev2]))
    return _ok("GATE_CHANGE_OK")


def gate_hwchange():
    c = pipeline.conn(_tmpdb())
    inv = sense.static_inventory()
    sync_static(c, inv, "gate")
    m, gone = _mutate_usb_pci(inv)
    sync_static(c, m, "gate")
    r = sync_static(c, m, "gate")
    assert r["stage"] == "passed" and r["version"] == 2, r
    am = pipeline.active_model(c)
    comps = am["model"]["derived"]["components"]
    old = twin.build(inv)["components"]
    removed = [k for k in old if k not in comps]
    added = [k for k in comps if k not in old]
    assert removed and added and any(k.startswith("pci.0000:ff") for k in added), (removed, added)
    ev = c.execute("SELECT detail FROM twz_event WHERE kind='promote'").fetchone()[0]
    assert gone["id"] in ev and "dead:beef" in ev, ev
    import copy
    sw = copy.deepcopy(m)
    sw["cpu"]["model"] = "SYNTHETIC OTHER CPU"
    rs = sync_static(c, sw, "gate")
    assert rs["stage"] == "rejected" and "same_body_lineage" in rs["reason"], rs
    assert c.execute("SELECT COUNT(*) FROM twz_event WHERE kind='new_body_suspected'").fetchone()[0] == 1
    print("removed=%s added=%s event_has_diff=True device_swap->new_body_suspected" % (removed, added))
    return _ok("GATE_HWCHANGE_OK")


def research_task(inv):
    """Research prompt built FROM the sensed inventory (no hand-typed identity). Read-only web research."""
    idn, cpu = inv["identity"], inv["cpu"]
    parts = ["%s %s %s (%s, BIOS %s)" % (idn.get("sys_vendor"), idn.get("product_name"), idn.get("product_version"), idn["device_class"], idn.get("bios_version")),
             "CPU %s" % cpu["model"]] + ["PCI %s" % p["name"] for p in inv["pci"] if p.get("name") and any(
                 w in (p["name"] or "").lower() for w in ("vga", "graphics", "non-volatile", "network controller"))] + [
        "disk %s" % d["model"] for d in inv["storage"]["disks"] if d.get("model")]
    return ("Read-only internet research. Machine facts (sensed by the machine itself): " + "; ".join(parts) +
            ". Find PUBLIC specs with source URLs (manufacturer ARK/PSREF/datasheets): TDP/base/max turbo power, Tjmax, clocks, caches, memory type/speed, "
            "battery Wh, adapter W. Write ONE JSON file public_specs.json with schema {component:{field:{value,unit,source_url}}}, components cpu/battery/storage/gpu; "
            "cpu fields: max_turbo_ghz,cores,threads,l3_cache_mb,tdp_w,max_turbo_power_w,tjmax_c; battery: capacity_wh; storage: capacity_gb. Only values you read on a page.")


def main(argv):
    nice()
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd.startswith("gate-"):
        fn = globals()["gate_" + cmd[5:]]
        try:
            return fn()
        except AssertionError as e:
            print("GATE FAILED:", e)
            return 1
    c = pipeline.conn()
    if cmd == "discover":
        print(json.dumps(sense.static_inventory(), indent=1)[:4000])
    elif cmd == "sync":
        r = sync_static(c)
        cur, ev = sync_dynamic(c, force="--force" in argv)
        print(json.dumps({"static": r, "events": ev, "T1": cur["T1"], "util": cur["util"], "mem_used_mb": cur["mem_used_mb"]}))
    elif cmd == "loop":
        every = float(argv[2]) if len(argv) > 2 else 600.0
        once = "--once" in argv
        sd = os.environ.get("ZWILLING_STATE_DIR")
        while True:
            try:
                r = sync_static(c)
                cur, ev = sync_dynamic(c)
                am = pipeline.active_model(c)
                line = {"ts": time.time(), "model_version": am["version"], "class": am["model"]["inventory"]["identity"]["device_class"],
                        "virtualized": am["model"]["inventory"]["identity"]["virtualized"], "components": am["model"]["derived"]["n_components"],
                        "static": r["stage"], "events": [e[1] for e in ev], "util": cur["util"], "mem_used_mb": cur["mem_used_mb"], "T1": cur["T1"]}
            except Exception as e:  # keep the loop alive; the failure itself is the record
                line = {"ts": time.time(), "error": repr(e)}
            print(json.dumps(line), flush=True)
            if sd:
                os.makedirs(sd, exist_ok=True)
                open(os.path.join(sd, "last.json"), "w").write(json.dumps(line))
            if once:
                return 0 if "error" not in line else 1
            time.sleep(every)
    elif cmd == "research-task":
        print(research_task(sense.static_inventory()))
    elif cmd == "state":
        print(json.dumps(last_state(c)[0], indent=1))
    elif cmd == "fidelity":
        series = argv[argv.index("--series") + 1] if "--series" in argv else SERIES
        params, res, span = run_fidelity(c, series)
        print(fidelity_md(res, span, params))
    elif cmd == "rollback":
        print("restored", pipeline.rollback(c, "cli"))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
