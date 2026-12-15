#!/usr/bin/env python3
"""Acceptance checks for mgd_gwt.py (Python port of OMEGA's Go GWT: competition, content attribution, soft credit, gap prior, lane registry).
Derived from omega_gwt_{competition,attribution,registry}_test.go and the credit/gap design notes. Written BEFORE the module.
pytest: `pytest test_mgd_gwt.py`; standalone (used by /api/gwt/selftest): `python3 test_mgd_gwt.py [--db scratch.db]` prints {check: [PASS|FAIL, detail]} JSON."""
import contextlib, json, math, os, random, shutil, sqlite3, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G

SCRATCH_DB = None  # --db: a throw-away copy of the guest brain schema


@contextlib.contextmanager
def env(**kw):
    old = {k: os.environ.get(k) for k in kw}
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def attr_off():
    return env(OMEGACV1_GWT_ATTRIBUTION="on", OMEGACV1_GWT_CREDIT="off")  # the attribution-only path (hard reward), like the Go tests


def store(**params):
    d = tempfile.mkdtemp(prefix="gwtt-")
    s = G.Store(os.path.join(d, "g.db"), params=params or None)
    s._tmp = d
    return s


def by_id(scored):
    return {s["cand"]["id"]: s for s in scored}


# ------------------------------------------------------------------ constants (copied from the Go source)
def test_constants_exact():
    assert (G.WEIGHT_RELEVANCE, G.WEIGHT_NOVELTY, G.WEIGHT_LEARNED) == (0.70, 0.10, 0.20)
    assert (G.RELATIVE_THRESHOLD, G.FLOOR, G.MIN_COVERED_WORDS, G.EIGEN_MIN) == (0.50, 0.08, 2, 0.30)
    assert (G.ALPHA_UP, G.ALPHA_DOWN, G.DECAY, G.LEARN_MIN) == (0.30, 0.15, 0.98, 0.02)
    assert (G.NOVELTY_K, G.NOVELTY_WINDOW, G.OFFER_MAX) == (0.6, 50, 3)
    assert (G.SHORT_WORD_MAX, G.STEM_THRESHOLD, G.INNER_THRESHOLD) == (4, 6, 5)
    assert (G.ATTR_MIN_NULL, G.ATTR_RING_MAX, G.ATTR_RECENT_MAX, G.ATTR_QUANTILE) == (20, 256, 50, 0.95)
    assert (G.CREDIT_WINDOW, G.CREDIT_REVERT_FRAC, G.CREDIT_MIN_BASELINE, G.CREDIT_SHARPEN, G.CREDIT_KEEP_MIN) == (60, 0.60, 0.05, 2.0, 0.15)
    assert (G.ATTR_BOOSTS_MAX, G.SURPRISE_MAX, G.PAYLOAD_MAX) == (256, 4096, 600)
    assert G.PARAMS["gap_ignorance_w"] == G.PARAMS["gap_surprise_w"] == G.PARAMS["gap_staleness_w"] == 0  # gen0: gap prior is identity


# ------------------------------------------------------------------ competition (omega_gwt_competition_test.go)
def test_nothing_admitted_when_no_candidate_clears_hurdles():
    c = [{"id": "c1", "payload": "titan_semantic concept unrelated topic entirely different vocabulary"},
         {"id": "c2", "payload": "titan_episodic pulse something else altogether"}]
    sc = G.compete(c, "wie funktioniert leihmich verleih ausleihe")
    assert len(sc) == 2 and not any(s["admitted"] for s in sc), sc


def test_empty_prompt_admits_nothing():
    sc = G.compete([{"id": "c1", "payload": "some real fact about leihmich verleih"}], "")
    assert not sc[0]["admitted"] and sc[0]["relevance"] == 0


def test_echo_excluded_by_eigenanteil():
    prompt = "wie heisst mein pruefrechner im keller"
    sc = by_id(G.compete([{"id": "echo", "payload": "wie heisst mein pruefrechner im keller"},
                          {"id": "real", "payload": "der pruefrechner im keller heisst quirlbaum acht laut inventar"}], prompt))
    assert not sc["echo"]["admitted"] and sc["echo"]["own"] < G.EIGEN_MIN and sc["echo"]["reject"] == "echo"
    assert sc["real"]["admitted"] and sc["real"]["reject"] == ""


def test_min_covered_words_excludes_single_word_overlap():
    sc = G.compete([{"id": "c1", "payload": "ein voellig anderes projekt ueber gartenbau und pflanzenpflege"}], "danke das war hilfreich fuer mein projekt heute")
    assert not sc[0]["admitted"]


