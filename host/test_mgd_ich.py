"""tests for mgd_ich.py: persistence (sha, damage), bounded merge/decay, provenance, honesty lint, parsers, influence vs. empty self.
Run: pytest -q host/test_mgd_ich.py (no network, no head: every source is injected)."""
import datetime
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_ich as I  # noqa: E402

NOW = datetime.datetime(2026, 12, 22, 15, 0).timestamp()
NACHT = datetime.datetime(2026, 12, 23, 2, 0).timestamp()
KOPF_ANDREAS = {"ok": True, "bilder_alter_s": 0.3, "gesichter": [{"person": "Andreas", "blick": "zu mir", "spricht": False, "seit_s": 240, "abstand_cm": 80, "ort": {"richtung": "mitte"}}],
                "wahrnehmung": {"ereignisse": [{"art": "kommt", "person": "Andreas", "vor_s": 100}], "abwesend": []}, "gespraech": {"stimme_zeile": "Stimme hörbar (geprueft)", "partner_s": 0},
                "objekte": {"gesehen": ["Tasse"]}}
KOPF_LEER = {"ok": True, "bilder_alter_s": 0.3, "gesichter": [], "wahrnehmung": {"ereignisse": [], "abwesend": []}, "gespraech": {}}
KOPF_BLIND = {"ok": True, "bilder_alter_s": 90, "gesichter": []}
BRIDGE = {"durable_memory": [97300], "ent_entitaet": [790], "meinungen": [214], "okulus": [2890, NOW - 300], "udb": [5000, NOW - 1200],
          "beat": {"tick": 936000, "epoch": 118, "wall_ns": int((NOW - 10) * 1e9), "surprise": 0.1}, "epoch": {"epoch": 118, "gap_class": "none"},
          "koerper": {"gesundheit": 0.8, "druck": 0.2, "gefahr": 0.1, "regime": "ruhig"}, "traeume": []}
EPQ = {"stimmung": "Angst/Anspannung 0.55", "charakter": "x", "gefuehle": []}
HOST_GEFUEHL = "Stimmung : neutral (+0.096)\nE-PQ : Praez +0.756\n"
MIND = [{"t": NOW - 600, "kind": "chat", "state": "done", "engine": "claude"}, {"t": NOW - 300, "kind": "inner", "say": "", "note": "ich habe heute lange niemanden gesehen", "t_iso": "x"}]


def tick(d, now=NOW, kopf=KOPF_ANDREAS, **kw):
    args = dict(kopf=kopf, bridge=BRIDGE, gefuehl_vm=EPQ, gefuehl_host=HOST_GEFUEHL, grf={"last": {"parts": {"valence": {"V": 0.1, "tonic_da": 0.49}, "self_model": {"F": 0.2}, "narrative": {"S": {"regime": "stabil"}}}}},
                mind_rows=MIND, failed_units=0, load=1.0, traum_api={})
    args.update(kw)
    return I.takt(d, now=now, **args)


@pytest.fixture
def d(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "DIR", tmp_path)
    monkeypatch.setenv("MGD_ICH_SPIEGEL", "0")
    return tmp_path


def test_persist_sha_and_survives_reload(d):
    st = tick(d)
    raw = json.loads((d / "ich.json").read_text())
    assert raw["sha"] == I._sha(raw["payload"]) and oct(os.stat(d / "ich.json").st_mode)[-3:] == "600"
    st2 = I.laden(d)
    assert st2["geboren"] == st["geboren"] and st2["takt"] == 1
    st3 = tick(d, now=NOW + 120)
    assert st3["geboren"] == st["geboren"] and st3["takt"] == 2


def test_damaged_state_is_set_aside_not_trusted(d):
    tick(d)
    raw = json.loads((d / "ich.json").read_text())
    raw["payload"]["takt"] = 999
    (d / "ich.json").write_text(json.dumps(raw))
    st = I.laden(d)
    assert st["takt"] == 0 and list(d.glob("ich.beschaedigt-*.json"))
    assert any(r.get("ereignis") == "zustand_beschaedigt" for r in I.tail_jsonl(d / "verlauf.jsonl"))


