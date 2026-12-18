import json
import sys
import stat

import pytest

import mgd_wachat
from mgd_wachat import State, Watcher, is_deep


class Bridge:
    def __init__(self):
        self.self_chat = True
        self.rows = []
        self.add("MG: Ready.", "Hello")
        self.sent = []
        self.deliver = True

    def add(self, *texts):
        for text in texts:
            self.rows.append({"id": str(len(self.rows)), "text": text})

    def __call__(self):
        return {"self_chat": self.self_chat, "messages": self.rows.copy()}

    def send(self, text):
        self.sent.append(text)
        if self.deliver:
            self.add(text)
            return {"ok": True, "verified": True}
        return {"ok": False, "error": "unconfirmed"}


class Chat:
    def __init__(self):
        self.prompts = []

    def __call__(self, conv, text, *, request_id=None):
        assert conv.startswith("wa-") and conv != "wa-conv"
        self.prompts.append(text)
        return "  Yes.\n\nAll done.  "


@pytest.fixture
def setup(tmp_path):
    return Bridge(), Chat(), State(tmp_path)


def test_settling_and_multiline_send(setup):
    bridge, chat, state = setup
    watcher = Watcher(bridge, chat, lambda: 100, state, settle_polls=2, native_send=bridge.send)
    assert watcher.poll() == "settling"
    bridge.rows[-1]["text"] += "\nSecond line"
    assert watcher.poll() == "settling"
    assert chat.prompts == []
    assert watcher.poll() == "sent"
    assert chat.prompts[0].endswith("Hello\nSecond line")
    assert bridge.sent == ["MG: Yes.\n\nAll done."]
    assert state.sent_texts == ["MG: Yes.\n\nAll done."]
    assert stat.S_IMODE(state.path.stat().st_mode) == 0o600
    assert json.loads((state.directory / "audit.jsonl").read_text()) == {
        "ts": 100, "in_chars": 17, "out_chars": 19, "secs": 0
    }


def test_restart_does_not_answer_same_text(setup):
    bridge, chat, state = setup
    old_rows = bridge.rows.copy()
    assert Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll() == "sent"
    bridge.rows = old_rows
    restarted = Watcher(bridge, chat, lambda: 120, State(state.home), native_send=bridge.send)
    assert restarted.poll() == "idle"
    assert len(chat.prompts) == 1


def test_wrong_chat(setup):
    bridge, chat, state = setup
    bridge.self_chat = False
    assert Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll() == "wrong-chat"
    assert not chat.prompts and not bridge.sent


def test_kill_switch(setup):
    bridge, chat, state = setup
    (state.home / "wachat.off").touch()

    def forbidden(*args):
        pytest.fail("kill switch must stop polling")

    assert Watcher(forbidden, chat, lambda: 100, state).poll() == "off"


def test_rate_limit_persists_and_expires(setup):
    bridge, chat, state = setup
    assert Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll() == "sent"
    bridge.add("Another question")
    clock = [200]
    watcher = Watcher(bridge, chat, lambda: clock[0], State(state.home),
                      max_replies_per_hour=1, native_send=bridge.send)
    assert watcher.poll() == "rate-limited"
    assert len(chat.prompts) == 1
    clock[0] = 3700
    assert watcher.poll() == "sent"


def test_unconfirmed_send_is_checked_after_restart(setup):
    bridge, chat, state = setup
    bridge.deliver = False
    assert Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll() == "unconfirmed"
    assert State(state.home).answered == []
    restarted = Watcher(bridge, chat, lambda: 110, State(state.home), native_send=bridge.send)
    assert restarted.poll() == "unconfirmed"
    bridge.add(bridge.sent[0])
    assert restarted.poll() == "sent"
    assert len(chat.prompts) == 1
    assert len(bridge.sent) == 1


def test_running_job_survives_restart(setup):
    bridge, _, state = setup
    calls = []
    answers = iter([None, "Done."])

    def chat(conv, text=None, *, job=None, request_id=None):
        calls.append((conv, job))
        return next(answers) if job else {"job": "abc"}

    assert Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll() == "running"
    watcher = Watcher(bridge, chat, lambda: 110, State(state.home), native_send=bridge.send)
    assert watcher.poll() == "running"
    assert watcher.poll() == "sent"
    assert [job for _, job in calls] == [None, "abc", "abc"] and len({c for c, _ in calls}) == 1 and calls[0][0].startswith("wa-")


