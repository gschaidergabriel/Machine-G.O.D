#!/usr/bin/env python3
"""Acceptance checks for mgd_kanaele.py: Mail, WhatsApp and Phone fully connected to the GWT (router producer, Okulus input, immune alarm, cdaemon via Okulus' line) WITHOUT their content.
Written BEFORE the module. Channels are stand-ins (dummies): no message is read or sent here. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON). Spec: docs/umzug/kanaele.md."""
import json, os, re, shutil, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_gwt_immune as I
import mgd_okulus as O
import mgd_retina as RT
import mgd_cdaemon as D
import mgd_kanaele as K

KEEP = []
T = [100000.0]
RAW_OK = dict(verbunden=True, fehler=0, neu=0, ungelesen=0, letzte_ts=None, bekannt=0, unbekannt=0, burst=False)


def mk(mode="active"):
    d = tempfile.mkdtemp(prefix="kanal-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode(mode)
    return s, R.Router(s, clock=lambda: T[0]), d


def line(kanal, **over):
    raw = dict(RAW_OK, **over)
    return K.zeile(kanal, K.klassen(raw, T[0]))


class Feed:
    """stand-in for Retina.recent(): newest first [{age_s,name,line}]"""
    def __init__(self):
        self.items = []

    def put(self, text, age=1.0, name="host-sehen"):
        self.items.insert(0, {"age_s": age, "name": name, "line": text})

    def __call__(self):
        return list(self.items)


def producer(**kw):
    s, r, d = mk()
    f = Feed()
    calls = []
    p = K.Produzent(r, f, clock=lambda: T[0], on_ausfall=lambda kanal, zustand, text: calls.append((kanal, zustand, text)), **kw)
    return p, r, f, calls, s, d


# ---------------------------------------------------------------- router kinds
def test_new_kinds_are_registered_and_old_ones_are_untouched():
    s, r, d = mk()
    assert s.registry.validate() == [], s.registry.validate()
    for k in ("immune.unit_down", "omni.backend", "connector.changed", "epq.mood", "retina.percept", "vorstufe.package", "cdaemon.workspace", "cdaemon.reflection", "okulus.urteil"):
        assert k in R.KINDS, k
    for k in ("kanal.zustand", "kanal.ausfall"):
        assert k in R.KINDS and R.KINDS[k]["system"] == "kanaele", k
    assert R.KINDS["kanal.ausfall"]["lane"] == "veto" and R.KINDS["kanal.zustand"]["lane"] == "state"       # neither competes for the prompt: only an outage may interrupt
    assert r.post("epq", "kanal.ausfall", "mail", "x", 0.9)["reason"] == "wrong_producer"                 # nobody else may speak for the channels


# ---------------------------------------------------------------- classes
def test_numbers_become_classes_and_nothing_else():
    now = 1_000_000.0
    c = K.klassen(dict(RAW_OK, neu=0, ungelesen=0), now)
    assert c == {"z": "ok", "neu": "0", "ung": "0", "alter": "keine", "abs": "keine", "dring": "normal", "fehler": "0", "burst": "0"}, c
    c = K.klassen(dict(RAW_OK, neu=2, ungelesen=7, letzte_ts=now - 120, bekannt=1, unbekannt=1), now)
    assert (c["neu"], c["ung"], c["alter"], c["abs"]) == ("1-3", "4-9", "frisch", "gemischt"), c
    assert K.klassen(dict(RAW_OK, neu=40, ungelesen=11, letzte_ts=now - 3600 * 5), now)["neu"] == "10+"
    assert K.klassen(dict(RAW_OK, letzte_ts=now - 3600 * 5, neu=1), now)["alter"] == "heute"
    assert K.klassen(dict(RAW_OK, letzte_ts=now - 3600 * 50, neu=1), now)["alter"] == "alt"
    assert K.klassen(dict(RAW_OK, verbunden=False), now)["z"] == "getrennt"
    assert K.klassen(dict(RAW_OK, verbunden=None), now)["z"] == "unbekannt"
    assert K.klassen(dict(RAW_OK, verbunden=True, fehler=4), now)["z"] == "fehler" and K.klassen(dict(RAW_OK, fehler=2), now)["fehler"] == "1-2"
    assert K.klassen(dict(RAW_OK, verbunden="aus"), now)["z"] == "aus"                                    # switched off on purpose: no outage
    assert K.klassen(dict(RAW_OK, ungelesen=None, bekannt=None, unbekannt=None), now)["ung"] == "-" and K.klassen(dict(RAW_OK, bekannt=None, unbekannt=None), now)["abs"] == "n/a"
    assert K.klassen(dict(RAW_OK, neu=1, unbekannt=1), now)["dring"] == "erhoeht"
    assert K.klassen(dict(RAW_OK, neu=5), now)["dring"] == "erhoeht" and K.klassen(dict(RAW_OK, burst=True, neu=12), now)["dring"] == "hoch"


def test_garbage_and_text_in_number_fields_never_survive():
    now = 1_000_000.0
    evil = dict(verbunden="ja: Max Mustermann +43 664 1234567", fehler="Betreff: Rechnung 4711", neu="sk-ABCDEF1234567890ABCDEF", ungelesen=float("nan"), letzte_ts="gestern",
                bekannt=["a@b.at"], unbekannt={"name": "Max"}, burst="x", extra="Passwort: hunter2")
    c = K.klassen(evil, now)
    assert set(c) == {"z", "neu", "ung", "alter", "abs", "dring", "fehler", "burst"}, c
    z = K.zeile("mail", c)
    assert re.fullmatch(r"Z\|kanal-mail\|z=[a-z]+;neu=[0-9+\-]+;ung=[0-9+\-]+;alter=[a-z]+;abs=[a-z/]+;dring=[a-z]+;fehler=[0-9+\-]+;burst=[01]", z), z
    for bad in ("Max", "Mustermann", "664", "Rechnung", "4711", "ABCDEF", "hunter2", "@"):
        assert bad not in z, (bad, z)
    assert K.zeile("unbekanntkanal", c) is None


def test_line_grammar_roundtrip_and_strict_parser():
    c = K.klassen(dict(RAW_OK, neu=2, unbekannt=1, letzte_ts=T[0] - 30), T[0])
    assert K.parse_zeile(K.zeile("wa", c)) == ("wa", c)
    assert K.parse_zeile("Z|kanal-wa|z=ok;neu=1-3") is None                                              # incomplete
    assert K.parse_zeile(K.zeile("wa", c).replace("z=ok", "z=ok Max Mustermann")) is None                  # free text in a field
    assert K.parse_zeile(K.zeile("wa", c) + ";betreff=Hallo") is None                                      # unknown key
    assert K.parse_zeile(K.zeile("wa", c).replace("kanal-wa", "kanal-telegram")) is None                   # unknown channel
    assert K.parse_zeile("S|kanal-wa|z=ok") is None and K.parse_zeile("") is None and K.parse_zeile(None) is None
    assert K.parse_zeile(K.zeile("wa", c).replace("neu=1-3", "neu=5000")) is None                          # value outside the classes


# ---------------------------------------------------------------- producer
def test_a_quiet_first_look_and_routine_heartbeats_post_nothing():
    p, r, f, calls, s, d = producer()
    f.put(line("mail"))
    f.put(line("wa"))
    f.put(line("phone", verbunden=True, ungelesen=None, bekannt=None, unbekannt=None))
    out = p.tick()
    assert out["posted"] == [] and sorted(out["kanaele"]) == ["mail", "phone", "wa"], out
    for _ in range(5):
        T[0] += 120
        f.put(line("mail"), age=1.0)                                                                   # the heartbeat: same classes again
        assert p.tick()["posted"] == []
    assert r._load()["queue"] == [] and calls == []


def test_routine_drift_stays_out_of_the_router_but_news_goes_in_as_classes_only():
    p, r, f, calls, s, d = producer()
    f.put(line("mail"))
    p.tick()
    T[0] += 60
    f.put(line("mail", neu=1, ungelesen=1, letzte_ts=T[0] - 10))                                         # one ordinary new mail: routine, Okulus' thalamus sees it in the feed
    out = p.tick()
    assert out["posted"] == [] and out["ruhig"] >= 1, out
    T[0] += 60
    f.put(line("mail", neu=2, ungelesen=2, unbekannt=1, letzte_ts=T[0] - 5))                             # a stranger writes: news
    out = p.tick()
    assert [x["kind"] for x in out["posted"]] == ["kanal.zustand"], out
    it = r._load()["queue"][-1]
    assert it["system"] == "kanaele" and it["key"] == "mail" and it["sev"] >= 0.5, it
    assert it["text"].startswith("Kanal mail") and "Max" not in it["text"] and "@" not in it["text"], it["text"]
    T[0] += 60
    f.put(line("wa", neu=14, burst=True, letzte_ts=T[0] - 1))
    out = p.tick()
    kinds = {(x["kind"], x["key"]) for x in out["posted"]}
    assert ("kanal.zustand", "wa") in kinds, out                                                         # a burst is news


def test_an_outage_is_debounced_then_alarms_router_immune_hook_and_recovers():
    p, r, f, calls, s, d = producer(entprell_s=60)
    f.put(line("mail"))
    p.tick()
    T[0] += 30
    f.put(line("mail", verbunden=False))
    assert p.tick()["posted"] == [] and calls == []                                                      # first bad look: a blip is no outage
    T[0] += 70
    f.put(line("mail", verbunden=False))
    out = p.tick()
    assert [(x["kind"], x["key"]) for x in out["posted"] if x["kind"] == "kanal.ausfall"] == [("kanal.ausfall", "mail")], out
    assert len(calls) == 1 and calls[0][:2] == ("mail", "getrennt") and "mail" in calls[0][2].lower() and "Max" not in calls[0][2], calls
    T[0] += 120
    f.put(line("mail", verbunden=False))
    p.tick()
    assert len(calls) == 1, "one alarm per episode, not one per beat"
    res = r.cycle("hello", [], budget_chars=400)                                                         # mail and WhatsApp outages interrupt the main layer once
    assert "mail" in res["line"].lower() and any(i.startswith("sig:kanal.ausfall") for i in res["interrupts"]), res
    T[0] += 130
    f.put(line("mail"))
    out = p.tick()
    assert any(x["kind"] == "kanal.ausfall" and x["value"].startswith("ok") for x in out["posted"]) and calls[-1][1] == "ok", (out, calls)       # the recovery clears the alarm
    assert p.view()["kanaele"]["mail"]["ausfall"] is False


def test_phone_outage_alarms_immune_but_does_not_interrupt_the_main_layer():
    p, r, f, calls, s, d = producer(entprell_s=0)
    f.put(line("phone", ungelesen=None, bekannt=None, unbekannt=None))
    p.tick()
    T[0] += 30
    f.put(line("phone", verbunden=False, ungelesen=None, bekannt=None, unbekannt=None))
    out = p.tick()
    assert any(x["kind"] == "kanal.ausfall" and x["key"] == "phone" for x in out["posted"]) and calls and calls[0][0] == "phone", (out, calls)
    res = r.cycle("hello", [], budget_chars=400)
    assert res["interrupts"] == [] and res["line"] == "", res                                            # a phone that is simply unplugged is no emergency for the main layer


def test_a_silent_source_is_an_outage_only_after_it_was_alive_and_a_deliberate_off_is_none():
    p, r, f, calls, s, d = producer(entprell_s=0, stumm_s=300)
    assert p.tick()["posted"] == [] and p.view()["kanaele"] == {}                                        # never connected: nothing to report
    f.put(line("wa"), age=10)
    p.tick()
    f.items = [dict(f.items[0], age_s=900)]                                                              # the host feed went quiet (daemon stopped, VM paused)
    T[0] += 900
    out = p.tick()
    assert any(x["kind"] == "kanal.ausfall" and x["value"].startswith("stumm") for x in out["posted"]) and calls[-1][1] == "stumm", (out, calls)
    p2, r2, f2, calls2, s2, d2 = producer(entprell_s=0)
    f2.put(line("wa", verbunden="aus"))
    p2.tick()
    T[0] += 60
    f2.put(line("wa", verbunden="aus"))
    assert p2.tick()["posted"] == [] and calls2 == []


def test_only_the_host_feed_device_may_speak_and_old_lines_do_not_count():
    p, r, f, calls, s, d = producer(entprell_s=0)
    f.put(line("mail", verbunden=False), name="evil-cam")                                                # another approved device forges a channel line
    assert p.tick()["kanaele"] == {} and calls == []
    f.put("Z|kanal-mail|z=ok;neu=0;ung=0;alter=keine;abs=keine;dring=normal;fehler=0;burst=0 Max schreibt")
    assert p.tick()["kanaele"] == {}, "a line with extra text is refused whole"
    f.put(line("mail"), age=7200)
    assert p.tick()["kanaele"] == {}


def test_signals_never_carry_content_over_an_adversarial_run():
    p, r, f, calls, s, d = producer(entprell_s=0)
    f.put(line("mail"))
    p.tick()
    for i in range(6):
        T[0] += 100
        f.put(line("mail", verbunden=bool(i % 2), neu=i * 3, unbekannt=i, burst=i == 4, fehler=i))
        p.tick()
    blob = json.dumps(r._load())
    for bad in ("@", "Betreff", "Subject", "http", "+43", "Passwort"):
        assert bad not in blob, bad
    assert r._load()["queue"], "the run must have produced signals, else this proves nothing"
    for it in r._load()["queue"]:
        assert it["system"] == "kanaele" and len(it["text"]) <= 160 and "\n" not in it["text"], it


# ---------------------------------------------------------------- Okulus (feed) and cdaemon
def okulus(llm_calls, flags=()):
    d = tempfile.mkdtemp(prefix="kanal-ok-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    rt = R.Router(s)
    ret = RT.Retina(os.path.join(d, "retina"))
    sid, tok = ret.register("host-sehen", "push", {"modality": "video"})
    ret.approve(sid)
    reply = json.dumps({"bewertung": [], "moeglichkeiten": [{"text": "mail channel steady", "p": 0.6, "erwartet": "quiet", "widerlegt_wenn": "burst"}],
                        "urteil": {"relevanz": 0.8, "konfidenz": 0.8, "kurz": "Mail channel is connected, one stranger wrote.", "lage": "arbeitet_am_rechner"}, "lehre": None,
                        "zusammenschau": {"verhaeltnis": "nur_sicht", "text": "Only the channel feed reports.", "folgerung": "keine"}})

    def llm(model, system, prompt):
        llm_calls.append(prompt)
        return reply
    fl = os.path.join(d, "flags")
    os.makedirs(fl)
    for f_ in flags:
        open(os.path.join(fl, f_), "w").close()
    ok = O.Okulus(rt, os.path.join(d, "okulus.db"), clock=time.time, retina=O.own_retina(ret), llm=llm, picker=lambda: ["m1"], flags_dir=fl, mem_ok=lambda: True)
    return ok, rt, ret, sid, tok, s


def test_channel_lines_reach_okulus_through_the_thalamus_and_only_its_verdict_goes_on():
    calls = []
    ok, rt, ret, sid, tok, s = okulus(calls)
    ret.push(sid, tok, "\n".join([line("mail", neu=2, unbekannt=1, letzte_ts=time.time() - 20), line("wa"), line("phone", ungelesen=None, bekannt=None, unbekannt=None)]))
    assert ok.tick() == "gedacht"
    assert "[kanal-mail] z=ok;neu=1-3" in calls[0] and "[kanal-wa]" in calls[0] and "[kanal-phone]" in calls[0], calls[0]
    q = rt._load()["queue"]
    assert [i["kind"] for i in q] == ["okulus.urteil"] and "kanal-mail" not in json.dumps(q), q            # raw channel lines never travel on; the verdict does
    assert ok.tick() == "unveraendert"                                                                    # the same feed again: nothing to think
    ret.push(sid, tok, line("mail", neu=2, unbekannt=1, letzte_ts=time.time() - 20))                      # heartbeat refresh
    assert ok.tick() in ("unveraendert", "zu_frueh") and len(calls) == 1, calls                          # same classes = same hash: no second model call


def test_cdaemon_reads_the_okulus_line_that_came_from_the_channel_feed():
    calls = []
    ok, rt, ret, sid, tok, s = okulus(calls)
    ret.push(sid, tok, line("mail", neu=2, unbekannt=1, letzte_ts=time.time() - 20))
    assert ok.tick() == "gedacht"
    prompts = []
    dbp = os.path.join(tempfile.mkdtemp(), "cd.db")
    KEEP.append(os.path.dirname(dbp))
    dd = D.CDaemon(lambda *a, **k: {"posted": True}, lambda system, prompt: prompts.append(prompt) or "I keep watch.", lambda: {"cpu": 0.1, "mem": 0.2, "load": 0.1, "latency": 0.1}, dbp,
                   sicht=lambda: ok.status().get("line") if (ok.status()["organs"].get("sehen") or {}).get("status") == "ok" else "")
    dd.tick_all()
    assert prompts and "Mail channel is connected" in prompts[0], prompts


def test_an_outage_reaches_okulus_as_news_through_its_gwt_ears():
    calls = []
    ok, rt, ret, sid, tok, s = okulus(calls)
    ret.push(sid, tok, line("mail"))
    assert ok.tick() == "gedacht"
    p = K.Produzent(rt, lambda: [{"age_s": 1.0, "name": "host-sehen", "line": line("mail", verbunden=False)}], clock=lambda: T[0], entprell_s=0)
    p.tick()
    T[0] += 30
    p.tick()
    assert any(i["kind"] == "kanal.ausfall" for i in rt.inbox("okulus")["items"]), rt.inbox("okulus")
    ok.zset("letzter_aufruf", 0)
    assert ok.tick() == "gedacht" and "Kanal mail" in calls[-1], calls[-1]                                # the outage text came in as a GWT ear item, classes only


def test_routine_is_filtered_before_any_model_and_news_and_bursts_get_through_with_the_gate_on():
    """measured, not assumed: with the thalamus gate ON a heartbeat or an ordinary new mail costs no model call; a stranger, a burst and an outage do (router ears + thalamus)"""
    calls = []
    ok, rt, ret, sid, tok, s = okulus(calls, flags=("VORSTUFE_GATE_AN",))
    now = [time.time()]
    ok.clock = rt.clock = lambda: now[0]
    p = K.Produzent(rt, lambda: ret.recent(3600, 50), clock=lambda: now[0], entprell_s=0)

    def beat(**kw):
        ret.push(sid, tok, "\n".join([line("mail", **kw), line("wa"), line("phone", ungelesen=None, bekannt=None, unbekannt=None)]))
        p.tick()
        return ok.tick()
    assert beat() == "gedacht" and len(calls) == 1
    for _ in range(8):
        now[0] += 10
        assert beat() == "unveraendert"
    assert len(calls) == 1, "routine heartbeats cost no model call"
    now[0] += 130
    assert beat(neu=1, ungelesen=1, letzte_ts=now[0] - 5) == "gewoehnt" and len(calls) == 1, "one ordinary new mail is habituated"
    now[0] += 130
    assert beat(neu=2, ungelesen=2, unbekannt=1, letzte_ts=now[0] - 5) == "gedacht" and len(calls) == 2, "a stranger is news"
    now[0] += 130
    assert beat(neu=14, burst=True, letzte_ts=now[0] - 1) == "gedacht" and len(calls) == 3, "a burst is news"
    now[0] += 130
    assert beat(verbunden=False) == "gedacht" and len(calls) == 4, "an outage is news"
    assert all("Betreff" not in c and "@" not in c for c in calls)


# ---------------------------------------------------------------- immune
def test_immune_gets_the_outage_as_an_alert_with_a_rest_period():
    s, r, d = mk()
    fl = os.path.join(d, "flags")
    os.makedirs(fl)
    im = I.Immune(s, r, os.path.join(d, "gwt-immune", "immune.db"), clock=lambda: T[0], flags_dir=fl, persona_path=os.path.join(HERE, "gwt_immune_persona.txt"), code_dir=d, test_runner=lambda d_: (True, "stub"))
    hook = K.alarm_immune(im)
    hook("mail", "getrennt", "Kanal mail: Verbindung weg (getrennt)")
    hook("mail", "getrennt", "Kanal mail: Verbindung weg (getrennt)")                                   # the same episode again: rests
    rows = [a for a in im.history("actions", 20) if a["knob"] == "alert:kanal-mail"]
    assert len(rows) == 1 and rows[0]["verdict"] == "alert" and "Verbindung weg" in str(rows[0]["new"]), rows
    hook("phone", "getrennt", "Kanal phone: Verbindung weg (getrennt)")
    assert any(a["knob"] == "alert:kanal-phone" for a in im.history("actions", 20))
    hook("mail", "ok", "Kanal mail: wieder verbunden")                                                  # recovery is no alert
    assert len([a for a in im.history("actions", 20) if a["knob"] == "alert:kanal-mail"]) == 1
    hook(None, None, None)                                                                              # a bad call never raises


# ---------------------------------------------------------------- tools stay in the main layer
def test_content_only_on_call_by_the_main_layer_read_only_and_redacted():
    seen = []

    def handle(tool, args):
        seen.append(tool)
        return 200, {"mails": [{"uid": 1, "from": "max@example.org", "subject": "Rechnung token=sk-ABCDEF1234567890ABCDEF", "date": "x"}]}
    ok = K.abruf("mail", "mail_list", {"account": "a", "unseen": True}, handle, wer="hauptschicht")
    assert ok["ok"] and "sk-ABCDEF" not in json.dumps(ok) and "Rechnung" in json.dumps(ok), ok
    for tool in ("mail_send", "mail_draft", "mail_move", "mail_mark"):
        res = K.abruf("mail", tool, {}, handle, wer="hauptschicht")
        assert res["ok"] is False and "Freigabe" in res["grund"], (tool, res)
    assert seen == ["mail_list"], seen                                                                   # the refused tools were never called
    for wer in ("okulus", "kanaele", "loop", "", None):
        assert K.abruf("mail", "mail_list", {}, handle, wer=wer)["ok"] is False                          # no background reader: content is pulled by the main layer only
    assert K.abruf("wa", "send", {}, handle, wer="hauptschicht")["ok"] is False and K.abruf("phone", "call", {}, handle, wer="hauptschicht")["ok"] is False
    assert seen == ["mail_list"]
    big = K.abruf("mail", "mail_read", {}, lambda t, a: (200, {"text": "x " * 20000}), wer="hauptschicht")
    assert len(json.dumps(big)) < 9000, len(json.dumps(big))


def test_counting_adapters_return_numbers_and_drop_what_they_saw():
    now = 1_000_000.0
    mails = [{"uid": 5, "from": "Max Mustermann <max@example.org>", "subject": "Geheim", "date": "Tue, 8 Dec 2026 10:00:00 +0100"},
             {"uid": 6, "from": "frau@bekannt.at", "subject": "Hallo", "date": "Tue, 8 Dec 2026 11:00:00 +0100"}]
    called = []

    def handle(tool, args):
        called.append((tool, dict(args)))
        return 200, {"mails": mails}
    raw = K.mail_zaehler(handle, "frank", {"frau@bekannt.at"}, now)
    assert called == [("mail_list", {"account": "frank", "unseen": True})], called                     # one read-only listing, nothing else
    assert raw["ungelesen"] == 2 and raw["unbekannt"] == 1 and raw["bekannt"] == 1 and raw["verbunden"] is True, raw
    assert "Max" not in json.dumps(raw) and "Geheim" not in json.dumps(raw) and "@" not in json.dumps(raw)
    assert K.mail_zaehler(lambda t, a: (502, {"error": "x"}), "frank", set(), now)["verbunden"] is False
    assert K.mail_zaehler(lambda t, a: 1 / 0, "frank", set(), now)["verbunden"] is False
    hb = {"wa_state": "ready", "ts": now - 10, "queue_len": 0, "last_error": None}
    assert K.wa_zaehler(hb, now)["verbunden"] is True and K.wa_zaehler(dict(hb, wa_state="qr"), now)["verbunden"] is False
    assert K.wa_zaehler(dict(hb, ts=now - 900), now)["verbunden"] is False and K.wa_zaehler(dict(hb, last_error="wrong-chat"), now)["fehler"] == 1
    assert K.wa_zaehler(None, now)["verbunden"] is None
    dev = {"adb": True, "geraete": [{"serial": "ABC123", "zustand": "device", "modell": "Pixel"}], "schritt": "verbunden"}
    assert K.phone_zaehler(dev)["verbunden"] is True and "ABC123" not in json.dumps(K.phone_zaehler(dev)) and "Pixel" not in json.dumps(K.phone_zaehler(dev))
    assert K.phone_zaehler({"adb": True, "geraete": [], "schritt": "kein_geraet"})["verbunden"] is False
    assert K.phone_zaehler({"adb": True, "geraete": [{"zustand": "unauthorized"}], "schritt": "nicht_autorisiert"})["fehler"] >= 3
    assert K.phone_zaehler({"adb": False, "geraete": [], "schritt": "adb_fehlt"})["verbunden"] is None


def test_the_module_cannot_send_and_does_not_talk_to_any_model_or_network():
    src = open(os.path.join(HERE, "mgd_kanaele.py")).read()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    code = re.sub(r'""".*?"""', "", code, flags=re.S)
    for bad in ("import mgd_wasend", "import mgd_walink", "import mgd_mail", "import mgd_wachat", "import mgd_phone", "urllib", "socket", "subprocess", "requests", "omni", "llm(", "smtplib", "imaplib"):
        assert bad not in code, bad
    for banned_call in ("handle(\"mail_send\"", "handle('mail_send'", "aktion(", "send_message("):
        assert banned_call not in code, banned_call


def test_status_view_for_the_gui_has_no_content():
    p, r, f, calls, s, d = producer(entprell_s=0)
    f.put(line("mail", neu=3, unbekannt=1, letzte_ts=T[0] - 5))
    p.tick()
    v = p.view()
    assert set(v) >= {"kanaele", "ausfaelle", "gesehen_s"} and v["kanaele"]["mail"]["z"] == "ok" and v["kanaele"]["mail"]["abs"] == "unbekannt", v


def test_a_standing_outage_is_posted_again_after_a_while_without_a_second_immune_alarm():
    p, r, f, calls, s, d = producer(entprell_s=0, reassert_s=1200)
    f.put(line("wa"))
    p.tick()
    T[0] += 30
    f.put(line("wa", verbunden=False))
    assert [x["kind"] for x in p.tick()["posted"]] == ["kanal.ausfall"]
    T[0] += 600
    f.put(line("wa", verbunden=False))
    assert p.tick()["posted"] == []
    T[0] += 700
    f.put(line("wa", verbunden=False))
    assert [x["kind"] for x in p.tick()["posted"]] == ["kanal.ausfall"] and len(calls) == 1, "re-posted for the router (its item would expire), immune alarmed once"


def test_real_unix_timestamps_are_not_capped():
    now = 1_800_000_000.0                                  # found on the first host run: a counter cap was applied to timestamps and every age became "alt"
    assert K.klassen(dict(RAW_OK, neu=1, letzte_ts=now - 30), now)["alter"] == "frisch"
    assert K.klassen(dict(RAW_OK, neu=1, letzte_ts=now - 7200), now)["alter"] == "heute"
    assert K.wa_zaehler({"wa_state": "ready", "ts": now - 5, "last_error": None}, now)["verbunden"] is True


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
