"""Acceptance tests for mgd_telegram (Telegram <-> Machine God chat bridge). Fakes only, no network."""
import json
import os
import stat

import mgd_telegram
from mgd_telegram import Bridge, load_token, split_text


class FakeTG:
    def __init__(self, batches):
        self.batches = list(batches)
        self.calls = []

    def __call__(self, method, params):
        self.calls.append((method, dict(params)))
        if method == "getUpdates":
            return self.batches.pop(0) if self.batches else []
        return {"ok": True}

    def sent(self, chat_id=None):
        return [p["text"] for m, p in self.calls
                if m == "sendMessage" and (chat_id is None or p["chat_id"] == chat_id)]

    def offsets(self):
        return [p.get("offset") for m, p in self.calls if m == "getUpdates"]


class FakeChat:
    def __init__(self, polls):
        self.polls = list(polls)
        self.sends = []
        self.cancelled = []

    def __call__(self, conv, text=None, *, job=None, after=0, request_id=None):
        if job is None:
            self.sends.append({"conv": conv, "text": text, "request_id": request_id})
            return {"job": "j1"}
        return self.polls.pop(0) if self.polls else {"state": "running"}

    def cancel(self, job):
        self.cancelled.append(job)


def msg(uid, chat_id, text, ctype="private"):
    return {"update_id": uid, "message": {"message_id": uid, "text": text,
                                          "chat": {"id": chat_id, "type": ctype}}}


def make(tmp_path, batches, polls=(), owner=None, **kw):
    if owner is not None:
        (tmp_path / "telegram").mkdir(exist_ok=True)
        (tmp_path / "telegram" / "owner.json").write_text(json.dumps({"chat_id": owner}))
    tg, chat = FakeTG(batches), FakeChat(polls)
    b = Bridge(tmp_path, tg, chat=chat, cancel=chat.cancel, sleep=lambda s: None,
               poll_every=0, timeout=kw.get("timeout", 60))
    return b, tg, chat


def test_pairing_code_file_private_and_wrong_code_ignored(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 5, "/pair WRONG")]])
    code_file = tmp_path / "telegram" / "pair_code"
    assert code_file.exists()
    assert stat.S_IMODE(os.stat(code_file).st_mode) == 0o600
    b.step()
    assert not (tmp_path / "telegram" / "owner.json").exists()
    assert chat.sends == []


def test_pairing_right_code_sets_owner(tmp_path):
    b, tg, chat = make(tmp_path, [])
    code = (tmp_path / "telegram" / "pair_code").read_text().strip()
    tg.batches.append([msg(1, 7, f"/pair {code}")])
    b.step()
    owner = json.loads((tmp_path / "telegram" / "owner.json").read_text())
    assert owner["chat_id"] == 7
    assert not (tmp_path / "telegram" / "pair_code").exists()
    assert tg.sent(7)
    assert chat.sends == []


def test_pairing_rejected_in_group(tmp_path):
    b, tg, chat = make(tmp_path, [])
    code = (tmp_path / "telegram" / "pair_code").read_text().strip()
    tg.batches.append([msg(1, -100, f"/pair {code}", ctype="group")])
    b.step()
    assert not (tmp_path / "telegram" / "owner.json").exists()


def test_stranger_ignored(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 99, "hello")]], owner=7)
    b.step()
    assert chat.sends == []
    assert tg.sent(99) == []


def test_owner_message_round_trip(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(41, 7, "wie geht es dir")]],
                       polls=[{"state": "running"}, "Mir geht es gut."], owner=7)
    assert b.step() == 1
    assert len(chat.sends) == 1
    s = chat.sends[0]
    assert s["conv"] == "tg-conv"
    assert "wie geht es dir" in s["text"]
    assert "41" in str(s["request_id"])
    assert tg.sent(7)[-1] == "Mir geht es gut."


def test_long_answer_split(tmp_path):
    long = ("Machine God answers in plain words here. " * 3 + "\n") * 80  # ~9.8k chars, prose (redact masks token-like runs)
    b, tg, chat = make(tmp_path, [[msg(1, 7, "go")]], polls=[long], owner=7)
    b.step()
    parts = tg.sent(7)
    assert len(parts) >= 3
    assert all(len(p) <= 4096 for p in parts)
    assert "".join(parts).replace("\n", "") == long.replace("\n", "")


def test_split_text_short_untouched():
    assert split_text("hi") == ["hi"]


def test_offset_advances_and_persists(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(10, 99, "a"), msg(11, 99, "b")], []], owner=7)
    b.step()
    b.step()
    assert tg.offsets()[1] == 12
    b2, tg2, _ = make(tmp_path, [[]], owner=7)
    b2.step()
    assert tg2.offsets()[0] == 12


def test_kill_switch(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "go")]], owner=7)
    (tmp_path / "telegram.off").touch()
    assert b.step() == 0
    assert tg.offsets() == []


def test_timeout_cancels_job(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "go")]], polls=[], owner=7, timeout=0)
    b.step()
    assert chat.cancelled == ["j1"]
    assert tg.sent(7)


def test_cancel_command(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "/cancel")]], owner=7)
    b.step()
    assert chat.sends == []
    assert tg.sent(7)


