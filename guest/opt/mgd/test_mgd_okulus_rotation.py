#!/usr/bin/env python3
"""Acceptance checks for mgd_okulus_rotation.py: depth from thalamus numbers, rotation over ALL healthy models with breakers, provider spread, ranking cache when the pool hangs, last resort without a model.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON). Models and the pool are stubs; the clock is injected (no sleeping)."""
import json, os, shutil, socket, sys, tempfile, time, traceback, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_okulus_rotation as R

KEEP = []


def rang(*modelle):
    """(provider, model, p, lat) -> pool ranking rows"""
    return [{"provider": p, "model": m, "p": pp, "lat": lat, "status": "ok"} for p, m, pp, lat in modelle]


class Welt:
    """a pool + models stub with a manual clock: llm() advances the clock by the latency the script says"""

    def __init__(self, rangs, verhalten=None, t0=100000.0):
        self.kw = []
        self.t, self.rangs, self.verhalten, self.calls, self.fetches, self.lernt = [t0], rangs, verhalten or {}, [], [], []
        self.pool_haengt = False

    def clock(self):
        return self.t[0]

    def fetch(self, klasse):
        self.fetches.append(klasse)
        if self.pool_haengt:
            raise socket.timeout("timed out")
        return self.rangs.get(klasse, [])

    def llm(self, modell, system, prompt, timeout, **kw):
        self.calls.append((modell, timeout)); self.kw.append(kw)
        v = self.verhalten.get(modell, ("ok", 1.0))
        art, dauer = v if not callable(v) else v()
        self.t[0] += min(dauer, timeout)                                                          # a real call is cut at its time limit
        if art == "429":
            raise urllib.error.HTTPError("u", 429, "rate", {}, None)
        if art == "500":
            raise urllib.error.HTTPError("u", 503, "down", {}, None)
        if art == "401":
            raise urllib.error.HTTPError("u", 401, "no", {}, None)
        if art == "timeout":
            raise socket.timeout("timed out")
        if art == "murks":
            return "kein json hier"
        return '{"urteil": {"kurz": "ok"}}'

    def rot(self, **kw):
        return R.Rotation(self.fetch, self.llm, lerne=lambda *a: self.lernt.append(a), clock=self.clock, **kw)


def parse(t):
    try:
        d = json.loads(t)
        return d if d.get("urteil", {}).get("kurz") else None
    except ValueError:
        return None


def test_depth_is_mechanical_flach_mittel_tief():
    S = lambda **k: R.signale_aus(k.pop("v", None), jetzt=k.pop("jetzt", 12 * 3600 + time.mktime((2026, 12, 16, 0, 0, 0, 0, 0, -1))), **k)      # noqa: E731
    assert R.tiefe_bestimmen(S())[0] == "flach"                                                    # heartbeat / nothing
    v_rel = {"bedeutsam": True, "burst": False, "lernt": False, "kanaele": {"kamera-tor/kamera_neu": {"z": 3.4, "relay": True, "burst": False}}, "kopplung": {"je_geraet": {"Kamera Tor": "beide_abweichend"}}}
    assert R.tiefe_bestimmen(S(v=v_rel))[0] == "mittel"                                            # a channel deviates, nothing dramatic
    assert R.tiefe_bestimmen(S(neu_n=2))[0] == "mittel" and R.tiefe_bestimmen(S(offene_n=3))[0] == "mittel"
    assert R.tiefe_bestimmen(S(offene_n=2))[0] == "flach"
    v_burst = dict(v_rel, burst=True)
    assert R.tiefe_bestimmen(S(v=v_burst)) == ("tief", "burst")
    v_wid = dict(v_rel, kopplung={"je_geraet": {"Kamera Tor": "nur_gehoer_abweichend", "Kamera Zufahrt": "beide_ueblich"}})
    assert R.tiefe_bestimmen(S(v=v_wid))[0] == "tief"                                              # contradiction between seeing and hearing of ONE device
    assert R.tiefe_bestimmen(S(v=v_rel, ueberraschung=True))[0] == "tief" and R.tiefe_bestimmen(S(ueberraschung=True))[0] == "flach"      # surprise alone is no reason, on top of a deviation it is
    assert R.tiefe_bestimmen(S(interaktion=True))[0] == "tief"
    mittag = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))
    nacht = time.mktime((2026, 12, 16, 2, 0, 0, 0, 0, -1))
    assert R.tiefe_bestimmen(R.signale_aus(None, texte=["Kamera Tor: Person nah"], jetzt=mittag))[0] == "flach"          # a person at noon is no depth by itself
    assert R.tiefe_bestimmen(R.signale_aus(None, texte=["Kamera Tor: Person nah"], jetzt=nacht)) == ("tief", "person nachts")
    assert R.tiefe_bestimmen(R.signale_aus(None, texte=["Kamera Tor: niemand, keine Person"], jetzt=nacht))[0] == "flach"
    assert R.tiefe_bestimmen(R.signale_aus(dict(v_rel, bedeutsam=False, lernt=True), jetzt=mittag))[0] == "mittel"          # still learning its normal: a normal reflection