def test_relative_threshold_excludes_far_behind():
    prompt = "wo liegt das verzeichnis fuer die leihmich artikel bilder"
    sc = by_id(G.compete([{"id": "best", "payload": "das leihmich artikel bilder verzeichnis liegt unter assets items pfad"},
                          {"id": "weak", "payload": "artikel bilder werden hier in einem voellig anderen kontext beilaeufig erwaehnt"}], prompt))
    assert sc["best"]["admitted"] and sc["weak"]["relevance"] > 0
    assert sc["weak"]["value"] < G.RELATIVE_THRESHOLD * sc["best"]["value"]
    assert not sc["weak"]["admitted"] and sc["weak"]["reject"] == "relative"


def test_offer_max_caps_admitted_count():
    prompt = "leihmich artikel verzeichnis bilder pfad assets items ordner struktur"
    filler = "quokka novemberlicht steinbruch gartenzaun wanderweg"
    sc = G.compete([{"id": "c" + "abcdef"[i], "payload": "%s %s %s" % (prompt, filler, "abcdef"[i])} for i in range(6)], prompt)
    n = sum(1 for s in sc if s["admitted"])
    assert n == G.OFFER_MAX, n
    assert sorted(s["reject"] for s in sc if not s["admitted"]) == ["cap"] * 3
    assert [s["rank"] for s in sc] == [1, 2, 3, 4, 5, 6]


def test_weights_fall_back_to_relevance():
    assert G.weights(False, False) == (1.0, 0.0, 0.0)
    r, n, l = G.weights(True, False)
    assert abs(r - 0.90) < 1e-12 and n == 0.10 and l == 0
    r, n, l = G.weights(False, True)
    assert abs(r - 0.80) < 1e-12 and n == 0 and l == 0.20
    assert G.weights(True, True) == (0.70, 0.10, 0.20)


def test_novelty_decays_with_repeat_count():
    assert G.novelty("x", None) == 1.0
    a, b, c = G.novelty("x", {}), G.novelty("x", {"x": 1}), G.novelty("x", {"x": 2})
    assert a > b > c and abs(b - 1 / 1.6) < 1e-12


def test_covers_three_tier_matching():
    with env(OMEGACV1_GWT_ATTRIBUTION="off", OMEGACV1_GWT_CREDIT="off"):
        assert G.covers("art", "welche art von zug")
        assert not G.covers("art", "startbahn")
        assert G.covers("slug", "leihmich-slug ist gesetzt")
        assert G.covers("wurzeln", "die domainwurzel liegt woanders")
        assert G.covers("training", "constraining")  # legacy stemming, flag off


def test_content_words_fold_stopwords_and_compounds():
    assert G.fold("Prüfrechner Straße Öl Ärger") == "pruefrechner strasse oel aerger"
    w = G.content_words("Wie heisst das LEIHMICH-slug der Prüfrechner?")
    assert "wie" not in w and "das" not in w and "der" not in w
    assert w[:3] == ["heisst", "leihmich-slug", "leihmich"] and "slug" in w and "pruefrechner" in w
    assert G.content_words("the and with only the") == []


# ------------------------------------------------------------------ store: broadcast window, bandit (Learn)
def test_record_broadcast_bounds_window_and_feeds_novelty():
    s = store()
    for _ in range(G.NOVELTY_WINDOW + 10):
        s.record_broadcast(["repeat-id"])
    assert len(s.get_state()["broadcast"]) == G.NOVELTY_WINDOW
    recent, _ = s.read_for_scoring()
    assert recent["repeat-id"] == G.NOVELTY_WINDOW and G.novelty("repeat-id", recent) < G.novelty("fresh", recent)


def _boost(s, prompt, cid):
    _, boosts = s.read_for_scoring()
    for w in G.content_words(prompt):
        if G.boost_key(w, cid) in (boosts or {}):
            return boosts[G.boost_key(w, cid)]
    return None


def test_learn_saturates_then_decays():
    s = store()
    prompt, cid = "wie funktioniert die leihmich artikel suche", "titan_semantic:leihmich-suche"
    last = 0.0
    for i in range(8):
        res = s.learn(prompt, [cid], "Die Antwort steht bei %s." % cid)
        assert res["cited"] == [cid]
        cur = _boost(s, prompt, cid)
        assert cur is not None and cur <= 1.0 and (i == 0 or cur > last)
        last = cur
    assert last >= 0.9
    prev = None
    for i in range(6):
        res = s.learn(prompt, [cid], "Eine ganz andere, nicht verwandte Antwort ohne jede Kennung.")
        assert len(res["uncited"]) == 1
        cur = _boost(s, prompt, cid)
        assert prev is None or cur < prev
        prev = cur
    assert prev < last


def test_learn_prunes_below_min_and_degrades_on_empty_input():
    s = store()
    prompt, cid = "alpha beta gamma delta", "x:1"
    s.learn(prompt, [cid], cid)
    for _ in range(60):
        s.learn(prompt, [cid], "nichts")
    assert s.get_state()["boosts"] == {}  # pruned below LEARN_MIN
    assert s.learn("", [cid], "x") == {"cited": [], "uncited": [], "words": 0}
    assert s.learn(prompt, [], "x")["cited"] == []