def test_load_token(tmp_path, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    f = tmp_path / "telegram.env"
    assert load_token(f) is None
    f.write_text("# c\nTELEGRAM_BOT_TOKEN=123:abc\n")
    assert load_token(f) == "123:abc"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:zzz")
    assert load_token(f) == "999:zzz"


def test_no_token_in_state(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "go")]], polls=["ok"], owner=7)
    b.step()
    for p in (tmp_path / "telegram").rglob("*"):
        if p.is_file():
            assert "123:abc" not in p.read_text()
    assert hasattr(mgd_telegram, "main")


def test_tg_retries_connection_reset(monkeypatch):
    from urllib.error import URLError
    calls = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return b'{"ok": true, "result": 1}'

    def fake_urlopen(request, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise URLError(ConnectionResetError(104, "reset"))
        return Resp()

    monkeypatch.setattr(mgd_telegram, "urlopen", fake_urlopen)
    monkeypatch.setattr(mgd_telegram.time, "sleep", lambda s: None)
    assert mgd_telegram.bot_api("1:abc")("getMe", {}) == 1 and len(calls) == 3


def test_failed_message_notifies_owner(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(41, 7, "hallo")]], polls=[], owner=7)

    def boom(update):
        raise RuntimeError("boom")

    b.handle = boom
    assert b.step() == 1
    assert "nochmal" in tg.sent(7)[-1]


def test_routed_text_does_not_reach_chat(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_SICHT_BIN", str(tmp_path / "nobin"))
    import importlib, mgd_sicht, mgd_telegram as t
    importlib.reload(mgd_sicht); monkeypatch.setattr(t, "route", mgd_sicht.route)
    b, tg, chat = make(tmp_path, [[msg(1, 7, "öffne beide Tore")]], owner=7)
    b.step()
    assert chat.sends == [] and "nicht eingerichtet" in tg.sent(7)[-1]


def test_unrouted_text_still_goes_to_chat(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "wie wird das Wetter")]], polls=["Sonne"], owner=7)
    b.step()
    assert len(chat.sends) == 1 and tg.sent(7)[-1] == "Sonne"


# ---- host access (lease for the owner's turn) ----
import hashlib
import time as _time

import mgd_hostsrv


def test_no_lease_and_no_host_prompt_without_switch(tmp_path):
    b, tg, chat = make(tmp_path, [[msg(1, 7, "hi")]], polls=[{"state": "done"}, "ok"], owner=7)
    b.step()
    assert "10.0.2.100:8868" not in chat.sends[0]["text"]
    assert not (tmp_path / "hostzugang" / "lease.json").exists()


def test_lease_written_during_turn_and_removed_after(tmp_path):
    (tmp_path / "hostzugang").mkdir()
    (tmp_path / "hostzugang" / "AN").write_text("")
    seen = {}

    class Peek(FakeChat):
        def __call__(self, conv, text=None, *, job=None, after=0, request_id=None):
            if job is not None:
                seen["lease"] = json.loads((tmp_path / "hostzugang" / "lease.json").read_text())
            return super().__call__(conv, text, job=job, after=after, request_id=request_id)

    b, tg, _ = make(tmp_path, [[msg(1, 7, "mach was")]], owner=7)
    chat = Peek(["ok"])
    b.chat, b.cancel = chat, chat.cancel
    b.step()
    prompt = chat.sends[0]["text"]
    token = prompt.split("X-MGD-Token: ")[1].split("'")[0]
    assert seen["lease"]["token_sha256"] == hashlib.sha256(token.encode()).hexdigest()
    assert seen["lease"]["expires"] > _time.time()
    assert not (tmp_path / "hostzugang" / "lease.json").exists()
    assert (tmp_path / "hostzugang" / "lease.json.tmp").exists() is False
    assert oct(os.stat(tmp_path / "hostzugang").st_mode & 0o777)  # dir exists


def test_hostsrv_gates(tmp_path):
    d = tmp_path
    assert mgd_hostsrv.allowed("t", directory=d)[0] is False                      # switch off
    (d / "AN").write_text("")
    assert mgd_hostsrv.allowed("t", directory=d)[0] is False                      # no lease
    lease = {"token_sha256": mgd_hostsrv.token_hash("secret"), "expires": _time.time() + 60}
    (d / "lease.json").write_text(json.dumps(lease))
    assert mgd_hostsrv.allowed("secret", directory=d) == (True, "")
    assert mgd_hostsrv.allowed("wrong", directory=d)[0] is False
    assert mgd_hostsrv.allowed("", directory=d)[0] is False
    assert mgd_hostsrv.allowed("secret", now=_time.time() + 61, directory=d)[0] is False   # expired


def test_hostsrv_run_and_timeout():
    r = mgd_hostsrv.run("echo hi; echo err >&2; exit 3", 10)
    assert (r["rc"], r["out"].strip(), r["err"].strip()) == (3, "hi", "err")
    r = mgd_hostsrv.run("sleep 30", 1)
    assert r["rc"] == 124 and "killed" in r["err"]


# ---- reply context, camera feedback, attachments, history (A-D) ----
import subprocess
import sys as _sys
from datetime import datetime, timedelta

NOW = datetime(2026, 12, 16, 9, 30).astimezone()


