#!/usr/bin/env python3
"""Tests for mgd_grf_time (organ 11, time sense). Prints {name: [PASS|FAIL, msg]}, exit 1 on any FAIL. Stdlib only."""
import json, math, os, random, sqlite3, sys, tempfile, time, traceback

D = tempfile.mkdtemp()
os.environ["MGD_GRF_STATE"] = os.path.join(D, "grfstate")
os.environ["MGD_GRF_INTEREST"] = os.environ["MGD_GRF_OPINION"] = "off"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_grf_time as TM  # noqa: E402

T0 = 1797280000.0
NOW = T0 + 4000
INFO = {}


def _pulse_db(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE pulse_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
    CREATE TABLE pulse_epoch(epoch INTEGER PRIMARY KEY, boot_id TEXT NOT NULL, wall_start_ns INTEGER NOT NULL, boot_start_ns INTEGER NOT NULL,
      tick_start INTEGER NOT NULL, tick_high INTEGER NOT NULL, wall_end_ns INTEGER, tick_end INTEGER, end_kind TEXT,
      gap_ns INTEGER, gap_class TEXT NOT NULL, gap_basis TEXT NOT NULL, prev_end TEXT NOT NULL);
    CREATE TABLE pulse_beat(id INTEGER PRIMARY KEY AUTOINCREMENT, epoch INTEGER NOT NULL, tick INTEGER NOT NULL, wall_ns INTEGER NOT NULL,
      scale TEXT NOT NULL, digest TEXT NOT NULL, novelty REAL, surprise REAL, n_links INTEGER NOT NULL DEFAULT 0, cpu_us INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
    CREATE TABLE pulse_event(id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER NOT NULL, wall_ns INTEGER NOT NULL, kind TEXT NOT NULL, severity INTEGER NOT NULL, detail TEXT NOT NULL);
    """)
    ns = lambda s: int(s * 1e9)
    c.execute("insert into pulse_meta values ('hz_epoch_1','1.0'),('hz_epoch_2','1.0')")
    # epoch 1: 1000 ticks, ended clean at T0+1000; epoch 2 starts 180 s later and runs to NOW
    c.execute("insert into pulse_epoch values (1,'b',?,0,1,1000,?,1000,'clean',NULL,'first','none','none')", (ns(T0), ns(T0 + 1000)))
    start2 = T0 + 1180
    tick, rows = 1000, []
    for k in range(int(NOW - start2) + 1):   # one beat per wall second; in the last 300 s every 4th tick is skipped under load
        w = start2 + k
        if w > NOW - 300 and k % 4 == 0:
            continue
        tick += 1
        rows.append((2, tick, ns(w), "s", "d", 0.1, 0.0))
    c.executemany("insert into pulse_beat(epoch,tick,wall_ns,scale,digest,novelty,surprise) values (?,?,?,?,?,?,?)", rows)
    c.execute("insert into pulse_epoch values (2,'b',?,0,1001,?,NULL,NULL,NULL,?,'short','same_boot','clean')", (ns(start2), tick, ns(180)))
    c.execute("insert into pulse_event(tick,wall_ns,kind,severity,detail) values (?,?,'late',1,'{}')", (tick, ns(NOW - 60)))
    c.commit()
    return tick


PDB = os.path.join(D, "pulse.db")
TICK_HIGH = _pulse_db(PDB)


def test_pulse_read_and_dilation():
    p = TM.read_pulse(PDB, now=NOW)
    INFO["pulse"] = {k: p[k] for k in ("epoch", "ticks_total", "inner_s", "dilation", "late_1h", "gap_class", "gap_s")}
    assert p["ok"] and p["epoch"] == 2 and p["ticks_total"] == TICK_HIGH
    assert p["gap_class"] == "short" and abs(p["gap_s"] - 180) < 1e-6 and p["prev_end"] == "clean"
    assert p["late_1h"] == 1
    assert abs(p["inner_s"] - (1000 + (TICK_HIGH - 1001 + 1))) < 1e-6
    assert p["dilation"] is not None and 0.70 < p["dilation"] < 0.80, p["dilation"]


def test_pulse_missing_is_safe():
    assert TM.read_pulse(os.path.join(D, "nope.db"), now=NOW) == {"ok": False}
    empty = os.path.join(D, "empty.db")
    sqlite3.connect(empty).execute("create table x(a)").connection.commit()
    assert TM.read_pulse(empty, now=NOW) == {"ok": False}


def _synthetic(n, seed=3):
    r = random.Random(seed)
    for _ in range(n):
        pl = r.randint(10, 2000)
        yield pl, 5 * (1 + pl / 100) * math.exp(r.gauss(0, 0.1))


def test_durations_learn():
    d = TM.Durations()
    for pl, s in _synthetic(300):
        d.observe("chat_turn", TM.feats(pl, 12), s)
    k = d.k["chat_turn"]
    INFO["durations"] = {"skill": round(d.skill("chat_turn"), 3), "model_err": round(k["em"], 3), "naive_err": round(k["eb"], 3)}
    assert d.skill("chat_turn") > 0.3 and k["em"] < k["eb"], INFO["durations"]


def test_durations_deterministic_and_roundtrip():
    a = TM.Durations()
    data = list(_synthetic(120, seed=7))
    for pl, s in data[:60]:
        a.observe("chat_turn", TM.feats(pl, 9), s)
    b = TM.Durations()
    b.restore(json.loads(json.dumps(a.snapshot())))
    for pl, s in data[60:]:
        ra, rb = a.observe("chat_turn", TM.feats(pl, 9), s), b.observe("chat_turn", TM.feats(pl, 9), s)
    assert ra == rb


def test_context_line():
    ts = TM.TimeSense(os.path.join(D, "ctx"))
    clock = {"offset_s": 0.4, "tz": "Asia/Phnom_Penh", "utc_offset_s": 25200}
    line = ts.context_line(NOW, TM.read_pulse(PDB, now=NOW), clock, 42.0, NOW - 250)
    INFO["context_line"] = line
    assert line.startswith("## Time (source: host clock + mg-pulse, measured)")
    assert "+07:00 Asia/Phnom_Penh" in line and "inner clock (mg-pulse)" in line and "expected to take" in line, line
    assert "last pause before this epoch: short 3 min 00 s" in line and "since the previous user message: 4 min 10 s" in line, line
    assert len(line) <= 800
    assert "host clock unreachable" in ts.context_line(NOW, {"ok": False}, None, None)


def test_prompt_stop_cycle():
    ts = TM.TimeSense(os.path.join(D, "cyc"))
    ts.on_prompt("hello", NOW, {"ok": False}, None)
    ts.on_stop(NOW + 42)
    rows = [json.loads(x) for x in open(os.path.join(D, "cyc", "durations.jsonl"))]
    assert abs(rows[-1]["actual_s"] - 42) < 1e-6 and rows[-1]["kind"] == "chat_turn", rows
    assert ts.on_stop(NOW + 50) is None   # no pending turn, nothing counted twice
    line = ts.on_prompt("again", NOW + 100, {"ok": False}, None)
    assert "since the previous user message: 1 min 40 s" in line and "expected to take ~42 s" in line, line
    ts.on_stop(NOW + 130)
    assert ts.summary()["last"]["abs_log_err"] is not None


def test_hook_injects_time_first():
    import mgd_gwt_hook as H
    out = H.run("prompt", {"session_id": "t", "prompt": "what time is it"}, "http://127.0.0.1:9", os.path.join(D, "gwt"),
                lambda p: "", None, lambda p: "## Time (source: host clock + mg-pulse, measured)\nnow: x")
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith("## Time"), ctx
    called = []
    H.run("stop", {"session_id": "t2"}, "http://127.0.0.1:9", os.path.join(D, "gwt"), lambda p: "", None, None, lambda: called.append(1))
    assert called == [1]


def test_host_clock_fallback():
    cp = os.path.join(D, "clock.json")
    t = time.time()
    assert TM.host_clock("http://127.0.0.1:9", cp, now=t, timeout=1.0) is None
    json.dump({"offset_s": 0.2, "tz": "Asia/Phnom_Penh", "utc_offset_s": 25200, "fetched": t - 600}, open(cp, "w"))
    r = TM.host_clock("http://127.0.0.1:9", cp, now=t, timeout=1.0)
    assert r and r["stale"] and r["tz"] == "Asia/Phnom_Penh", r


def _brain(path):
    c = sqlite3.connect(path)
    c.execute("create table f3_grid_v2_log (ts real, legacy_winner text, v2_winner text, abstain integer, max_score real, thresh real)")
    c.execute("create table aktion_log (ts real, ev text, tool text, ok integer, inp text)")
    for i in range(200):
        ts = T0 - 300 * i
        c.execute("insert into f3_grid_v2_log values (?,?,?,?,?,?)", (ts, "ab"[i % 2], "ab"[(i // 3) % 2], i % 5 == 0, 0.5 + (i % 7) / 10, 0.5))
        c.execute("insert into aktion_log values (?,?,?,?,?)", (ts, ["UserPromptSubmit", "PostToolUse"][i % 2], "t%d" % (i % 4), i % 3 != 0, "x" * (10 + i % 40)))
    c.commit()
    return c


def test_grf_time_cell():
    import mgd_grf as GRF
    os.environ["MGD_PULSE_DB"] = PDB
    c = _brain(os.path.join(D, "brain.db"))
    try:
        r = GRF.GRF().step(c, t=T0, act=False)
        assert "time" in r["parts"] and "time" in r["parts"]["meta_grid"]["cells"], r["parts"].keys()
        assert r["parts"]["time"]["gap_class"] == "short"
        os.environ["MGD_GRF_TIME"] = "off"
        r0 = GRF.GRF().step(c, t=T0, act=False)
        assert "time" not in r0["parts"] and "time" not in r0["parts"]["meta_grid"]["cells"]
    finally:
        os.environ.pop("MGD_GRF_TIME", None)
        os.environ.pop("MGD_PULSE_DB", None)


def test_off_switch():
    os.environ["MGD_TIME"] = "off"
    try:
        assert TM.off() and TM.prompt_block("x") == ""
    finally:
        os.environ.pop("MGD_TIME")
    assert not TM.off()


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
            rc = 1
    res["_info"] = INFO
    print(json.dumps(res, indent=1, default=str))
    return rc


if __name__ == "__main__":
    sys.exit(main())
