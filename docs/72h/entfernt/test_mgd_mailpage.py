"""Acceptance tests (controller-written) for the Mail page of the Machine God GUI: pane HTML + script + the /api/mail/* proxy to the host mail service.
The GUI never gets credentials; mail text is data and is shown with textContent only. Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_mailpage.py"""
import os, shutil, subprocess, sys, tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_mailpage as mp


class Rec:
    def __init__(self):
        self.calls = []

    def call(self, tool, args):
        self.calls.append((tool, args))
        return 200, {"ok": True, "tool": tool}

    def ui(self, method, path, body):
        self.calls.append(("ui", method, path, body))
        return 200, {"ok": True}


def test_pane_has_the_sections_and_the_tab_label():
    assert mp.TAB_LABEL == "Mail"
    for i in ("mail-accounts", "mail-list", "mail-read", "mail-compose", "mail-pending", "mail-profile", "mail-jobs", "mail-msg"):
        assert 'id="%s"' % i in mp.PANE_HTML


def test_script_shows_mail_as_text_only_and_defines_the_loader():
    assert "function loadMail" in mp.PAGE_JS and "textContent" in mp.PAGE_JS
    assert "innerHTML" not in mp.PAGE_JS and "document.write" not in mp.PAGE_JS and "eval(" not in mp.PAGE_JS
    assert "/api/mail/" in mp.PAGE_JS and 'X-MGD' in mp.PAGE_JS      # POSTs carry the guard header
    assert "password" not in mp.PAGE_JS.lower().replace("never", "")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_script_is_valid_javascript():
    p = os.path.join(tempfile.mkdtemp(), "page.js")
    open(p, "w").write(mp.PAGE_JS)
    r = subprocess.run(["node", "--check", p], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr


def test_read_routes_map_to_connector_tools_with_whitelisted_args():
    r = Rec()
    assert mp.proxy("GET", "/api/mail/accounts", {}, r.call, r.ui)[0] == 200
    mp.proxy("GET", "/api/mail/list?account=frank&folder=INBOX&q=from:a%40x.at+is:unread&limit=20&evil=1", {}, r.call, r.ui)
    mp.proxy("GET", "/api/mail/read?account=frank&uid=7", {}, r.call, r.ui)
    assert r.calls[0] == ("mail_accounts", {})
    t, a = r.calls[1]
    assert t == "mail_list" and a["account"] == "frank" and a["folder"] == "INBOX" and "evil" not in a and a["limit"] == 20
    assert r.calls[2][0] == "mail_read" and r.calls[2][1]["uid"] == 7


def test_write_routes_map_and_clip_input():
    r = Rec()
    mp.proxy("POST", "/api/mail/send", {"account": "frank", "to": ["a@x.at"], "subject": "Hi", "body": "x" * 50000, "in_reply_to_uid": 7, "evil": 1}, r.call, r.ui)
    t, a = r.calls[0]
    assert t == "mail_send" and a["to"] == ["a@x.at"] and "evil" not in a and len(a["body"]) <= 20000
    mp.proxy("POST", "/api/mail/draft", {"account": "frank", "to": ["a@x.at"], "subject": "S", "body": "b"}, r.call, r.ui)
    mp.proxy("POST", "/api/mail/mark", {"account": "frank", "uid": 7, "seen": True}, r.call, r.ui)
    mp.proxy("POST", "/api/mail/move", {"account": "frank", "uid": 7, "folder": "Archive"}, r.call, r.ui)
    assert [c[0] for c in r.calls] == ["mail_send", "mail_draft", "mail_mark", "mail_move"]


def test_profile_jobs_and_pending_go_to_the_ui_handler_unchanged():
    r = Rec()
    mp.proxy("GET", "/api/mail/profile?account=frank", {}, r.call, r.ui)
    mp.proxy("POST", "/api/mail/profile?account=frank", {"name": "F"}, r.call, r.ui)
    mp.proxy("GET", "/api/mail/jobs?account=frank", {}, r.call, r.ui)
    mp.proxy("DELETE", "/api/mail/jobs?account=frank&id=j1", {}, r.call, r.ui)
    mp.proxy("GET", "/api/mail/pending?account=frank", {}, r.call, r.ui)
    mp.proxy("POST", "/api/mail/pending/approve", {"id": "p1"}, r.call, r.ui)
    assert [c[0] for c in r.calls] == ["ui"] * 6
    assert r.calls[0][1:3] == ("GET", "/api/profile?account=frank") and r.calls[3][1:3] == ("DELETE", "/api/jobs?account=frank&id=j1")
    assert r.calls[5][1:3] == ("POST", "/api/pending/approve")


def test_unknown_paths_methods_and_tools_are_refused_without_a_call():
    r = Rec()
    for m, p in (("GET", "/api/mail/nope"), ("GET", "/api/mail/../../etc/passwd"), ("PUT", "/api/mail/send"), ("GET", "/api/other")):
        assert mp.proxy(m, p, {}, r.call, r.ui)[0] in (400, 404, 405)
    assert r.calls == []
