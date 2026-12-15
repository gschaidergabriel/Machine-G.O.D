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