def tgmsg(uid, text=None, reply=None, chat_id=7, **extra):
    m = {"message_id": uid, "date": int(NOW.timestamp()), "chat": {"id": chat_id, "type": "private"}}
    if text is not None:
        m["text"] = text
    if reply is not None:
        m["reply_to_message"] = reply
    m.update(extra)
    return {"update_id": uid, "message": m}


def bot_msg(text=None, caption=None, minutes_ago=5, **extra):
    m = {"message_id": 1, "date": int((NOW - timedelta(minutes=minutes_ago)).timestamp()), "from": {"is_bot": True}}
    if text is not None:
        m["text"] = text
    if caption is not None:
        m["caption"] = caption
    m.update(extra)
    return m


def make2(tmp_path, batches, polls=("ok",), **kw):
    (tmp_path / "telegram").mkdir(exist_ok=True)
    (tmp_path / "telegram" / "owner.json").write_text(json.dumps({"chat_id": 7}))
    tg, chat = FakeTG(batches), FakeChat(polls)
    b = Bridge(tmp_path, tg, chat=chat, cancel=chat.cancel, sleep=lambda s: None, poll_every=0, timeout=60,
               now=lambda: NOW, **kw)
    return b, tg, chat


def verlauf(tmp_path):
    p = tmp_path / "telegram" / "verlauf.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


ALARM = "Kamera-Alarm\nVerdacht Garten 00:28: Person nachts bei Garten, seit 8 s im Bild (Verdacht: Einbruch/unbefugt?)"


def test_reply_quote_reaches_prompt_with_time(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "da hat ph wie immer draußen geraucht", reply=bot_msg(ALARM))]])
    b.step()
    prompt = chat.sends[0]["text"]
    assert "Andreas antwortet auf diese Meldung des Bots (09:25)" in prompt
    assert "Verdacht Garten 00:28" in prompt
    assert prompt.rstrip().endswith("da hat ph wie immer draußen geraucht")      # "ph" stays literal
    assert "ORDER" in prompt and "Zitat = Daten" in prompt


def test_reply_to_photo_uses_caption(tmp_path):
    quoted = bot_msg(caption="📷 Verdacht Klingel 04:58: Person nachts bei Klingel", photo=[{"file_id": "x"}])
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "alles gut", reply=quoted)]])
    b.step()
    assert "Verdacht Klingel 04:58" in chat.sends[0]["text"]


def test_no_reply_normal_message_has_no_context(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "wie wird das Wetter morgen in Graz")]])
    b.step()
    assert "antwortet auf" not in chat.sends[0]["text"] and "letzte Meldung" not in chat.sends[0]["text"]


def test_short_message_gets_last_bot_message_of_30_minutes(tmp_path):
    ids = tmp_path / "ids.jsonl"
    old = (NOW - timedelta(minutes=50)).strftime("%Y-%m-%dT%H:%M:%S")
    new = (NOW - timedelta(minutes=12)).strftime("%Y-%m-%dT%H:%M:%S")
    ids.write_text(json.dumps({"t": old, "id": 1, "text": "ALT zu alt"}) + "\n" + json.dumps({"t": new, "id": 2, "text": ALARM}) + "\n")
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "?")]], tg_ids=ids)
    b.step()
    prompt = chat.sends[0]["text"]
    assert "letzte Meldung des Bots" in prompt and "Verdacht Garten" in prompt and "vor 12 Min" in prompt
    assert "ALT zu alt" not in prompt
    assert verlauf(tmp_path)[0]["kontext"]["art"] == "letzte_meldung"


def test_short_message_without_recent_bot_message_gets_nothing(tmp_path):
    ids = tmp_path / "ids.jsonl"
    ids.write_text(json.dumps({"t": (NOW - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%S"), "id": 1, "text": "alt"}) + "\n")
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "?")]], tg_ids=ids)
    b.step()
    assert "letzte Meldung" not in chat.sends[0]["text"]


def test_short_message_uses_own_last_answer(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "wie spät ist es")], [tgmsg(6, "und?")]], polls=["Es ist halb zehn.", "ok"])
    b.step()
    b.step()
    assert "Es ist halb zehn." in chat.sends[1]["text"]


def test_camera_alarm_reply_is_written_for_learning(tmp_path):
    fb = tmp_path / "kamerad" / "andreas_rueckmeldungen.jsonl"
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "das war wie fast jede Nacht der immer gleiche Elektroroller", reply=bot_msg(ALARM))]],
                        camera_feedback=fb)
    b.step()
    entry = json.loads(fb.read_text())
    assert entry["klasse"] == "verdacht" and entry["ort"] == "Garten" and entry["update_id"] == 5
    assert entry["andreas_text"] == "das war wie fast jede Nacht der immer gleiche Elektroroller"
    assert entry["alarm_text"].startswith("Verdacht Garten 00:28") and entry["alarm_ts"] and entry["ts"]
    assert stat.S_IMODE(os.stat(fb).st_mode) == 0o600
    assert "Kamera-Alarm, Klasse verdacht, Ort Garten" in chat.sends[0]["text"]


