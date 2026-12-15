#!/usr/bin/env python3
"""Checks for the added parts of the thinking pre-stage: EntityOS contested readings (mgd_vorstufe_sinne), the guest's own organs as ORGANS/STATE, lessons ranked by relevance, the model's review of a failed
package, the richer Needle, the one-sidedness flag, and the ONE evaluation text (water-filling shares, nothing said twice). Stub model, no network. pytest or standalone (JSON)."""
import json, os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_vorstufe as V
import mgd_vorstufe_sinne as SN
from test_mgd_vorstufe import env, mk, CANDS


def test_hyperposition_finds_a_subject_with_different_readings_and_ignores_noise():
    c = [{"id": "c1", "text": "the omnipool listens on port 8799 (router-calibration)"}, {"id": "c2", "text": "the omnipool listens on port 8800 (router-calibration)"},
         {"id": "c3", "text": "delivered finished completed 1234567890abcdef status"}, {"id": "c4", "text": "unrelated sentence about nothing"}]
    h = SN.hyperposition(c)
    assert h and h[0]["readings"] == ["c1", "c2"] and h[0]["uncertainty"] == 0.5, h
    assert all(x["subject"] not in SN.GENERIC for x in h)
    assert SN.hyperposition([{"id": "a", "text": "same text router-calibration"}, {"id": "b", "text": "same text router-calibration"}]) == []     # identical values are no contest
    assert SN.hyperposition(None) == []                                                                                                     # never raises


def test_contested_readings_reach_the_model_and_the_block():
    cands = [{"id": "c1", "text": "the omnipool listens on port 8799 (router-calibration)"}, {"id": "c2", "text": "the omnipool listens on port 8800 (router-calibration)"}]
    v, calls = mk([env()])
    r = v.run("which port", cands)
    p = json.loads(calls[0]["prompt"])
    assert p["ENTITYOS"]["hyperposition"][0]["readings"] == ["c1", "c2"], p.keys()
    assert "ENTITYOS contested" in r["block"] and "none is chosen" in r["block"], r["block"]
    assert "ENTITYOS" in calls[0]["system"]


def test_organs_and_state_default_to_the_guests_own_and_a_failing_source_never_stops_the_pre_stage():
    v, calls = mk([env()])
    v.organs_fn = lambda: ("okulus: sehen=ok; immune/unit_down: mgd-brain down", "gwt mode=active")
    v.run("t", CANDS)
    p = json.loads(calls[0]["prompt"])
    assert "mgd-brain down" in p["ORGANS"] and p["STATE"] == "gwt mode=active", p
    v2, calls2 = mk([env()])
    v2.organs_fn = lambda: 1 / 0
    assert v2.run("t", CANDS)["ok"]
    v3, calls3 = mk([env()])
    v3.run("t", CANDS, organs="given by the caller", state="s")                                              # the caller's senses win, the default is not asked
    assert json.loads(calls3[0]["prompt"])["ORGANS"] == "given by the caller"
    assert SN.default_organs(guest=False) == ("", "")                                                         # outside the guest: nothing is read