def test_chat_api_reads_repository_history_shape(monkeypatch):
    requests = []

    def request(port, path, body=None):
        requests.append((path, body))
        if path.endswith("/send"):
            return {"job": "abc"}
        if "/poll?" in path:
            return {"state": "done", "done": True}
        return {"jobs": [
            {"id": "abc", "state": "done", "answer": "For this job"},
            {"id": "xyz", "state": "done", "answer": "For a later job"},
        ]}

    monkeypatch.setattr(mgd_wachat, "request_json", request)
    assert mgd_wachat.chat_call("wa-conv", "prompt") == {"job": "abc"}
    assert mgd_wachat.chat_call("wa-conv", job="abc") == "For this job"
    assert requests == [
        ("/api/chat/send", {"text": "prompt", "conv": "wa-conv"}),
        ("/api/chat/poll?job=abc&conv=wa-conv", None),
        ("/api/chat/history?conv=wa-conv", None),
    ]


class JobChat:
    def __init__(self):
        self.prompts = []
        self.answers = {}
        self.cancelled = []
        self.progress = {}

    def __call__(self, conv, text=None, *, job=None, after=0, request_id=None):
        if job:
            if job in self.answers:
                return self.answers[job]
            cursor = self.progress.get(job, 0)
            return {"events": ["progress"] * (cursor - after), "next": cursor}
        self.prompts.append(text)
        return {"job": str(len(self.prompts))}

    def cancel(self, job):
        self.cancelled.append(job)


@pytest.fixture
def inbox(tmp_path):
    bridge, chat, state = Bridge(), JobChat(), State(tmp_path)
    clock, sent = [100], []

    def send(text):
        sent.append(text)
        bridge.add(text)
        return {"ok": True, "verified": True}

    def watcher():
        return Watcher(bridge, chat, lambda: clock[0], State(state.home),
                       native_send=send, cancel=chat.cancel)

    return bridge, chat, clock, sent, watcher


def test_fifo_keeps_reading_and_survives_restart(inbox):
    bridge, chat, clock, sent, watcher = inbox
    first = watcher()
    assert first.poll_s == 3
    assert first.poll() == "running"
    bridge.add("Second")
    clock[0] += 3
    assert first.poll() == "running"
    assert [item["text"] for item in first.state.queue] == ["Hello", "Second"]
    assert len(chat.prompts) == 1

    restarted = watcher()
    chat.answers["1"] = "First done."
    assert restarted.poll() == "sent"
    assert restarted.poll() == "running"
    chat.answers["2"] = "Second done."
    assert restarted.poll() == "sent"
    assert watcher().poll() == "idle"
    assert sent == ["MG: First done.", "MG: Second done."]
    assert len(chat.prompts) == 2


def test_ack_once_after_eight_seconds_and_for_queued_message(inbox):
    bridge, chat, clock, sent, watcher = inbox
    bridge.add("Second")
    current = watcher()
    current.poll()
    clock[0] += 8
    current.poll()
    assert sent == []
    clock[0] += 1
    current.poll()
    current = watcher()
    current.poll()
    assert sent == ["MG: gesehen, bin dran.",
                    "MG: gesehen, in der Warteschlange (1 vor mir)."]
    assert current.state.replies == []


def test_watchdog_counts_events_and_retries_once(inbox):
    _, chat, clock, sent, watcher = inbox
    current = watcher()
    current.poll()
    clock[0] += 299
    chat.progress["1"] = 1
    current.poll()
    clock[0] += 299
    current.poll()
    assert chat.cancelled == []
    clock[0] += 1
    current.poll()
    assert chat.cancelled == ["1"]
    assert chat.prompts[1].endswith("Hello\nprevious attempt hung, do the smallest next step first")
    clock[0] += 300
    current.poll()
    assert chat.cancelled == ["1", "2"]
    assert sent[-1].startswith("MG: Auftrag hing zweimal und wurde abgebrochen:")
    assert current.poll() == "idle"