def test_depth_picks_the_class_and_the_speed_weighting():
    w = Welt({"json": rang(("groq", "schnell", 0.60, 0.5), ("nvidia", "langsam-gut", 0.80, 40.0)), "reason": rang(("groq", "schnell", 0.60, 0.5), ("nvidia", "langsam-gut", 0.80, 40.0))})
    r = w.rot()
    flach, _ = r.kandidaten("json", "flach")
    tief, _ = r.kandidaten("reason", "tief")
    assert flach[0][0] == "schnell" and tief[0][0] == "langsam-gut", (flach, tief)               # a routine reflection takes the fast one, a deep one the best one
    res = w.rot().denke("kopf", "flach", "S", "P", parse)
    assert res["klasse"] == "json" and res["tiefe"] == "flach" and w.fetches[0] == "json"
    w2 = Welt({"reason": rang(("nvidia", "r1", 0.7, 3.0)), "json": rang(("groq", "j1", 0.9, 1.0))})
    assert w2.rot().denke("kopf", "tief", "S", "P", parse)["klasse"] == "reason"


def test_rotation_tries_all_models_not_only_three_then_the_neighbour_class():
    modelle = [("groq", "m%02d" % i, 0.9 - i * 0.01, 1.0) for i in range(12)]
    w = Welt({"json": rang(*modelle), "de": rang(("nvidia", "de1", 0.5, 1.0)), "reason": []}, {m[1]: ("500", 1.0) for m in modelle})
    res = w.rot().denke("aussen-a", "flach", "S", "P", parse, budget_s=500)
    assert res["erg"] is not None and res["modell"] == "de1" and res["klasse"] == "de", res
    assert len([c for c in w.calls if c[0].startswith("m")]) == 12, w.calls                         # ALL twelve, not three
    assert [x["fehler"] for x in res["versuche"]][:12] == ["5xx"] * 12 and len(res["versuche"]) == 13


def test_429_cools_the_model_down_and_it_comes_back_after_the_pause():
    w = Welt({"json": rang(("groq", "a", 0.9, 1.0), ("nvidia", "b", 0.5, 1.0))}, {"a": ("429", 0.5)})
    r = w.rot()
    first = r.denke("kopf", "flach", "S", "P", parse)
    assert first["modell"] == "b" and first["versuche"][0]["fehler"] == "429"
    n = len(w.calls)
    r.denke("kopf", "flach", "S", "P", parse)
    assert all(c[0] != "a" for c in w.calls[n:]), w.calls[n:]                                      # resting: not asked again
    w.t[0] += 91.0 + 120.0                                                                         # past the 90 s pause
    w.verhalten["a"] = ("ok", 1.0)
    again = r.denke("kopf", "flach", "S", "P", parse)
    assert again["modell"] == "a", again                                                           # healthy again, best again
    assert [x for x in w.lernt if x[2] == "a" and x[3] is False] == [], w.lernt                     # a 429 is no verdict on the model: not reported as a failure
    assert any(x[2] == "b" and x[3] is True and x[1] == "nvidia" for x in w.lernt), w.lernt          # a success is reported to the pool, with its provider
    w3 = Welt({"json": rang(("groq", "x", 0.9, 1.0))}, {"x": ("500", 1.0)})
    w3.rot().denke("kopf", "flach", "S", "P", parse)
    assert w3.lernt and w3.lernt[0][1:4] == ("groq", "x", False), w3.lernt                          # a real failure is


