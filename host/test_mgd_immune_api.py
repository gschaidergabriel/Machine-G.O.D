#!/usr/bin/env python3
"""Acceptance for the P2 host API of the immune entity (serve() in host/mgd_immune_host.py). Written before the code; never edited to pass.
The guest (mgd-immune, FranKenstein's report_fault) reaches it via guestfwd 10.0.2.100:8869; every writer lands in the same unified.db as entity mg-immune."""
import json, os, sqlite3, sys, tempfile, threading, traceback, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402


def start():
    d = tempfile.mkdtemp()
    im = H.Immune(d)
    srv = H.make_server(im, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % srv.server_address[1], d, srv


def call(url, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def q(d, sql):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def test_server_binds_loopback_only():
    url, d, srv = start()
    assert srv.server_address[0] == "127.0.0.1", srv.server_address


def test_status_endpoint():
    url, d, _ = start()
    code, s = call(url, "/status")
    assert code == 200 and s["mode"] == "shadow" and "playbooks" in s, (code, s)


def test_report_fault_from_frankenstein_is_one_entity():
    url, d, _ = start()
    code, r = call(url, "/report_fault", {"symptom": "chat answers stall", "evidence": "3x timeout", "priority": 2})
    assert code == 200 and isinstance(r["id"], int), (code, r)
    assert q(d, "SELECT entity, worker, symptom, state FROM repair_requests WHERE id=%d" % r["id"]) == [("mg-immune", "frankenstein", "chat answers stall", "open")]


def test_report_fault_needs_a_symptom():
    url, d, _ = start()
    code, _ = call(url, "/report_fault", {"evidence": "x"})
    assert code == 400, code


def test_guest_event_lands_in_the_same_db_as_worker_guest_immune():
    url, d, _ = start()
    code, r = call(url, "/event", {"worker": "guest-immune", "playbook": "unit:mgd-gui", "outcome": "fixed", "detail": "restart ok"})
    assert code == 200, code
    assert q(d, "SELECT entity, worker, playbook, state FROM incidents") == [("mg-immune", "guest-immune", "unit:mgd-gui", "fixed")]


def test_guest_outcomes_teach_the_playbook():
    url, d, _ = start()
    for outcome in ("fixed", "failed", "fixed"):
        call(url, "/event", {"worker": "guest-immune", "playbook": "unit:mgd-relay", "outcome": outcome})
    assert q(d, "SELECT tries, successes FROM playbooks WHERE id='unit:mgd-relay'") == [(3, 2)]


def test_event_without_outcome_is_logged_but_not_scored():
    url, d, _ = start()
    call(url, "/event", {"worker": "guest-immune", "playbook": "unit:mgd-relay", "detail": "breaker open"})
    assert q(d, "SELECT count(*) FROM incidents")[0][0] == 1
    assert q(d, "SELECT tries FROM playbooks WHERE id='unit:mgd-relay'") in ([], [(0,)])


def test_closing_a_request_closes_it_with_a_fixed_incident():
    url, d, _ = start()
    _, r = call(url, "/report_fault", {"symptom": "grf null", "priority": 1})
    code, _ = call(url, "/close", {"id": r["id"], "result": "b381373 deployed, /api/grf ok", "worker": "claude-code"})
    assert code == 200, code
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % r["id"]) == [("closed",)]
    inc = q(d, "SELECT worker, state, diagnosis FROM incidents WHERE playbook='request:%d'" % r["id"])
    assert inc == [("claude-code", "fixed", "b381373 deployed, /api/grf ok")], inc


def test_bad_json_and_big_bodies_are_rejected():
    url, d, _ = start()
    assert call(url, "/event", raw=b"{nope")[0] == 400
    assert call(url, "/event", raw=b'{"x":"' + b"a" * 70000 + b'"}')[0] == 413


def test_unknown_path_is_404():
    url, d, _ = start()
    assert call(url, "/drop_tables", {})[0] == 404


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_API_OK" if rc == 0 else "IMMUNE_API_FAIL"); sys.exit(rc)