def test_bridge_timeout_updates_heartbeat_and_recovers(inbox):
    bridge, _, clock, _, watcher = inbox
    current = watcher()

    def timeout(*args):
        raise TimeoutError

    current.read_inbox = timeout
    current.cycle()
    heartbeat = current.state.directory / "heartbeat.json"
    assert json.loads(heartbeat.read_text())["last_error"] == "TimeoutError"
    current.read_inbox = bridge
    clock[0] += 3
    current.cycle()
    assert json.loads(heartbeat.read_text()) == {
        "ts": 103, "queue_len": 1, "running_job": "1", "last_error": None
    }


def test_own_lines_do_not_start_jobs(inbox):
    bridge, chat, _, _, watcher = inbox
    bridge.rows.clear()
    bridge.add("MG: Seen.", "MG: Done.\nDetails.")
    assert watcher().poll() == "idle"
    assert not chat.prompts


def test_polls_inbox_while_native_send_waits(inbox):
    from concurrent.futures import Future

    bridge, chat, _, sent, watcher = inbox
    current = watcher()
    future = Future()

    class Sender:
        def submit(self, send, text):
            assert text == "MG: Done."
            return future

    current.sender = Sender()
    current.poll()
    chat.answers["1"] = "Done."
    assert current.poll() == "sending"
    bridge.add("Arrived during send")
    assert current.poll() == "running"
    assert [item["text"] for item in current.state.queue] == ["Hello", "Arrived during send"]
    future.set_result({"ok": True, "verified": True})
    assert current.poll() == "sent"
    assert current.poll() == "running"
    assert sent == []


def test_retry_reuses_job_request_after_timeout(tmp_path):
    bridge = Bridge()
    calls = []

    def chat(conv, text=None, *, request_id=None, job=None):
        if job:
            return "Done."
        calls.append(request_id)
        if len(calls) == 1:
            raise TimeoutError
        return {"job": request_id}

    def watcher():
        return Watcher(bridge, chat, lambda: 100, State(tmp_path), native_send=bridge.send)

    assert watcher().cycle() == "TimeoutError"
    current = watcher()
    assert current.poll() == "running"
    assert current.poll() == "sent"
    assert calls[0] and calls[0] == calls[1]


def test_read_whatsapp_uses_one_tab_and_returns_message_bubbles(monkeypatch):
    import mgd_wasend

    tabs = [{"type": "page", "url": "https://web.whatsapp.com/", "webSocketDebuggerUrl": "fake"}]
    snapshot = {"header": "Owner (You)", "self_chat": True, "messages": [
        {"id": "1", "text": "One\nmultiline message"},
        {"id": "2", "text": "Another message"},
    ]}
    closed = []

    class Page:
        def __init__(self, url, timeout):
            assert (url, timeout) == ("fake", 1)
            self.s = self

        def ev(self, script):
            assert script == mgd_wasend.INBOX_JS
            return snapshot

        def close(self):
            closed.append(True)

    monkeypatch.setattr(mgd_wasend, "_whatsapp_tabs", lambda timeout: tabs)
    monkeypatch.setattr(mgd_wasend, "_Page", Page)
    assert mgd_wasend.read_whatsapp() == snapshot
    tabs.append(tabs[0])
    assert not mgd_wasend.read_whatsapp()["self_chat"]
    assert closed == [True]


def test_watchdog_also_caps_total_runtime(inbox):
    _, chat, clock, _, watcher = inbox
    current = watcher()
    current.poll()
    for seconds in (240, 240, 240, 180):
        clock[0] += seconds
        chat.progress["1"] = chat.progress.get("1", 0) + 1
        current.poll()
    assert chat.cancelled == ["1"]
    assert current.state.queue[0]["job"] == "2"


def test_status_uses_heartbeat_freshness(tmp_path, monkeypatch, capsys):
    import mgd_wasend

    state = State(tmp_path)
    state.write(state.directory / "heartbeat.json", {
        "ts": 100, "queue_len": 2, "running_job": "abc", "last_error": None
    })
    monkeypatch.setattr(mgd_wachat, "request_json", lambda port, path: {"ok": path == "/health"})
    monkeypatch.setattr(mgd_wasend, "read_whatsapp",
                        lambda: {"header": "Owner (You)", "self_chat": True})
    monkeypatch.setattr(mgd_wachat.time, "time", lambda: 129)
    assert mgd_wachat.status(tmp_path) == 0
    output = capsys.readouterr().out
    assert "29.0 s, queue length 2" in output
    assert "Bridge reachable" in output
    assert "Owner (You) (self chat yes)" in output
    monkeypatch.setattr(mgd_wachat.time, "time", lambda: 130)
    assert mgd_wachat.status(tmp_path) == 1