# ------------------------------------------------------------------ content attribution (omega_gwt_attribution_test.go)
def test_attribution_ratio_and_null_p95_nearest_rank():
    a, n = G.attribution({"a", "b", "c", "d"}, {"a", "b", "z"})
    assert (a, n) == (0.5, 2) and G.attribution(set(), {"a"}) == (0, 0) and G.attribution({"a"}, set()) == (0, 0)
    ring = [{"w%d" % i} for i in range(20)]
    ans = {"w%d" % i for i in range(19, 5, -1)}  # hits w6..w19 -> att 1.0 for 14 ring entries, 0 for 6
    p95, nn = G.null_p95(ring, ans)
    assert nn == 20 and p95 == 1.0
    ring2 = [{"u%d" % i, "v%d" % i} for i in range(20)]  # att = 0 or .5 ; nearest rank idx = int(.95*20+.999999)-1 = 18 (19th of 20)
    assert G.null_p95(ring2, {"u0"}) == (0.0, 20)  # one hit sits at index 19, above the nearest-rank p95
    assert G.null_p95(ring2, {"u0", "u1"}) == (0.5, 20)
    assert G.null_p95([set(), set()], {"a"}) == (0, 0)


def zipf_gen(rng, n, start=0):
    weights = [1.0 / (k + 2) ** 1.1 for k in range(2000)]
    out = []
    for i in range(n):
        cands, used, ans = [], [], []
        for k in range(3):
            toks = ["tpc%04d" % (rng.randrange(400) * 40 + rng.randrange(40)) for _ in range(6)]
            toks += ["bg%04d" % rng.choices(range(2000), weights)[0] for _ in range(6)]
            cands.append({"id": "titan_semantic:syn%d-%d" % (start + i, k), "source": "titan_semantic", "payload": " ".join(toks)})
            u = rng.random() < 0.5
            used.append(u)
            if u:
                ans += toks[::2]
        ans += ["bg%04d" % rng.choices(range(2000), weights)[0] for _ in range(40)]
        rng.shuffle(ans)
        out.append((cands, used, " ".join(ans)))
    return out


def auroc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    w = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return w / (len(pos) * len(neg))


def test_synthetic_auroc_attribution_beats_id_rule():
    with attr_off():
        rep_a = rep_i = 0.0
        for seed in range(10, 14):
            rng = random.Random(seed)
            sa, si, lab = [], [], []
            for cands, used, ans in zipf_gen(rng, 200):
                aset, folded = G.token_set(ans), G.fold(ans)
                for c, u in zip(cands, used):
                    sa.append(G.attribution(G.token_set(c["payload"]), aset)[0])
                    si.append(1.0 if G.fold(c["id"]) in folded else 0.0)
                    lab.append(u)
            rep_a += auroc(sa, lab) / 4
            rep_i += auroc(si, lab) / 4
        assert rep_a >= 0.70 and rep_a >= rep_i + 0.10, (rep_a, rep_i)
        assert rep_i <= 0.55, rep_i  # IDs are never quoted: the old rule is chance


def test_small_null_is_unknown_no_update():
    with attr_off():
        s = store()
        s.learn_candidates("frage thema", [{"id": "x:1", "payload": "alpha1 beta22 gamma33 delta44"}], "alpha1 beta22 gamma33 delta44 und mehr")
        st = s.get_state()
        assert st["boosts"] == {} and st["attribution"]["unknown"] == 1 and st["attribution"]["turns"] == 1


def test_id_citation_still_counts_with_unknown_null():
    with attr_off():
        s = store()
        s.learn_candidates("frage thema", [{"id": "titan_semantic:abc123", "payload": "gar nichts gemeinsam hier"}], "siehe titan_semantic:abc123 dazu")
        st = s.get_state()
        assert st["boosts"] and st["attribution"]["used_id"] == 1


def test_shuffled_answer_false_use_rate_below_5_percent():
    with attr_off():
        fu = tot = 0
        for seed in range(10, 15):
            s = store()
            rng = random.Random(seed)
            for cands, _, ans in zipf_gen(rng, 40):
                s.learn_candidates("frage thema", cands, ans)
            test = zipf_gen(rng, 60, 1000)
            for i, (cands, _, _) in enumerate(test):
                res = s.learn_candidates("frage thema", cands, test[(i + 37) % len(test)][2])
                fu += len(res["cited"])
                tot += len(res["cited"]) + len(res["uncited"])
        assert tot > 0 and fu / tot <= 0.05, (fu, tot)


