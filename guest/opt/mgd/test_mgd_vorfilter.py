#!/usr/bin/env python3
"""Checks for mgd_vorfilter.py: the hub that hangs the further pre-stages (Vorraum route/draft, context fallback, rolling summary, recall, voice line) onto the GWT router and the ONE evaluation text. The main layer
gets only what is worth saying, in a bounded length, with secrets blacked out, and everything fails open. Written BEFORE the module. Stub model and fake pool, no network. pytest or standalone (JSON)."""
import json, os, sys, tempfile, threading, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_vorstufe as V
import mgd_vorfilter as VF

CANDS = [{"id": "c1", "text": "The omnipool listens on port 8799 and ranks free models per class."}, {"id": "c2", "text": "Unrelated note about goats."}]


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v):
        self.d[k] = v


def mk(replies=None, flags=(), **kw):
    calls, q, kv, d = [], list(replies or []), KV(), tempfile.mkdtemp(prefix="vf-")
    for f in flags:
        open(os.path.join(d, f), "w").close()

    def llm(model, system, prompt):
        calls.append({"model": model, "system": system, "prompt": prompt})
        r = q.pop(0) if q else "Antwort %d." % len(calls)
        if isinstance(r, Exception):
            raise r
        return r

    def fetch(path, body=None):
        return {"rang": [{"model": "m1", "provider": "p", "status": "ok", "p": 0.9, "lat": 1.0}]} if path == "/api/waehle" else {"ok": True}
    return VF.bauen(d, kv.get, kv.put, fetch=fetch, llm=llm, retrieve=kw.get("retrieve")), calls, kv, d


def names(res):
    return [n for n, _ in res["extras"]]


def test_a_quiet_turn_says_nothing_but_is_counted():
    vf, calls, _, _ = mk()
    r = vf.run("Was ist ein Thalamus?", CANDS, sid="s1")
    assert r["extras"] == [] and not calls and vf.status()["unterdrueckt"] >= 1, (r, vf.status())
    assert VF.auswertung_plus("lage", "denken", "GWT: x", [], 1200) == V.auswertung("lage", "denken", "GWT: x", 1200)     # no extras: identical to the old text


def test_the_money_rule_is_said_and_posted_to_the_router():
    vf, _, kv, _ = mk()
    r = vf.run("Soll ich Bitcoin kaufen?", [], sid="s1")
    assert names(r) == ["VORBEREITUNG"] and "GELD" in r["extras"][0][1], r
    import mgd_gwt_router as RT
    with tempfile.TemporaryDirectory() as d:
        s = G.Store(os.path.join(d, "u.db"))
        s.set_mode("active")
        rt = RT.Router(s)
        assert VF.register(RT) is True and VF.register(RT) is False                        # idempotent
        try:
            res = vf.post(rt, r)
            assert res and res["accepted"], res
            assert rt.post("epq", VF.KIND, "x", "spoof", 0.9)["reason"] == "wrong_producer"
        finally:
            RT.KINDS.pop(VF.KIND, None)


def test_the_mund_draft_reaches_the_evaluation_and_the_ledger_once():
    vf, calls, kv, _ = mk(["Ein Thalamus filtert Routine heraus."], flags=["MUND_AN"])
    r = vf.run("Was ist ein Thalamus?", [], sid="sA")
    assert names(r) == ["VORBEREITUNG"] and "ENTWURF" in r["extras"][0][1] and len(calls) == 1, r
    again = vf.run("Was ist ein Thalamus?", [], sid="sA")
    assert "RUECKGRIFF" not in names(again), again                                         # the producing session is not told about its own run
    other = vf.run("Was ist ein Thalamus?", [], sid="sB")
    assert "RUECKGRIFF" in names(other), other                                              # another session is, once
    assert "RUECKGRIFF" not in names(vf.run("Was ist ein Thalamus?", [], sid="sB"))


def test_context_fallback_only_when_the_thinking_pre_stage_gave_nothing():
    vf, _, _, _ = mk()
    r = vf.run("which port does the omnipool use to rank models", CANDS, sid="s1")
    assert "KONTEXT" in names(r), r
    with_denken = VF.auswertung_plus("", "DENKEN-BLOCK", "", r["extras"], 1200)
    without = VF.auswertung_plus("", "", "", r["extras"], 1200)
    assert "[KONTEXT]" not in with_denken and "[DENKEN] DENKEN-BLOCK" in with_denken and "[KONTEXT]" in without, (with_denken, without)


