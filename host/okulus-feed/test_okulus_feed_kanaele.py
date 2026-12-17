#!/usr/bin/env python3
"""Checks for the HOST channel source of the Okulus feed (okulus_feed.KanalQuelle): mail monitor, WhatsApp watch and adb phone state as Z|kanal-* lines, counters and states only, never content.
All sources are stand-ins in temp dirs; nothing real is read. The lines must be accepted by the guest's strict parser (mgd_kanaele). pytest or standalone (JSON)."""
import json, os, shutil, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import okulus_feed as F
import mgd_kanaele as K

KEEP = []
NOW = [1_800_000_000.0]


def env():
    d = tempfile.mkdtemp(prefix="kanalhost-")
    KEEP.append(d)
    st, conf, mg = os.path.join(d, "state"), os.path.join(d, "conf"), os.path.join(d, "mgd")
    for x in (st, conf, os.path.join(st, "wa-web"), os.path.join(mg, "wachat")):
        os.makedirs(x)
    return d, st, conf, mg


def put(path, text, mtime=None):
    open(path, "w").write(text)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def mail_files(st, uid, fehler=0, run_age=60.0, log_age=7200.0):
    put(os.path.join(st, "mail-monitor-buchung-letzte-uid.txt"), str(uid), NOW[0] - run_age)
    put(os.path.join(st, "mail-monitor-buchung-fehlerlaeufe.txt"), str(fehler))
    log = os.path.join(st, "mail-monitor-buchung.log")
    os.path.exists(log) and os.chmod(log, 0o644)
    put(log, "2026-12-08T15:05:37 46702 | Subject: GEHEIM Rechnung From: Max Mustermann <max@example.org>\n", NOW[0] - log_age)


def quelle(st, conf, mg, active="active", phone=None):
    return F.KanalQuelle(state=st, mgd=mg, conf=conf, clock=lambda: NOW[0], run=lambda argv: (0, active + "\n"), adb_status=lambda: phone if phone is not None else {"adb": True, "geraete": [], "schritt": "kein_geraet"})


def parsed(recs):
    out = {}
    for ch, key, text in recs:
        assert ch == "Z" and key.startswith("kanal-"), (ch, key)
        k = K.parse_zeile("Z|%s|%s" % (key, text))
        assert k, (key, text)                                     # the guest's strict parser accepts every line the host builds
        out[k[0]] = k[1]
    return out


def test_all_three_channels_become_accepted_class_lines_and_nothing_else():
    d, st, conf, mg = env()
    mail_files(st, 100)
    q = quelle(st, conf, mg, phone={"adb": True, "geraete": [{"serial": "SERIAL123", "zustand": "device", "modell": "Pixel 9"}], "schritt": "verbunden"})
    recs = q()
    c = parsed(recs)
    assert sorted(c) == ["mail", "phone", "wa"] and c["mail"]["z"] == "ok" and c["phone"]["z"] == "ok" and c["wa"]["z"] == "ok", c
    blob = json.dumps(recs)
    for bad in ("SERIAL123", "Pixel", "GEHEIM", "Mustermann", "@", "Rechnung"):
        assert bad not in blob, bad


def test_the_off_switch_and_missing_sources_say_nothing_or_unknown_never_invent():
    d, st, conf, mg = env()
    open(os.path.join(conf, "KANAELE_AUS"), "w").close()
    assert quelle(st, conf, mg)() == []                                                          # Andreas' switch: nothing leaves
    os.remove(os.path.join(conf, "KANAELE_AUS"))
    c = parsed(quelle(st, conf, mg, phone={"adb": False, "geraete": [], "schritt": "adb_fehlt"})())
    assert c["mail"]["z"] == "unbekannt" and c["phone"]["z"] == "unbekannt", c                  # no mail files, no adb: unknown, not "connected"
    open(os.path.join(st, "wa-web", "AUS"), "w").close()
    assert parsed(quelle(st, conf, mg)())["wa"]["z"] == "aus"                                    # switched off on purpose is not an outage
    assert parsed(quelle(st, conf, mg, active="failed")())["wa"]["z"] == "aus"