def test_real_use_is_detected_after_warmup():
    with attr_off():
        s = store()
        rng = random.Random(3)
        turns = zipf_gen(rng, 80)
        hit = n = 0
        for i, (cands, used, ans) in enumerate(turns):
            res = s.learn_candidates("frage thema", cands, ans)
            if i >= 40:
                hit += sum(1 for c, u in zip(cands, used) if u and c["id"] in res["cited"])
                n += sum(used)
        assert n and hit / n > 0.6, (hit, n)
        assert s.get_state()["boosts"], "learned-boost table must not stay empty (the Go motivation: 0 entries after 91 revisions)"


def test_recurring_candidate_can_be_rewarded():
    with attr_off():
        s = store()
        rng = random.Random(11)
        rec = {"id": "titan_semantic:recurring-goal", "source": "titan_semantic", "payload": " ".join("recur%02d" % i for i in range(1, 9))}
        for i, (cands, _, ans) in enumerate(zipf_gen(rng, 120)):
            s.learn_candidates("frage thema%d ueber synthese" % (i % 7), [rec] + cands, ans + " recur01 recur03 recur05 recur07")
        got = sum(b["boost"] for k, b in s.get_state()["boosts"].items() if k.endswith("recurring-goal") and b["rewarded"] > 0)
        assert got > 0


def test_null_ring_bounded_deduplicated_memory_only():
    with attr_off():
        s = store()
        for i in range(G.ATTR_RING_MAX + 40):
            s.learn_candidates("frage thema", [{"id": "a:%d" % i, "payload": "ring%d tok%d zzz%d" % (i, i, i)}], "x")
        assert len(s.null_ring) == G.ATTR_RING_MAX == len(s.null_keys)
        n0 = len(s.null_ring)
        s.learn_candidates("frage thema", [{"id": "a:dup", "payload": "ring%d tok%d zzz%d" % (G.ATTR_RING_MAX + 39, G.ATTR_RING_MAX + 39, G.ATTR_RING_MAX + 39)}], "x")
        assert len(s.null_ring) == n0  # an identical payload set is not stored twice
        raw = json.dumps(s.get_state()) + "".join(str(r[1]) for r in sqlite3.connect(s.path).execute("select * from mgd_gwt_kv"))
        assert "ring5 " not in raw and "tok5" not in raw, "payload tokens must never reach the DB"


def test_flag_off_matches_legacy_learn_and_writes_no_attribution():
    for flag in ("", "off"):
        with env(OMEGACV1_GWT_ATTRIBUTION=flag or None, OMEGACV1_GWT_CREDIT="off"):
            a, b = store(), store()
            rng = random.Random(7)
            for i, (cands, _, ans) in enumerate(zipf_gen(rng, 30)):
                ans += " " + cands[i % 3]["id"]
                prompt = "frage thema%d ueber synthese" % (i % 5)
                a.learn_turn(prompt, cands, ans)
                b.learn(prompt, [c["id"] for c in cands], ans)
            sa, sb = a.get_state(), b.get_state()
            for st in (sa, sb):
                for e in st["boosts"].values():
                    e.pop("ts", None)
            assert "attribution" not in sa and sa["boosts"] == sb["boosts"] and sa["revision"] == sb["revision"]


def test_english_covers_without_stemming_when_attribution_on():
    with attr_off():
        assert not G.covers("training", "constraining")
        assert G.covers("training", "training data")
        assert G.covers("wurzeln", "die domainwurzel liegt woanders")


def test_attribution_on_default_follows_go_resolution():
    with env(OMEGACV1_GWT_ATTRIBUTION=None, OMEGACV1_GWT_CREDIT=None):
        assert G.credit_mode() == "soft" and G.attribution_on()  # Go integ3 default
    with env(OMEGACV1_GWT_ATTRIBUTION=None, OMEGACV1_GWT_CREDIT="off"):
        assert not G.attribution_on()
    with env(OMEGACV1_GWT_ATTRIBUTION="on", OMEGACV1_GWT_CREDIT="off"):
        assert G.attribution_on()
    with env(OMEGACV1_GWT_ATTRIBUTION="off", OMEGACV1_GWT_CREDIT="hard"):
        assert G.attribution_on()  # any credit mode other than off turns attribution on
    with env(OMEGACV1_GWT_CREDIT="garbage"):
        assert G.credit_mode() == "soft"


def test_per_turn_aggregates_bounded_and_counted():
    with attr_off():
        s = store()
        for i in range(G.ATTR_RECENT_MAX + 10):
            s.learn_candidates("frage thema", [{"id": "titan:%d" % i, "source": "titan", "payload": "p%d q%d" % (i, i)}, {"id": "web:%d" % i, "payload": "r%d" % i}], "x")
        ag = s.get_state()["attribution"]
        assert ag["turns"] == G.ATTR_RECENT_MAX + 10 and ag["admitted"] == 2 * ag["turns"]
        assert len(ag["recent"]) == G.ATTR_RECENT_MAX
        assert ag["sources"]["titan"] == ag["turns"] and ag["sources"]["web"] == ag["turns"]  # no source -> prefix of the id
        assert set(ag["recent"][-1]) >= {"admitted", "used_att", "used_id", "null_n", "null_p95"}


