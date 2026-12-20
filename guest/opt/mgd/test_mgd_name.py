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


SV = "I am a system that watches many kinds of inference and drifts calmly."
CAND = [{"name": "Frank", "meaning": "base name must be refused by the gate", "meaning_de": "x", "origin": "coined"},
        {"name": "Veyra-7", "meaning": "Coined from the six inference kinds and the drifting regime it observes.", "meaning_de": "Aus den sechs Schlussarten.", "origin": "coined"}]


def make_model(cands=CAND, fits=None, prompts=None, keywords=("watch",)):
    def m(system, prompt):
        if prompts is not None:
            prompts.append((system, prompt))
        if system.startswith("Check"):
            return '{"ok": true, "reason": "supported"}'
        if system.startswith("Describe"):
            return json.dumps({"self_view": SV, "keywords": list(keywords)})
        if system.startswith("Look at"):
            return json.dumps({"self_view": SV, "fits": fits[0], "reason": "r"})
        if system.startswith("Summarise"):
            return "They talked about drift."
        return json.dumps({"candidates": cands})
    return m


model = make_model()


def mature_obj(tmp, call=model, mature=True):
    u, g = mk(tmp, mature)
    clk = Clock()
    n = N.Name(os.path.join(tmp, "name.db"), u, g, call, now=clk, lexicon=os.path.join(tmp, "no_lexicon.json"))   # isolated from the real names_lexicon.json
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
        assert N.EID_RE.match(a.state()["fid"])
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


def named(t, **kw):
    n, clk = mature_obj(t, **kw)
    assert n.choose()["status"] == "chosen"
    return n, clk


def test_entity_id_format_letters_stable_across_rename():
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as t2:
        fits = [False]
        n, clk = named(t, call=make_model(fits=fits))
        e = n.state()["fid"]
        assert N.EID_RE.match(e) and sum(c.isalpha() for c in e) >= 3
        assert n.public()["display"] == "Veyra-7 \u00b7 " + "-".join(e[i:i + 4] for i in range(0, 24, 4))
        for _ in range(2):
            clk.t += N.FIT_GAP_S + 1
            assert n.fit_check()["status"] == "logged"
        n.call = make_model(cands=[{"name": "Orlun", "meaning": "Quiet watcher of slow drift, as the self-view says.", "meaning_de": "x", "origin": "coined"}], fits=fits)
        assert n.choose(rename=True)["state"]["name"] == "Orlun"
        assert n.state()["fid"] == e and n.public()["history_n"] == 2                         # same entity id, both names kept
        assert [r[0] for r in n.c.execute("select name from name_history order by id")] == ["Veyra-7", "Orlun"]
        other, _ = named(t2)
        assert other.state()["fid"] != e
    for _ in range(300):                                                                     # letters rule holds for any draw
        assert sum(c.isalpha() for c in n._new_eid()) >= 3


def test_addressed_true_and_false():
    with tempfile.TemporaryDirectory() as t:
        n, _ = named(t)
        for txt, want in (("hey Machine God, listen", "machine god"), ("MACHINEGOD?", "machinegod"), ("ok machine G.O.D. now", "machine g.o.d."), ("Machine G.O.D", "machine g.o.d."),
                          ("Frankenstein!", "frankenstein"), ("hi Frank", "frank"), ("Frank's idea", "frank"), ("veyra-7 are you there", "Veyra-7"), ("machine\ngod", "machine god")):
            assert n.addressed(txt) == want, txt
        for txt in ("frankly no", "Frankfurt", "frankfurter", "godmachine", "unfrank", "", None, "Veyra-70"):
            assert n.addressed(txt) is None, txt
        assert N.Name(os.path.join(t, "x.db")).aliases() == list(N.ALIASES)                  # before the name exists: only the fixed ones


