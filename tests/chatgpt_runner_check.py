#!/usr/bin/env python3
"""Checks for bin/mgd-chatgpt-runner (way B helper for a Claude session with the Chrome gate). Stand-ins only: no browser, no ChatGPT, no network.
Rule (Andreas 2026-12-10): Andreas and Gabriel share ONE ChatGPT account, so the start condition is 'logged in at ChatGPT: yes/no/unclear', not whose Chrome it is."""
import importlib.machinery, importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, time, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(ROOT, "bin", "mgd-chatgpt-runner")
PROV = os.path.join(ROOT, "bin", "mgd-chatgpt-provider")
loader = importlib.machinery.SourceFileLoader("mgd_chatgpt_provider", PROV)
P = importlib.util.module_from_spec(importlib.util.spec_from_loader("mgd_chatgpt_provider", loader))
loader.exec_module(P)
KEEP = []


def home():
    d = tempfile.mkdtemp(prefix="cgr-")
    KEEP.append(d)
    return d


def fake_check(h, out, rc=0):
    p = os.path.join(h, "fakecheck")
    open(p, "w").write("#!/bin/sh\necho '%s'\nexit %d\n" % (out, rc))
    os.chmod(p, 0o700)
    return p


def run(h, *args, check=None, stdin=None):
    env = dict(os.environ, MGD_CHATGPT_HOME=h, MGD_RUNNER_CHECK_CMD=check or "", MGD_RUNNER_CACHE_S="0")
    return subprocess.run([sys.executable, RUN] + list(args), input=stdin, capture_output=True, text=True, env=env, timeout=60)


def enqueue(h, prompt="Antworte mit OK"):
    req = P._spool(h, "req")
    jid = "ab12cd34ef56ab12"
    json.dump({"id": jid, "ts": int(time.time()), "mode": "chat", "purpose": "zweitmeinung", "prompt": prompt}, open(os.path.join(req, jid + ".json"), "w"))
    return jid


LOGGED_IN = '{"chrome_laeuft": true, "native_host_aktiv": true, "profile": [{"profil": "Profile 3", "erweiterung": true, "chatgpt_eingeloggt": true}], "bereit": true}'
LOGGED_OUT = '{"chrome_laeuft": true, "native_host_aktiv": true, "profile": [{"profil": "Profile 3", "erweiterung": true, "chatgpt_eingeloggt": false}], "bereit": false}'
NO_CHROME = '{"chrome_laeuft": false, "native_host_aktiv": false, "profile": [], "bereit": false}'


def test_check_says_yes_no_or_unclear_and_prints_no_names():
    h = home()
    r = run(h, "check", check=fake_check(h, LOGGED_IN))
    assert r.returncode == 0 and json.loads(r.stdout)["anmeldung"] == "ja", r.stdout
    r = run(h, "check", check=fake_check(h, LOGGED_OUT, 3))
    assert r.returncode == 1 and json.loads(r.stdout)["anmeldung"] == "nein", r.stdout
    r = run(h, "check", check=fake_check(h, NO_CHROME, 2))
    assert r.returncode == 2 and json.loads(r.stdout)["anmeldung"] == "unklar", r.stdout
    r = run(h, "check", check=fake_check(h, "not json", 0))
    assert r.returncode == 2 and json.loads(r.stdout)["anmeldung"] == "unklar"
    assert "Profile" not in r.stdout and "@" not in r.stdout


def test_next_gives_a_job_only_when_logged_in_and_sets_the_heartbeat_only_then():
    h = home()
    jid = enqueue(h)
    r = run(h, "next", check=fake_check(h, LOGGED_OUT, 3))
    assert r.returncode == 3 and not os.path.exists(os.path.join(h, "spool", "runner.alive")), "no heartbeat when not logged in: B counts as dead"
    r = run(h, "next", check=fake_check(h, NO_CHROME, 2))
    assert r.returncode == 3 and not os.path.exists(os.path.join(h, "spool", "runner.alive"))
    r = run(h, "next", check=fake_check(h, LOGGED_IN))
    assert r.returncode == 0 and os.path.exists(os.path.join(h, "spool", "runner.alive"))
    job = json.loads(r.stdout)
    assert job["id"] == jid and job["mode"] == "chat" and job["prompt"] == "Antworte mit OK"
    assert run(h, "next", check=fake_check(h, LOGGED_IN)).returncode == 1, "idle = exit 1"


def test_next_waits_for_a_job_and_refreshes_the_heartbeat_while_waiting():
    h = home()
    t0 = time.time()
    r = run(h, "next", "--wait", "3", check=fake_check(h, LOGGED_IN))
    assert r.returncode == 1 and 2.5 < time.time() - t0 < 10
    assert time.time() - os.stat(os.path.join(h, "spool", "runner.alive")).st_mtime < 5


def test_next_refuses_work_or_agent_jobs_and_kill_switch():
    h = home()
    req = P._spool(h, "req")
    json.dump({"id": "ff00ff00ff00ff00", "mode": "work", "prompt": "mach was"}, open(os.path.join(req, "ff00ff00ff00ff00.json"), "w"))
    r = run(h, "next", check=fake_check(h, LOGGED_IN))
    assert r.returncode == 4 and "work" not in r.stdout.lower().replace("chat", ""), (r.returncode, r.stdout)
    open(os.path.join(h, "AUS"), "w").close()
    enqueue(h)
    r = run(h, "next", check=fake_check(h, LOGGED_IN))
    assert r.returncode == 3


def test_answer_and_fail_write_the_response_the_adapter_waits_for():
    h = home()
    r = run(h, "answer", "ab12cd34ef56ab12", stdin="Antwort X")
    assert r.returncode == 0
    assert json.load(open(os.path.join(h, "spool", "resp", "ab12cd34ef56ab12.json")))["text"] == "Antwort X"
    r = run(h, "fail", "cd34ef56ab12cd34")
    assert r.returncode == 0 and json.load(open(os.path.join(h, "spool", "resp", "cd34ef56ab12cd34.json")))["text"] == "", "fail = empty answer, so the provider ends with 503 at once"
    assert run(h, "answer", "../etc", stdin="x").returncode != 0


def test_prompt_text_and_unit_proposal_hold_the_rules():
    h = home()
    t = run(h, "prompt").stdout
    for w in ("__fk.frag", "Chat", "Work", "answer", "fail", "nie"):
        assert w in t, w
    u = open(os.path.join(ROOT, "host", "chatgpt", "mgd-chatgpt-runner.service.proposal")).read()
    assert "ExecCondition=" in u and "runner check" in u.replace("mgd-chatgpt-runner check", "runner check") and "PROPOSAL" in u
    assert "WantedBy" not in u or "# " in u


def main():
    rc, res = 0, {}
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, indent=1))
    if rc == 0:
        print("CHATGPT_RUNNER_OK")
    return rc


if __name__ == "__main__":
    sys.exit(main())