def test_every_source_counted_with_provenance(d):
    st = tick(d)
    for q in ("kopf", "gefuehl", "puls", "welt", "okulus", "udb", "selbst", "koerper", "notiz"):
        assert st["quellen"][q]["anzahl"] > 0 and st["quellen"][q]["zuletzt"], q
    assert all(e["q"] in I.QUELLEN and e["t"] for e in st["erlebt"])
    assert st["quellen"]["traum"]["anzahl"] == 0  # no runner writes dreams and it is day: honest zero


def test_dream_is_own_consolidation_at_night_only(d):
    for i in range(12):
        tick(d, now=NOW + 60 * i)
    st = I.laden(d)
    assert not st["traeume"]
    st = tick(d, now=NACHT, kopf=KOPF_LEER)
    assert len(st["traeume"]) == 1 and st["traeume"][0]["art"] == "konsolidierung" and st["quellen"]["traum"]["anzahl"] == 1
    st = tick(d, now=NACHT + 600, kopf=KOPF_LEER)
    assert len(st["traeume"]) == 1  # at most once per 20 h


def test_dreams_table_rows_are_taken_once(d):
    br = dict(BRIDGE, traeume=[{"kind": "night", "ts": NOW - 100, "topic": "Reservoir", "title": "t"}])
    st = tick(d, bridge=br)
    assert st["quellen"]["traum"]["anzahl"] == 1
    st = tick(d, now=NOW + 60, bridge=br)
    assert st["quellen"]["traum"]["anzahl"] == 1


def test_qualities_bind_several_things(d):
    st = tick(d)
    q = st["qualitaeten"]["naehe"]
    assert "Andreas" in q["bindungen"] and "nachmittag" in q["bindungen"] and q["stimmung_mittel"] is not None
    assert "Andreas" in st["bedeutung"]["wichtig"] and "Andreas" in st["selbst"]["beziehungen"]


def test_mood_and_values_are_bounded_and_decay(d):
    st = tick(d)
    for _ in range(300):
        I.aufnehmen(st, [I.eindruck("kopf", "zustimmung", "x", valenz=5.0, dinge=["Andreas"])], NOW)
    assert -1.0 <= st["jetzt"]["stimmung"] <= 1.0 and 0.0 <= st["jetzt"]["erregung"] <= 1.0
    assert st["bedeutung"]["wichtig"]["Andreas"]["wert"] <= 100.0
    w0 = st["bedeutung"]["wichtig"]["Andreas"]["wert"]
    st["zuletzt"] = I.jetzt_iso(NOW)
    I.zerfall(st, NOW + 7 * 86400)
    assert abs(st["bedeutung"]["wichtig"]["Andreas"]["wert"] - w0 / 2) < 0.05 * w0
    I.spannung(st, "x", 1.0, NOW)
    st["zuletzt"] = I.jetzt_iso(NOW)
    I.zerfall(st, NOW + 30 * 86400)
    assert not st["bedeutung"]["spannungen"]


def test_line_is_first_person_short_and_honest(d):
    st = tick(d)
    z = I.ich_zeile(st, NOW)
    assert z.startswith("Ich") and len(z) <= 600 and "Andreas" in z and "nachmittag" in z
    assert I.pruefe_ehrlich(z) == []
    assert I.pruefe_ehrlich("Ich bin mir bewusst, dass") and I.pruefe_ehrlich("I truly feel this") and I.pruefe_ehrlich("als KI habe ich")
    assert I.ich_zeile(I.leer(NOW), NOW).startswith("Ich")
    (d / "AUS").touch()
    assert I.ich_zeile(st, NOW) == ""


def test_tensions_follow_facts(d):
    st = tick(d, kopf=dict(KOPF_ANDREAS, gesichter=[{"person": "unerkannt"}]), failed_units=2, bridge=dict(BRIDGE, durable_memory=None))
    was = [s["was"] for s in st["bedeutung"]["spannungen"]]
    assert any("unbenannte Person" in w for w in was) and any("Benutzerdienste" in w for w in was) and any("Weltablage" in w for w in was)
    st = tick(d, now=NOW + 120, failed_units=0)
    was = [s["was"] for s in st["bedeutung"]["spannungen"]]
    assert not any("Benutzerdienste" in w or "Weltablage" in w or "unbenannte" in w for w in was)