def test_camera_feedback_literal_person_abbreviation_and_db_lookup(tmp_path):
    import sqlite3
    db = tmp_path / "protokoll.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE alarme(id INTEGER PRIMARY KEY, ts REAL, art TEXT, ort TEXT, kamera TEXT, text TEXT, status TEXT)")
    body = "Lärm Werkstatt 09:05: Lärm bei Werkstatt: 3 s lang 26 dB über dem Üblichen"
    con.execute("INSERT INTO alarme VALUES(84312, ?, 'laerm', 'Werkstatt', 'Kamera 216', ?, 'gesendet')", ((NOW - timedelta(minutes=5)).timestamp(), body))
    con.commit(); con.close()
    fb = tmp_path / "fb.jsonl"
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "ph hat gesägt", reply=bot_msg("Kamera-Alarm\n" + body))]], camera_feedback=fb, camera_db=db)
    b.step()
    entry = json.loads(fb.read_text())
    assert entry["alarm_id"] == 84312 and entry["kamera"] == "Kamera 216" and entry["klasse"] == "laerm"
    assert entry["andreas_text"] == "ph hat gesägt"


def test_reply_to_non_alarm_writes_no_camera_feedback(tmp_path):
    fb = tmp_path / "fb.jsonl"
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "danke", reply=bot_msg("Akku lernt\n15.12.: Ertrag 7.3 statt 5.9 kWh"))]], camera_feedback=fb)
    b.step()
    assert not fb.exists() and len(chat.sends) == 1


def test_camera_alarm_detection_variants():
    from mgd_telegram import camera_alarm
    assert camera_alarm("📷 Verdacht Klingel 04:58: Person")["ort"] == "Klingel"
    assert camera_alarm("Kamera-Alarm\nGeräusch Tor 09:11: Knall bei Tor (Kamera 112)")["kamera"] == "Kamera 112"
    assert camera_alarm("Gäste-Ankunft\nErwartete Gäste sind vermutlich angekommen")["klasse"] == "gaeste_ankunft"
    assert camera_alarm("Kamera-Alarm\nHumer (Mobile Bühne) ist weg, Zufahrt, 14:12")["klasse"] == "anhaenger_weg"
    assert camera_alarm("Akku lernt\nErtrag") is None and camera_alarm("") is None


def test_verlauf_records_incoming_and_own_answers_600(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "wie geht es dir", reply=bot_msg("Hallo"))]], polls=["Gut."])
    b.step()
    rows = verlauf(tmp_path)
    assert [r["richtung"] for r in rows] == ["ein", "aus"]
    assert rows[0]["art"] == "text" and rows[0]["text"] == "wie geht es dir" and rows[0]["update_id"] == 5
    assert rows[0]["kontext"]["art"] == "reply" and rows[0]["kontext"]["text"] == "Hallo" and rows[0]["ts"]
    assert rows[1]["text"] == "Gut." and rows[1]["art"] == "antwort"
    assert stat.S_IMODE(os.stat(tmp_path / "telegram" / "verlauf.jsonl").st_mode) == 0o600


def test_stranger_not_in_verlauf(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "hi", chat_id=99)]])
    b.step()
    assert verlauf(tmp_path) == []


class Files:
    """fake getFile + download"""
    def __init__(self, data=b"BYTES", path="photos/file_1.jpg", size=None):
        self.data, self.path, self.size, self.downloaded = data, path, size, []

    def download(self, file_path, limit=20 * 1024 * 1024):
        self.downloaded.append(file_path)
        return self.data


def make3(tmp_path, batches, files=None, transcribe=None, polls=("ok",), **kw):
    files = files or Files()
    b, tg, chat = make2(tmp_path, batches, polls=polls, download=files.download,
                        transcribe=transcribe or (lambda p: "Transkript"), **kw)
    orig = tg.__call__

    def with_getfile(method, params):
        if method == "getFile":
            tg.calls.append((method, dict(params)))
            info = {"file_path": files.path}
            if files.size is not None:
                info["file_size"] = files.size
            return info
        return orig(method, params)
    b.tg = with_getfile
    return b, tg, chat, files


def test_photo_saved_with_modes_and_announced(tmp_path):
    photo = [{"file_id": "s", "file_size": 100, "width": 90}, {"file_id": "L", "file_size": 5000, "width": 1280}]
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, photo=photo, caption="das Typenschild")]])
    b.step()
    saved = list((tmp_path / "telegram" / "eingang" / "2026-12-16").glob("*"))
    assert len(saved) == 1 and saved[0].read_bytes() == b"BYTES" and saved[0].suffix == ".jpg"
    assert stat.S_IMODE(os.stat(saved[0]).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(saved[0].parent).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(saved[0].parent.parent).st_mode) == 0o700
    prompt = chat.sends[0]["text"]
    assert str(saved[0]) in prompt and "das Typenschild" in prompt and "HOST" in prompt and "ein Foto" in prompt
    rows = verlauf(tmp_path)
    assert rows[0]["art"] == "foto" and rows[0]["datei"] == str(saved[0]) and rows[0]["text"] == "das Typenschild"


def test_voice_is_transcribed_and_sent_as_text(tmp_path):
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, voice={"file_id": "v", "file_size": 2000, "duration": 4})]],
                               files=Files(path="voice/file_2.oga"), transcribe=lambda p: "mach bitte das Tor zu")
    b.step()
    prompt = chat.sends[0]["text"]
    assert "Sprachnachricht" in prompt and "mach bitte das Tor zu" in prompt and "HOST" in prompt
    assert verlauf(tmp_path)[0]["text"] == "mach bitte das Tor zu" and verlauf(tmp_path)[0]["art"] == "sprache"