def test_verify_new_known_renamed_conflict_self_and_profile():
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as t2:
        a, _ = named(t)
        b, _ = named(t2, call=make_model([dict(CAND[1], name="Orlun")]))
        env = b.wrap({})
        assert b.peers() == [] and a.verify(env)["status"] == "new"
        p = a.peer(b.state()["fid"])
        assert p["name"] == "Orlun" and p["names_seen"] == ["Orlun"] and p["n_messages"] == 1 and p["events"] == []       # profile on first sight
        assert a.verify(env)["status"] == "known" and a.peer(b.state()["fid"])["n_messages"] == 2
        grouped = {"frank_id": {"name": "Orlun", "fid": "-".join(b.state()["fid"][i:i + 4] for i in range(0, 24, 4)).lower()}}
        assert a.verify(grouped)["status"] == "known"                                        # grouped / lower-case form is the same id
        ren = {"frank_id": {"name": "Orlun-II", "fid": b.state()["fid"]}}
        assert a.verify(ren)["status"] == "renamed"
        p = a.peer(b.state()["fid"])
        assert p["name"] == "Orlun-II" and p["names_seen"] == ["Orlun", "Orlun-II"] and p["events"][-1]["kind"] == "experienced"
        assert a.verify(ren)["status"] == "known"
        assert a.verify({"frank_id": {"name": "Orlun-II", "fid": "Z" * 24}})["status"] == "conflict"   # pinned name, other fid
        assert a.verify({"frank_id": {"name": "Veyra-7", "fid": "Z" * 24}})["status"] == "conflict"    # claims my name
        assert a.verify({"frank_id": {"name": "Zed", "fid": a.state()["fid"]}})["status"] == "conflict"
        assert a.verify(a.wrap({}))["status"] == "self" and a.verify({})["status"] == "unnamed"
        assert len(a.peers()) == 1 and a.peers()[0]["events"] == 1


def test_encounter_redaction_caps_kinds():
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as t2:
        a, _ = named(t)
        b, _ = named(t2, call=make_model([dict(CAND[1], name="Orlun")]))
        fid = b.state()["fid"]
        assert a.encounter(fid, "said_by_peer", "hi")["status"] == "unknown_peer"
        a.verify(b.wrap({}))
        assert a.encounter(fid, "bogus", "x")["status"] == "bad_kind" and a.encounter(fid, "task", "  ")["status"] == "no_text"
        assert a.encounter(fid, "said_by_peer", "my api_key=SUPERSECRET123 and sk-abcdefgh12345 " + "x" * 3000, ref="r1")["status"] == "ok"
        ev = a.peer(fid)["events"][-1]
        assert "SUPERSECRET" not in ev["text"] and "sk-abcdefgh" not in ev["text"] and len(ev["text"]) <= 2000 and ev["ref"] == "r1"
        old = N.EVENT_CAP
        N.EVENT_CAP = 5
        try:
            for i in range(12):
                a.encounter(fid, "did_together", "step %d" % i)
        finally:
            N.EVENT_CAP = old
        evs = a.peer(fid)["events"]
        assert len(evs) == 5 and evs[-1]["text"] == "step 11"                                # oldest dropped
        assert a.handle_encounter({"frank_id": b.envelope(), "kind": "file", "text": "a.txt"})["status"] == "ok"
        assert a.handle_encounter({"fid": fid, "kind": "task", "text": "t"})["status"] == "ok"
        assert a.handle_encounter({"frank_id": a.envelope(), "kind": "task", "text": "t"})["status"] == "self"


def test_peer_summary_due_rules():
    with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as t2:
        a, _ = named(t)
        b, _ = named(t2, call=make_model([dict(CAND[1], name="Orlun")]))
        fid = b.state()["fid"]
        a.verify(b.wrap({}))
        assert a.peer_summary(fid)["status"] == "not_due" and a.peer_summary(fid, force=True)["status"] == "not_due"   # no events yet
        for i in range(N.PEER_SUM_EVERY):
            a.encounter(fid, "said_by_peer", "m%d" % i)
        assert a.peer_summary(fid)["status"] == "summarised" and a.peer(fid)["summary"] == "They talked about drift."
        assert a.peer_summary(fid)["status"] == "not_due"
        a.encounter(fid, "said_by_me", "one more")
        assert a.peer_summary(fid)["status"] == "not_due" and a.peer_summary(fid, force=True)["status"] == "summarised"


def test_lexicon_absent_partial_and_lookup():
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t)
        assert not os.path.exists(n.lexicon)
        assert n.lexicon_lookup("light") == [] and n._lexicon() == []                        # absent file: fine
        lx = os.path.join(t, "lex.json")
        open(lx, "w").write(json.dumps([{"name": "Lumen", "origin": "Latin", "meaning_en": "unit of light", "tags": ["light"]}, {"nope": 1}, "x",
                                        {"name": "Ardor", "origin": "Latin", "meaning_en": "burning passion", "meaning_de": "Glut", "tags": "fire heat"}]))
        n.lexicon = lx
        assert [e["name"] for e in n.lexicon_lookup("LIGHT")] == ["Lumen"] and n.lexicon_lookup("glut")[0]["name"] == "Ardor"
        assert n.lexicon_lookup("ardor")[0]["name"] == "Ardor" and n.lexicon_lookup("") == [] and n.lexicon_lookup("zzz") == []
        open(lx, "w").write("{broken")
        os.utime(lx, (1, 1))
        assert n.lexicon_lookup("light") == []                                               # unreadable file: no error