def test_breaker_doubles_and_distinguishes_error_kinds():
    w = Welt({"json": rang(("groq", "a", 0.9, 1.0))}, {"a": ("timeout", 2.0)})
    r = w.rot()
    r.denke("kopf", "flach", "S", "P", parse)
    b1 = r.kuehl["a"]["bis"] - w.clock()
    w.t[0] += b1 + 1
    r.denke("kopf", "flach", "S", "P", parse)
    b2 = r.kuehl["a"]["bis"] - w.clock()
    assert b2 > b1 * 1.5, (b1, b2)
    assert R.fehlerart(urllib.error.HTTPError("u", 401, "x", {}, None)) == "auth" and R.fehlerart(urllib.error.HTTPError("u", 502, "x", {}, None)) == "5xx"
    assert R.fehlerart(urllib.error.URLError(socket.timeout("timed out"))) == "timeout" and R.fehlerart(ValueError("boom")) == "fehler"
    w2 = Welt({"json": rang(("groq", "a", 0.9, 1.0))}, {"a": ("murks", 1.0)})
    r2 = w2.rot()
    assert r2.denke("kopf", "flach", "S", "P", parse)["versuche"][0]["fehler"] == "kein_json" and r2.kuehl["a"]["art"] == "kein_json"


def test_all_models_fail_gives_the_marked_verdict_without_a_model():
    w = Welt({k: rang(("groq", "a", 0.9, 1.0), ("nvidia", "b", 0.5, 1.0)) for k in ("json", "de", "reason")}, {"a": ("429", 0.2), "b": ("500", 0.2)})
    res = w.rot().denke("kopf", "tief", "S", "P", parse)
    assert res["erg"] is None and res["fallback"] is True
    sig = R.signale_aus({"bedeutsam": True, "burst": False, "kanaele": {"x/kamera_neu": {"z": 4.0, "relay": True}}, "kopplung": {"je_geraet": {"Kamera Tor": "nur_gehoer_abweichend"}}}, texte=[], jetzt=0.0)
    u = R.urteil_ohne_modell("Einfahrt", sig, "Vorstufe: Kamera-Neuheit z +4")
    assert u["urteil"]["kurz"].startswith("[ohne Modell]") and u["urteil"]["relevanz"] <= 0.5 and u["urteil"]["lage"] == "unklar" and u["zusammenschau"]["verhaeltnis"] == "nur_gehoer", u
    assert u["moeglichkeiten"] == [] and u["bewertung"] == [] and u["lehre"] is None                 # no invented readings, no learning from a verdict without a model
    # nothing at all: no pool, no cache -> still no exception and an empty result
    w2 = Welt({})
    w2.pool_haengt = True
    r2 = w2.rot().denke("kopf", "mittel", "S", "P", parse)
    assert r2["erg"] is None and r2["fallback"] and r2["rangliste"] == "leer"


def test_pool_hangs_the_cached_ranking_carries_on_and_survives_a_restart():
    d = tempfile.mkdtemp(prefix="okurot-")
    KEEP.append(d)
    pfad = os.path.join(d, "rang.json")
    w = Welt({"json": rang(("groq", "a", 0.9, 1.0))})
    r = w.rot(cache_pfad=pfad)
    assert r.denke("kopf", "flach", "S", "P", parse)["rangliste"] == "frisch" and os.path.exists(pfad)
    w.pool_haengt = True
    w.t[0] += 600.0                                                                                # the cache is stale, the pool does not answer
    res = r.denke("kopf", "flach", "S", "P", parse)
    assert res["modell"] == "a" and res["rangliste"] == "cache" and r.stat["cache_genutzt"] >= 1, res
    r2 = w.rot(cache_pfad=pfad)                                                                    # new process, pool still hanging: the file brings the ranking back
    assert r2.denke("kopf", "flach", "S", "P", parse)["modell"] == "a"
    w.t[0] += 7 * 3600
    assert r2.denke("kopf", "flach", "S", "P", parse)["rangliste"] == "cache_alt"                  # very old, but better than nothing, and it says so


def test_provider_spread_demotes_the_provider_another_stage_is_using():
    w = Welt({"json": rang(("groq", "g1", 0.80, 1.0), ("groq", "g2", 0.79, 1.0), ("nvidia", "n1", 0.785, 1.0))})
    r = w.rot()
    first, _ = r.kandidaten("json", "flach")
    assert first[0] == ("g1", "groq")
    r.inflight["groq"] = 1                                                                         # another stage is calling groq right now
    spread, _ = r.kandidaten("json", "flach")
    assert spread[0] == ("n1", "nvidia") and [m for m, _p in spread][1:] == ["g1", "g2"], spread
    r.inflight["groq"] = 0
    r.denke("aussen-a", "flach", "S", "P", parse)                                                  # a call just made at groq: the next stage prefers nvidia for a while
    nxt, _ = r.kandidaten("json", "flach")
    assert nxt[0][1] == "nvidia", nxt
    w.t[0] += R.ANBIETER_FENSTER_S + 1
    assert r.kandidaten("json", "flach")[0][0][1] == "groq"


