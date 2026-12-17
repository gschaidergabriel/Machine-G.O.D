#!/usr/bin/env python3
"""Checks for mgd_sprachvorstufe.py: the TEXT side of the host's voice mode pre-stage (gespraechsmodus.py wake/end words, voice_retrieval.kontext_fuer with a hard time budget, frei_gespraech sentence streaming).
Microphone, speech recognition and speaker stay on the host (hardware); what arrives here is text. Written BEFORE the module. No model, no network. pytest or standalone (JSON)."""
import json, os, sys, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_sprachvorstufe as SV


def test_wake_end_filler_and_shortness():
    n = SV.normalisiere("Hey Frankenstein, aehm, wie ist der Stand beim Okulus?")
    assert n["wake"] and not n["ende"] and n["text"] == "wie ist der Stand beim Okulus?" and not n["kurz"], n
    assert SV.normalisiere("ok das reicht")["ende"] and SV.normalisiere("Beende bitte das Gespraech")["ende"]
    assert SV.normalisiere("ja")["kurz"] and SV.normalisiere("")["kurz"] and SV.normalisiere(None)["text"] == ""
    assert not SV.normalisiere("Was ist ein Thalamus eigentlich")["ende"]


def test_context_has_a_hard_time_budget_and_skips_short_utterances():
    calls = []

    def schnell(u):
        calls.append(u)
        return [{"id": "c1", "text": "Der Okulus filtert Sehen und Hoeren vor."}]

    def langsam(u):
        time.sleep(2)
        return [{"id": "c1", "text": "Der Okulus filtert Sehen und Hoeren vor."}]
    assert SV.kontext_fuer("ja", schnell) == "" and not calls                                   # fewer than 4 words: no retrieval at all
    assert "c1" in SV.kontext_fuer("Wie arbeitet der Okulus beim Hoeren", schnell)
    t0 = time.time()
    assert SV.kontext_fuer("Wie arbeitet der Okulus beim Hoeren", langsam, budget_ms=200) == "" and time.time() - t0 < 1.0
    assert SV.kontext_fuer("Wie arbeitet der Okulus beim Hoeren", lambda u: 1 / 0) == ""      # a failing source never raises


def test_sprechbar_removes_what_cannot_be_spoken():
    t = "## Ergebnis\n- **Punkt eins** ist fertig.\n```python\nprint(1)\n```\nSiehe https://example.org/x fuer Details. Zweiter Satz. Dritter Satz. Vierter Satz. Fuenfter Satz."
    s = SV.sprechbar(t, max_saetze=3)
    assert "```" not in s and "print" not in s and "http" not in s and "**" not in s and "#" not in s, s
    assert "Link" in s and "Code" in s and s.count(".") <= 4 and len(s) <= 320, s
    assert SV.sprechbar("") == "" and SV.sprechbar(None) == ""
    assert len(SV.sprechbar("Wort " * 500, max_chars=100)) <= 100


def test_sentence_streaming_does_not_split_numbers_or_abbreviations():
    chunks = ["Das ist der erste Sa", "tz. Der zweite hat 3.5 Pu", "nkte, z.B. so. Und der Rest ohne Punkt"]
    out = list(SV.saetze(iter(chunks)))
    assert out == ["Das ist der erste Satz.", "Der zweite hat 3.5 Punkte, z.B. so.", "Und der Rest ohne Punkt"], out


def test_vorbereiten_builds_one_short_line():
    r = SV.vorbereiten("Hey Frankenstein, wie arbeitet der Okulus beim Hoeren", lambda u: [{"id": "c1", "text": "Der Okulus filtert Sehen und Hoeren vor."}])
    assert r["wake"] and r["line"].startswith("SPRACHE") and "max 3 Saetze" in r["line"] and "KONTEXT c1" in r["line"] and len(r["line"]) <= 400, r
    e = SV.vorbereiten("ok das reicht")
    assert e["ende"] and "beenden" in e["line"].lower(), e
    assert SV.vorbereiten("")["line"] == ""


def test_no_hardware_no_model_no_network():
    src = open(os.path.join(HERE, "mgd_sprachvorstufe.py")).read().lower()
    for bad in ("http://", "https://", "urllib", "socket", "subprocess", "pyaudio", "sounddevice", "whisper", "piper", "groq", "openrouter", "ollama"):
        assert bad not in src, bad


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
