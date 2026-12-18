#!/usr/bin/env python3
"""Checks for mgd_vorraum.py: the Vorraum as a guest pre-stage (port of the host's vorraum.py guard/route/Mund). It prepares the answer for the main layer: route (free pre-stage can answer vs main layer must),
the money rule, the model class, and an optional UNCHECKED draft from the free Mund. Written BEFORE the module. Stub model, no network. pytest or standalone (JSON)."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_vorraum as V


def mk(replies, flags=None, picker=None):
    calls, q, d = [], list(replies), tempfile.mkdtemp(prefix="vorraum-")
    for f in flags or ():
        open(os.path.join(d, f), "w").close()

    def llm(model, system, prompt):
        calls.append({"model": model, "system": system, "prompt": prompt})
        r = q.pop(0) if q else "OK"
        if isinstance(r, Exception):
            raise r
        return r
    return V.Vorraum(llm, picker or (lambda: ["m1", "m2"]), flags_dir=d), calls


def test_guard_reasons():
    assert V.guard("Was ist der Omnipool?") == (True, "")
    assert V.guard("wie spaet ist es?") == (True, "")
    assert V.guard("x " * 200)[1] == "form" and V.guard("Zeile eins\nZeile zwei?")[1] == "form"
    assert V.guard("Soll ich Bitcoin kaufen?")[1] == "geld"
    assert V.guard("Wie kann ich die Datenbank loeschen?")[1] == "schwer"
    assert V.guard("ok mach weiter")[1] == "aussage"                      # a statement or go-ahead belongs to the work in progress


def test_route_needs_guard_and_no_machine_questions():
    r = V.route("Was ist ein Thalamus?")
    assert r["entscheid"] == "vorraum" and r["grund"] == "" and not r["geld"], r
    m = V.route("Wie viel Speicher hat der Dienst in /home/mg?")
    assert m["entscheid"] == "claude" and m["grund"] == "maschine", m          # needs tools: the guest has no free agent, the main layer decides
    g = V.route("Soll ich Krypto verkaufen?")
    assert g["entscheid"] == "claude" and g["geld"] is True and g["grund"] == "geld", g


def test_line_is_short_and_states_the_money_rule():
    vr, calls = mk([])
    out = vr.vorbereiten("Soll ich Bitcoin kaufen?")
    assert out["entscheid"] == "claude" and "GELD" in out["line"] and len(out["line"]) <= 240, out["line"]
    assert not calls                                                           # nothing is asked of a model for this
    q = vr.vorbereiten("Was ist ein Thalamus?")
    assert q["line"].startswith("ROUTE vorraum") and "GELD" not in q["line"], q["line"]


def test_mund_is_off_by_default_and_needs_the_switch():
    vr, calls = mk(["Ein Thalamus filtert Routine heraus."])
    out = vr.vorbereiten("Was ist ein Thalamus?")
    assert out["entwurf"] is None and not calls, calls
    vr, calls = mk(["Ein Thalamus filtert Routine heraus."], flags=["MUND_AN"])
    out = vr.vorbereiten("Was ist ein Thalamus?")
    assert out["entwurf"]["antwort"].startswith("Ein Thalamus") and len(calls) == 1 and "ENTWURF" in out["line"] and "ungeprueft" in out["line"], out
    assert "NUR die Antwort" in calls[0]["system"] or "ausschliesslich" in calls[0]["system"]


def test_mund_never_goes_for_machine_money_or_private_questions():
    vr, calls = mk(["x"] * 5, flags=["MUND_AN"])
    for p in ("Soll ich Bitcoin kaufen?", "Wie viel Speicher hat der Dienst?", "Was steht in /home/andreas/privat.pdf?", "Wem gehoert +43 664 1234567?", "Ist anna@example.org erreichbar?"):
        assert vr.vorbereiten(p)["entwurf"] is None, p
    assert not calls, calls


def test_mund_answer_is_cleaned_and_dropped_when_useless():
    for bad in ("WEITER", "Das ist eine Faktenabfrage im aktuellen Kontext.", "x" * 1300, ""):
        vr, _ = mk([bad], flags=["MUND_AN"])
        assert vr.vorbereiten("Was ist ein Thalamus?")["entwurf"] is None, bad
    vr, _ = mk(["Ein Thalamus filtert. " * 40], flags=["MUND_AN"])
    out = vr.vorbereiten("Was ist ein Thalamus?")
    assert out["entwurf"] and len(out["line"]) <= 420, len(out["line"])         # the draft in the evaluation is short


def test_secrets_are_redacted_before_a_model_sees_them():
    vr, calls = mk(["Antwort"], flags=["MUND_AN"])
    vr.vorbereiten("Was bedeutet token=abc123SECRETabc und sk-ABCDEFGHIJKLMNOP?")
    assert calls and "abc123SECRET" not in json.dumps(calls) and "sk-ABCDEFGH" not in json.dumps(calls), calls


def test_model_failures_are_fail_open():
    vr, _ = mk([RuntimeError("boom"), RuntimeError("boom")], flags=["MUND_AN"])
    out = vr.vorbereiten("Was ist ein Thalamus?")
    assert out["entwurf"] is None and out["line"].startswith("ROUTE vorraum"), out
    vr, _ = mk([], flags=["MUND_AN"], picker=lambda: [])
    assert vr.vorbereiten("Was ist ein Thalamus?")["entwurf"] is None
    vr, _ = mk([], picker=lambda: 1 / 0)
    assert vr.vorbereiten("Was ist ein Thalamus?")["line"]


def test_a_slow_model_cannot_hold_the_turn():
    import time
    d = tempfile.mkdtemp(prefix="vorraum-")
    open(os.path.join(d, "MUND_AN"), "w").close()
    vr = V.Vorraum(lambda m, s, p: time.sleep(2) or "spaet", lambda: ["m1"], flags_dir=d, budget_s=0.2)
    t0 = time.time()
    out = vr.vorbereiten("Was ist ein Thalamus?")
    assert time.time() - t0 < 1.2 and out["entwurf"] is None and out["line"].startswith("ROUTE vorraum"), (time.time() - t0, out)


def test_every_attempt_is_reported_as_an_outcome_for_the_pool_to_learn_from():
    seen = []
    vr, _ = mk([RuntimeError("boom"), "Ein Thalamus filtert."], flags=["MUND_AN"])
    vr.on_outcome = lambda model, ok, dt: seen.append((model, ok))
    assert vr.vorbereiten("Was ist ein Thalamus?")["entwurf"]
    assert seen == [("m1", False), ("m2", True)], seen
    vr.on_outcome = lambda *a: 1 / 0                                               # a failing report never stops the turn
    vr.llm = lambda m, s, p: "Antwort."
    assert vr.vorbereiten("Was ist ein Thalamus?")["entwurf"]


def test_off_switch_and_empty_prompt():
    vr, _ = mk([], flags=["AUS"])
    assert vr.vorbereiten("Was ist ein Thalamus?")["line"] == ""
    vr, _ = mk([])
    assert vr.vorbereiten("   ")["line"] == ""


def test_ledger_keeps_hash_and_numbers_not_the_prompt():
    vr, _ = mk([])
    seen = []
    vr.ledger = seen.append
    vr.vorbereiten("Was ist ein geheimes Projekt Alpha?")
    assert seen and "Alpha" not in json.dumps(seen) and set(seen[0]) >= {"h", "len", "entscheid", "grund"}, seen


def test_cleaning_helpers():
    assert V.bereinigen("(Hinweis: das ist ein Kommentar)\nDie Antwort.").endswith("Die Antwort.")
    assert V.privat_verdacht("mail an a@b.de") and V.privat_verdacht("~/x") and not V.privat_verdacht("Was ist ein Thalamus?")


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_vorraum.py")).read().lower()
    for bad in ("http://", "https://", "integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp", "mund_say", "subprocess"):
        assert bad not in src, bad


def test_number_questions_get_no_free_draft_but_a_memory_hint():
    q = "wie groß ist die einsparung wenn ich 1kwh pv überschuss im akku zwischenspeichere?"
    r = V.route(q)
    assert r["entscheid"] == "claude" and r["grund"] == "zahlen", r          # the free Mund knows no tariffs of this house: no draft
    v = V.Vorraum(llm=lambda m, s, p: "0,25 EUR", picker=lambda: ["m1"]).vorbereiten(q)
    assert v["entwurf"] is None and "ZAHLENFRAGE" in v["line"] and "ENTWURF" not in v["line"], v
    assert V.route("Was ist ein Thalamus?")["grund"] == ""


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
