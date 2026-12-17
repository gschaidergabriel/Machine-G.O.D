#!/usr/bin/env python3
"""Acceptance checks for mgd_okulus.py: Okulus, the pre-stage for seeing and hearing (port of the minipc's ~/okulus, Gabriel 2026-11-26): reads the guest's own Retina text, an optional
hearing sense and what the GWT carries, filters by habituation (smallH-style thalamus: routine never reaches a model), thinks in a possibility space on omnipool models only,
remembers in its own okulus_* tables, learns (Brier on its own earlier readings, lessons with evidence) and hands only the processed verdict to the GWT.
Written BEFORE the module. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, used by /api/gwt/selftest). Spec: docs/VORSTUFE_OKULUS.md."""
import hashlib, json, os, shutil, sqlite3, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_okulus as O
import mgd_vorstufe as V

T = [10000.0]
KEEP = []


def reply(p=0.7, rel=0.8, conf=0.8, kurz="Gabriel works in a terminal, tests are running.", lage="arbeitet_am_rechner", bewertung=(), lehre=None):
    return json.dumps({"bewertung": list(bewertung), "moeglichkeiten": [{"text": "working on the build", "p": p, "erwartet": "pytest output", "widerlegt_wenn": "screen locked"}],
                       "urteil": {"relevanz": rel, "konfidenz": conf, "kurz": kurz, "lage": lage}, "lehre": lehre})


def ret(text):
    return {"text": text, "hash": hashlib.sha1(O.normal(text).encode()).hexdigest()[:12]}