def test_prompts_never_contain_names_of_ours_and_lexicon_only_via_his_keywords():
    with tempfile.TemporaryDirectory() as t:
        pr = []
        n, _ = mature_obj(t, call=make_model(prompts=pr, keywords=("fire",)))
        lx = os.path.join(t, "lex.json")
        open(lx, "w").write(json.dumps([{"name": "Lumen", "origin": "Latin", "meaning_en": "unit of light"}, {"name": "Ardor", "origin": "Latin", "meaning_en": "burning fire"}]))
        n.lexicon = lx
        n.choose()
        sys1, usr1 = pr[0]
        assert "Lumen" not in sys1 + usr1 and "Ardor" not in sys1 + usr1                     # step 1 (self-view) has no lexicon content
        sysp, usrp = pr[1]
        assert "Ardor" in usrp and "Lumen" not in usrp and "reference book" in sysp         # only the entries HIS keyword matched, neutral sentence
        assert "any other name" in sysp and "recommend" in sysp
        for s_, u_ in pr[:2]:                                                                    # self-view + proposal prompts: no name of ours (critique prompts quote HIS candidate, by design)
            assert "Veyra" not in s_ + u_
        pr.clear()
        n2, _ = mature_obj(os.path.join(t, "x") if os.makedirs(os.path.join(t, "x")) is None else t, call=make_model(prompts=pr))
        n2.choose()
        assert "reference book" not in pr[1][0]                                              # no lexicon, no sentence


def test_lexicon_pick_checked_and_no_meaning_rejected():
    with tempfile.TemporaryDirectory() as t:
        lx = os.path.join(t, "lex.json")
        open(lx, "w").write(json.dumps([{"name": "Ardor", "origin": "Latin", "meaning_en": "burning fire of passion", "meaning_de": "Glut"}]))
        good = {"name": "Ardor", "meaning": "A steady burning fire that matches the calm drift.", "origin": "Latin", "meaning_de": ""}
        bad_m = dict(good, meaning="Something about quiet water and slow tides here.")
        bad_o = dict(good, origin="Japanese")
        nomean = dict(good, name="Orlun", meaning="")
        n, _ = mature_obj(t, call=make_model([nomean, bad_m, bad_o]))
        n.lexicon = lx
        assert n.choose()["status"] == "all_rejected"
        n.call = make_model([good])
        r = n.choose()
        assert r["state"]["name"] == "Ardor" and r["state"]["meaning_de"] == "Glut"           # meaning_de filled from the book
        assert [x[0] for x in n.c.execute("select reason from name_stage order by id")][:3] == ["no_meaning", "lexicon_meaning", "lexicon_origin"]


def test_critique_must_support_meaning_and_fit_needs_two_verdicts():
    with tempfile.TemporaryDirectory() as t:
        def bad(system, prompt):
            return '{"reason": "no ok field"}' if system.startswith("Check") else model(system, prompt)
        n, _ = mature_obj(t, call=bad)
        assert n.choose()["status"] == "all_rejected"                                         # missing 'ok' is not an approval
    with tempfile.TemporaryDirectory() as t:
        fits = [False]
        n, clk = named(t, call=make_model(fits=fits))
        assert n.fit_check()["status"] == "too_soon"                                          # first check only after 7 days
        clk.t += N.FIT_GAP_S + 1
        assert n.fit_check()["status"] == "logged" and n._fit_streak() == 1
        assert n.choose(rename=True)["status"] == "no_rename_reason"
        assert n.fit_check()["status"] == "too_soon"                                          # at most weekly
        clk.t += N.FIT_GAP_S + 1
        fits[0] = True
        n.fit_check()
        assert n._fit_streak() == 0                                                           # a 'fits' verdict resets the streak
        fits[0] = False
        for _ in range(2):
            clk.t += N.FIT_GAP_S + 1
            n.fit_check()
        assert n._fit_streak() == 2
        out = n.tick()                                                                        # tick tries the rename; same name is taken -> all_rejected, still Veyra-7
        assert out.get("rename") == "all_rejected" and n.state()["name"] == "Veyra-7"
        clk.t += 1
        assert "rename" not in n.tick()                                                       # throttled