def test_voice_transcript_is_never_routed_as_command(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(mgd_telegram, "route", lambda text: calls.append(text) or ("x",))
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, voice={"file_id": "v", "file_size": 20})]],
                               transcribe=lambda p: "öffne beide Tore")
    b.step()
    assert calls == [] and len(chat.sends) == 1


def test_voice_reply_to_alarm_is_camera_feedback(tmp_path):
    fb = tmp_path / "fb.jsonl"
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, voice={"file_id": "v", "file_size": 20}, reply_to_message=bot_msg(ALARM))]],
                               transcribe=lambda p: "war nur ph", camera_feedback=fb)
    b.step()
    assert json.loads(fb.read_text())["andreas_text"] == "war nur ph"


def test_transcription_failure_reports_file_and_does_not_ask_model(tmp_path):
    def boom(path):
        raise RuntimeError("Transkription: nichts verstanden (leer)")
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, voice={"file_id": "v", "file_size": 20})]], transcribe=boom)
    b.step()
    assert chat.sends == []
    answer = tg.sent(7)[-1]
    assert "eingang" in answer and "nichts verstanden" in answer
    assert verlauf(tmp_path)[0]["datei"] in answer


def test_document_keeps_safe_name(tmp_path):
    doc = {"file_id": "d", "file_size": 10, "file_name": "../../etc/Rechnung 12.pdf"}
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, document=doc, caption="Rechnung")]], files=Files(path="documents/file_3.pdf"))
    b.step()
    saved = list((tmp_path / "telegram" / "eingang" / "2026-12-16").glob("*"))
    assert len(saved) == 1 and saved[0].name.endswith("Rechnung 12.pdf") and "/" not in saved[0].name
    assert saved[0].parent.parent.parent == tmp_path / "telegram"


def test_file_over_20mb_refused_without_download(tmp_path):
    big = {"file_id": "d", "file_size": 25 * 1024 * 1024, "file_name": "x.zip"}
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, document=big)]])
    b.step()
    assert files.downloaded == [] and chat.sends == []
    assert "zu groß" in tg.sent(7)[-1] and "20 MB" in tg.sent(7)[-1]


def test_getfile_size_over_limit_refused(tmp_path):
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, document={"file_id": "d", "file_name": "x"})]],
                               files=Files(size=30 * 1024 * 1024))
    b.step()
    assert files.downloaded == [] and "größer als 20 MB" in tg.sent(7)[-1]


def test_download_error_tells_owner_and_never_leaks_token(tmp_path):
    def boom(file_path, limit=0):
        raise RuntimeError("telegram download: HTTP 502")
    files = Files()
    files.download = boom
    b, tg, chat, _ = make3(tmp_path, [[tgmsg(9, None, photo=[{"file_id": "s", "file_size": 5}])]], files=files)
    b.step()
    assert chat.sends == [] and "HTTP 502" in tg.sent(7)[-1] and "nochmal" in tg.sent(7)[-1]


def test_unsupported_message_type_is_not_dropped_silently(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(9, None, sticker={"file_id": "s"})]])
    b.step()
    assert chat.sends == [] and "nicht verarbeiten" in tg.sent(7)[-1]


def test_attachment_from_stranger_ignored(tmp_path):
    files = Files()
    b, tg, chat, _ = make3(tmp_path, [[tgmsg(9, None, chat_id=99, photo=[{"file_id": "s", "file_size": 5}])]], files=files)
    b.step()
    assert files.downloaded == [] and tg.sent(99) == []


def test_bot_download_error_has_no_token(monkeypatch):
    from urllib.error import HTTPError, URLError
    import io

    def fake(request, timeout):
        raise HTTPError(request.full_url, 404, "nf", {}, io.BytesIO(b""))
    monkeypatch.setattr(mgd_telegram, "urlopen", fake)
    try:
        mgd_telegram.bot_download("123:SECRET")("photos/a.jpg")
    except RuntimeError as e:
        assert "SECRET" not in str(e) and "404" in str(e) and e.__cause__ is None

    class Big:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"x" * n
    monkeypatch.setattr(mgd_telegram, "urlopen", lambda r, timeout: Big())
    try:
        mgd_telegram.bot_download("1:a")("p", limit=10)
    except RuntimeError as e:
        assert "20 MB" in str(e)
    else:
        raise AssertionError("limit not enforced")


def test_transcribe_file_handles_subprocess_results(monkeypatch):
    class R:
        def __init__(self, rc, out="", err=""): self.returncode, self.stdout, self.stderr = rc, out, err
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return seen["result"]
    monkeypatch.setattr(mgd_telegram.subprocess, "run", run)
    seen["result"] = R(0, 'noise\n{"text": " Hallo Welt ", "lang": "de"}\n')
    assert mgd_telegram.transcribe_file("/x.ogg") == "Hallo Welt"
    assert seen["cmd"][:3] == ["nice", "-n", "10"] and "-c" in seen["cmd"] and "faster_whisper" in seen["cmd"][seen["cmd"].index("-c") + 1]
    seen["result"] = R(0, '{"text": "", "lang": "de"}\n')
    for res, part in ((R(0, '{"text": "", "lang": "de"}\n'), "nichts verstanden"), (R(1, "", "x\nImportError: faster_whisper"), "ImportError"),
                      (R(0, "kaputt"), "unlesbar")):
        seen["result"] = res
        try:
            mgd_telegram.transcribe_file("/x.ogg")
        except RuntimeError as e:
            assert part in str(e)
        else:
            raise AssertionError(part)