def test_default_organs_reads_the_local_gui_in_the_guest():
    import http.server, threading
    pages = {"/api/gwt/okulus": {"organs": {"sehen": {"status": "ok"}, "neu_organ": {"status": "neu"}}, "gate_on": True, "entlastung": {"gesehen": 10, "gedacht": 3, "gewoehnt": 7}},
             "/api/gwt/inbox": {"items": [{"system": "immune", "kind": "immune.unit_down", "text": "mgd-brain is down"}]}, "/api/gwt/status": {"mode": "active"}}

    class Hd(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            b = json.dumps(pages.get(self.path.split("?")[0], {})).encode()
            self.send_response(200), self.send_header("Content-Length", str(len(b))), self.end_headers(), self.wfile.write(b)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        o, s = SN.default_organs(base="http://127.0.0.1:%d" % srv.server_address[1], guest=True)
    finally:
        srv.shutdown()
    assert "sehen=ok" in o and "neu_organ" not in o and "immune/unit_down: mgd-brain is down" in o, o
    assert "okulus gate=on" in s and "gwt mode=active" in s, s
    assert SN.default_organs(base="http://127.0.0.1:1", guest=True) == ("", "")                                # GUI not answering: empty, no exception


def test_lessons_are_ranked_by_relevance_plus_the_newest():
    v, calls = mk([env()], lessons=["router calibration needs the omnipool row", "weather has nothing to do with it", "banana", "apple", "pear", "plum"])
    v.run("tune the router calibration", CANDS)
    learned = json.loads(calls[0]["prompt"])["LEARNED"]
    assert "router calibration needs the omnipool row" in learned and "plum" in learned and len(learned) <= 6, learned


def test_a_failed_package_is_reviewed_by_the_model_once_and_its_rule_becomes_the_lesson():
    store = []
    v, calls = mk([env(), json.dumps({"broadcast_ids": [], "mistake": "chose c9 too early", "rule": "read the omnipool row before choosing", "applies_to": "router"})], lessons=store)
    v.run("tune", CANDS)
    v.feedback("fail", "the thinker had to ask again")
    assert store == ["read the omnipool row before choosing"], store
    assert len(calls) == 2 and "reviewing one of YOUR OWN" in calls[1]["system"]
    v.feedback("fail", "second failure of the same package")                                                  # reviewed once per package: the detail itself is the lesson now
    assert store[-1] == "second failure of the same package" and len(calls) == 2, (store, len(calls))


def test_needle_is_a_route_hint_not_a_permission():
    n = V.needle("please remember what we recorded damals about the router", 5, "organs")
    assert n["recall"] and n["route"] == "memory_first" and 0.0 < n["score"] <= 1.0 and n["organs_present"] is True, n
    assert V.needle("delete the backups")["route"] == "effect_aware" and V.needle("what is up")["route"] == "deep_local"


def test_one_sided_and_invented_ids_are_flagged_mechanically():
    v, _ = mk([env(counter_hypotheses=[], broadcast_ids=["c1", "ghost"])])
    r = v.run("tune", CANDS)
    assert r["env"]["one_sided"] is True and r["env"]["invented_ids"] == ["ghost"], r["env"]
    assert "one-sided" in r["block"]


def test_auswertung_gives_unused_room_to_the_long_part_and_says_nothing_twice():
    a = V.auswertung(lage="short lage", denken="read these words please " * 40, signale="a b c", max_chars=1200)
    assert "[LAGE] short lage" in a and len(a) <= 1200 and a.count("words") > 30, (len(a), a[:80])      # the pre-stage block is no longer cut to a third
    b = V.auswertung(lage="Okulus 10:05: person at the gate", signale="GWT: [okulus:urteil lage] Okulus 10:05: person at the gate | [immune:unit_down mgd-brain] mgd-brain is down")
    assert b.count("person at the gate") == 1 and "mgd-brain is down" in b, b                           # the router's copy of Okulus' verdict is dropped, the immune alarm stays
    c = V.auswertung(signale="GWT: [okulus:urteil lage] only the verdict")
    assert "only the verdict" in c                                                                       # without LAGE/DENKEN the router line is all there is
    d = V.auswertung(lage="x " * 2500, denken="y " * 2500, signale="[immune:u] z " * 400, max_chars=600)
    assert len(d) <= 600 and all(t in d for t in ("[LAGE]", "[DENKEN]", "[SIGNALE]")), d[:100]


def test_stale_okulus_line_is_gone_from_the_evaluation():
    import tempfile
    import mgd_gwt as G, mgd_gwt_router as R, mgd_okulus as O
    t = [1000.0]
    with tempfile.TemporaryDirectory() as d:
        ok = O.Okulus(R.Router(G.Store(os.path.join(d, "u.db"))), os.path.join(d, "o.db"), clock=lambda: t[0], flags_dir=d)
        ok._init()
        ok.zset("line", "Okulus 10:05: old scene"), ok.zset("line_ts", 1000.0)
        assert ok.latest_line() == "Okulus 10:05: old scene"
        t[0] += O.LINE_MAX_AGE_S + 1
        assert ok.latest_line() == ""


def test_judge_marks_a_package_whose_pick_the_thinker_never_used_as_failed():
    store = []
    v, calls = mk([env(), env(), json.dumps({"broadcast_ids": [], "rule": "prefer rows that name the file", "mistake": "m"})], lessons=store)
    v.run("tune", CANDS)                                                      # picks c1, c2, c3
    assert v.judge({"cited": ["c2"], "uncited": ["c1", "c3"]}) == "used" and store == [] and v.stats == {"judged": 1, "used": 1}
    v.run("tune again", CANDS)
    assert v.judge({"cited": [], "uncited": ["c1", "c2", "c3"]}) == "unused" and store == ["prefer rows that name the file"], store
    assert v.judge({"cited": []}) is None and v.stats["judged"] == 2           # one verdict per package, nothing left to judge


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