def test_wrong_chat_heals_only_after_five_minutes_in_another_chat(setup):
    bridge, chat, state = setup
    bridge.self_chat = False
    calls, clock = [], [100]
    watcher = Watcher(bridge, chat, lambda: clock[0], state, native_send=bridge.send, heal=lambda: calls.append(clock[0]))
    for t in (100, 103, 106, 200, 399):
        clock[0] = t
        watcher.cycle()
    assert calls == []                      # the user reads another chat: never yank them out early
    clock[0] = 400
    watcher.cycle()
    assert calls == [400]
    clock[0] = 650
    watcher.cycle()
    assert calls == [400]                   # at most once per five minutes
    clock[0] = 700
    watcher.cycle()
    assert calls == [400, 700]
    bridge.self_chat = True
    watcher.cycle()
    assert watcher.wrong_polls == 0 and watcher.wrong_since is None


def test_heal_failure_never_kills_the_loop(setup):
    bridge, chat, state = setup
    bridge.self_chat = False
    def boom():
        raise OSError("tab gone")
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, heal=boom)
    for _ in range(3):
        assert watcher.cycle() == "wrong-chat"


def test_main_wiring_names_resolve(monkeypatch, tmp_path):
    """main() builds the Watcher with its real callables; a NameError there once crash-looped the service."""
    import mgd_wachat, mgd_wasend
    seen = {}

    class Stop(Exception):
        pass

    class W:
        poll_s = 0
        def __init__(self, *a, **k):
            seen.update(k)
        def cycle(self):
            raise Stop

    monkeypatch.setattr(mgd_wachat, "Watcher", W)
    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["mgd_wachat.py"])
    try:
        mgd_wachat.main()
    except Stop:
        pass
    assert seen["heal"] is mgd_wasend.open_self_whatsapp and callable(seen["native_send"])


@pytest.fixture
def mentions(setup):
    from concurrent.futures import Future

    bridge, chat, state = setup
    bridge.rows.pop()
    rows, replies, clock = [], [], [100]
    (state.home / "wamention.on").touch()

    class Sender:
        def submit(self, fn, *args):
            future = Future()
            future.set_result(fn(*args))
            return future

    def send(name, text):
        assert State(state.home).data["mention_seen"]
        replies.append((name, text))
        return {"verified": name != "Unverified"}

    def make():
        return Watcher(bridge, chat, lambda: clock[0], State(state.home),
                       native_send=bridge.send, sender=Sender(),
                       read_chat_list=lambda: rows, send_mention=send)

    return make, rows, replies, bridge, chat, clock, state.home


def mention(name="Andreas", preview="FRanK, bitte Preise suchen", **changes):
    return dict(name=name, preview=preview, time="10:00", unread=1,
                is_group=False, is_self=False) | changes


def test_mention_filters_deduplicates_and_notifies(mentions):
    make, rows, replies, bridge, chat, _, _ = mentions
    rows.extend([mention(), mention("City", "frankfurt"), mention("Self", is_self=True),
                 mention("Group", "Alice: machine god", is_group=True),
                 mention("Read", unread=0), mention("Other", "hello MGd!"),
                 mention("Unverified", "Frankenstein, hallo", time="10:01")])
    watcher = make()
    watcher.cycle()
    watcher.cycle()
    restarted = make()
    restarted.cycle()
    restarted.cycle()
    template = ("FranKenstein (Gabriels KI): gesehen, ich kuemmere mich, das dauert ein "
                "bisschen. Auftraege fuehre ich auf Gabriels Ansage aus.")
    assert replies == [(name, template) for name in ("Andreas", "Other", "Unverified")]
    assert len(bridge.sent) == 4
    assert "Ich habe kurz geantwortet." in bridge.sent[0]
    assert "Gruppe" in bridge.sent[1]
    assert "nicht bestaetigen" in bridge.sent[3]
    assert not chat.prompts


