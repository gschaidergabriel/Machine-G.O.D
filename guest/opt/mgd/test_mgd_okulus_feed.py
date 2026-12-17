#!/usr/bin/env python3
"""Checks for the input side of Okulus (Feed-Format, docs/umzug/vorstufen.md): lines pushed into the guest's own Retina by approved devices become the Sehen text and the Hoeren state of
Okulus; raw text never goes to the router; a stale scene is not handed on. Real Retina, real router, stub model. pytest or standalone (JSON)."""
import json, os, shutil, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_okulus as O
import mgd_retina as RT
import mgd_collectors as C

KEEP = []
T = [50000.0]


def reply(**kw):
    d = {"bewertung": [], "moeglichkeiten": [{"text": "someone at the gate", "p": 0.6, "erwartet": "motion", "widerlegt_wenn": "empty"}],
         "urteil": {"relevanz": 0.8, "konfidenz": 0.8, "kurz": "A person stands at the gate while a knock is audible.", "lage": "anwesend_ruhig"},
         "lehre": None, "zusammenschau": {"verhaeltnis": "bestaetigt", "text": "Camera sees a person, microphone hears a knock.", "folgerung": "Someone arrived."}}
    d.update(kw)
    return json.dumps(d)


def mk(replies=()):
    d = tempfile.mkdtemp(prefix="okufeed-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    rt = R.Router(s, clock=lambda: T[0])
    ret = RT.Retina(os.path.join(d, "retina"))
    sid, tok = ret.register("host-sehen", "push", {"modality": "video"})
    hid, htok = ret.register("host-hoeren", "push", {"modality": "audio"})
    ret.approve(sid), ret.approve(hid)
    q, calls = list(replies), []

    def llm(model, system, prompt):
        calls.append({"system": system, "prompt": prompt})
        return q.pop(0) if q else "{}"
    eyes = O.own_retina(ret, clock=lambda: time.time())
    fl = os.path.join(d, "flags")
    os.makedirs(fl)
    ok = O.Okulus(rt, os.path.join(d, "okulus.db"), clock=lambda: time.time(), retina=eyes, llm=llm, picker=lambda: ["m1"], flags_dir=fl, mem_ok=lambda: True)
    return ok, rt, ret, eyes, calls, (sid, tok), (hid, htok), d


def test_pushed_lines_become_the_sehen_text_per_source():
    ok, rt, ret, eyes, calls, (sid, tok), _h, d = mk()
    ret.push(sid, tok, "S|schirm1|Terminal, dunkel; Themen: build\nS|schirm2|Web, hell\nK|tor|Person nah, 4 s, Konfidenz 0.8, 2 Fahrzeuge\nZ|foto-lerner|87 Fotos, 15 unklar")
    r = eyes()
    assert "schirm1: Terminal" in r["text"] and "Kamera tor: Person nah" in r["text"] and "[foto-lerner] 87 Fotos" in r["text"], r
    assert r["kamera"].startswith("Kamera tor") and "schirm" not in r["kamera"], r
    ret.push(sid, tok, "S|schirm1|Terminal, hell; Themen: deploy")                         # the newest line per source wins
    r2 = eyes()
    assert "Themen: deploy" in r2["text"] and "Themen: build" not in r2["text"] and r2["hash"] != r["hash"], r2


def test_unprefixed_lines_count_as_sehen_of_the_device_and_secrets_never_pass():
    ok, rt, ret, eyes, calls, (sid, tok), _h, d = mk()
    ret.push(sid, tok, "plain old line with password=hunter2 and sk-ABCDEF1234567890ABCDEFGH")
    r = eyes()
    assert "host-sehen: plain old line" in r["text"] and "hunter2" not in r["text"] and "ABCDEF1234567890" not in r["text"], r


def test_an_unapproved_or_wrong_device_delivers_nothing():
    ok, rt, ret, eyes, calls, (sid, tok), _h, d = mk()
    nid, ntok = ret.register("new-cam", "push", {"modality": "video"})                    # not approved: Andreas' gate
    try:
        ret.push(nid, ntok, "K|x|should never arrive")
        assert False
    except PermissionError:
        pass
    assert eyes() is None
    ret.revoke(sid)
    ret.push  # revoked device cannot push either
    try:
        ret.push(sid, tok, "S|a|b")
        assert False
    except PermissionError:
        pass


def test_ttl_the_latest_line_per_source_inside_its_time_to_live():
    lines = [{"age_s": 10, "name": "x", "line": "S|schirm1|new"}, {"age_s": 400, "name": "x", "line": "S|schirm1|old"}, {"age_s": 500, "name": "x", "line": "S|schirm2|too old for S (300 s)"},
             {"age_s": 500, "name": "x", "line": "K|tor|still fine for K (600 s)"}, {"age_s": 100, "name": "x", "line": "H|k1|abw=2"}]
    st = O.feed_state(lines)
    assert st["S"] == {"schirm1": "new"} and st["K"] == {"tor": "still fine for K (600 s)"} and "k1" not in st["H"], st    # H lives 90 s


def test_hearing_folds_several_microphones_numbers_and_labels_only():
    now = 1_800_000_000.0
    st = O.feed_state([{"age_s": 5, "name": "h", "line": "H|kamera-13|db=-65.0;abw=0.2;n30=0;aktiv=;lernt=0;tz=tag"},
                       {"age_s": 5, "name": "h", "line": "H|kamera-54|db=-40.5;abw=4.5;n30=1;aktiv=knall,stimmen;lernt=1;tz=tag;ev=knall@%d,schrei@%d" % (now - 60, now - 4000)}])
    g = O.gehoer_text(st, now)
    assert g["zahlen"]["abw"] == 4.5 and g["zahlen"]["n30"] == 1 and g["aktiv"] == ["knall", "stimmen"], g       # worst deviation, events only inside 30 min (the one 4000 s ago is out)
    assert "Mikrofone (2)" in g["text"] and "Knall/Impuls" in g["text"] and "kein Ton" in g["text"] and "Profil lernt noch" in g["text"], g["text"]
    assert O.gehoer_text(O.feed_state([]), now) is None
    assert O.gehoer_text({"H": {"k": {"db": "-40"}}}, now) is None                                         # abw is mandatory: without it there is no hearing state


def test_okulus_thinks_over_sight_and_hearing_with_no_extra_wiring_and_hands_on_the_verdict_only():
    ok, rt, ret, eyes, calls, (sid, tok), (hid, htok), d = mk([reply()])
    ret.push(sid, tok, "K|tor|Person nah, 4 s")
    ret.push(hid, htok, "H|kamera-54|db=-40.5;abw=4.5;n30=1;aktiv=knall;lernt=0;tz=tag;ev=knall@%d" % int(time.time() - 30))
    assert ok.hearing is not None                                                                         # taken from the Retina reader
    assert ok.tick() == "gedacht", calls
    p = calls[0]["prompt"]
    assert "Kamera tor: Person nah" in p and "<<<DATEN GEHOER" in p and "Mikrofone (1)" in p, p
    assert "zusammenschau" in calls[0]["system"]
    line = ok.latest_line()
    assert line.startswith("Okulus") and "Zusammenschau Sehen+Hoeren [bestaetigt]" in line and "Someone arrived" in line, line
    q = rt._load()["queue"]
    assert [i["kind"] for i in q] == ["okulus.urteil"], q                                                  # the router carries the verdict, never the raw feed
    assert "Person nah" not in json.dumps(q) and "Person nah" not in line
    assert O.sqlite3.connect(os.path.join(d, "okulus.db")).execute("select zusammenschau from okulus_urteil").fetchone()[0].count("bestaetigt") == 1


def test_collectors_do_not_pass_the_raw_retina_text_to_the_router():
    ok, rt, ret, eyes, calls, (sid, tok), _h, d = mk()
    ret.push(sid, tok, "S|schirm1|private looking window title and text")
    res = C.collect(rt, epq=lambda: {"ok": False}, retina=eyes)
    assert res["retina"].startswith("skip: gated by Okulus"), res
    assert not [i for i in rt._load()["queue"] if i["kind"] == "retina.percept"]
    plain = C.collect(rt, epq=lambda: {"ok": False}, retina=lambda: {"text": "x y z", "hash": "h"})        # a plain reader (no Okulus gate) still posts as before
    assert plain["retina"] == "posted", plain


def test_a_stale_scene_is_not_handed_on():
    ok, rt, ret, eyes, calls, (sid, tok), _h, d = mk([reply()])
    ret.push(sid, tok, "S|schirm1|a scene")
    assert ok.tick() == "gedacht" and ok.latest_line()
    assert ok.latest_line(max_age_s=-1) == ""                                                              # older than the limit: nothing
    assert ok.latest_line() != ""


def test_an_older_db_without_the_zusammenschau_column_is_migrated():
    d = tempfile.mkdtemp(prefix="okufeed-")
    KEEP.append(d)
    c = O.sqlite3.connect(os.path.join(d, "okulus.db"))
    c.executescript("CREATE TABLE okulus_urteil(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tick INTEGER, relevanz REAL, konfidenz REAL, kurz TEXT, warum TEXT, modell TEXT, ms INTEGER);")
    c.commit(), c.close()
    s = G.Store(os.path.join(d, "u.db"))
    ok = O.Okulus(R.Router(s), os.path.join(d, "okulus.db"), flags_dir=d)
    ok._init()
    cols = [r[1] for r in O.sqlite3.connect(os.path.join(d, "okulus.db")).execute("pragma table_info(okulus_urteil)")]
    assert "zusammenschau" in cols, cols


def test_parse_keeps_a_valid_zusammenschau_and_drops_a_broken_one():
    a = O.parse(reply(), set())
    assert a["zusammenschau"]["verhaeltnis"] == "bestaetigt" and O.zusammenschau_zeile(a["zusammenschau"]).startswith("Zusammenschau Sehen+Hoeren [bestaetigt]")
    b = O.parse(reply(zusammenschau={"verhaeltnis": "weird", "text": "x"}), set())
    assert b["zusammenschau"]["verhaeltnis"] == "unklar" and O.zusammenschau_zeile(b["zusammenschau"]) == ""   # 'unklar' is no news
    assert "zusammenschau" not in O.parse(reply(zusammenschau="nonsense"), set())


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
