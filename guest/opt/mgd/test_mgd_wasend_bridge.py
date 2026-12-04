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