def test_mention_budgets_persist_and_roll_over(mentions):
    make, rows, replies, bridge, _, clock, _ = mentions
    rows.extend(mention(time=str(i)) for i in range(4))
    rows.extend(mention(f"Chat {i}") for i in range(30))
    watcher = make()
    watcher.cycle()
    watcher.cycle()
    assert len(replies) == 30
    assert sum(name == "Andreas" for name, _ in replies) == 3
    assert sum("Limit" in line for line in bridge.sent) == 4
    restarted = make()
    rows[:] = [mention("New"), mention(time="later")]
    restarted.cycle()
    assert len(replies) == 30
    clock[0] += 3600
    rows[:] = [mention("New", time="later still")]
    restarted.cycle()
    assert len(replies) == 31


@pytest.mark.parametrize("switch", ["wachat.off", "wamention.off", "missing-opt-in"])
def test_mention_kill_switches(mentions, switch):
    make, rows, replies, bridge, _, _, home = mentions
    rows.append(mention())
    if switch == "missing-opt-in":
        (home / "wamention.on").unlink()
    else:
        (home / switch).touch()
    watcher = make()
    watcher.cycle()
    watcher.cycle()
    assert not replies and not bridge.sent


def test_owner_approval_starts_one_job_with_the_original_preview(mentions):
    make, rows, replies, bridge, chat, _, _ = mentions
    rows.append(mention(preview="frank, suche Preise\n" + "a" * 150))
    watcher = make()
    watcher.cycle()
    watcher.cycle()
    assert len(bridge.sent) == 1
    assert "a" * 120 not in bridge.sent[0] and "\n" not in bridge.sent[0]
    bridge.add("ja Andre", "JA aNdReAs", "ja Andreas")
    make().cycle()
    make().cycle()
    assert len(chat.prompts) == 1
    assert all(value in chat.prompts[0] for value in
               ["frank, suche Preise", "a" * 150, "JA aNdReAs", "Andreas", "wa_send_chat"])


def test_expired_approval_does_not_start_a_job(mentions):
    make, rows, _, bridge, chat, clock, _ = mentions
    rows.append(mention())
    watcher = make()
    watcher.cycle()
    watcher.cycle()
    clock[0] += 86401
    bridge.add("ja Andreas")
    watcher.cycle()
    assert not chat.prompts


def test_mention_send_leaves_polling_free_and_redacts_notice(mentions):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    make, rows, _, bridge, chat, _, _ = mentions
    rows.append(mention(preview="frank, password: hide-this"))
    entered, release = Event(), Event()

    def send(name, text):
        entered.set()
        assert release.wait(3)
        return {"verified": True}

    with ThreadPoolExecutor(max_workers=1) as sender:
        watcher = make()
        watcher.sender = sender
        watcher.send_mention = send
        watcher.cycle()
        try:
            assert entered.wait(1)
            watcher.cycle()
            assert not bridge.sent and not chat.prompts
        finally:
            release.set()
    watcher.cycle()
    assert len(bridge.sent) == 1
    assert '[REDACTED]' in bridge.sent[0] and 'hide-this' not in bridge.sent[0]


def test_each_job_gets_a_fresh_conversation_and_the_known_contacts(setup):
    bridge, chat, state = setup
    (state.home / "wa_contacts.json").write_text('{"Eva Gschaider": "Gabriels Mutter"}', encoding="utf-8")
    Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send).poll()
    assert "chat name \"Eva Gschaider\" (use exactly this string as \"chat\"): Gabriels Mutter" in chat.prompts[0]


def test_talk_chat_with_new_unread_messages_queues_one_reply_job_up_front(setup):
    bridge, chat, state = setup
    (state.home / "wa_talk.json").write_text('["Lena"]', encoding="utf-8")
    rows = [dict(name="Lena", preview="I want to know more", unread=3, time="", is_group=False, is_self=False),
            dict(name="Stranger", preview="hi", unread=1, time="", is_group=False, is_self=False)]
    read = []
    def read_chat(name):
        read.append(name)
        return {"ok": True, "messages": ["[20:51, 12/4/2026] Lena: Gabi friend", "[20:52, 12/4/2026] Lena: I want to know more"]}
    state.queue.append(dict(id="x", text="owner job", digest="d", seen_ts=0, acked=True, job="running"))
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send,
                      read_chat_list=lambda: rows, read_chat=read_chat)
    watcher._poll_talk()
    watcher._poll_talk()    # same unread state again: no second job
    talk = [item for item in state.queue if item.get("talk")]
    assert read == ["Lena"] and len(talk) == 1 and state.queue[1] is talk[0]
    assert "I want to know more" in talk[0]["text"] and '"Lena"' in talk[0]["text"] and talk[0]["acked"]
    rows[0]["preview"] = "and another"
    state.queue.remove(talk[0])
    watcher._poll_talk()
    assert len([item for item in state.queue if item.get("talk")]) == 1