# ------------------------------------------------------------------ soft credit (omega_gwt_credit.go)
def test_apply_credit_matches_hard_reward_at_the_ends():
    p = G.PARAMS
    for c, cited in ((1.0, True), (0.0, False)):
        s1 = {"boosts": {G.boost_key("w", "id"): {"boost": 0.4, "n": 3, "rewarded": 1}}}
        s2 = {"boosts": {G.boost_key("w", "id"): {"boost": 0.4, "n": 3, "rewarded": 1}}}
        G.apply_credit(p, s1, ["w"], "id", c, "t")
        G.apply_reward(p, s2, ["w"], "id", cited, "t")
        assert s1 == s2, (s1, s2)
    st = {"boosts": {}}
    G.apply_credit(p, st, ["w"], "id", 0.5, "t")
    e = st["boosts"][G.boost_key("w", "id")]
    assert abs(e["boost"] - (0.30 * 0.5 * 1.0)) < 1e-12 and e["rewarded"] == 1 and e["n"] == 1


def test_explained_score_explains_away_shared_tokens():
    idf = lambda t: 1.0
    score, ov = G.explained_score({"a", "b"}, {"a", "b"}, {"a": 1, "b": 2}, idf)
    assert ov == 2 and abs(score - 0.75) < 1e-12
    assert G.explained_score({"a"}, {"a"}, {"a": 1}, lambda t: 0.0) == (0, 1)  # no idf mass


def test_soft_credits_unknown_then_graded():
    nulls = [{"n%d_%d" % (i, j) for j in range(8)} for i in range(40)]
    cur = [{"u%d" % j for j in range(8)}, {"v%d" % j for j in range(8)}]
    ans = {"u0", "u1", "u2", "u3", "u4", "zzz"}
    cr, ov, known = G.soft_credits(cur, ans, nulls[:10])
    assert known is False and cr == [0.0, 0.0]
    cr, ov, known = G.soft_credits(cur, ans, nulls)
    assert known and cr[0] > 0.9 and cr[1] == 0.0 and ov == [5, 0]
    assert all(0.0 <= c <= 1.0 for c in cr)


def test_credit_monitor_trips_on_decay_not_on_healthy_run():
    m = G.CreditMonitor()
    assert all(m.observe(0.5) == "" for _ in range(120))
    tripped = [i for i in range(60) if m.observe(0.1)]
    assert tripped and tripped[0] <= 40
    assert m.tripped == "admitted-credit window mean fell below 60% of its peak"
    z = G.CreditMonitor()
    assert all(z.observe(0.01) == "" for _ in range(200))  # peak below min baseline: no signal, no trip


def test_soft_mode_learns_and_records_credit_aggregates():
    with env(OMEGACV1_GWT_ATTRIBUTION=None, OMEGACV1_GWT_CREDIT="soft"):
        s = store()
        rng = random.Random(5)
        for cands, _, ans in zipf_gen(rng, 80):
            s.learn_candidates("frage thema", cands, ans)
        st = s.get_state()
        assert st["attribution"]["credit_turns"] > 0 and st["boosts"]
        assert all(b["boost"] >= G.CREDIT_KEEP_MIN for b in st["boosts"].values()) and len(st["boosts"]) <= G.ATTR_BOOSTS_MAX
        assert s.last_credit and all(0 <= c <= 1 for c in s.last_credit)


def test_soft_mode_auto_reverts_to_hard_when_credit_collapses():
    with env(OMEGACV1_GWT_ATTRIBUTION=None, OMEGACV1_GWT_CREDIT="soft"):
        s = store()
        rng = random.Random(9)
        for cands, _, ans in zipf_gen(rng, 120):
            s.learn_candidates("frage thema", cands, ans)
        bad = zipf_gen(rng, 200)
        for i, (cands, _, _) in enumerate(bad):
            s.learn_candidates("frage thema", cands, bad[(i + 37) % len(bad)][2])  # answers unrelated to the shown candidates
            if G.credit_mode() == "hard":
                break
        assert G.credit_mode() == "hard" and s.get_state()["attribution"]["credit_reverted"]
        G.set_credit_mode("")  # back to the environment


