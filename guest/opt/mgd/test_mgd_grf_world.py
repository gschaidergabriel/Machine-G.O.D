#!/usr/bin/env python3
"""Tests for mgd_grf_world (organ 10) and its weaving into GRF. Prints {name: [PASS|FAIL, msg]}, exit 1 on any FAIL. Stdlib only."""
import copy, json, math, os, random, sqlite3, sys, tempfile, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["MGD_GRF_INTEREST"] = "off"
import mgd_grf as GRF  # noqa: E402
import mgd_grf_world as WO  # noqa: E402
import mgd_grf_opinion as OP  # noqa: E402
import mgd_grf_counterfactual as CF  # noqa: E402

T0 = 1797280000.0
D = tempfile.mkdtemp()
INFO = {}


def _sig(n, seed=1):
    r = random.Random(seed)
    return [[math.sin(2 * math.pi * t / 17 + i) + 0.5 * math.sin(2 * math.pi * t / 43 + 2 * i) + r.gauss(0, 0.05) for i in range(6)] for t in range(n)]


def _db(path):
    c = sqlite3.connect(path)
    c.execute("create table f3_grid_v2_log (ts real, legacy_winner text, v2_winner text, abstain integer, max_score real, thresh real)")
    c.execute("create table aktion_log (ts real, ev text, tool text, ok integer, inp text)")
    for i in range(400):
        ts = T0 - 300 * i
        c.execute("insert into f3_grid_v2_log values (?,?,?,?,?,?)", (ts, "ab"[i % 2], "ab"[(i // 3) % 2], i % 5 == 0, 0.5 + (i % 7) / 10, 0.5))
        c.execute("insert into aktion_log values (?,?,?,?,?)", (ts, ["UserPromptSubmit", "PostToolUse"][i % 2], "t%d" % (i % 4), i % 3 != 0, "x" * (10 + i % 40)))
    c.commit()
    return c


C = _db(os.path.join(D, "brain.db"))


def test_beats_persistence():
    w, E, P = WO.World(6), [], []
    for t, u in enumerate(_sig(1200)):
        o = w.step(u)
        if t >= 1000:
            E.append(o["err"]); P.append(o["persist_err"])
    e, p = sum(E) / len(E), sum(P) / len(P)
    INFO["beats_persistence"] = {"err": round(e, 5), "persist": round(p, 5), "ratio": round(e / p, 4)}
    assert e < 0.8 * p, (e, p)


def test_deterministic():
    a, b = WO.World(6), WO.World(6)
    for u in _sig(60):
        ra, rb = a.step(u), b.step(u)
    assert json.dumps(ra, sort_keys=True) == json.dumps(rb, sort_keys=True)


def test_snapshot_roundtrip():
    s, a = _sig(120), WO.World(6)
    for u in s[:60]:
        a.step(u)
    b = WO.World(6)
    b.restore(json.loads(json.dumps(a.snapshot())))
    for u in s[60:]:
        ra, rb = a.step(u), b.step(u)
    assert ra == rb, (ra, rb)


def test_entities_and_episodes():
    names = ["user_n", "user_len", "act_n", "act_ok"]
    w, sd = WO.World(4, names=names), os.path.join(D, "ep")
    os.makedirs(sd)
    for t in range(200):
        u = [1.0 + 0.1 * math.sin(t / 5.0), 1.0, 0.3 * math.sin(t / 7.0), 0.5]
        if t == 199:
            u[0] = u[1] = -3.0   # the user suddenly goes quiet
        w.step(u, now=T0 + t)
        w.log_episodes(T0 + t, -0.2, "steady", sd)
    rows = [json.loads(x) for x in open(os.path.join(sd, "episodes.jsonl"))]
    last = [r for r in rows if r["entity"] == "user" and r["ts"] == T0 + 199]
    assert last, rows[-3:]
    assert set(last[0]) == {"ts", "entity", "surprise", "valence_r", "regime", "label"}, last[0]
    assert "dropped below" in last[0]["label"], last[0]
    assert w.entity_summary(3)[0].startswith("user:"), w.entity_summary(3)


def _run_grf(world_on, steps=10):
    os.environ["MGD_GRF_OPINION"] = "off"
    os.environ["MGD_GRF_WORLD"] = "on" if world_on else "off"
    try:
        g = GRF.GRF()
        out = [g.step(C, t=T0 - 3600 * (steps - k), act=False) for k in range(steps)]
    finally:
        os.environ.pop("MGD_GRF_WORLD", None)
    return g, out


def test_grf_woven():
    g1, on = _run_grf(True)
    g0, off = _run_grf(False)
    assert "world" in on[-1]["parts"] and "world" not in off[-1]["parts"]
    assert "world" in on[-1]["parts"]["meta_grid"]["cells"]
    assert "world" not in off[-1]["parts"]["meta_grid"]["cells"]
    diffs = [abs(a["parts"]["valence"]["r"] - b["parts"]["valence"]["r"]) for a, b in zip(on, off)]
    INFO["grf_woven"] = {"max_r_diff": round(max(diffs), 6), "skill_last": on[-1]["parts"]["world"]["skill"]}
    assert max(diffs) > 1e-9, diffs


def test_old_snapshot_restores():
    _, _ = _run_grf(False, 3)
    os.environ["MGD_GRF_WORLD"] = "off"
    try:
        old = GRF.GRF()
        old.step(C, t=T0, act=False)
        snap = copy.deepcopy(old.snapshot())
    finally:
        os.environ.pop("MGD_GRF_WORLD", None)
    assert "world" not in snap
    g = GRF.GRF()
    g.restore(snap)
    r = g.step(C, t=T0 + 3600, act=False)
    assert "world" in r["parts"]


def _facts(tonic, skill):
    return {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "regime steady", "confidence_self": 0.6, "tonic_da": tonic, "regime": "steady",
            "world": ["user: expected 0.40 observed 0.10 (surprise 0.31)"], "world_skill": skill}


def test_unpleasant_stance_kept():
    os.environ["MGD_GRF_OPINION_MAX_PER_H"] = "10"
    conn, sd = sqlite3.connect(":memory:"), os.path.join(D, "op1")
    os.makedirs(sd)
    neg = json.dumps({"haltung": "The user ignores my outputs; the measured interaction value is low.", "sicherheit": 0.7, "gegenargument": "few samples"})
    r = OP.Opinions().step(conn, lambda s, p: neg, _facts(0.3, -0.2), [], sd, time.time())
    assert r["formed"] and "ignores my outputs" in r["haltung"], r
    assert "Do NOT soften" in OP.SYSTEM_PROMPT
    conn2 = sqlite3.connect(":memory:")
    bad = json.dumps({"haltung": "I am conscious and I feel things.", "sicherheit": 0.9, "gegenargument": ""})
    r2 = OP.Opinions().step(conn2, lambda s, p: bad, _facts(0.3, -0.2), [], sd, time.time())
    assert not r2["formed"] and r2["reason"] == "claims_policy", r2


def test_revision():
    os.environ["MGD_GRF_OPINION_MAX_PER_H"] = "10"
    conn, sd = sqlite3.connect(":memory:"), os.path.join(D, "op2")
    os.makedirs(sd)
    OP._ensure_table(conn)
    for subj in OP.CORE_SUBJECTS:   # stances formed under positive evidence
        OP._insert_row(conn, subj, subj, "old stance on " + subj, 0.55, "tonic:0.700; world_skill:0.5; evidence_sign:+1", [], "2026-01-01T00:00:00Z")
    conn.execute("update f2_meinung set letzte_ts='2026-01-01T00:00:00Z'")
    new = json.dumps({"haltung": "Revised: the measured evidence now points the other way.", "sicherheit": 0.5, "gegenargument": "short window"})
    o, seen = OP.Opinions(), []
    for _ in range(6):   # two contradicting rounds per subject
        seen.append(o.step(conn, lambda s, p: new, _facts(0.2, -0.5), [], sd, time.time()))
    assert any(r["reason"] == "evidence_contradicting" for r in seen), seen
    rows = conn.execute("select gegenstand, sicherheit, haltung, revisionen from f2_meinung").fetchall()
    revs = [json.loads(r[3]) for r in rows]
    hit = [x for rv in revs for x in rv if x.get("old", "").startswith("old stance") and x.get("new", "").startswith("Revised")]
    assert hit and "reason" in hit[0], rows


def test_counterfactual_world_surprise():
    os.environ["MGD_GRF_OPINION"] = "off"
    g = GRF.GRF()
    for k in range(12):
        g.step(C, t=T0 - 3600 * (12 - k), act=False)
    P = copy.deepcopy(g.snapshot())
    r = CF.simulate(P, C, {"world_surprise": 4.0}, t=T0)
    INFO["cf_world_surprise"] = r["changed"]
    assert r["changed"] or any(abs(v) > 1e-9 for k, v in r["delta"].items() if k != "z_self"), r


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
            rc = 1
    res["_info"] = INFO
    print(json.dumps(res, indent=1, default=str))
    return rc


if __name__ == "__main__":
    sys.exit(main())
