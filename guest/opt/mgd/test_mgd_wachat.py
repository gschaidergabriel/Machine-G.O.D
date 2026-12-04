import json
import stat

import pytest

import mgd_wachat
from mgd_wachat import State, Watcher, new_user_text, parse_chat


HEADER = "https://web.whatsapp.com/\n---\nOwner (You)\nMessage yourself\n"
FIRST = "MG: Ready."


class Bridge:
    def __init__(self, text="Hello"):
        self.page = HEADER + FIRST + "\n" + text
        self.events = []
        self.draft = ""
        self.deliver = True

    def __call__(self, tool, args):
        if tool == "tabs_context_mcp":
            assert args == {"createIfEmpty": True}
            result = "tabs: tabId 1042"
        else:
            assert args["tabId"] == 1042
            result = self.page
        if tool == "computer":
            action, text = args["action"], args.get("text")
            self.events.append((action, text))
            if action == "left_click":
                assert args["coordinate"] == [600, 800]
            if action == "type":
                assert "\n" not in text and "\r" not in text
                self.draft += text
            if action == "key" and text == "shift+Return":
                self.draft += "\n"
            if action == "key" and text == "Return" and self.deliver:
                self.page += "\n" + self.draft + "\n5:32 PM"
                self.draft = ""
        return {"result": {"content": [{"type": "text", "text": result}]}}


class Chat:
    def __init__(self):
        self.prompts = []

    def __call__(self, conv, text):
        assert conv == "wa-conv"
        self.prompts.append(text)
        return "  Yes.\n\nAll done.  "


def test_parse_chat():
    page = ("Message yourself\nold copy\n" + HEADER +
            "Tuesday\nReport.pdf\n14 pages•PDF•146 kB\n05:30\n"
            "MG: Ready.\nYesterday\n12/3/2026\nDecember 4, 2026\n"
            "Hello\n5:31 pm\nAnother line")
    assert parse_chat(page) == [
        "Report.pdf", "14 pages•PDF•146 kB", FIRST, "Hello", "Another line"
    ]


@pytest.mark.parametrize(("lines", "sent", "expected"), [
    ([FIRST, "Hello"], [], "Hello"),
    ([FIRST, "MG: Again"], [], ""),
    ([FIRST, "Hello", "Second line"], [], "Hello\nSecond line"),
    ([FIRST, "Hello", "Former reply", "Last paragraph", "Next"],
     ["Former reply\n\nLast paragraph"], "Next"),
    ([FIRST, "MG: Multiline", "Continued"], ["MG: Multiline\nContinued"], ""),
])
def test_new_user_text(lines, sent, expected):
    assert new_user_text(lines, sent) == expected


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("MGD_WA_COMPOSER", raising=False)
    return Bridge(), Chat(), State(tmp_path)


def test_settling_and_multiline_send(setup):
    bridge, chat, state = setup
    watcher = Watcher(bridge, chat, lambda: 100, state, settle_polls=2)
    assert watcher.poll() == "settling"
    bridge.page += "\nSecond line"
    assert watcher.poll() == "settling"
    assert chat.prompts == []
    assert watcher.poll() == "sent"
    assert chat.prompts[0].endswith("Hello\nSecond line")
    assert bridge.events == [
        ("left_click", None), ("type", "MG: Yes."),
        ("key", "shift+Return"), ("key", "shift+Return"),
        ("type", "All done."), ("key", "Return"),
    ]
    assert state.sent_texts == ["MG: Yes.\n\nAll done."]
    assert stat.S_IMODE(state.path.stat().st_mode) == 0o600
    assert json.loads((state.directory / "audit.jsonl").read_text()) == {
        "ts": 100, "in_chars": 17, "out_chars": 19, "secs": 0
    }


def test_restart_does_not_answer_same_text(setup):
    bridge, chat, state = setup
    old_page = bridge.page
    assert Watcher(bridge, chat, lambda: 100, state).poll() == "sent"
    bridge.page = old_page
    restarted = Watcher(bridge, chat, lambda: 120, State(state.home))
    assert restarted.poll() == "idle"
    assert len(chat.prompts) == 1


def test_wrong_chat(setup):
    bridge, chat, state = setup
    bridge.page = "Other chat\nMessage yourself\nHello"
    assert Watcher(bridge, chat, lambda: 100, state).poll() == "wrong-chat"
    assert not chat.prompts and not bridge.events


def test_kill_switch(setup):
    bridge, chat, state = setup
    (state.home / "wachat.off").touch()

    def forbidden(*args):
        pytest.fail("kill switch must stop polling")

    assert Watcher(forbidden, chat, lambda: 100, state).poll() == "off"


def test_rate_limit_persists_and_expires(setup):
    bridge, chat, state = setup
    assert Watcher(bridge, chat, lambda: 100, state).poll() == "sent"
    bridge.page += "\nAnother question"
    clock = [200]
    watcher = Watcher(bridge, chat, lambda: clock[0], State(state.home),
                      max_replies_per_hour=1)
    assert watcher.poll() == "rate-limited"
    assert len(chat.prompts) == 1
    clock[0] = 3700
    assert watcher.poll() == "sent"


def test_unconfirmed_send_is_checked_after_restart(setup):
    bridge, chat, state = setup
    bridge.deliver = False
    assert Watcher(bridge, chat, lambda: 100, state).poll() == "unconfirmed"
    assert State(state.home).answered == []
    restarted = Watcher(bridge, chat, lambda: 110, State(state.home))
    assert restarted.poll() == "unconfirmed"
    bridge.page += "\n" + bridge.draft
    assert restarted.poll() == "sent"
    assert len(chat.prompts) == 1
    assert bridge.events.count(("key", "Return")) == 1


def test_running_job_survives_restart(setup):
    bridge, _, state = setup
    calls = []
    answers = iter([None, "Done."])

    def chat(conv, text=None, *, job=None):
        calls.append((conv, job))
        return next(answers) if job else {"job": "abc"}

    assert Watcher(bridge, chat, lambda: 100, state).poll() == "running"
    watcher = Watcher(bridge, chat, lambda: 110, State(state.home))
    assert watcher.poll() == "running"
    assert watcher.poll() == "sent"
    assert calls == [("wa-conv", None), ("wa-conv", "abc"), ("wa-conv", "abc")]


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


def test_composer_placeholder_is_not_a_user_message():
    page = "x\n+43 676 4378932\n(You)\nMessage yourself\nToday\nMG: Hallo\n18:48\n\n\n\nType a message"
    assert new_user_text(parse_chat(page), []) == ""
