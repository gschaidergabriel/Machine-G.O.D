#!/usr/bin/env python3
"""Acceptance for the P2 guest link (mgd_immune_link.py + bin/mgd-report-fault): the guest half of the one immune entity writes into the host DB
through 10.0.2.100:8869 and spools when the host is unreachable. Written before the code; never edited to pass. A local server stands in for the host."""
import http.server, json, os, subprocess, sys, tempfile, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_link as L  # noqa: E402

GOT = []


def host():
    class Hd(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            GOT.append((self.path, body))
            out = json.dumps({"id": len(GOT)} if self.path == "/report_fault" else {"ok": True}).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(out)

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), Hd)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % s.server_port


DEAD = "http://127.0.0.1:9"


def test_send_reaches_the_host():
    GOT.clear()
    url, spool = host(), tempfile.mktemp()
    r = L.send("/event", {"playbook": "unit:mgd-gui", "outcome": "fixed"}, url=url, spool=spool)
    assert r == {"ok": True} and GOT == [("/event", {"playbook": "unit:mgd-gui", "outcome": "fixed"})], (r, GOT)
    assert not os.path.exists(spool) or os.path.getsize(spool) == 0


def test_unreachable_host_spools_and_flush_resends_in_order():
    GOT.clear()
    spool = tempfile.mktemp()
    assert L.send("/event", {"playbook": "a"}, url=DEAD, spool=spool) is None
    assert L.send("/event", {"playbook": "b"}, url=DEAD, spool=spool) is None
    assert len(open(spool).read().splitlines()) == 2
    assert L.flush(url=host(), spool=spool) == 2
    assert [b["playbook"] for _, b in GOT] == ["a", "b"] and os.path.getsize(spool) == 0


def test_flush_keeps_what_still_fails():
    spool = tempfile.mktemp()
    L.send("/event", {"playbook": "a"}, url=DEAD, spool=spool)
    assert L.flush(url=DEAD, spool=spool) == 0 and len(open(spool).read().splitlines()) == 1


def test_spool_is_capped():
    spool = tempfile.mktemp()
    for i in range(L.SPOOL_MAX + 50):
        L.send("/event", {"playbook": "p%d" % i}, url=DEAD, spool=spool, timeout=0.2)
    lines = open(spool).read().splitlines()
    assert len(lines) == L.SPOOL_MAX and json.loads(lines[-1])["body"]["playbook"] == "p%d" % (L.SPOOL_MAX + 49)


def test_guest_immune_events_map_to_scored_outcomes():
    assert L.event_for("mgd-gui", "restart", "erfolg=True") == {"worker": "guest-immune", "playbook": "unit:mgd-gui", "outcome": "fixed", "detail": "erfolg=True"}
    assert L.event_for("mgd-gui", "restart", "erfolg=False")["outcome"] == "failed"
    e = L.event_for("mgd-relay", "circuit_open", "open_count=2")
    assert e["playbook"] == "unit:mgd-relay" and "outcome" not in e
    assert L.event_for("x", "drill", "stopped by drill request") is None      # drills are tests, not body faults


def run_cli(*args, url):
    env = dict(os.environ, MGD_IMMUNE_URL=url, MGD_IMMUNE_SPOOL=tempfile.mktemp())
    return subprocess.run([sys.executable, os.path.join(HERE, "bin", "mgd-report-fault")] + list(args), capture_output=True, text=True, env=env, timeout=30)


def test_cli_reports_a_fault_as_frankenstein():
    GOT.clear()
    r = run_cli("chat answers stall", "--evidence", "3x timeout", "--priority", "2", url=host())
    assert r.returncode == 0 and "id" in r.stdout, (r.returncode, r.stdout, r.stderr)
    assert GOT[-1] == ("/report_fault", {"symptom": "chat answers stall", "evidence": "3x timeout", "priority": 2, "worker": "frankenstein"}), GOT


def test_cli_with_host_down_spools_and_says_so():
    r = run_cli("disk full", url=DEAD)
    assert r.returncode == 0 and "spooled" in r.stdout, (r.returncode, r.stdout, r.stderr)


def test_cli_needs_a_symptom():
    assert run_cli(url=DEAD).returncode != 0


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_LINK_OK" if rc == 0 else "IMMUNE_LINK_FAIL"); sys.exit(rc)
