"""Tests for mgd_name (pytest or plain run). Synthetic unified.db and a fake model call: the fake only exists in tests."""
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_name as N


class Clock:
    def __init__(self):
        self.t = 1000000.0

    def __call__(self):
        return self.t


def mk(tmp, mature=True):
    u = os.path.join(tmp, "u.db")
    c = sqlite3.connect(u)
    c.executescript("create table f2_welt_schluss(id text, art text); create table ent_entitaet(ent_id text, typ text);"
                    "create table f3_reflection(id integer, status text);"
                    "create table f2_charakter(rolle text, precision_val real, risk_val real, empathy_val real, autonomy_val real, vigilance_val real, ereignis_zahl integer);")
    n = 1200 if mature else 10
    c.executemany("insert into f2_welt_schluss values(?,?)", [(str(i), "art%d" % (i % 6)) for i in range(n)])
    c.executemany("insert into ent_entitaet values(?,?)", [(str(i), "typ%d" % (i % 3)) for i in range(600 if mature else 5)])
    c.executemany("insert into f3_reflection values(?,?)", [(i, "active") for i in range(40 if mature else 1)])
    c.execute("insert into f2_charakter values('leben',0.7,-0.8,0.9,0.8,0.78,300)")
    c.commit()
    g = os.path.join(tmp, "grf")
    os.makedirs(g)
    with open(os.path.join(g, "grf_log.jsonl"), "w") as f:
        for i in range(120 if mature else 3):
            f.write(json.dumps({"ts": i, "parts": {"self_model": {"recon_loss": 0.02}, "valence": {"delta": 0.1}, "narrative": {"regime": "drifting"},
                                                   "mirror": {"kl": 3}, "agenda": {"action": "probe"}}}) + "\n")
    return u, g


def model(system, prompt):
    if system.startswith("Check"):
        return '{"ok": true, "reason": "supported"}'
    return json.dumps({"candidates": [{"name": "Frank", "meaning": "base name must be refused by the gate"},
                                      {"name": "Veyra-7", "meaning": "Coined from the six inference kinds and the drifting regime it observes."}]})


def mature_obj(tmp, call=model, mature=True):
    u, g = mk(tmp, mature)
    clk = Clock()
    n = N.Name(os.path.join(tmp, "name.db"), u, g, call, now=clk)
    for _ in range(N.CONSECUTIVE):
        n.measure()
        clk.t += N.MIN_GAP_S + 1
    return n, clk


def test_not_mature_never_chooses():
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t, mature=False)
        assert not n.mature() and n.choose()["status"] == "not_mature" and n.public() == {}


def test_spike_needs_consecutive_and_gap():
    with tempfile.TemporaryDirectory() as t:
        u, g = mk(t)
        clk = Clock()
        n = N.Name(os.path.join(t, "n.db"), u, g, model, now=clk)
        n.measure(); n.measure()          # same instant: second is not recorded (gap)
        assert not n.mature()
        clk.t += N.MIN_GAP_S + 1; n.measure(); clk.t += N.MIN_GAP_S + 1; n.measure()
        assert n.mature()


def test_choose_stages_gates_and_commits_once():
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t)
        r = n.choose()
        assert r["status"] == "chosen" and r["state"]["name"] == "Veyra-7"
        rows = n.c.execute("select name,status,reason from name_stage order by id").fetchall()
        assert rows[0][:2] == ("Frank", "rejected") and rows[1][1] == "accepted"      # reserved base name rejected at the gate, never committed
        assert n.choose()["status"] == "already" and n.public()["name"] == "Veyra-7"


def test_critique_reject_keeps_world_clean():
    def bad(system, prompt):
        return '{"ok": false, "reason": "unsupported"}' if system.startswith("Check") else model(system, prompt)
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t, call=bad)
        assert n.choose()["status"] == "all_rejected" and n.public() == {} and n.state() is None