def test_talk_chat_is_answered_straight_from_the_free_model_and_owner_is_told(setup):
    bridge, chat, state = setup
    (state.home / "wa_talk.json").write_text('["Andreas"]', encoding="utf-8")
    rows = [dict(name="Andreas", preview="und die dritte?", unread=1, time="", is_group=False, is_self=False)]
    sent, prompts = [], []
    def quick(prompt):
        prompts.append(prompt)
        return "Hallo Andreas, ich bin FranKenstein."
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, read_chat_list=lambda: rows,
                      read_chat=lambda name: {"ok": True, "messages": ["[20:59, 12/4/2026] Andreas: und die dritte?"]},
                      send_mention=lambda name, text: sent.append((name, text)) or {"ok": True},
                      quick_reply=quick, pause=lambda: None)
    watcher._poll_talk()
    assert sent == [("Andreas", "Hallo Andreas, ich bin FranKenstein.")] and not state.queue
    assert "und die dritte?" in prompts[0] and "FranKenstein" in prompts[0]
    assert any("an Andreas geantwortet" in text for text in bridge.sent)


def test_failed_quick_reply_falls_back_to_a_queued_job(setup):
    bridge, chat, state = setup
    (state.home / "wa_talk.json").write_text('["Andreas"]', encoding="utf-8")
    rows = [dict(name="Andreas", preview="hi", unread=1, time="", is_group=False, is_self=False)]
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, read_chat_list=lambda: rows,
                      read_chat=lambda name: {"ok": True, "messages": ["[20:59, 12/4/2026] Andreas: hi"]},
                      send_mention=lambda name, text: {"ok": False}, quick_reply=lambda p: "ok text", pause=lambda: None)
    watcher._poll_talk()
    assert [item.get("talk") for item in state.queue] == ["Andreas"]


def _talk_watcher(bridge, chat, state, quick, rows, sent):
    return Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, read_chat_list=lambda: rows,
                   read_chat=lambda name: {"ok": True, "messages": [f"[20:59, 12/4/2026] {name}: hallo frank"]},
                   send_mention=lambda name, text: sent.append((name, text)) or {"ok": True, "verified": True},
                   quick_reply=quick, pause=lambda: None)


def test_job_request_in_a_talk_chat_is_answered_and_waits_for_the_owner(setup):
    bridge, chat, state = setup
    (state.home / "wa_talk.json").write_text('["Andreas"]', encoding="utf-8")
    (state.home / "wamention.on").write_text("")
    rows = [dict(name="Andreas", preview="such mir bitte eine dritte Kamera", unread=1, time="", is_group=False, is_self=False)]
    sent = []
    quick = lambda p: '{"reply": "Ich frage Gabriel.", "job_request": true, "job": "dritte Kamera suchen"}'
    _talk_watcher(bridge, chat, state, quick, rows, sent)._poll_talk()
    assert sent == [("Andreas", "Ich frage Gabriel.")]
    assert "ja Andreas" in bridge.sent[-1] and "dritte Kamera suchen" in bridge.sent[-1]
    assert state.data["mention_pending"]["Andreas"]["preview"] == "dritte Kamera suchen"


def test_active_conversation_from_the_audit_counts_as_talk_chat(setup):
    bridge, chat, state = setup
    audit = state.home / "eos" / "run"
    audit.mkdir(parents=True)
    (audit / "browser-audit.jsonl").write_text(
        json.dumps({"tool": "wa_send_chat", "args": {"chat": "Lena"}, "ok": True, "ts": 50}) + "\n" +
        json.dumps({"tool": "wa_send_chat", "args": {"chat": "Old"}, "ok": True, "ts": -100000}) + "\n" +
        json.dumps({"tool": "wa_send_chat", "args": {"chat": "Failed"}, "ok": False, "ts": 50}) + "\n")
    watcher = _talk_watcher(bridge, chat, state, lambda p: "x", [], [])
    assert watcher._talk_names() == ["Lena"]