def test_gaze_from_self_differs_from_empty_self(d):
    st = tick(d)
    leer = I.leer(NOW)
    # Andreas matters to the self and looks away in a group: the self wants to look at him; the empty self has no preference
    k = {"ok": True, "gesichter": [{"person": "Andreas", "blick": "weg"}, {"person": "unerkannt"}]}
    assert I.blick_vorschlag(st, k, NOW) == "schau zu Andreas" and I.blick_vorschlag(leer, k, NOW) is None
    assert I.blick_vorschlag(st, {"ok": True, "gesichter": [{"person": "Andreas", "spricht": True}]}, NOW) is None  # never while someone speaks
    assert I.blick_vorschlag(st, KOPF_LEER, NACHT) == "ruh dich aus"
    assert I.blick_vorschlag(None, k, NOW) is None


def test_gwt_weights_follow_what_matters(d):
    st = tick(d, failed_units=3)
    g = I.gwt_gewichte(st, I.REPLAY_KANDIDATEN)
    assert g["c1"] > 1.0 and g["c2"] > 1.0 and g["c3"] == 1.0
    assert all(v == 1.0 for v in I.gwt_gewichte(I.leer(NOW), I.REPLAY_KANDIDATEN).values())
    r = I.einfluss_replay(st, NOW)
    assert r["faelle"] >= 4 and r["blick_anders"] >= 1 and r["gwt_anders"] >= 1


def test_parsers_tolerate_garbage():
    assert I.lese_kopf(None, I.leer(NOW), NOW) == ([], {"anwesend": [], "angeschaut_von": [], "sehe": None, "spricht": []})
    assert I.lese_gefuehl({"stimmung": "???"}, "nonsense") == ([], "")
    e, _ = I.lese_gefuehl(EPQ, HOST_GEFUEHL)
    assert e[0]["valenz"] < 0 and e[1]["valenz"] > 0
    st = I.leer(NOW)
    assert I.lese_puls(st, {"tick": None, "epoch": None, "wall_ns": None}, None, NOW)[0]
    assert I.lese_traum(st, [{"ts": "bad"}]) == []


def test_note_is_taken_in_next_tick(d):
    I.notiz("die rote Tasse gehört Andreas", d=d, valenz=0.2)
    st = tick(d)
    assert st["quellen"]["notiz"]["anzahl"] >= 1 and any("rote Tasse" in e["was"] for e in st["erlebt"])


def test_status_and_kompakt_carry_no_camera_content(d):
    st = tick(d)
    s = I.status(st, NOW)
    assert "anwesend" not in s["jetzt"] and s["anwesend_n"] == 1
    k = I.kompakt(st)
    assert json.dumps(k, ensure_ascii=False) and k["hinweis"] == I.HINWEIS


def test_vm_dream_organ_taken_once_and_sleep_state(d):
    api = {"asleep": False, "counts": {"day": 133, "night": 7}, "llm_fail": 19, "off": False,
           "last_day": {"id": 140, "kind": "day", "ts": NOW - 1000, "topic": "Kaffee", "title": "", "duration": 110.9},
           "last_night": {"id": 123, "kind": "night", "ts": NOW - 50000, "topic": "x", "title": "Der Garten", "duration": 175.9}}
    st = tick(d, traum_api=api)
    assert st["quellen"]["traum"]["anzahl"] == 2 and st["jetzt"]["schlaeft"] is False and "Nachttraum" in st["qualitaeten"]["traum"]["bindungen"]
    st = tick(d, now=NOW + 60, traum_api=dict(api, asleep=True, llm_fail=21))
    assert st["quellen"]["traum"]["anzahl"] == 4 and st["jetzt"]["schlaeft"] is True      # falling asleep + 2 failures; no dream counted twice
    assert "schlafe" in I.ich_zeile(st, NOW + 60)
