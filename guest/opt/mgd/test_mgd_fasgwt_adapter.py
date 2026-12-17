#!/usr/bin/env python3
"""Acceptance checks for mgd_fasgwt_adapter.py: both GWTs get the same signals, the comparison log is written, the old GWT's behaviour is unchanged, the FAS side cannot break it.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import json, os, sqlite3, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_fasgwt as F
import mgd_fasgwt_adapter as A

T = [1000.0]


def mk(d, record=True):
    s = G.Store(os.path.join(d, "t.db"))
    s.set_mode("active")
    r = R.Router(s, clock=lambda: T[0])
    f = F.FasGwt(os.path.join(d, "fas"), clock=lambda: T[0])
    return s, r, f, A.Duo(r, f, os.path.join(d, "t.db"), clock=lambda: T[0], record=record)


def sig(**kw):
    return dict(dict(system="immune", kind="immune.unit_down", key="mgd-gui", text="mgd-gui is down", severity=0.9, value="rot"), **kw)


def schema(db):
    c = sqlite3.connect(db)
    try:
        return {r[0]: r[1] for r in c.execute("select name, sql from sqlite_master where name not like 'mg72_%' and name not like 'sqlite_%'")}
    finally:
        c.close()


def test_both_get_the_same_accepted_signals_and_the_router_result_is_unchanged():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        with tempfile.TemporaryDirectory() as d2:
            s2 = G.Store(os.path.join(d2, "t.db")); s2.set_mode("active"); r2 = R.Router(s2, clock=lambda: T[0])
            for kw in (sig(), sig(), sig(kind="nope"), sig(system="epq"), sig(key="b", value="gruen", severity=0.0), sig(key="b", value="rot", severity=0.9)):
                T[0] += 30
                a, b = duo.post(**kw), r2.post(**kw)
                assert a == b, (a, b)
        st = f.status()["counts"]
        accepted = sum(1 for x in r.why(100) if x["consumer"] == "claude" or True)
        assert st["observed"] == 2 and st["signals"] == 2, st      # 1st post accepted, 2nd unchanged, 3rd/4th rejected, 5th baseline, 6th accepted
        assert A.alt_top({"selected": [{"id": "x"}]}) == "x" and A.alt_top({}) == ""


def test_cycle_logs_a_pair_and_leaves_the_old_output_alone():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        duo.post(**sig())
        T[0] += 6
        out = duo.cycle("was ist los", [])
        ref = {"mode", "injected", "line", "selected", "excluded", "scored", "interrupts", "dropped"}
        assert set(out) == ref and out["injected"] and "mgd-gui" in out["line"]
        c = sqlite3.connect(os.path.join(d, "t.db"))
        rows = c.execute("select art, signal_id, alt_gewinner, fas_konzept, latenz_alt_us, latenz_fas_us, modus from mg72_gwt_vergleich order by id").fetchall()
        arts = [x[0] for x in rows]
        assert "post" in arts and "cycle" in arts, rows
        cyc = [x for x in rows if x[0] == "cycle"][0]
        assert cyc[2] == "sig:immune.unit_down:mgd-gui" and cyc[6] == "shadow" and cyc[4] is not None and cyc[5] is not None, cyc


def test_fas_broadcast_row_has_delay_and_concept():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        duo.post(**sig())
        T[0] += 6
        duo.cycle("x", [])
        c = sqlite3.connect(os.path.join(d, "t.db"))
        rows = c.execute("select fas_konzept, fas_verzoegerung_s, fas_score from mg72_gwt_vergleich where art='fas_broadcast'").fetchall()
        assert rows and rows[0][0] == "failure" and 0 < rows[0][1] < 5 and rows[0][2] > 0, rows


def test_existing_tables_untouched():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, record=False)
        s._put("probe", {"a": 1})
        c = sqlite3.connect(os.path.join(d, "t.db")); c.execute("create table zz_alt(a)"); c.commit(); c.close()
        before = schema(os.path.join(d, "t.db"))
        A.ensure_tables(os.path.join(d, "t.db"))
        duo2 = A.Duo(r, f, os.path.join(d, "t.db"), clock=lambda: T[0])
        duo2.post(**sig()); T[0] += 6; duo2.cycle("x", [])
        assert schema(os.path.join(d, "t.db")) == before
        c = sqlite3.connect(os.path.join(d, "t.db"))
        names = {x[0] for x in c.execute("select name from sqlite_master where type='table'")}
        assert {"mg72_gwt_vergleich", "mg72_fasgwt_log", "mgd_gwt_kv", "zz_alt"} <= names


def test_fas_failure_cannot_break_or_change_the_old_gwt():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        def boom(*a, **k):
            raise RuntimeError("fas down")
        f.signal = boom
        f.cycle = boom
        res = duo.post(**sig())
        assert res["accepted"]
        out = duo.cycle("x", [])
        assert out["selected"] or out["interrupts"]
        assert duo.errors >= 1


def test_db_failure_is_swallowed():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        duo.db_path = os.path.join(d, "no", "such", "dir", "x.db")
        assert duo.post(**sig())["accepted"] and duo.errors >= 1


def test_install_feeds_both_for_every_producer_and_undo_restores():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        orig_post = r.post
        duo.install()
        assert r.post != orig_post
        res = r.post(**sig())                 # a producer (immune, okulus, amygdala ...) only knows router.post
        assert res["accepted"] and f.status()["counts"]["observed"] == 1
        T[0] += 6
        out = r.cycle("x", [])
        assert out["injected"] and A.summary(os.path.join(d, "t.db"))["rows"].get("cycle") == 1
        duo.undo()
        assert r.post == orig_post


def test_summary_numbers():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d)
        duo.install()
        for i in range(4):
            T[0] += 30
            r.post(**sig(key="k%d" % i, severity=0.9))
            T[0] += 6
            r.cycle("x", [])
        sm = A.summary(os.path.join(d, "t.db"))
        assert sm["rows"]["post"] == 4 and sm["rows"]["cycle"] == 4 and sm["post_alt_us"]["n"] == 4 and sm["cycle_fas_us"]["p50"] is not None, sm
        assert sm["agreement"]["both_decided"] >= 1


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
