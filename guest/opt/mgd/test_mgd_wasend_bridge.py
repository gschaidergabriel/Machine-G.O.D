import json

import pytest

import mgd_browser
import mgd_wasend
from mgd_wachat import State, Watcher
from test_mgd_wachat import Bridge, Chat


def test_send_requires_write_consent(tmp_path, monkeypatch):
    consent = tmp_path / "browser_consent.json"
    consent.write_text('{"hosts": {"web.whatsapp.com": "read"}}')
    monkeypatch.setattr(mgd_browser, "CONSENT", str(consent))
    audits = []
    monkeypatch.setattr(mgd_browser, "audit", lambda **entry: audits.append(entry))
    chrome_calls = []
    monkeypatch.setattr(mgd_wasend.mgd_chrome, "http", chrome_calls.append)

    status, result = mgd_browser.handle_call({
        "tool": "wa_send_self", "args": {"text": "MG: private"}
    })

    assert status == 403
    assert "write consent" in result["error"]
    assert chrome_calls == []
    assert audits[0]["args"] == {"chars": 11}


def test_native_send_preserves_multiline_and_confirms(tmp_path):
    bridge, state = Bridge(), State(tmp_path)
    calls = []

    def native_send(text):
        assert State(tmp_path).data["pending"]["submitted"] is True
        calls.append(text)
        bridge.page += "\n" + text + "\n5:32 PM"
        return {"ok": True, "verified": True}

    watcher = Watcher(bridge, Chat(), lambda: 100, state, native_send=native_send)
    assert watcher.poll() == "sent"
    assert calls == ["MG: Yes.\n\nAll done."]
    assert state.sent_texts == calls
    assert bridge.events == []


def test_failed_native_send_is_unconfirmed_and_never_retried(tmp_path):
    bridge, chat = Bridge(), Chat()
    calls = []

    def native_send(text):
        calls.append(text)
        return {"ok": False, "error": "unconfirmed"}

    watcher = Watcher(bridge, chat, lambda: 100, State(tmp_path), native_send=native_send)
    assert watcher.poll() == "unconfirmed"
    state = State(tmp_path)
    assert state.data["pending"]["submitted"] is True
    restarted = Watcher(bridge, chat, lambda: 110, state, native_send=native_send)
    assert restarted.poll() == "unconfirmed"
    assert calls == ["MG: Yes.\n\nAll done."]
    assert bridge.events == []


@pytest.mark.parametrize("allowlist, consent, expected", [
    (None, "write", 403),
    (["andreas", "Lena"], "write", 403),
    (["Andreas"], "write", 200),
    (["Andreas"], None, 403),
])
def test_named_send_requires_exact_allowlist_and_write_consent(
        tmp_path, monkeypatch, allowlist, consent, expected):
    monkeypatch.setattr(mgd_browser, "MGD_HOME", str(tmp_path))
    monkeypatch.setattr(mgd_browser, "consent",
                        lambda: {"web.whatsapp.com": consent} if consent else {})
    if allowlist is not None:
        (tmp_path / "wa_chats.json").write_text(json.dumps(allowlist))
    audits, calls = [], []
    verified = {"ok": True, "verified": True}

    def send_chat(name, text):
        calls.append((name, text))
        return verified

    monkeypatch.setattr(mgd_browser, "audit", lambda **entry: audits.append(entry))
    monkeypatch.setattr(mgd_wasend, "send_chat_whatsapp", send_chat, raising=False)
    status, result = mgd_browser.handle_call({
        "tool": "wa_send_chat", "args": {"chat": "Andreas", "text": "private text"}
    })

    assert status == expected
    assert audits[0]["args"] == {"chat": "Andreas", "chars": 12}
    if expected == 200:
        assert result == verified
        assert calls == [("Andreas", "private text")]
    else:
        assert calls == []
        assert ("write consent" if consent is None else "wa_chats.json") in result["error"]
