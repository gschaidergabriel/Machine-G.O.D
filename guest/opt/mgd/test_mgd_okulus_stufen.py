#!/usr/bin/env python3
"""Acceptance checks for mgd_okulus_stufen.py: Okulus in THREE pre-stages (kopf / aussen-a / aussen-b), seeing and hearing tied to the single device, the self-image (kinds okulus.kopf vs okulus.aussen),
own db / thalamus / switches per stage, the compatible outside face (status, latest_line, log), the rotation inside. Feed lines are artificial (no real Retina content). pytest or standalone."""
import json, os, shutil, sqlite3, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as GR
import mgd_okulus as O
import mgd_okulus_stufen as S
import mgd_okulus_rotation as ROT

KEEP, T = [], [time.time()]
H_RUHIG = "abw=0.4;db=-50.0;n30=0;aktiv=;lernt=0;tz=tag"


def feed(**extra):
    """artificial feed lines (newest first dicts as Retina.recent gives them)"""
    L = {"K|pixy-kopf": "K|pixy-kopf|Kopf pan +5 tilt -3 (regler); 1 Gesicht(er): Andreas (92%) 80 cm", "K|pixy-kopf-selbst": "K|pixy-kopf-selbst|PIXY = mein Kopf",
         "H|pixy-kopf": "H|pixy-kopf|aktiv=;sprecher=;n30=0;abw=0", "S|schirm-1": "S|schirm-1|Terminal offen",
         "K|tor": "K|tor|Kamera Tor: niemand", "K|zufahrt": "K|zufahrt|Zufahrt leer", "K|torfixzuzufahrtreolink": "K|torfixzuzufahrtreolink|Reolink Zufahrt leer",
         "K|klingel": "K|klingel|Klingel ruhig", "K|werkstatt": "K|werkstatt|Werkstatt ruhig", "K|garten-wache": "K|garten-wache|Garten ruhig",
         "H|kamera-112": "H|kamera-112|" + H_RUHIG, "H|kamera-210": "H|kamera-210|" + H_RUHIG, "H|kamera-54": "H|kamera-54|" + H_RUHIG, "H|kamera-13": "H|kamera-13|" + H_RUHIG,
         "H|kamera-216": "H|kamera-216|" + H_RUHIG, "H|kamera-31": "H|kamera-31|" + H_RUHIG, "Z|foto-lerner": "Z|foto-lerner|n=12", "Z|profil-waechter": "Z|profil-waechter|n=3", "Z|kanal-mail": "Z|kanal-mail|z=ok"}
    L.update(extra)
    return [{"age_s": 1, "name": "x", "line": v} for v in L.values() if v]


def antwort(kurz="Alles ruhig.", lage="unklar", rel=0.8):
    return json.dumps({"bewertung": [], "moeglichkeiten": [{"text": "ruhig", "p": 0.6, "erwartet": "nichts", "widerlegt_wenn": "Bewegung"}], "urteil": {"relevanz": rel, "konfidenz": 0.8, "kurz": kurz, "lage": lage}, "lehre": None,
                       "zusammenschau": {"verhaeltnis": "unabhaengig", "text": "Sicht und Gehoer ueblich", "folgerung": "keine"}})