def test_name_match_that_the_model_calls_not_for_me_is_ignored_and_chat_kind_is_answered(setup):
    bridge, chat, state = setup
    (state.home / "wamention.on").write_text("")
    rows = [dict(name="Peter", preview="der frank kommt morgen", unread=1, time="", is_group=False, is_self=False)]
    sent = []
    watcher = _talk_watcher(bridge, chat, state, lambda p: '{"kind": "none"}', rows, sent)
    watcher._poll_mentions()
    assert not sent and not watcher.mention_sends
    rows[0].update(name="Eva", preview="hey frank wie gehts")
    watcher.quick_reply = lambda p: '{"kind": "chat"}' if "kind" in p and "Decide" in p else '{"reply": "Gut, danke!", "job_request": false, "job": ""}'
    watcher._poll_mentions()
    assert sent == [("Eva", "Gut, danke!")] and not watcher.mention_sends


def _health_watcher(bridge, chat, state, states, selftests, calls, clock):
    health = dict(state=lambda: {"state": states.pop(0), "dialog": ""},
                  recover=lambda s: calls.append(("recover", s)), dedupe=lambda: calls.append(("dedupe",)),
                  selftest=lambda: selftests.pop(0), notify=lambda m: calls.append(("notify", m)))
    return Watcher(bridge, chat, lambda: clock[0], state, native_send=bridge.send, health=health)


def test_health_fixes_what_is_safe_and_warns_about_a_logged_out_page_once(setup):
    bridge, chat, state = setup
    calls, clock = [], [1000]
    watcher = _health_watcher(bridge, chat, state, ["elsewhere", "multiple tabs", "qr", "qr", "qr", "qr"],
                              [{"ok": True, "checks": {}}], calls, clock)
    for _ in range(6):
        clock[0] += 130
        watcher._check_health()
    assert calls[:2] == [("recover", "elsewhere"), ("dedupe",)]
    notes = [call for call in calls if call[0] == "notify"]
    assert len(notes) == 1 and "QR" in notes[0][1]


def test_selftest_runs_every_15_minutes_and_warns_when_a_selector_breaks(setup):
    bridge, chat, state = setup
    calls, clock = [], [1000]
    watcher = _health_watcher(bridge, chat, state, ["ready"] * 10,
                              [{"ok": False, "checks": {"composer": False, "header": True}}, {"ok": True, "checks": {}}], calls, clock)
    for _ in range(10):
        clock[0] += 130
        watcher._check_health()
    notes = [call[1] for call in calls if call[0] == "notify"]
    assert len(notes) == 1 and "composer" in notes[0] and "header" not in notes[0]
    assert state.data["selftest"]["ok"] is True


def test_no_reply_when_the_last_message_in_the_chat_is_ours(setup):
    bridge, chat, state = setup
    (state.home / "wa_owner_label").write_text("Gabby\n")
    sent = []
    watcher = _talk_watcher(bridge, chat, state, lambda p: '{"reply": "x"}', [], sent)
    assert watcher._talk_fast("Lena", ["[20:51, 04/12/2026] Lena: hi", "[21:01, 04/12/2026] Gabby: Hi Lena, I'm FranKenstein"]) is True
    assert not sent
    assert watcher._talk_fast("Lena", ["[21:02, 04/12/2026] Lena: thanks"]) is True and len(sent) == 1


def test_long_job_pings_the_owner_every_two_minutes_with_the_last_step(setup):
    bridge, chat, state = setup
    item = dict(id="x", text="job", digest="d", seen_ts=0, acked=True, job="j", started=1000)
    state.queue.append(item)
    watcher = Watcher(bridge, chat, lambda: 1000, state, native_send=bridge.send)
    events = [{"kind": "tool", "text": 'Bash {"command": "x", "description": "Read the product page"}'}]
    watcher._ping(item, events, 1060)
    assert not bridge.sent
    watcher._ping(item, events, 1130)
    assert bridge.sent[-1] == "MG: noch dran (130 s), zuletzt: Read the product page"
    watcher._ping(item, events, 1200)
    assert len(bridge.sent) == 1