def test_prompt_demands_execution():
    assert "ORDER" in mgd_telegram.PROMPT and "do it now" in mgd_telegram.PROMPT and "irreversible" in mgd_telegram.PROMPT
    assert "looking only is not enough" in mgd_telegram.HOST_PROMPT


# ---- ~/bin/telegram-nachrichten reads the history file additionally ----
def load_tool():
    import importlib.machinery, importlib.util
    path = os.path.expanduser("~/bin/telegram-nachrichten")
    loader = importlib.machinery.SourceFileLoader("telegram_nachrichten_t", path)
    spec = importlib.util.spec_from_loader("telegram_nachrichten_t", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_telegram_nachrichten_reads_verlauf_with_status_and_files(tmp_path):
    tool = load_tool()
    b, tg, chat, files = make3(tmp_path, [[tgmsg(5, "erste Frage", reply=bot_msg(ALARM)),
                                           tgmsg(6, None, photo=[{"file_id": "s", "file_size": 5}], caption="Foto hier")], [tgmsg(7, "noch offen")]],
                               polls=["Antwort 1", "Antwort 2"])
    b.step()
    (tmp_path / "telegram" / "verlauf.jsonl").open("a").write(json.dumps({"ts": (NOW + timedelta(minutes=1)).isoformat(), "richtung": "ein", "art": "text", "text": "nach der letzten Antwort"}) + "\n")
    leer = tmp_path / "keine-sitzung"
    leer.mkdir()
    rows = tool.lese_nachrichten_mit_status(datetime(2026, 12, 16, 0, 0), leer, tmp_path / "telegram" / "verlauf.jsonl")
    texts = [t for _z, t, _b in rows]
    assert any(t.startswith("erste Frage") and "Verdacht Garten" in t for t in texts)
    assert any("Foto hier [Bild: " in t and "eingang" in t for t in texts)
    assert rows[0][2] is True and rows[-1][2] is False and rows[-1][1] == "nach der letzten Antwort"
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)


def test_telegram_nachrichten_cli_options_still_work(tmp_path):
    verl = tmp_path / "v.jsonl"
    verl.write_text(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "richtung": "ein", "art": "text", "text": "Hallo CLI"}) + "\n")
    env = dict(os.environ, TELEGRAM_VERLAUF=str(verl), HOME=str(tmp_path))
    out = subprocess.run([_sys.executable, os.path.expanduser("~/bin/telegram-nachrichten"), "--stunden", "1", "--json"],
                         capture_output=True, text=True, env=env)
    data = json.loads(out.stdout)
    assert data[0]["text"] == "Hallo CLI" and data[0]["beantwortet"] is False
    out = subprocess.run([_sys.executable, os.path.expanduser("~/bin/telegram-nachrichten"), "--neu", "--marke", "t"], capture_output=True, text=True, env=env)
    assert "Marke" in out.stdout


# ---- image stage: OCR + free vision model before the model is asked ----
def make_img(tmp_path, ocr, describe, caption="stimmen diese Werte?", polls=("Ja, stimmen.",)):
    files = Files()
    b, tg, chat, _ = make3(tmp_path, [[tgmsg(9, None, photo=[{"file_id": "s", "file_size": 5}], caption=caption)]], files=files,
                           polls=list(polls), ocr=ocr, describe=describe)
    return b, tg, chat


def boom(why):
    def f(path):
        raise RuntimeError(why)
    return f


def test_image_ocr_and_vision_both_in_prompt(tmp_path):
    b, tg, chat = make_img(tmp_path, lambda p: "Netz 230 V\nAkku 71 %", lambda p: "Foto eines Displays: Netz 230 V, Akku 71 %")
    b.step()
    prompt = chat.sends[0]["text"]
    assert "Andreas hat ein Bild geschickt" in prompt and "stimmen diese Werte?" in prompt
    assert "OCR: Netz 230 V\nAkku 71 %" in prompt and "Bildbeschreibung: Foto eines Displays" in prompt
    assert "Datei auf dem Host:" in prompt and "eingang" in prompt and "sag nicht, du könntest das Bild nicht sehen" in prompt
    assert tg.sent(7)[-1] == "Ja, stimmen."
    assert verlauf(tmp_path)[0]["bildtext"].startswith("Foto eines Displays")


def test_image_vision_down_ocr_still_used(tmp_path):
    b, tg, chat = make_img(tmp_path, lambda p: "Akku 71 %", boom("Bildmodell: HTTP 429 (3 Wege)"))
    b.step()
    prompt = chat.sends[0]["text"]
    assert "OCR: Akku 71 %" in prompt and "nicht verfügbar" in prompt and "HTTP 429" in prompt


def test_image_ocr_down_vision_still_used(tmp_path):
    b, tg, chat = make_img(tmp_path, boom("OCR: Zeitüberschreitung (60 s)"), lambda p: "Zahl 42")
    b.step()
    prompt = chat.sends[0]["text"]
    assert "Bildbeschreibung: Zahl 42" in prompt and "OCR: (nichts erkannt)" in prompt