def test_time_budget_per_tick_is_kept():
    w = Welt({"json": rang(*[("groq", "m%d" % i, 0.9 - i * 0.01, 1.0) for i in range(10)])}, {"m%d" % i: ("timeout", 20.0) for i in range(10)})
    res = w.rot().denke("kopf", "flach", "S", "P", parse)
    assert res["erg"] is None and res["ms"] <= R.BUDGET_S["flach"] * 1000 and 4 <= len(res["versuche"]) <= int(R.BUDGET_S["flach"] / R.MIN_VERSUCH_S), (res["ms"], len(res["versuche"]))
    assert max(t for _m, t in w.calls) <= R.VERSUCH_S["flach"] and all(t <= R.BUDGET_S["flach"] for _m, t in w.calls)


def test_banned_models_are_left_out_and_results_are_reported_to_the_pool():
    w = Welt({"json": rang(("groq", "gesperrt", 0.99, 1.0), ("groq", "gut", 0.5, 1.0))})
    r = w.rot(skip=lambda: {"gesperrt"})
    res = r.denke("kopf", "flach", "S", "P", parse)
    assert res["modell"] == "gut" and all(c[0] != "gesperrt" for c in w.calls)
    assert w.lernt and w.lernt[-1][0] == "json" and w.lernt[-1][3] is True, w.lernt
    st = r.status()
    assert st["letzte"]["kopf"]["modell"] == "gut" and st["stat"]["erfolge"] == 1 and "kuehl" in st


def test_the_rotation_never_raises_and_never_holds_a_key():
    boom = R.Rotation(lambda k: (_ for _ in ()).throw(RuntimeError("pool kaputt")), lambda *a: (_ for _ in ()).throw(RuntimeError("llm kaputt")), clock=time.time)
    res = boom.denke("kopf", "tief", "S", "P", parse)
    assert res["fallback"] is True
    src = open(os.path.join(HERE, "mgd_okulus_rotation.py")).read()
    assert "print(" not in src and "logging" not in src                                           # nothing is printed or logged here, so no key can leak through this module
    fake = tempfile.mkdtemp(prefix="okurot-")
    KEEP.append(fake)
    kf = os.path.join(fake, "omni.key")
    open(kf, "w").write("geheim-test-key-123\n")
    w = Welt({"json": rang(("groq", "a", 0.9, 1.0))})
    r = w.rot()
    r.denke("kopf", "flach", "S", "P", parse)
    assert "geheim-test-key" not in json.dumps(r.status()) and callable(R.llm_bauen("http://127.0.0.1:1", kf))