# ------------------------------------------------------------------ gap prior (omega_gwt_gap.go)
def test_gap_ignorance_staleness_surprise_terms():
    boosts = {G.boost_key("w1", "a"): {"boost": 0.5, "n": 10, "rewarded": 5}, G.boost_key("w2", "a"): {"boost": 0.1, "n": 0, "rewarded": 0}}
    ev = G.GapEvidence(entries=boosts, broadcast=["a", "b", "c"], window=50, surprise={"a": 0.25})
    v1, v2 = 12 * 36 / (12 * 12 * 13), 1.0
    assert abs(ev.ignorance("a", ["w1", "w2"]) - (v1 + v2) / 2) < 1e-12
    assert ev.ignorance("a", ["nope"]) is None and ev.ignorance("zz", ["w1"]) is None
    assert ev.surprise_of("a") == 0.25 and ev.surprise_of("b") is None
    assert abs(ev.staleness("a") - 2 / 50) < 1e-12 and ev.staleness("c") == 0.0
    assert ev.staleness("zz") is None  # window not full: never observed is ignorance, not staleness
    full = G.GapEvidence(entries={}, broadcast=["x"] * 50, window=50, surprise={})
    assert full.staleness("zz") == 1.0
    assert G.GapEvidence({}, [], 0, {}).staleness("a") is None


def test_gap_prior_counts_measured_vs_unknown_and_skips_zero_weights():
    ev = G.GapEvidence(entries={}, broadcast=["a"], window=50, surprise={"a": 0.5})
    st = {"measured": [0, 0, 0], "unknown": [0, 0, 0]}
    prior = G.gap_prior({"gap_ignorance_w": 0.0, "gap_surprise_w": 0.4, "gap_staleness_w": 0.2}, ev, ["w"], st)
    assert abs(prior({"id": "a"}) - (0.4 * 0.5 + 0.2 * 0.0)) < 1e-12
    assert st["measured"] == [0, 1, 1] and st["unknown"] == [0, 0, 0]  # zero weight: neither measured nor unknown
    assert abs(prior({"id": "q"}) - 0.0) < 1e-12 and st["unknown"] == [0, 1, 1]  # UNKNOWN contributes nothing, never a fabricated 0/1 measurement


def test_surprise_recorded_only_with_weight_and_bounded():
    s0 = store()
    s0.learn("alpha beta gamma", ["x:1"], "x:1")
    assert s0.surprise == {}  # gen0 never records
    s = store(gap_surprise_w=0.5)
    s.learn("alpha beta gamma", ["x:1"], "nothing")
    assert s.surprise["x:1"] == 0.0  # no boost yet => pred 0, outcome 0
    s.learn("alpha beta gamma", ["x:1"], "x:1")
    assert s.surprise["x:1"] == 1.0  # the zero boost was pruned: pred 0, outcome 1
    s.learn("alpha beta gamma", ["x:1"], "nothing")
    assert 0.0 < s.surprise["x:1"] < 1.0  # pred = decayed boost (0.30*0.98), outcome 0
    s = store(gap_surprise_w=0.5)  # fresh: exactly SURPRISE_MAX distinct ids fill the map, the next new one resets it
    for i in range(G.SURPRISE_MAX):
        s._record_surprise("k%d" % i, 0.1)
    assert len(s.surprise) == G.SURPRISE_MAX
    s._record_surprise("overflow", 0.2)
    assert s.surprise == {"overflow": 0.2}  # crude bound: everything returns to UNKNOWN


def test_gap_prior_only_rescales_value_never_admits_irrelevant():
    cands = [{"id": "a", "payload": "leihmich artikel verzeichnis bilder pfad assets"}, {"id": "irrelevant", "payload": "voellig anderes thema hier"}]
    prompt = "leihmich artikel verzeichnis bilder"
    base = by_id(G.compete(cands, prompt))
    up = by_id(G.compete(cands, prompt, prior=lambda c: 0.5 if c["id"] == "irrelevant" else 0.25))
    assert abs(up["a"]["value"] - base["a"]["value"] * 1.25) < 1e-12 and up["a"]["relevance"] == base["a"]["relevance"]
    assert not up["irrelevant"]["admitted"] and up["irrelevant"]["reject"] == "no_relevance"


# ------------------------------------------------------------------ lane / class registry (omega_gwt_registry.go)
def test_lanes_compete_only_content_percept_thought():
    assert G.LANES == ("content", "percept", "thought", "control", "state", "veto", "rpc", "act", "audit")
    assert [l for l in G.LANES if G.lane_competes(l)] == ["content", "percept", "thought"]
    assert not G.lane_competes("") and not G.lane_competes("nonsense")


def test_class_lane_pairing():
    ok = G.class_lane_ok
    assert all(ok("", l) for l in ("content", "percept", "thought")) and not ok("", "control")
    assert ok("state", "state") and not ok("state", "content")
    assert ok("control", "control") and ok("request", "rpc") and ok("response", "rpc")
    assert ok("proposal", "act") and ok("verdict", "act")
    assert ok("event", "veto") and ok("event", "audit") and not ok("event", "act")
    assert not ok("bogus", "rpc")