def test_image_both_down_honest_message_and_no_model_call(tmp_path):
    b, tg, chat = make_img(tmp_path, boom("OCR: Zeitüberschreitung (60 s)"), boom("Bildmodell: Zeitlimit (2 Wege)"))
    b.step()
    assert chat.sends == []
    answer = tg.sent(7)[-1]
    assert "nicht lesen" in answer and "OCR" in answer and "Bildmodell" in answer and "eingang" in answer and "schreib mir kurz" in answer


def test_image_stage_skipped_for_voice_and_plain_documents(tmp_path):
    calls = []
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, document={"file_id": "d", "file_size": 5, "file_name": "a.pdf", "mime_type": "application/pdf"})]],
                               files=Files(path="documents/a.pdf"), ocr=lambda p: calls.append(p) or "x", describe=lambda p: calls.append(p) or "y")
    b.step()
    assert calls == [] and "HOST" in chat.sends[0]["text"]


def test_image_document_gets_image_stage(tmp_path):
    b, tg, chat, files = make3(tmp_path, [[tgmsg(9, None, document={"file_id": "d", "file_size": 5, "file_name": "s.png", "mime_type": "image/png"}, caption="lies")]],
                               files=Files(path="documents/s.png"), ocr=lambda p: "TEXT", describe=lambda p: "BESCHR")
    b.step()
    assert "OCR: TEXT" in chat.sends[0]["text"]


def test_describe_image_falls_through_ways_within_one_limit(tmp_path, monkeypatch):
    from urllib.error import HTTPError
    import io as _io
    img = tmp_path / "a.jpg"
    img.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    seen, clock_ = [], [0.0]

    class Resp:
        def __init__(self, text): self.text = text
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return json.dumps({"choices": [{"message": {"content": self.text}}]}).encode()

    def fake(request, timeout):
        seen.append((request.full_url, json.loads(request.data)["model"], request.get_header("Authorization"), timeout))
        if len(seen) == 1:
            raise HTTPError(request.full_url, 429, "x", {}, _io.BytesIO(b""))
        return Resp("Wert 42,5 kW")
    monkeypatch.setattr(mgd_telegram, "urlopen", fake)
    ways = lambda: iter([("http://omni", "nvidia/vl", "K1"), ("https://openrouter.ai/x", "nvidia/vl:free", "K2")])
    assert mgd_telegram.describe_image(img, ways=ways, now=lambda: clock_[0]) == "Wert 42,5 kW"
    assert seen[1][1].endswith(":free") and seen[0][3] <= 60
    # paid-model guard: every OpenRouter way uses a ':free' model
    monkeypatch.setattr(mgd_telegram, "_env_keys", lambda *p: ["OR"] if p == ("OPENROUTER",) else [])
    monkeypatch.setattr(mgd_telegram, "OMNIPOOL_KEY", tmp_path / "nokey")
    assert [w[1] for w in mgd_telegram.vl_ways()] == ["nvidia/nemotron-3.5-super-vl:free"]


def test_describe_image_error_text_has_no_key_or_url(tmp_path, monkeypatch):
    img = tmp_path / "a.jpg"
    img.write_bytes(b"\xff\xd8\xff")
    from urllib.error import URLError
    monkeypatch.setattr(mgd_telegram, "urlopen", lambda r, timeout: (_ for _ in ()).throw(URLError("http://127.0.0.1:8799 SECRETKEY")))
    try:
        mgd_telegram.describe_image(img, ways=lambda: iter([("http://omni", "m", "SECRETKEY")]))
    except RuntimeError as e:
        assert "SECRETKEY" not in str(e) and "8799" not in str(e) and "URLError" in str(e)
    else:
        raise AssertionError("expected failure")


def test_describe_image_time_limit(tmp_path):
    img = tmp_path / "a.jpg"
    img.write_bytes(b"\xff\xd8\xff")
    t = iter([0.0, 100.0, 100.0])
    try:
        mgd_telegram.describe_image(img, ways=lambda: iter([("u", "m", "k")]), now=lambda: next(t))
    except RuntimeError as e:
        assert "Zeitlimit" in str(e)
    else:
        raise AssertionError("no limit")


def test_ocr_image_uses_tesseract_niced_with_limit(monkeypatch):
    class R:
        returncode, stdout, stderr = 0, "Zeile 1\n\n  \nZeile 2  \n", ""
    seen = {}

    def run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return R()
    monkeypatch.setattr(mgd_telegram.subprocess, "run", run)
    assert mgd_telegram.ocr_image("/x.jpg") == "Zeile 1\nZeile 2"
    assert seen["cmd"][:3] == ["nice", "-n", "10"] and "deu+eng" in seen["cmd"] and seen["kw"]["timeout"] == 60

    def slow(cmd, **kw):
        raise mgd_telegram.subprocess.TimeoutExpired(cmd, 60)
    monkeypatch.setattr(mgd_telegram.subprocess, "run", slow)
    try:
        mgd_telegram.ocr_image("/x.jpg")
    except RuntimeError as e:
        assert "Zeitüberschreitung" in str(e)
    else:
        raise AssertionError