def test_three_stages_do_not_pile_onto_the_same_provider_at_the_same_time():
    import threading
    w = Welt({"json": rang(("groq", "g1", 0.80, 1.0), ("nvidia", "n1", 0.79, 1.0), ("openrouter", "o1", 0.78, 1.0))})
    gleichzeitig, maxi, lock = {}, {}, threading.Lock()

    def llm(modell, system, prompt, timeout, **kw):
        with lock:
            gleichzeitig[modell] = gleichzeitig.get(modell, 0) + 1
            maxi[modell] = max(maxi.get(modell, 0), gleichzeitig[modell])
        time.sleep(0.15)
        with lock:
            gleichzeitig[modell] -= 1
        return '{"urteil": {"kurz": "ok"}}'
    r = R.Rotation(w.fetch, llm, clock=time.time)
    ts = [threading.Thread(target=lambda n=n: r.denke(n, "flach", "S", "P", parse)) for n in ("kopf", "aussen-a", "aussen-b")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert max(maxi.values()) == 1 and len(maxi) == 3, maxi                                       # each stage got a different model/provider while the others were calling


def test_time_limits_are_short_and_at_least_four_attempts_fit_into_a_routine_budget():
    assert R.BUDGET_S["flach"] >= 4 * R.VERSUCH_S["flach"] and R.BUDGET_S["mittel"] >= 4 * R.VERSUCH_S["mittel"] and R.VERSUCH_S["flach"] <= 15 and R.VERSUCH_S["mittel"] <= 25
    w = Welt({"json": rang(*[("p%d" % (i % 3), "m%d" % i, 0.9 - i * 0.01, 5.0) for i in range(8)])}, {"m%d" % i: ("timeout", None) for i in range(8)})
    w.verhalten = {m: ("timeout", R.VERSUCH_S["flach"]) for m in w.verhalten}
    res = w.rot().denke("kopf", "flach", "S", "P", parse)
    assert res["erg"] is None and len(res["versuche"]) >= 4, len(res["versuche"])                    # the measured failure was: two attempts of 45 s and the budget was gone
    assert all(t <= R.VERSUCH_S["flach"] for _m, t in w.calls) and res["ms"] <= (R.BUDGET_S["flach"] + 1) * 1000


def test_max_tokens_and_the_answer_size_follow_the_depth():
    w = Welt({"json": rang(("groq", "a", 0.9, 1.0)), "de": rang(("groq", "a", 0.9, 1.0)), "reason": rang(("groq", "a", 0.9, 1.0))})
    for tiefe in R.TIEFEN:
        w.rot().denke("kopf", tiefe, "S", "P", parse)
    assert [k["max_tokens"] for k in w.kw] == [R.MAX_TOKENS[t] for t in R.TIEFEN] and R.MAX_TOKENS["flach"] < R.MAX_TOKENS["mittel"] < R.MAX_TOKENS["tief"] <= 1800
    assert R.MAX_TOKENS["flach"] >= 900 and R.MAX_TOKENS["mittel"] >= 1000          # measured live: at 500 reasoning models cut the JSON off (2 of 4 answers), at 900 and more 12 of 12 were whole


def test_a_time_out_demotes_the_provider_and_the_measured_latency_sets_order_and_limit():
    w = Welt({"json": rang(("groq", "g-slow", 0.80, 3.0), ("groq", "g2", 0.79, 3.0), ("nvidia", "n1", 0.70, 3.0))}, {"g-slow": ("timeout", 12.0), "g2": ("ok", 2.0), "n1": ("ok", 4.0)})
    r = w.rot()
    first = r.denke("kopf", "flach", "S", "P", parse)
    assert first["versuche"][0]["modell"] == "g-slow" and first["versuche"][0]["fehler"] == "timeout"
    assert first["modell"] == "n1", first["versuche"]                                              # after the time-out the next attempt went to ANOTHER provider (groq is demoted), not to the groq sibling
    w.t[0] += 200
    again = r.denke("kopf", "flach", "S", "P", parse)
    assert again["versuche"][0]["modell"] != "g-slow" and again["erg"] is not None, again["versuche"]    # the model that hung is not tried first again (track record), a proven or fresh fast one is
    assert r.eigen["n1"]["ok"] == 1 and 3.0 < r.eigen["n1"]["lat"] < 5.0 and r.eigen["g-slow"]["ok"] == 0
    assert 8.0 <= r.limit("n1", "flach", 100.0) <= 14.0 and r.limit("unbekannt", "flach", 100.0) == R.VERSUCH_S["flach"] and r.limit("n1", "flach", 5.0) == 5.0      # learned limit, default for strangers, never more than the budget left


def test_success_rate_with_a_model_stays_above_80_percent_when_most_of_the_pool_hangs():
    import random
    rnd = random.Random(7)
    modelle = [("p%d" % (i % 4), "m%02d" % i, 0.9 - i * 0.01, rnd.choice([3.0, 20.0, 50.0])) for i in range(14)]
    gut = set(rnd.sample([m[1] for m in modelle], 4))                                              # only 4 of 14 answer; the others hang (as measured live: 7 of 9 timed out)
    w = Welt({k: rang(*modelle) for k in ("json", "de", "reason")}, {m[1]: (("ok", 2.5) if m[1] in gut else ("timeout", R.VERSUCH_S["mittel"])) for m in modelle})
    r = w.rot()
    erfolg = 0
    for i in range(60):
        w.t[0] += 31.0
        res = r.denke(("kopf", "aussen-a", "aussen-b")[i % 3], ("flach", "mittel")[i % 2], "S", "P", parse)
        erfolg += res["erg"] is not None
    assert erfolg / 60 >= 0.9, erfolg                                                              # the track record and the breakers find the working models and keep them
    assert w.verhalten and sum(1 for m, _t in w.calls if m in gut) > len(w.calls) / 2             # most calls end up at the models that answer


def test_the_track_record_survives_a_restart():
    d = tempfile.mkdtemp(prefix="okurot-")
    KEEP.append(d)
    pfad = os.path.join(d, "rang.json")
    w = Welt({"json": rang(("groq", "a", 0.9, 3.0), ("nvidia", "b", 0.6, 5.0))}, {"a": ("timeout", 12.0), "b": ("ok", 3.0)})
    w.rot(cache_pfad=pfad).denke("kopf", "flach", "S", "P", parse)
    r2 = w.rot(cache_pfad=pfad)
    assert r2.eigen["b"]["ok"] == 1 and r2.eigen["a"]["ok"] == 0 and r2.eigen["a"]["n"] == 1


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