def test_mail_counts_new_mail_from_the_uid_without_ever_opening_the_log():
    d, st, conf, mg = env()
    mail_files(st, 100)
    log = os.path.join(st, "mail-monitor-buchung.log")
    q = quelle(st, conf, mg)
    assert parsed(q())["mail"]["neu"] == "0"                                                     # first look: no history, no news
    os.chmod(log, 0)                                                                             # unreadable: a source that only stats it still works
    NOW[0] += 60
    mail_files(st, 102, log_age=30)
    os.chmod(log, 0)
    c = parsed(q())["mail"]
    assert c["neu"] == "1-3" and c["alter"] == "frisch" and c["z"] == "ok" and c["ung"] == "-" and c["abs"] == "n/a", c
    NOW[0] += 60
    mail_files(st, 112, log_age=10)
    c = parsed(q())["mail"]
    assert c["neu"] == "10+" and c["burst"] == "1" and c["dring"] == "hoch", c
    NOW[0] += 60
    mail_files(st, 112, fehler=3, run_age=60)
    assert parsed(q())["mail"]["z"] == "fehler"
    NOW[0] += 60
    mail_files(st, 112, run_age=4000)
    assert parsed(q())["mail"]["z"] == "getrennt"                                                # the monitor has not run for over 30 minutes
    os.chmod(log, 0o644)


def test_whatsapp_counts_only_numbers_from_the_content_free_watch_log_and_its_service_state():
    d, st, conf, mg = env()
    t = NOW[0]
    rows = [{"ts": t - 7200, "e": "Max Mustermann schrieb", "grund": "Betreff", "quelle": "web"}, {"ts": t - 600, "e": "x", "quelle": "web", "neu": 1, "textlaenge": 16},
            {"ts": t - 40, "e": "y", "quelle": "web", "neu": 2, "doppelt": 0}]
    put(os.path.join(st, "wa-web", "log.jsonl"), "\n".join(json.dumps(r) for r in rows) + "\nnot json at all Max\n")
    recs = quelle(st, conf, mg)()
    c = parsed(recs)["wa"]
    assert c["z"] == "ok" and c["neu"] == "1-3" and c["alter"] == "frisch", c
    assert "Max" not in json.dumps(recs) and "Betreff" not in json.dumps(recs)
    put(os.path.join(mg, "wachat", "heartbeat.json"), json.dumps({"wa_state": "qr", "ts": t - 5, "queue_len": 0, "last_error": None}), t - 5)
    assert parsed(quelle(st, conf, mg)())["wa"]["z"] == "getrennt"                               # the page is not in the ready state: not connected
    assert parsed(quelle(st, conf, mg, active="inactive")())["wa"]["z"] == "getrennt"
    assert parsed(quelle(st, conf, mg, active="failed")())["wa"]["z"] == "getrennt"
    put(os.path.join(st, "wa-web", "log.jsonl"), "".join(json.dumps({"ts": t - 10, "neu": 1}) + "\n" for _ in range(6)))
    os.remove(os.path.join(mg, "wachat", "heartbeat.json"))
    c = parsed(quelle(st, conf, mg)())["wa"]
    assert c["burst"] == "1" and c["neu"] == "4-9", c


def test_the_feeder_pushes_each_channel_line_through_its_own_device_and_the_guest_producer_reads_them():
    d, st, conf, mg = env()
    mail_files(st, 100)
    sent = []
    f = F.Feeder([quelle(st, conf, mg)], lambda dev, text: sent.append((dev.name, text)), clock=lambda: NOW[0])
    assert f.beat()["zeilen"] == 3 and sorted(n for n, _t in sent) == ["Kanal Handy", "Kanal Mail", "Kanal WhatsApp"], sent        # three channels = three devices, one line each
    lines = [t for _n, t in sent]
    assert sorted(l.split("|")[1] for l in lines) == ["kanal-mail", "kanal-phone", "kanal-wa"] and all(l.startswith("Z|") and "\n" not in l for l in lines), lines
    p = K.Produzent(type("R", (), {"post": lambda *a, **k: {"accepted": False}})(), lambda: [{"age_s": 1.0, "name": "host-sehen", "line": l} for l in lines], clock=lambda: NOW[0])
    assert sorted(p.tick()["kanaele"]) == ["mail", "phone", "wa"]
    NOW[0] += 15
    assert f.beat()["zeilen"] == 0, "unchanged classes: silence until the heartbeat"


def test_real_sources_list_the_channel_source_and_a_broken_one_never_stops_the_beat():
    assert any(isinstance(s, F.KanalQuelle) for s in F.real_sources())

    def boom():
        raise RuntimeError("x")
    sent = []
    f = F.Feeder([boom, lambda: [("Z", "kanal-mail", "z=ok")]], lambda k, t: sent.append(t))
    assert f.beat()["zeilen"] == 1


def test_the_channel_code_reads_no_content_and_sends_nothing():
    src = open(os.path.join(HERE, "okulus_feed.py")).read()
    for bad in ("imaplib", "smtplib", "mail_send", "send_message", "wasend", "sendkeys", "adb\", \"shell", "\"shell\""):
        assert bad not in src, bad


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-800:]]
    for x in KEEP:
        shutil.rmtree(x, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