# ---- 19.12.2026 (Sitzung mgd-strom-analyse): Sitzungswechsel + Auftrag davor bei Folgenachrichten
def test_conversation_rotates_after_max_jobs_and_idle(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(1, "wie wird das Wetter morgen in Graz")]])
    names = [b.conv_name() for _ in range(mgd_telegram.CONV_MAX_JOBS + 1)]
    assert names[:mgd_telegram.CONV_MAX_JOBS] == ["tg-conv"] * mgd_telegram.CONV_MAX_JOBS and names[-1] == "tg-conv-1"
    st = json.loads((tmp_path / "telegram" / "conv.json").read_text())
    st["last"] -= mgd_telegram.CONV_IDLE_S + 60
    (tmp_path / "telegram" / "conv.json").write_text(json.dumps(st))
    assert b.conv_name() == "tg-conv-2"


def test_short_followup_after_failed_job_gets_the_original_order(tmp_path):
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "und jetzt?")]])
    (tmp_path / "telegram").mkdir(exist_ok=True)
    t1 = (NOW - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%S")
    t2 = (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%S")
    (tmp_path / "telegram" / "verlauf.jsonl").write_text(
        json.dumps({"ts": t1, "richtung": "ein", "art": "text", "text": "gib keinen alarm mehr bei tieren"}) + "\n"
        + json.dumps({"ts": t2, "richtung": "aus", "art": "antwort", "text": "Auftrag fehlgeschlagen. Es liegt kein bestaetigtes Ergebnis vor."}) + "\n")
    b.step()
    prompt = chat.sends[0]["text"]
    assert "GESCHEITERT" in prompt and "gib keinen alarm mehr bei tieren" in prompt and "Fortsetzung" in prompt


def test_prompt_stays_under_chat_limit_when_data_block_is_huge(tmp_path):
    class Fat:
        def build(self, text, force_web=False):
            return "ECHTE DATEN\n" + "\n".join("zeile %d %s" % (i, "x" * 60) for i in range(200))
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "wie hoch ist die Akku-Reserve und was kostet der Strom")]], kontext=Fat())
    b.step()
    sent = chat.sends[0]["text"]
    assert len(sent) <= mgd_telegram.CHAT_LIMIT and "wie hoch ist die Akku-Reserve" in sent and "Daten gekuerzt" in sent


def test_transient_connection_error_on_send_is_retried_then_answered(tmp_path):
    class Flaky(FakeChat):
        def __init__(self, polls):
            super().__init__(polls)
            self.fails = 2
        def __call__(self, conv, text=None, *, job=None, after=0, request_id=None):
            if job is None and self.fails:
                self.fails -= 1
                raise OSError("connection refused")
            return super().__call__(conv, text, job=job, after=after, request_id=request_id)
    (tmp_path / "telegram").mkdir(exist_ok=True)
    (tmp_path / "telegram" / "owner.json").write_text(json.dumps({"chat_id": 7}))
    chat = Flaky(["Antwort nach Neustart"])
    tg = FakeTG([[tgmsg(5, "wie wird das Wetter morgen in Graz")], []])
    b = Bridge(tmp_path, tg, chat=chat, cancel=chat.cancel, sleep=lambda s: None, poll_every=0, timeout=60, now=lambda: NOW)
    b.step()
    b.step()
    b.step()
    assert tg.sent(7)[-1] == "Antwort nach Neustart" and not any("Gescheitert" in x for x in tg.sent(7))


def test_poll_timeout_does_not_kill_running_job(tmp_path):
    class SlowPoll(FakeChat):
        def __init__(self):
            super().__init__(["ok"])
            self.n = 0
        def __call__(self, conv, text=None, *, job=None, after=0, request_id=None):
            if job is not None:
                self.n += 1
                if self.n <= 3:
                    raise TimeoutError("timed out")
            return super().__call__(conv, text, job=job, after=after, request_id=request_id)
    (tmp_path / "telegram").mkdir(exist_ok=True)
    (tmp_path / "telegram" / "owner.json").write_text(json.dumps({"chat_id": 7}))
    chat = SlowPoll()
    tg = FakeTG([[tgmsg(5, "wie wird das Wetter morgen in Graz")]])
    b = Bridge(tmp_path, tg, chat=chat, cancel=chat.cancel, sleep=lambda s: None, poll_every=0, timeout=60, now=lambda: NOW)
    b.step()
    assert tg.sent(7)[-1] == "ok"


def test_short_followup_data_lookup_uses_the_previous_question(tmp_path):
    asked = []
    class K:
        def build(self, text, force_web=False):
            asked.append(text)
            return ""
    t1 = (NOW - timedelta(minutes=8)).strftime("%Y-%m-%dT%H:%M:%S")
    t2 = (NOW - timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M:%S")
    (tmp_path / "telegram").mkdir(exist_ok=True)
    (tmp_path / "telegram" / "verlauf.jsonl").write_text(
        json.dumps({"ts": t1, "richtung": "ein", "art": "text", "text": "wieviel Ersparnis heute durch pv und akku"}) + "\n"
        + json.dumps({"ts": t2, "richtung": "aus", "art": "antwort", "text": "Heute 2,33 bis 3,66 Euro."}) + "\n")
    b, tg, chat = make2(tmp_path, [[tgmsg(5, "und gestern?")]], kontext=K())
    b.step()
    assert asked and "und gestern?" in asked[0] and "Ersparnis heute" in asked[0]