def test_envelope_and_verify_pin_conflict_impersonation():
    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
        a, _ = mature_obj(t1)
        a.choose()
        assert a.wrap({"text": "hi"})["frank_id"] == {"base": "Frank", "name": "Veyra-7", "fid": a.state()["fid"]}
        b, _ = mature_obj(t2, call=lambda s, p: model(s, p).replace("Veyra-7", "Orlun"))
        b.choose()
        assert b.state()["fid"] != a.state()["fid"]                                         # same data, different instance -> different fid
        assert b.verify(a.wrap({}))["status"] == "new" and b.verify(a.wrap({}))["status"] == "known"
        assert a.verify(a.wrap({}))["status"] == "self"
        fake = {"frank_id": {"base": "Frank", "name": "Veyra-7", "fid": "deadbeefdeadbeef"}}
        assert b.verify(fake)["status"] == "conflict"                                       # same name, other fid
        assert a.verify({"frank_id": {"name": "Veyra-7", "fid": "deadbeefdeadbeef"}})["status"] == "conflict"   # claims MY name
        assert a.verify({"text": "x"})["status"] == "unnamed"
        assert "salt" not in json.dumps(a.wrap({}))


def test_drift_bounded_logged_rollback():
    with tempfile.TemporaryDirectory() as t:
        n, clk = mature_obj(t)
        n.choose()
        g0 = n.seed_persona()
        assert g0["risk"] == -0.8
        ev = dict.fromkeys(N.DIMS, 1.0)
        for _ in range(400):
            clk.t += N.STEP_GAP_S + 1
            n.drift_step(ev)
        p = n.persona()
        assert all(abs(p[d] - g0[d]) <= N.CAP + 1e-9 and -1 <= p[d] <= 1 for d in N.DIMS)  # hard cap around golden
        rows = n.c.execute("select before,after from name_drift_log where kind='step' order by id").fetchall()
        assert len(rows) == 400 and all(abs(json.loads(a)[d] - json.loads(b)[d]) <= N.MAX_STEP + 1e-9 for b, a in rows for d in N.DIMS)
        mid = n.c.execute("select id from name_drift_log where kind='step' order by id limit 1 offset 9").fetchone()[0]
        assert n.rollback(mid)["status"] == "rolled_back"
        assert n.rollback()["persona"] == g0 and n.persona() == g0
        assert n.c.execute("select count(*) from name_drift_log where kind='rollback'").fetchone()[0] == 2
        assert n.state()["name"] == "Veyra-7"                                               # drift never touches the name
        clk.t += N.STEP_GAP_S + 1
        assert n.drift_step(ev)["status"] == "stepped"
        os.makedirs(os.path.join(t, "fl")); open(os.path.join(t, "fl", "DRIFT_AUS"), "w").close()
        n.flag_dir = os.path.join(t, "fl"); clk.t += 99
        assert n.drift_step(ev)["status"] == "off"


def test_drift_rate_gap_and_events_from_grf():
    with tempfile.TemporaryDirectory() as t:
        n, clk = mature_obj(t)
        n.choose()
        ev = n.events_from_grf()
        assert set(ev) == set(N.DIMS) and all(-1 <= x <= 1 for x in ev.values())
        assert n.drift_step()["status"] == "stepped" and n.drift_step()["status"] == "too_soon"


def test_tick_end_to_end_names_after_three_measures():
    with tempfile.TemporaryDirectory() as t:
        u, g = mk(t)
        clk = Clock()
        n = N.Name(os.path.join(t, "n.db"), u, g, model, now=clk)
        out = []
        for _ in range(4):
            out.append(n.tick()); clk.t += N.MIN_GAP_S + 1
        assert "choose" not in out[0] and out[2].get("choose") == "chosen" and n.public()["name"] == "Veyra-7"


if __name__ == "__main__":
    ok = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f(); ok += 1
    print("NAME_TESTS_OK %d" % ok)