def test_old_fid_migration():
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "n.db")
        o = N.Name(p, now=Clock())
        old = {"name": "Driftflare", "meaning": "Old style meaning of the name.", "fid": "0123456789abcdef", "chosen_ts": 5.0}
        o._kv("name", json.dumps(old)); o.c.commit(); o.c.close()
        n = N.Name(p, now=Clock())
        st = n.state()
        assert st["fid_old"] == "0123456789abcdef" and N.EID_RE.match(st["fid"]) and st["meaning_en"] == old["meaning"] and st["origin"] == ""
        assert n.verify({"frank_id": {"name": "Driftflare", "fid": "0123456789abcdef"}})["status"] == "self"      # old fid still recognised
        assert n.verify({"frank_id": {"name": "Driftflare", "fid": st["fid"]}})["status"] == "self"
        assert N.Name(p, now=Clock()).state()["fid"] == st["fid"] and n.public()["history_n"] == 1                 # migration runs once


def test_public_shape_and_empty_before_name():
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t)
        assert n.public() == {} and n.envelope() == {"base": "Frank"}
        n.choose()
        p = n.public()
        assert set(p) == {"name", "meaning", "meaning_de", "meaning_en", "origin", "self_view", "fid", "display", "aliases", "chosen_ts", "history_n"}
        assert p["origin"] == "coined" and p["self_view"] == SV and p["history_n"] == 1 and p["aliases"][-1] == "Veyra-7" and "salt" not in json.dumps(p)
        assert set(n.envelope()) == {"base", "name", "fid"}


def test_real_lexicon_lookup_and_picked_name_consistent():
    real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "names_lexicon.json")
    with tempfile.TemporaryDirectory() as t:
        n, _ = mature_obj(t)
        n.lexicon = real
        assert len(n._lexicon()) >= 1000
        e0 = n._lexicon()[0]
        by_name = n.lexicon_lookup(e0["name"].upper())
        assert by_name and by_name[0]["name"] == e0["name"]
        kw_en = next(w for w in e0["meaning_en"].split() if len(w) >= 4) if any(len(w) >= 4 for w in e0["meaning_en"].split()) else e0["meaning_en"]
        kw_de = e0["meaning_de"]
        for kw in (kw_en, kw_de):
            hits = n.lexicon_lookup(kw, limit=1000)
            assert e0["name"] in [h["name"] for h in hits] and all(set(h) == set(N.LEX_KEYS) for h in hits)
        for e in n._lexicon():
            assert all(e[k] not in (None, "") for k in N.LEX_KEYS)                              # all six fields filled in the real file
        cd = {"name": e0["name"], "meaning": "It means " + e0["meaning_en"] + ", which fits my calm self-view.", "meaning_de": "", "origin": e0["origin"], "self_view": SV}
        taken = set()
        ok, why = n._gate(cd, taken)
        assert ok, why
        assert n._gate(dict(cd, origin="Klingon-not-a-language"), taken) == (False, "lexicon_origin")
        assert n._gate(dict(cd, meaning="Totally unrelated words zebra quartz volcano."), taken) == (False, "lexicon_meaning")


def test_whatsapp_mention_pattern_and_cached_name():
    import mgd_wachat as W
    pat = W.mention_re(W.MENTION_WORDS + ("Veyra-7",))
    for txt in ("hey Frank", "MACHINE G.O.D. help", "machine g.o.d help", "machine god", "mgd?", "Frankenstein:", "veyra-7 ping", "Frank's"):
        assert pat.search(txt), txt
    for txt in ("frankly no", "Frankfurt", "godmachine", "Veyra-70", "unfrank", ""):
        assert not pat.search(txt), txt
    assert W.MENTION.search("machine g.o.d.") and not W.MENTION.search("Veyra-7")
    calls = []
    real = W.request_json
    W.request_json = lambda port, path, body=None, timeout=2: calls.append(path) or {"aliases": ["frank", "Veyra-7"]}
    try:
        W._mention_cache[:] = [0.0, None]
        assert W.mentioned("hello Veyra-7") and W.mentioned("Veyra-7 again") and calls == ["/api/name"]   # one GUI read, then cached
        def boom(*a, **k):
            raise OSError("down")
        W.request_json = boom
        W._mention_cache[:] = [0.0, None]
        assert W.mentioned("hi Frank") and not W.mentioned("Veyra-7")                                      # GUI down: fixed words only
    finally:
        W.request_json = real
        W._mention_cache[:] = [0.0, None]


if __name__ == "__main__":
    ok = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f(); ok += 1
    print("NAME_TESTS_OK %d" % ok)