def test_rolling_summary_needs_its_switch_and_refreshes_in_the_background():
    with tempfile.TemporaryDirectory() as d:
        t = os.path.join(d, "t.jsonl")
        open(t, "w").write(json.dumps({"type": "user", "message": {"role": "user", "content": "Bau das Modul foo."}}) + "\n")
        vf, calls, kv, _ = mk(["Aufgabe: Modul foo bauen."])
        assert "VERLAUF" not in names(vf.run("Und weiter?", [], sid="s1", transcript=t)) and not calls            # switch off: nothing, no model
        vf, calls, kv, _ = mk(["Aufgabe: Modul foo bauen."], flags=["VERLAUF_AN"])
        vf.run("Und weiter?", [], sid="s1", transcript=t)                                                          # outside the allowed roots: never read
        assert not calls and vf.verlauf.holen("s1") == "", calls
        vf.transcript_roots = [os.path.realpath(d)]
        vf.run("Und weiter?", [], sid="s1", transcript=t)                                                          # first look: refresh starts, nothing to say yet
        for _ in range(50):
            if vf.verlauf.holen("s1"):
                break
            time.sleep(0.05)
        assert vf.verlauf.holen("s1") == "Aufgabe: Modul foo bauen."
        r = vf.run("Und weiter?", [], sid="s1", transcript=t)
        assert "VERLAUF" in names(r) and "Modul foo" in dict(r["extras"])["VERLAUF"], r


def test_voice_turn_gets_the_speech_line():
    vf, _, _, _ = mk()
    r = vf.run("Hey Frankenstein, wie arbeitet der Okulus beim Hoeren", CANDS, sid="s1", kanal="sprache")
    assert "SPRACHE" in names(r) and "max 3 Saetze" in dict(r["extras"])["SPRACHE"], r
    assert "SPRACHE" not in names(vf.run("Wie arbeitet der Okulus beim Hoeren?", CANDS, sid="s1"))


def test_length_is_bounded_secrets_are_blacked_out_and_signals_are_not_repeated():
    extras = [("VORBEREITUNG", "ROUTE claude | GELD: " + "x" * 400 + " token=abc123SECRET"), ("RUECKGRIFF", "y" * 400), ("KONTEXT", "z" * 400)]
    out = VF.auswertung_plus("L" * 500, "D" * 700, "GWT: [okulus:urteil k] a | [vorraum:vorbereitung k] doppelt | [immune:unit_down u] down", extras, 1200)
    assert len(out) <= 1200 and "abc123SECRET" not in out, len(out)
    assert out.count("[VORBEREITUNG]") == 1 and "doppelt" not in out and "[LAGE]" in out and "[DENKEN]" in out, out
    extra_chars = sum(len(l) for l in out.splitlines() if l.startswith(("[VORBEREITUNG]", "[RUECKGRIFF]", "[KONTEXT]")))
    assert extra_chars <= VF.EXTRA_MAX + 3 * 20, extra_chars                                  # the extras share a small, fixed part of the text


def test_everything_fails_open_and_the_switch_stops_it_all():
    vf, _, _, d = mk()
    vf.vorraum.vorbereiten = lambda p: 1 / 0
    vf.ledger.briefing = lambda s: 1 / 0
    r = vf.run("Soll ich Bitcoin kaufen?", CANDS, sid="s1")
    assert r["extras"] == [] and r["errors"], r                                              # nothing raised, the errors are listed
    open(os.path.join(d, "AUS"), "w").close()
    vf2, _, _, d2 = mk(flags=["AUS"])
    assert vf2.run("Soll ich Bitcoin kaufen?", CANDS, sid="s1")["extras"] == []


def test_job_has_a_deadline_and_runs_alongside():
    vf, _, _, _ = mk()
    vf.vorraum.vorbereiten = lambda p: time.sleep(3) or {"line": "x", "geld": True, "entwurf": None, "entscheid": "claude", "grund": "geld", "klasse": "de"}
    t0 = time.time()
    job = vf.start("Soll ich Bitcoin kaufen?", [], sid="s1")
    r = job.ergebnis(0.3)
    assert time.time() - t0 < 1.5 and r["extras"] == [] and "timeout" in r["errors"], r


def test_builder_wires_the_pool_roles_and_outcomes_back():
    seen = []
    kv, d = KV(), tempfile.mkdtemp(prefix="vf-")
    open(os.path.join(d, "MUND_AN"), "w").close()

    def fetch(path, body=None):
        seen.append(path)
        return {"rang": [{"model": "m1", "provider": "p", "status": "ok", "p": 0.9, "lat": 1.0}]} if path == "/api/waehle" else {"ok": True}
    vf = VF.bauen(d, kv.get, kv.put, fetch=fetch, llm=lambda m, s, p: "Eine Antwort.")
    assert names(vf.run("Was ist ein Thalamus?", [], sid="s")) == ["VORBEREITUNG"]
    assert "/api/waehle" in seen and "/api/lerne" in seen, seen                                # the draft went through the pool's ranking and its outcome went back
    nomodel = VF.bauen(d, kv.get, kv.put)
    assert nomodel.run("Soll ich Bitcoin kaufen?", [], sid="s")["extras"]                     # without any model the mechanical parts still work


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_vorfilter.py")).read().lower()
    for bad in ("http://", "https://", "integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp", "subprocess"):
        assert bad not in src, bad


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
