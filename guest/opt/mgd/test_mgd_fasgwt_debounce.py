#!/usr/bin/env python3
"""Acceptance checks for FAS2: mgd_fasgwt_debounce (input debounce) and the extended adapter (mg72_gwt_vergleich2, debounce before FAS, GRID frames into FAS).
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import json, os, sqlite3, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_fasgwt as F
import mgd_fasgwt_adapter as A
import mgd_fasgwt_debounce as D

T = [5000.0]


def mk(d, **kw):
    s = G.Store(os.path.join(d, "t.db"))
    s.set_mode("active")
    r = R.Router(s, clock=lambda: T[0])
    f = F.FasGwt(os.path.join(d, "fas"), clock=lambda: T[0])
    return s, r, f, A.Duo(r, f, os.path.join(d, "t.db"), clock=lambda: T[0], **kw)


def test_content_hash_ignores_numbers_case_and_blanks_but_not_words():
    assert D.content_hash("Load 3.1  high") == D.content_hash("load 47 HIGH")
    assert D.content_hash("load high") != D.content_hash("load low")
    assert D.content_hash("x", value="rot") == D.content_hash("y", value="rot") != D.content_hash("x", value="gruen")


def test_rules_in_order():
    d = D.Debounce(sig_min=0.3, window=900, gap=900, sev_jump=0.2)
    k = dict(kind="cdaemon.reflection", key="reflection", sig=0.456, concept="memory", sev=0.6)
    assert d.decide(text="a 1", t=0, **k)[:2] == (True, "first")
    assert d.decide(text="a 2", t=100, **k)[:2] == (False, "dedup_hash")           # same content after normalisation
    assert d.decide(text="b", t=200, **k)[:2] == (False, "throttle")               # other content, same kind, gap not over
    assert d.decide(text="b", t=1000, **k)[:2] == (True, "elapsed")
    assert d.decide(text="c", t=1001, **dict(k, concept="failure"))[:2] == (True, "state_change")   # concept change is news
    assert d.decide(text="c", t=1002, **dict(k, sev=0.95, concept="failure"))[:2] == (True, "state_change")   # severity jump
    assert d.decide(text="z", t=1003, **dict(k, sig=0.1, concept="failure"))[:2] == (False, "below_sig")
    assert d.decide(kind="epq.mood", key="mood", text="m", sig=0.2, concept="uncertain", sev=0.5, t=1)[:2] == (False, "below_sig")
    v = d.decide(kind="kanal.ausfall", key="phone", text="down", sig=0.1, concept="failure", sev=0.6, t=2)
    assert v[:2] == (True, "first")                                                 # veto kinds are never dropped on sig for their first sight / change
    assert d.counts["dedup_hash"] == 1 and d.counts["throttle"] == 1


def test_flood_of_changing_text_is_cut_to_the_throttle_rate():
    d = D.Debounce(gap=300, window=900)
    fed = sum(d.decide("cdaemon.reflection", "reflection", "wort " + "".join(chr(97 + (i // 26 ** k) % 26) for k in range(3)), None, 0.6, 0.456, "memory", 60.0 * i)[0] for i in range(100))   # one post per minute for 100 min, all different words
    assert 10 <= fed <= 22, fed                                                        # ~ one per 5 min (the first + one per gap), not 100


def test_state_is_bounded_and_params_parse():
    d = D.Debounce()
    for i in range(1000):
        d.decide("kanal.zustand", "k%d" % i, "x", None, 0.5, 0.9, "context", float(i))
    assert len(d.last) <= D.MAX_KEYS
    p = D.Debounce.from_env("sig_min=0.5, gap=60,bogus=1,window=abc").p
    assert p["sig_min"] == 0.5 and p["gap"] == 60.0 and p["window"] == D.DEFAULTS["window"] and "bogus" not in p


def test_default_duo_is_unchanged_debounce_and_grid_off():
    with tempfile.TemporaryDirectory() as d:
        os.environ.pop("MGD_FASGWT_DEBOUNCE", None); os.environ.pop("MGD_FASGWT_GRID", None)
        s, r, f, duo = mk(d)
        assert duo.deb is None and duo.grid is False and duo.param_hash == "off"


def test_vergleich2_rows_carry_sev_sig_kind_source_hash_and_old_table_still_written():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, debounce=D.Debounce(gap=900, window=900))
        kw = dict(system="cdaemon", kind="cdaemon.reflection", severity=0.6)
        for i, tx in enumerate(["erste Idee 1", "andere Sache", "dritte Sache"]):
            T[0] += 70
            duo.post(key="reflection", text=tx, **kw)
        c = sqlite3.connect(os.path.join(d, "t.db"))
        rows = c.execute("select art,system,kind,key,source,signal_id,sev,sig,vhash,konzept,entscheidung,grund,param_hash from mg72_gwt_vergleich2 where art='post' order by id").fetchall()
        assert [x[10] for x in rows] == ["fed", "dropped", "dropped"], rows
        assert rows[0][1:9] == ("cdaemon", "cdaemon.reflection", "reflection", "cdaemon", "sig:cdaemon.reflection:reflection", 0.6, 0.456, rows[0][8]) and len(rows[0][8]) == 12
        assert rows[1][11] == "throttle" and rows[0][12] == duo.param_hash != "off"
        old = c.execute("select count(*) from mg72_gwt_vergleich where art='post'").fetchone()[0]
        assert old == 1                                                     # the old table lists what FAS actually got
        assert f.status()["counts"]["observed"] == 1                         # FAS saw 1 of 3 accepted posts
        assert duo.status()["debounce"]["counts"]["throttle"] == 2


def test_alarm_state_change_passes_the_debounce_and_ignites():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, debounce=D.Debounce())
        T[0] += 60
        duo.post("immune", "immune.unit_down", "mgd-gui", "mgd-gui is up", 0.0, "gruen")
        T[0] += 60
        duo.post("immune", "immune.unit_down", "mgd-gui", "mgd-gui is down", 0.9, "rot")
        T[0] += 10
        duo.tick()
        c = sqlite3.connect(os.path.join(d, "t.db"))
        assert c.execute("select count(*) from mg72_gwt_vergleich2 where art='post' and entscheidung='fed'").fetchone()[0] >= 1
        assert c.execute("select count(*) from mg72_gwt_vergleich2 where art='fas_broadcast' and konzept='failure'").fetchone()[0] == 1


def _grid_db(path, rows):
    c = sqlite3.connect(path)
    c.execute("create table if not exists f3_grid_v2_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, signals TEXT)")
    c.executemany("insert into f3_grid_v2_log(ts,session,legacy_winner,v2_winner,abstain,max_score,thresh,signals) values(?,?,?,?,?,?,?,?)", rows)
    c.commit(); c.close()


def test_grid_frames_reach_fas_abstain_frames_do_not_and_there_is_no_backlog():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, grid=True)
        db = os.path.join(d, "t.db")
        _grid_db(db, [(1.0, "s", "", "G1", 0, 5.0, 4.0, "{}")])                      # old backlog: must NOT be fed
        T[0] += 10; duo.tick()
        assert f.status()["counts"]["observed"] == 0
        _grid_db(db, [(2.0, "s", "", "", 1, 1.0, 4.0, "{}"), (3.0, "s", "", "G6", 0, 9.0, 4.0, "{}"), (4.0, "s", "", "G5", 0, 12.0, 4.0, "{}")])
        T[0] += 10; duo.tick()
        c = sqlite3.connect(db)
        g = c.execute("select entscheidung, konzept, sig from mg72_gwt_vergleich2 where art='grid' order by id").fetchall()
        assert [x[0] for x in g] == ["grid_quiet", "grid_fed", "grid_fed"] and g[1][1] == "test" and g[2][1] == "conflict" and abs(g[2][2] - 1.0) < 1e-9, g
        assert f.status()["counts"]["observed"] == 2
        T[0] += 1; duo.tick()                                                         # no new rows: nothing again
        assert f.status()["counts"]["observed"] == 2


def test_grid_poll_never_raises_without_the_table_and_ignores_foreign_table_names():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, grid=True, grid_tables=["f3_grid_v2_log", "unified_secrets"])
        T[0] += 10; duo.tick(); T[0] += 10; duo.tick()
        assert duo.grid_cursor == {} or "unified_secrets" not in duo.grid_cursor


def test_existing_tables_untouched_by_fas2():
    with tempfile.TemporaryDirectory() as d:
        s, r, f, duo = mk(d, debounce=D.Debounce(), grid=True)
        c = sqlite3.connect(os.path.join(d, "t.db"))
        before = {x[0]: x[1] for x in c.execute("select name, sql from sqlite_master where name not like 'mg72_%' and name not like 'sqlite_%'")}
        duo.post("immune", "immune.unit_down", "x", "x down", 0.9, "rot"); T[0] += 10; duo.tick()
        after = {x[0]: x[1] for x in c.execute("select name, sql from sqlite_master where name not like 'mg72_%' and name not like 'sqlite_%'")}
        assert before == after


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