def test_depth_picks_a_reasoning_model_only_for_hard_questions():
    ask = lambda text: is_deep([f"[10:00, 4/12/2026] Lena: {text}"])
    assert ask("Warum ist der Himmel blau und wie funktioniert das genau?")
    assert ask("Soll ich den Job wechseln oder bleiben? Ich bin unsicher")
    assert ask("Explain the difference between TCP and UDP")
    assert ask("what is this? and that? and why?")
    assert ask("x" * 300)
    assert not ask("hallo") and not ask("ok danke") and not ask("kannst du mir die Uhrzeit sagen")


def test_talk_reply_uses_reasoning_model_for_a_deep_question_and_says_so(setup):
    bridge, chat, state = setup
    (state.home / "wa_talk.json").write_text('["Lena"]', encoding="utf-8")
    rows = [dict(name="Lena", preview="x", unread=1, time="", is_group=False, is_self=False)]
    calls, sent = [], []
    def quick(prompt, deep=False):
        calls.append(deep)
        return "Antwort."
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, read_chat_list=lambda: rows,
                      read_chat=lambda name: {"ok": True, "messages": ["[20:59, 12/4/2026] Lena: Warum funktioniert das eigentlich so, erklaer es mir bitte?"]},
                      send_mention=lambda name, text: sent.append(text) or {"ok": True}, quick_reply=quick, pause=lambda: None)
    watcher._poll_talk()
    assert calls == [True] and sent == ["Antwort."] and any("Reasoning-Modell" in text for text in bridge.sent)


def test_talk_reply_carries_the_persona_brief(setup, monkeypatch):
    bridge, chat, state = setup
    monkeypatch.setattr(mgd_wachat, "mgd_persona", type("P", (), {"brief": staticmethod(lambda: "WHO YOU ARE RIGHT NOW: test-worldview\n")}))
    (state.home / "wa_talk.json").write_text('["Lena"]', encoding="utf-8")
    prompts = []
    rows = [dict(name="Lena", preview="x", unread=1, time="", is_group=False, is_self=False)]
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send, read_chat_list=lambda: rows,
                      read_chat=lambda name: {"ok": True, "messages": ["[20:59, 12/4/2026] Lena: hi"]},
                      send_mention=lambda name, text: {"ok": True}, quick_reply=lambda p, deep=False: prompts.append(p) or "yo", pause=lambda: None)
    watcher._poll_talk()
    assert prompts and prompts[0].startswith("WHO YOU ARE RIGHT NOW: test-worldview")


def test_old_command_is_skipped_not_run(setup):
    # 2026-12-16: a command queued on Dec 5 ran 11 days later and messaged Andreas; anything older than an hour is dropped unrun
    bridge, chat, state = setup
    state.queue.append(dict(id="x", text="answer Andreas about the webcam", digest="d-old", seen_ts=0))
    watcher = Watcher(bridge, chat, lambda: 10_000, state, native_send=bridge.send)
    watcher.poll()
    assert all("Andreas" not in p for p in chat.prompts) and "d-old" in state.answered
    assert all(item["digest"] != "d-old" for item in state.queue)


def test_failed_send_gives_up_after_three_tries(setup):
    # 'draft mismatch' was retried every 3 s forever (12088 attempts); three tries, then it stops typing
    bridge, chat, state = setup
    sent = []
    watcher = Watcher(bridge, chat, lambda: 100, state,
                      native_send=lambda text: (sent.append(text), {"ok": False, "error": "draft mismatch"})[1])
    for _ in range(12):
        watcher.poll()
    assert len(sent) == 3 and not state.queue and len(state.unconfirmed) == 1


def test_text_the_bridge_sent_is_not_a_command(setup):
    # Machine God's own wa_send_chat text in the self chat ('FranKenstein hier. ...') came back as a new command
    bridge, chat, state = setup
    state.directory.mkdir(parents=True, exist_ok=True)
    (state.directory / "bridge_sent.json").write_text(json.dumps(["FranKenstein hier. Zu der Webcam."]))
    bridge.add("FranKenstein hier. Zu der Webcam.")
    watcher = Watcher(bridge, chat, lambda: 100, state, native_send=bridge.send)
    for _ in range(3):
        watcher.poll()
    assert all("Webcam" not in p for p in chat.prompts)