def test_kind_registry_fails_closed():
    r = G.Registry()
    good = dict(kind="state.load/v1", lane="state", cls="state", publishers=["strain"])
    assert r.register_kind(**good) is None and r.register_kind(**good) is None  # idempotent
    for bad, why in ((dict(good, kind=""), "empty"), (dict(good, kind="a b"), "whitespace"), (dict(good, kind="a#b"), "hash"),
                     (dict(good, kind="k2", cls=""), "candidate"), (dict(good, kind="k3", lane="content"), "lane"),
                     (dict(good, kind="k4", publishers=[]), "publisher"), (dict(good, publishers=["other"]), "different spec")):
        assert isinstance(r.register_kind(**bad), str), why
    assert r.allows("state.load/v1", "strain") and not r.allows("state.load/v1", "rogue") and not r.allows("unknown.kind", "strain")
    assert [k["kind"] for k in r.kinds()] == ["state.load/v1"]


def test_publisher_lookup_exact_before_prefix_and_validate_drill():
    r = G.Registry()
    assert r.publisher_for("hook")["lane"] in ("content", "percept", "thought") and r.publisher_for("rogue") is None
    assert r.publisher_for("model:free-nvidia/x")["producer"] == "model:"
    assert r.validate() == [], r.validate()
    bad = G.Registry()
    bad.publishers.append(dict(producer="p1", prefix=False, component="x", lane="control", note=""))   # candidate lane that does not compete
    bad.publishers.append(dict(producer="hook", prefix=False, component="x", lane="content", note=""))   # twice
    bad.publishers.append(dict(producer="hook", prefix=True, component="x", lane="content", note=""))    # prefix shadows exact
    bad.routes["extra:ghost"] = ("", "no lane")
    bad.route_lanes["extra:orphan"] = "content"
    bad.register_kind("k/v1", "state", "state", ["a"])
    bad.kind_reg["k/v1"]["lane"] = "content"
    probs = " | ".join(bad.validate())
    for needle in ("p1", "registered twice", "shadows", "extra:ghost", "extra:orphan", "k/v1"):
        assert needle in probs, (needle, probs)


def test_default_registry_routes_all_have_competing_lanes():
    r = G.Registry()
    assert set(r.routes) == set(G.ROUTES) == set(r.route_lanes)
    assert all(G.lane_competes(l) for l in r.route_lanes.values())
    assert "publish" in r.routes and "extra:grid" in r.routes


def test_bus_mode_resolution():
    with env(OMEGACV1_GWT_BUS=None, OMEGACV1_GWT_BUS_CLASSES=None):
        assert G.bus_mode("CLASSES") == "off"
    with env(OMEGACV1_GWT_BUS="on", OMEGACV1_GWT_BUS_CLASSES=None):
        assert G.bus_mode("CLASSES") == "shadow"  # "on" runs as shadow
    with env(OMEGACV1_GWT_BUS="off", OMEGACV1_GWT_BUS_CLASSES="shadow"):
        assert G.bus_mode("CLASSES") == "off"  # master kill switch
    with env(OMEGACV1_GWT_BUS="shadow", OMEGACV1_GWT_BUS_CLASSES=""):
        assert G.bus_mode("classes") == "shadow"
    with env(OMEGACV1_GWT_BUS=None, OMEGACV1_GWT_BUS_CLASSES=" Shadow "):
        assert G.bus_mode("CLASSES") == "shadow"
    with env(OMEGACV1_GWT_BUS="garbage", OMEGACV1_GWT_BUS_CLASSES=None):
        assert G.bus_mode("CLASSES") == "off"


# ------------------------------------------------------------------ cycle: lanes, shadow default, persistence, status
def test_mode_defaults_to_shadow_and_persists():
    with env(MGD_GWT_MODE=None):
        s = store()
        assert s.mode() == "shadow"
        assert s.set_mode("active") == "active" and G.Store(s.path).mode() == "active"
        assert s.set_mode("bogus") == "active"  # refused, unchanged
    with env(MGD_GWT_MODE="off"):
        assert s.mode() == "off"


PROMPT = "wo liegt das verzeichnis fuer die leihmich artikel bilder"
CANDS = [{"id": "best", "payload": "das leihmich artikel bilder verzeichnis liegt unter assets items pfad", "producer": "hook"},
         {"id": "ctl", "payload": "das leihmich artikel bilder verzeichnis liegt unter assets items pfad", "lane": "control"},
         {"id": "st", "payload": "das leihmich artikel bilder verzeichnis liegt unter assets items pfad", "lane": "state"}]