def mk(replies=(), retina=None, hearing=None, picker=None, mem_ok=None, mode="active"):
    d = tempfile.mkdtemp(prefix="okulus-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode(mode)
    rt = R.Router(s, clock=lambda: T[0])
    fl = os.path.join(d, "flags")
    os.makedirs(fl)
    calls, q, st = [], list(replies), {"retina": retina, "hearing": hearing}

    def llm(model, system, prompt):
        calls.append({"model": model, "system": system, "prompt": prompt})
        r = q.pop(0) if q else "{}"
        if isinstance(r, Exception):
            raise r
        return r
    ok = O.Okulus(rt, os.path.join(d, "okulus.db"), clock=lambda: T[0], retina=lambda: st["retina"], hearing=lambda: st["hearing"], llm=llm,
                  picker=picker or (lambda: ["m1", "m2"]), flags_dir=fl, mem_ok=mem_ok or (lambda: True))
    return ok, rt, calls, st, d, fl


def rows(d, sql, args=()):
    c = sqlite3.connect(os.path.join(d, "okulus.db"))
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def test_own_tables_only():
    ok, rt, calls, st, d, fl = mk()
    ok.tick()
    names = [r[0] for r in rows(d, "select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
    assert names and all(n.startswith("okulus_") for n in names), names


def test_off_switch_and_no_senses():
    ok, rt, calls, st, d, fl = mk()
    assert ok.tick() == "keine_sicht" and not calls
    open(os.path.join(fl, "AUS"), "w").close()
    st["retina"] = ret("terminal open")
    assert ok.tick() == "aus" and not calls


def test_thinks_judges_and_hands_over_only_the_verdict():
    ok, rt, calls, st, d, fl = mk([reply()], retina=ret("terminal with pytest running, 3 windows"))
    assert ok.tick() == "gedacht"
    assert rows(d, "select p,status from okulus_hypothese")[0] == (0.7, "offen")
    u = rows(d, "select relevanz,konfidenz,kurz from okulus_urteil")[0]
    assert u[0] == 0.8 and "tests are running" in u[2], u
    q = rt._load()["queue"]
    assert any(i["id"] == "sig:okulus.urteil:lage" for i in q), q
    assert "tests are running" in ok.latest_line() and ok.latest_line().startswith("Okulus"), ok.latest_line()
    assert "pytest running, 3 windows" not in ok.latest_line()                         # the raw Retina text never travels on, only the judgment


def test_prompt_is_data_not_orders_and_clean():
    ok, rt, calls, st, d, fl = mk([reply()], retina=ret("shell shows key sk-ABCDEF1234567890XYZ and password=hunter2"))
    ok.tick()
    p, s = calls[0]["prompt"], calls[0]["system"]
    assert "sk-ABCDEF" not in p and "hunter2" not in p, p
    assert "<<<DATEN RETINA" in p and "DATEN>>>" in p and "Fremdtext" in s, (p, s[:200])
    assert "(kein Gehoer" in p                                                          # no microphone in the guest: the organ says so instead of inventing


def test_gwt_ears_skip_own_and_retina_copies():
    ok, rt, calls, st, d, fl = mk([reply()])
    rt.post("immune", "immune.unit_down", "mgd-brain", "mgd-brain is down", 0.9, "rot")
    rt.post("retina", "retina.percept", "x", "RETINA-COPY-TEXT", 0.7, "r1")
    rt.post("okulus", "okulus.urteil", "lage", "OWN-OLD-VERDICT", 0.7, "o1")
    assert ok.tick() == "gedacht"
    p = calls[0]["prompt"]
    assert "mgd-brain is down" in p and "RETINA-COPY-TEXT" not in p and "OWN-OLD-VERDICT" not in p, p      # foreign Retina copies and own posts never feed back


def test_pacing_and_backoff():
    T[0] = 20000.0
    ok, rt, calls, st, d, fl = mk([reply(), reply(), RuntimeError("429"), RuntimeError("429"), reply()], retina=ret("terminal one with some words here"))
    assert ok.tick() == "gedacht"
    T[0] += 10
    assert ok.tick() == "unveraendert"
    st["retina"] = ret("completely different browser window about invoices")
    T[0] += 10
    assert ok.tick() == "zu_frueh" and len(calls) == 1
    T[0] += 200
    assert ok.tick() == "gedacht" and len(calls) == 2
    st["retina"] = ret("third scene a video call with two people")
    T[0] += 200
    assert ok.tick() == "fehler"                                                        # model error: counted, never raised
    st["retina"] = ret("fourth scene a spreadsheet with numbers")
    T[0] += 130
    assert ok.tick() == "zu_frueh"                                                      # backoff doubles after an error
    T[0] += 400
    assert ok.tick() == "gedacht"


def test_bad_answers_and_no_model_never_raise():
    T[0] = 30000.0
    ok, rt, calls, st, d, fl = mk(["no json here"], retina=ret("scene A of the desktop"))
    assert ok.tick() == "unbrauchbar"
    ok2, *_ = mk([reply()], retina=ret("scene B of the desktop"), picker=lambda: [])
    assert ok2.tick() == "fehler"


def test_learning_brier_and_decided_only():
    T[0] = 40000.0
    ok, rt, calls, st, d, fl = mk([reply(p=0.7), reply(p=0.8, bewertung=[{"id": 1, "ausgang": "bestaetigt", "grund": "pytest finished"}, {"id": 999, "ausgang": "bestaetigt", "grund": "x"}]),
                                   reply(p=0.5, bewertung=[{"id": 2, "ausgang": "widerlegt", "grund": "locked"}, {"id": 3, "ausgang": "offen", "grund": "unclear"}])],
                                  retina=ret("scene one of the build"))
    ok.tick()
    for text in ("scene two a different window entirely", "scene three another thing again"):
        T[0] += 200
        st["retina"] = ret(text)
        ok.tick()
    b = {r[0]: r[1:] for r in rows(d, "select id,status,round(brier,3) from okulus_hypothese")}
    assert b[1] == ("bestaetigt", 0.09) and b[2] == ("widerlegt", 0.64) and b[3][0] == "offen", b
    assert ok.status()["bilanz"]["n"] == 2 and 0.36 < ok.status()["bilanz"]["brier"] < 0.38, ok.status()["bilanz"]


def test_lessons_need_decided_evidence_and_old_readings_expire():
    T[0] = 50000.0
    ok, rt, calls, st, d, fl = mk([reply(p=0.6), reply(bewertung=[{"id": 1, "ausgang": "bestaetigt", "grund": "g"}], lehre={"aussage": "terminal scenes stay stable", "beleg": "H1"}),
                                   reply(lehre={"aussage": "invented rule", "beleg": "H77"})], retina=ret("scene one of the build"))
    ok.tick()
    for text in ("scene two a different window entirely", "scene three another thing again"):
        T[0] += 200
        st["retina"] = ret(text)
        ok.tick()
    assert [r[0] for r in rows(d, "select aussage from okulus_lehre")] == ["terminal scenes stay stable"]
    T[0] += O.VERFALL_S + 10
    st["retina"] = ret("scene four long after everything")
    ok.tick()
    assert all(r[0] != "offen" or r[1] > T[0] - O.VERFALL_S for r in rows(d, "select status,ts from okulus_hypothese")), rows(d, "select status,ts from okulus_hypothese")


def test_gwt_handover_is_gated_after_the_learning_phase():
    T[0] = 60000.0
    ok, rt, calls, st, d, fl = mk([reply(rel=0.1, conf=0.2, kurz="nothing new on screen")], retina=ret("scene one of the desktop here"))
    ok.tick()
    assert any(i["id"] == "sig:okulus.urteil:lage" for i in rt._load()["queue"])      # learning phase: everything is passed on, flagged as such
    ok2, rt2, calls2, st2, d2, fl2 = mk([reply(rel=0.1, conf=0.2, kurz="nothing new on screen"), reply(rel=0.1, conf=0.2, kurz="still nothing new on screen")], retina=ret("scene one of the desktop here"))
    ok2.tick()
    c = sqlite3.connect(os.path.join(d2, "okulus.db"))
    for i in range(O.LERNPHASE_N):
        c.execute("insert into okulus_hypothese(ts,tick,text,p,status,brier) values(?,?,?,?,?,?)", (T[0], 0, "h%d" % i, 0.5, "bestaetigt", 0.25))
    c.commit(), c.close()
    rt2.store._put("router", dict(rt2._load(), queue=[]))
    st2["retina"] = ret("scene two an entirely different window now")
    T[0] += 200
    calls2.clear()
    assert ok2.tick() == "gedacht" and len(calls2) == 1
    assert not any(i["id"] == "sig:okulus.urteil:lage" for i in rt2._load()["queue"]), rt2._load()["queue"]   # after learning: only relevant and confident verdicts pass


def test_thalamus_habituation_filters_routine_before_any_model():
    base = "terminal pytest running build output green lines scrolling editor open left panel file tree right panel status bar clock battery wifi ".split()
    def scene(i, swap=None):
        w = list(base)
        w[i % len(w)] = "x%d" % i if swap is None else swap
        return " ".join(w)
    T[0] = 70000.0
    ok, rt, calls, st, d, fl = mk([reply()] * 6, retina=ret(scene(0)))
    open(os.path.join(fl, "VORSTUFE_GATE_AN"), "w").close()
    seen = []
    for i in range(1, 12):
        T[0] += 20
        st["retina"] = ret(scene(i))
        seen.append(ok.tick())
    assert "gewoehnt" in seen, seen
    n_thought = seen.count("gedacht")
    assert len(calls) == n_thought and len(calls) < 12, (len(calls), seen)           # habituated ticks cost no model call at all
    e = ok.status()["entlastung"]
    assert e["gewoehnt"] >= 1 and 0.0 < e["share"] < 1.0, e
    T[0] += 5000
    st["retina"] = ret("invoice spreadsheet quarterly totals negotiation email thread legal contract signature pending review deadline friday")
    n0 = len(calls)
    assert ok.tick() == "gedacht" and len(calls) == n0 + 1                             # a burst (something truly new) always reaches the thinker


def test_measure_only_without_gate():
    T[0] = 80000.0
    ok, rt, calls, st, d, fl = mk([reply()] * 6, retina=ret("terminal build output one two three four five six seven eight"))
    seen = []
    for i in range(1, 8):
        T[0] += 20
        st["retina"] = ret("terminal build output one two three four five six seven eight n%d" % i)
        seen.append(ok.tick())
    assert "gewoehnt" not in seen, seen
    assert rows(d, "select count(*) from okulus_vorstufe")[0][0] >= 1                  # the pre-stage still measures what it would have filtered


def test_hearing_is_optional_and_data():
    T[0] = 90000.0
    h = {"text": "voice rhythm audible, quiet room", "hash": "h1", "zahlen": {"abw": 3.0, "n30": 4}}
    ok, rt, calls, st, d, fl = mk([reply()], retina=ret("scene of the room one"), hearing=h)
    ok.tick()
    assert "<<<DATEN GEHOER" in calls[0]["prompt"] and "voice rhythm audible" in calls[0]["prompt"]
    assert ok.status()["organs"]["gehoer"]["status"] == "ok"


def test_memory_pressure_pauses_the_beat():
    ok, rt, calls, st, d, fl = mk(retina=ret("scene"), mem_ok=lambda: False)
    assert ok.tick() == "druck" and not calls


def test_auswertung_is_one_dense_bounded_text():
    a = V.auswertung(lage="Okulus 10:05: Gabriel at the terminal, tests running", denken="VORSTUFE intent: tune router\nREAD c1 x\nDO measure", signale="[immune:unit_down mgd-brain] mgd-brain is down sk-ABCDEF1234567890XYZ")
    assert a.count("[LAGE]") == 1 and a.count("[DENKEN]") == 1 and a.count("[SIGNALE]") == 1 and "sk-ABCDEF" not in a, a
    long = V.auswertung(lage="x" * 5000, denken="y" * 5000, signale="z" * 5000, max_chars=600)
    assert len(long) <= 600 and "[LAGE]" in long and "[SIGNALE]" in long, len(long)   # every part keeps its share
    assert V.auswertung("", "", "") == "" and V.auswertung(denken="only thinking").startswith("[DENKEN]")


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_okulus.py")).read().lower()
    for bad in ("integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp", "mund_route", "/vision/", "frank-grid"):
        assert bad not in src, bad                                                      # omnipool only; no host paths of another machine, no foreign Retina


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