def mk(lines=None, reply=None, rotation="stub", mode="active"):
    d = tempfile.mkdtemp(prefix="okustufen-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode(mode)
    rt = GR.Router(s, clock=lambda: T[0])
    calls, st = [], {"lines": lines if lines is not None else feed()}

    def llm(modell, system, prompt, timeout, **kw):
        calls.append({"modell": modell, "system": system, "prompt": prompt})
        return reply if reply is not None else antwort()
    rot = ROT.Rotation(lambda k: [{"provider": "groq", "model": "m1", "p": 0.7, "lat": 1.0, "status": "ok"}], llm, clock=lambda: T[0]) if rotation == "stub" else rotation
    fl = os.path.join(d, "flags")
    os.makedirs(fl)
    f = S.OkulusStufen(rt, d, flags_dir=fl, rotation=rot, clock=lambda: T[0], mem_ok=lambda: True, lines_fn=lambda: st["lines"], cfg=S.lade_gruppen(fl))
    return f, rt, calls, st, d, fl


def bloecke(st_lines, jetzt=None):
    gr = S.Gruppen(S.lade_gruppen(None))
    return S.zerlege(O.feed_state(st_lines), gr, jetzt or T[0]), gr


def test_three_stages_split_the_senses_head_screens_and_two_outdoor_groups():
    bl, gr = bloecke(feed())
    ids = {n: [b["id"] for b in v] for n, v in bl.items()}
    assert ids["kopf"][:2] == ["kopf", "schirme"], ids                                              # the head and the screens it looks at
    assert ids["aussen-a"] == ["kamera-torfixzuzufahrtreolink", "kamera-tor", "kamera-zufahrt", "zahlen-foto-lerner"] or sorted(ids["aussen-a"]) == sorted(["kamera-tor", "kamera-zufahrt", "kamera-torfixzuzufahrtreolink", "zahlen-foto-lerner"]), ids
    assert sorted(ids["aussen-b"]) == sorted(["kamera-klingel", "kamera-werkstatt", "kamera-garten-wache", "zahlen-profil-waechter"]), ids
    assert not any("pixy" in str(b) for b in bl["aussen-a"] + bl["aussen-b"]) and not any(b["art"] == "kamera" for b in bl["kopf"])        # no head in the outdoor stages, no outdoor camera in the head
    assert [b["id"] for b in bl["kopf"]] == ["kopf", "schirme", "zahlen-kanal-mail"] and "kanal-mail" not in json.dumps(bl["aussen-a"] + bl["aussen-b"])      # channel state numbers reach Okulus as Sehen text (kanaele.md) and belong to the head's stage
    assert "selbst" not in json.dumps(bl["kopf"]).lower().replace("selbstbild", "")                 # the static self-description line is not re-sent every beat


def test_every_microphone_belongs_to_exactly_its_own_camera_never_folded():
    knall = "abw=7.0;db=-30.0;n30=3;aktiv=knall;lernt=0;tz=tag"
    bellen = "abw=6.0;db=-33.0;n30=2;aktiv=bellen;lernt=0;tz=tag"
    bl, gr = bloecke(feed(**{"H|kamera-112": "H|kamera-112|" + knall, "H|kamera-210": "H|kamera-210|" + bellen}))
    byid = {b["id"]: b for v in bl.values() for b in v}
    t_tor, t_zu = S.sehen_hoeren_text(byid["kamera-tor"], T[0]), S.sehen_hoeren_text(byid["kamera-zufahrt"], T[0])
    assert "Knall" in t_tor and "Bellen" not in t_tor, t_tor                                        # the sound of camera 112 is in the Tor block only
    assert "Bellen" in t_zu and "Knall" not in t_zu, t_zu
    assert "Mikrofone (" not in t_tor + t_zu                                                       # never 'several microphones folded into one sentence'
    for ort in ("tor", "zufahrt", "werkstatt", "klingel", "garten-wache", "torfixzuzufahrtreolink"):  # property: a block carries exactly the mic the table says (and no other)
        b = byid["kamera-" + ort]
        assert b["ref"] == gr.orte[ort]["mikrofon"][0], (ort, b["ref"])
    refs = [b["ref"] for v in bl.values() for b in v if b.get("ref")]
    assert len(refs) == len(set(refs)) == 7, refs                                                  # 6 outdoor mics + the head's: each in exactly one block


def test_unmapped_microphone_and_unknown_camera_stay_visibly_unassigned_and_are_not_folded():
    bl, gr = bloecke(feed(**{"H|kamera-99": "H|kamera-99|abw=5.0;db=-35.0;n30=1;aktiv=knall;lernt=0;tz=tag", "K|neue-cam": "K|neue-cam|Kamera neu: Person"}))
    b = bl[gr.unz]
    mic = [x for x in b if x["id"] == "mikrofon-kamera-99"][0]
    cam = [x for x in b if x["id"] == "kamera-neue-cam"][0]
    assert "keiner Kamera zugeordnet" in mic["label"] and mic["sicht"] is None and "keiner Gruppe zugeordnet" in cam["label"], (mic, cam)
    for v in bl.values():
        for x in v:
            if x["id"] not in ("mikrofon-kamera-99",):
                assert x.get("ref") != "kamera-99"
    # an ort= field sent by the feed wins over the table when it names a known place
    bl2, gr2 = bloecke(feed(**{"H|kamera-99": "H|kamera-99|abw=5.0;db=-35.0;n30=1;aktiv=knall;lernt=0;tz=tag;ort=werkstatt", "H|kamera-216": None}))
    w = [x for v in bl2.values() for x in v if x["id"] == "kamera-werkstatt"][0]
    assert w["ref"] == "kamera-99" and "Knall" in S.sehen_hoeren_text(w, T[0])
    bl3, gr3 = bloecke(feed(**{"H|kamera-31": "H|kamera-31|abw=5.0;db=-35.0;n30=1;aktiv=knall;lernt=0;tz=tag;ort=garten"}))   # the host's slug of the orte.json name 'Garten' reaches the K key garten-wache through the alias
    assert [x["ref"] for v in bl3.values() for x in v if x["id"] == "kamera-garten-wache"] == ["kamera-31"]


def test_thalamus_runs_per_device_a_sound_on_one_camera_is_not_coupled_to_another():
    f, rt, calls, st, d, fl = mk()
    gr = f.gr
    z, v = None, None
    for i in range(6):                                                                              # learn the normal of every device
        T[0] += 30
        z, v = S.schritt_geraete(z, [b for b in S.zerlege(O.feed_state(feed()), gr, T[0])["aussen-a"]], T[0])
    T[0] += 30
    laut = feed(**{"H|kamera-112": "H|kamera-112|abw=14.0;db=-20.0;n30=6;aktiv=knall;lernt=0;tz=tag"})
    z, v = S.schritt_geraete(z, [b for b in S.zerlege(O.feed_state(laut), gr, T[0])["aussen-a"]], T[0])
    je = v["kopplung"]["je_geraet"]
    assert je["Kamera Tor"] in ("nur_gehoer_abweichend", "beide_abweichend") and je["Kamera Zufahrt"] == "beide_ueblich", je
    assert v["bedeutsam"] and any(k.startswith("kamera-tor/hoer") for k in v["kanaele"]) and not any(k.startswith("kamera-zufahrt/") and v["kanaele"][k]["relay"] for k in v["kanaele"]), v["kanaele"]
    assert "[Kamera Tor]" in v["text"] and "[Kamera Zufahrt]" in v["text"]


def test_the_self_image_head_vs_outdoor_eyes_in_signals_texts_and_prompts():
    f, rt, calls, st, d, fl = mk()
    assert f.tick() == {"kopf": "gedacht", "aussen-a": "gedacht", "aussen-b": "gedacht"}
    q = rt._load()["queue"]
    ks = {(i["kind"], i["key"]) for i in q}
    assert ks == {("okulus.kopf", "kopf"), ("okulus.aussen", "aussen-a"), ("okulus.aussen", "aussen-b")}, ks     # head and outdoor eyes are different signal types
    by = {i["key"]: i["text"] for i in q}
    assert by["kopf"].startswith("Mein Kopf (PIXY im Wohnzimmer bei Andreas)"), by
    assert by["aussen-a"].startswith("Aussenaugen Einfahrt (feste Kameras am Grundstueck, Ueberwachung)") and by["aussen-b"].startswith("Aussenaugen Hof"), by
    sk = [c for c in calls if "Okulus-Kopf" in c["system"]][0]["system"]
    sa = [c for c in calls if "Okulus-Aussen" in c["system"]][0]["system"]
    assert "Ich-Form" in sk and "nicht eine Ueberwachungskamera" in sk and "ich schaue nach links" in sk
    assert "NICHT der Kopf" in sa and "schwenken nie" in sa and "NIE vermischt" in sa and "ueberwachung" in sa.lower()
    pk = [c for c in calls if "Okulus-Kopf" in c["system"]][0]["prompt"]
    pa = [c for c in calls if "Okulus-Aussen" in c["system"]][0]["prompt"]
    assert "Mein Kopf (PIXY)" in pk and "Bildschirme im Raum" in pk and "Kamera Tor" not in pk and "<<<DATEN GWT" in pk
    assert "Kamera Tor:" in pa and "sieht:" in pa and "hoert:" in pa and "Mein Kopf" not in pa and "Bildschirme" not in pa and "<<<DATEN GWT" not in pa
    assert "Kamera Klingel" not in pa and "Kamera Zufahrt:" in pa                                  # group A has its three cameras, not group B's


def test_the_outdoor_stages_have_no_ears_for_the_gwt_and_the_head_has():
    f, rt, calls, st, d, fl = mk()
    rt.post("epq", "epq.mood", "mood", "ruhig und gut gelaunt", 0.9)
    f.tick()
    assert any("<<<DATEN GWT" in c["prompt"] and "gut gelaunt" in c["prompt"] for c in calls if "Okulus-Kopf" in c["system"])
    assert not any("gut gelaunt" in c["prompt"] for c in calls if "Okulus-Aussen" in c["system"])


def test_own_db_own_switches_and_the_old_db_stays_untouched():
    f, rt, calls, st, d, fl = mk()
    old = os.path.join(d, "okulus.db")                                                              # the archive of the single Okulus: not written, not created
    f.tick()
    assert sorted(x for x in os.listdir(d) if x.endswith(".db") and x != "u.db") == ["okulus-aussen-a.db", "okulus-aussen-b.db", "okulus-kopf.db"] and not os.path.exists(old)
    open(os.path.join(fl, "AUS-kopf"), "w").close()
    T[0] += 700
    r = f.tick()
    assert r["kopf"] == "aus" and r["aussen-a"] != "aus" and r["aussen-b"] != "aus", r                 # one stage off, the others run
    os.remove(os.path.join(fl, "AUS-kopf"))
    open(os.path.join(fl, "AUS"), "w").close()                                                      # the global switch stops all three
    assert set(f.tick().values()) == {"aus"}
    for n in S.STUFEN:
        c = sqlite3.connect(os.path.join(d, S.DB_NAME[n]))
        tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        c.close()
        assert tabs and all(t.startswith("okulus_") for t in tabs) and "okulus_rotation" in tabs, tabs


def test_rotation_inside_depth_telemetry_and_the_status_line():
    f, rt, calls, st, d, fl = mk()
    f.tick()
    c = sqlite3.connect(os.path.join(d, "okulus-kopf.db"))
    row = c.execute("select stufe,tiefe,klasse,modell,anbieter,versuch,fehlerart,ms,ergebnis from okulus_rotation").fetchall()
    c.close()
    assert row and row[0][0] == "kopf" and row[0][1] in R_TIEFEN and row[0][3] == "m1" and row[0][4] == "groq" and row[0][8] == "ok", row
    stt = f.status()
    assert stt["rotation"].startswith("Rotation: ") and "kopf " in stt["rotation"] and "(groq)" in stt["rotation"], stt["rotation"]
    assert stt["stufen"]["kopf"]["rotation"]["letzte"]["tiefe"] in R_TIEFEN


R_TIEFEN = ROT.TIEFEN


def test_every_model_fails_okulus_still_delivers_a_marked_verdict_and_no_gwt_post():
    def kaputt(m, system, prompt, timeout, **kw):
        raise OSError("down")
    rot = ROT.Rotation(lambda k: [{"provider": "groq", "model": "m1", "p": 0.7, "lat": 1.0, "status": "ok"}, {"provider": "nvidia", "model": "m2", "p": 0.6, "lat": 1.0, "status": "ok"}], kaputt, clock=lambda: T[0])
    f, rt, calls, st, d, fl = mk(rotation=rot)
    res = f.tick()
    assert set(res.values()) == {"ohne_modell"}, res
    assert f.latest_line().count("[ohne Modell]") == 3 and "Mein Kopf" in f.latest_line()
    assert not [i for i in rt._load()["queue"] if i["kind"].startswith("okulus.")]                 # a verdict without a model is for the line, not for the bus
    c = sqlite3.connect(os.path.join(d, "okulus-aussen-b.db"))
    assert c.execute("select modell from okulus_urteil").fetchone()[0] == "ohne-modell" and c.execute("select count(*) from okulus_hypothese").fetchone()[0] == 0
    assert c.execute("select ergebnis from okulus_rotation order by id desc limit 1").fetchone()[0] == "ohne_modell"
    c.close()
    f2, *_ = mk(rotation=None)                                                                      # no rotation at all (no key file): still a verdict
    assert set(f2.tick().values()) == {"ohne_modell"}


def test_the_outside_face_stays_compatible_status_line_log():
    f, rt, calls, st, d, fl = mk()
    f.tick()
    s = f.status()
    assert {"bilanz", "line", "line_age_s", "entlastung", "organs", "stufen", "rotation"} <= set(s), set(s)
    assert s["organs"]["sehen"]["status"] == "ok" and s["organs"]["gehoer"]["status"] == "ok" and set(s["entlastung"]) >= {"gesehen", "gedacht", "gewoehnt", "share"} and s["entlastung"]["gedacht"] == 3
    assert set(s["stufen"]) == set(S.STUFEN) and all(v["gruppe"] for v in s["stufen"].values())
    line = f.latest_line()
    assert line.count("\n") >= 2 and line.splitlines()[0].startswith("Mein Kopf") and any(x.startswith("Aussenaugen Einfahrt") for x in line.splitlines())
    assert len(f.latest_line(max_chars=300)) <= 300 + 3
    items, last = f.log(0, 50)
    assert [i["stufe"] for i in items] and {i["stufe"] for i in items} == set(S.STUFEN) and last == items[-1]["id"] and all(i["kurz"] for i in items)
    assert f.log(last, 50)[0] == []
    T[0] += 700
    f.tick()
    assert len(f.log(last, 50)[0]) >= 1
    assert f.latest_line(max_age_s=-1) == ""                                                        # a stale scene is no scene, as before


def test_head_movement_alone_is_no_news_and_interaction_or_a_person_at_night_makes_the_reflection_deep():
    f, rt, calls, st, d, fl = mk()
    z, v = None, None
    for i in range(8):                                                                              # the head sweeps pan/tilt every beat: its own movement is not a change of the scene
        T[0] += 30
        ln = feed(**{"K|pixy-kopf": "K|pixy-kopf|Kopf pan %+d tilt %+d (regler); 1 Gesicht(er): Andreas (92%%) 80 cm" % (i * 7 - 20, 9 - i * 3)})
        bl = S.zerlege(O.feed_state(ln), f.gr, T[0])["kopf"]
        z, v = S.schritt_geraete(z, bl, T[0])
    assert v and not v["kanaele"]["kopf/kamera_neu"]["relay"] and not v["burst"], v["kanaele"]
    st["lines"] = feed(**{"H|pixy-kopf": "H|pixy-kopf|aktiv=sprache;sprecher=Andreas;konf=0.9;n30=1;abw=0"})
    T[0] += 700
    f.tick("kopf")
    c = sqlite3.connect(os.path.join(d, "okulus-kopf.db"))
    assert c.execute("select tiefe,grund,klasse from okulus_rotation order by id desc limit 1").fetchone() == ("tief", "kopf-interaktion", "reason")
    c.close()
    nacht = time.mktime((2026, 12, 16, 2, 30, 0, 0, 0, -1))
    saved, T[0] = T[0], nacht
    st["lines"] = feed(**{"K|tor": "K|tor|Kamera Tor: Person nah, 4 s"})
    f.tick("aussen-a")
    c = sqlite3.connect(os.path.join(d, "okulus-aussen-a.db"))
    assert c.execute("select tiefe,grund from okulus_rotation order by id desc limit 1").fetchone() == ("tief", "person nachts")
    c.close()
    T[0] = saved


def test_routine_depths_ask_for_a_compact_answer_only_the_deep_one_gets_the_full_schema():
    f, rt, calls, st, d, fl = mk()
    for n, stufe in f.stufen.items():
        flach, mittel, tief = stufe.system_fuer("flach"), stufe.system_fuer("mittel"), stufe.system_fuer("tief")
        assert "KOMPAKTMODUS" in flach and "KOMPAKTMODUS" in mittel and "KOMPAKTMODUS" not in tief and tief == stufe.system, n
        assert len(flach) > len(stufe.system) and "unter 120 Woertern" in flach and "2 moeglichkeiten" in mittel
    ra = ROT.Rotation(lambda k: [{"provider": "groq", "model": "m1", "p": 0.7, "lat": 1.0, "status": "ok"}], lambda m, sy, pr, t, **kw: (calls.append({"modell": m, "system": sy, "kw": kw}), antwort())[1], clock=lambda: T[0])
    f2, *_ = mk(rotation=ra)
    f2.tick("aussen-b")
    assert calls[-1]["kw"]["max_tokens"] in (ROT.MAX_TOKENS["flach"], ROT.MAX_TOKENS["mittel"]) and "KOMPAKTMODUS" in calls[-1]["system"], calls[-1]["kw"]      # the first beats of a stage (thalamus learning) are 'mittel'


def test_a_blind_stage_reports_blind_and_a_silent_outdoor_camera_is_named_not_assumed_quiet():
    ln = [x for x in feed() if "|tor|" not in x["line"] and "kamera-112" not in x["line"]]
    f, rt, calls, st, d, fl = mk(lines=ln)
    f.tick("aussen-a")
    pa = [c for c in calls if "Okulus-Aussen" in c["system"]][0]["prompt"]
    assert "Ohne aktuelle Daten" in pa and "Tor" in pa.split("Ohne aktuelle Daten")[1], pa
    f2, rt2, calls2, st2, d2, fl2 = mk(lines=[x for x in feed() if "pixy" not in x["line"] and "schirm" not in x["line"] and "kanal-" not in x["line"]])
    assert f2.tick("kopf") == "keine_sicht"                                                         # PIXY off and no screen text: the head is blind, it says so instead of thinking


def test_config_is_one_editable_file_with_an_override_and_a_broken_file_is_ignored():
    d = tempfile.mkdtemp(prefix="okucfg-")
    KEEP.append(d)
    c = S.lade_gruppen(d)
    assert c["stufen"]["aussen-a"]["orte"] == ["tor", "zufahrt", "torfixzuzufahrtreolink"] and c["orte"]["tor"]["mikrofon"] == ["kamera-112"] and "beleg" not in S.STANDARD
    open(os.path.join(d, "gruppen.json"), "w").write(json.dumps({"stufen": {"kopf": {"name": "Kopf"}, "aussen-a": {"name": "X", "orte": ["tor"]}, "aussen-b": {"name": "Y", "orte": ["zufahrt", "klingel", "werkstatt", "garten-wache", "torfixzuzufahrtreolink"]}}}))
    c2 = S.lade_gruppen(d)
    gr = S.Gruppen(c2)
    assert gr.stufe_fuer_ort("tor") == "aussen-a" and gr.stufe_fuer_ort("zufahrt") == "aussen-b" and gr.ort_von_mikrofon("kamera-112") == "tor"
    open(os.path.join(d, "gruppen.json"), "w").write("{kaputt")
    assert S.lade_gruppen(d)["stufen"]["aussen-b"]["orte"] == ["klingel", "werkstatt", "garten-wache"]
    shipped = json.load(open(os.path.join(HERE, S.GRUPPEN_DATEI)))                                  # the shipped file and the built-in default say the same
    assert shipped["stufen"] == {k: v for k, v in S.STANDARD["stufen"].items()} or [shipped["stufen"][k].get("orte") for k in ("aussen-a", "aussen-b")] == [S.STANDARD["stufen"][k]["orte"] for k in ("aussen-a", "aussen-b")]
    assert {k: v["mikrofon"] for k, v in shipped["orte"].items()} == {k: v["mikrofon"] for k, v in S.STANDARD["orte"].items()}


def test_outdoor_stages_never_steer_a_camera_and_the_head_stage_only_reads():
    for fn in ("mgd_okulus_stufen.py", "mgd_okulus_rotation.py"):
        src = open(os.path.join(HERE, fn)).read().lower()
        for bad in ("ptz", "onvif", "continuousmove", "relativemove", "speaker", "playsound", "pixy-kopf absicht", "/dev/video", "aplay"):
            assert bad not in src, (fn, bad)                                                       # no pan/tilt, no sound output, no device access in the stages: they only read text


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