def test_cycle_only_competing_lanes_enter_competition():
    with env(MGD_GWT_MODE="shadow"):
        s = store()
        r = s.cycle(PROMPT, CANDS)
        assert [c["id"] for c in r["selected"]] == ["best"]
        assert {x["cand"]["id"] for x in r["scored"]} == {"best"}
        assert r["excluded"] == {"control": 1, "state": 1}
        assert G.lane_of({"id": "z", "producer": "model:abc"}) == "content" and G.lane_of({"id": "z", "lane": "thought"}) == "thought"
        assert G.lane_of({"id": "z", "lane": "bogus"}) == "content"


def test_cycle_shadow_records_but_injects_nothing_active_injects_one_line():
    with env(MGD_GWT_MODE="shadow"):
        s = store()
        r = s.cycle(PROMPT, CANDS)
        assert r["mode"] == "shadow" and r["injected"] is False and r["line"] == ""
        assert s.get_state()["broadcast"] == ["best"]  # recorded for novelty
        assert s.cycle(PROMPT, CANDS)["scored"][0]["novelty"] < 1.0
    with env(MGD_GWT_MODE="active"):
        s = store()
        r = s.cycle(PROMPT, CANDS)
        assert r["injected"] is True and r["line"].startswith("GWT: ") and len(r["line"]) <= 260 and "[" in r["line"]
    with env(MGD_GWT_MODE="off"):
        s = store()
        r = s.cycle(PROMPT, CANDS)
        assert r["selected"] == [] and r["injected"] is False and s.get_state()["broadcast"] == []


def test_cycle_budget_trims_selection_and_nothing_wins_is_reachable():
    with env(MGD_GWT_MODE="shadow"):
        s = store()
        big = [{"id": "c%d" % i, "payload": "leihmich artikel verzeichnis bilder pfad assets items struktur ordner " + "x" * 400 + chr(97 + i)} for i in range(3)]
        r = s.cycle("leihmich artikel verzeichnis bilder pfad assets", big, budget_tokens=150)
        assert len(r["selected"]) == 1  # 400+ chars ~ 100+ tokens each
        r = s.cycle("voellig anderes thema gartenbau", CANDS)
        assert r["selected"] == [] and r["line"] == ""


def test_gap_gen0_is_identity_in_cycle_and_weights_rescale():
    with env(MGD_GWT_MODE="shadow"):
        a, b = store(), store(gap_staleness_w=0.5)
        va = a.cycle(PROMPT, CANDS)["scored"][0]["value"]
        vb = b.cycle(PROMPT, CANDS)["scored"][0]["value"]
        assert va == vb  # staleness UNKNOWN on a fresh window: nothing contributes
        for _ in range(60):
            b.record_broadcast(["other"])
        base = a.cycle(PROMPT, CANDS)["scored"][0]["value"]
        stale = b.cycle(PROMPT, CANDS)["scored"][0]["value"]
        assert stale > base and b.last_gap["measured"][2] >= 1


def test_state_lives_in_the_guest_db_and_survives_reopen():
    s = store()
    s.record_broadcast(["a:1", "b:2"])
    s.learn("frage thema alpha", ["a:1"], "a:1")
    s2 = G.Store(s.path)
    assert s2.get_state()["broadcast"] == ["a:1", "b:2"] and s2.get_state()["boosts"] and s2.get_state()["revision"] == 2
    c = sqlite3.connect(s.path)
    assert {r[0] for r in c.execute("select k from mgd_gwt_kv")} >= {"state"}


def test_status_shape_and_registry_health():
    with env(MGD_GWT_MODE=None, OMEGACV1_GWT_ATTRIBUTION=None, OMEGACV1_GWT_CREDIT=None):
        s = store()
        s.cycle(PROMPT, CANDS)
        st = s.status()
        assert st["mode"] == "shadow" and st["registry_problems"] == [] and st["lanes"]["competing"] == ["content", "percept", "thought"]
        assert st["attribution_on"] is True and st["credit_mode"] == "soft"
        assert st["state"]["broadcast"] == 1 and st["state"]["revision"] == 1 and st["null_ring"] == 0
        assert set(st["params"]) >= {"alpha_up", "alpha_down", "decay", "learn_min", "novelty_window", "gap_ignorance_w"}
        json.dumps(st)


def test_runs_next_to_the_real_guest_schema():
    if not SCRATCH_DB:
        return "skipped: no --db"
    s = G.Store(SCRATCH_DB)
    s.record_broadcast(["z:1"])
    c = sqlite3.connect(SCRATCH_DB)
    assert c.execute("select count(*) from mgd_gwt_kv").fetchone()[0] >= 1
    assert c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0] > 5  # the brain schema is there, ours is additive
    return "ok on %d tables" % c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0]


# ------------------------------------------------------------------ standalone runner
def main(argv):
    global SCRATCH_DB
    if "--db" in argv:
        SCRATCH_DB = argv[argv.index("--db") + 1]
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            d = fn()
            res[name[5:]] = ["PASS", d if isinstance(d, str) else ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
