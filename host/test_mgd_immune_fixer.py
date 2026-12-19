#!/usr/bin/env python3
"""Acceptance for RealFixer (P3) in host/mgd_immune_host.py: real workers in a throw-away git worktree, a test gate, deploy only when armed for it.
Written before the code; never edited to pass. Fake `frank-agent` and `claude` binaries on PATH stand in for the models; a temp git repo for the code."""
import json, os, subprocess, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402

FIX = 'import re,sys; p="guest/opt/mgd/mod.py"; s=open(p).read(); open(p,"w").write(s.replace("return 1","return 2"))'
BREAK = 'p="guest/opt/mgd/mod.py"; open(p,"w").write("def f(:\\n")'


def repo():
    r = tempfile.mkdtemp()
    os.makedirs(os.path.join(r, "guest/opt/mgd"))
    open(os.path.join(r, "guest/opt/mgd/mod.py"), "w").write("def f():\n    return 1\n")
    open(os.path.join(r, "guest/opt/mgd/test_mod.py"), "w").write("import mod, sys\nsys.exit(0 if mod.f() == 2 else 1)\n")
    open(os.path.join(r, "guest/opt/mgd/other.py"), "w").write("X = 1\n")
    for c in (["init", "-q"], ["add", "."], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git"] + c, cwd=r, check=True)
    return r


def fakes(agent_code=None, claude_code=None):
    b = tempfile.mkdtemp()
    log = os.path.join(b, "calls.log")
    for name, code in (("frank-agent", agent_code), ("claude", claude_code)):
        body = "#!/bin/sh\necho \"%s $PWD\" >> %s\n" % (name, log)
        if code:
            body += "cd \"$PWD\" && python3 -c '%s'\n" % code
        open(os.path.join(b, name), "w").write(body); os.chmod(os.path.join(b, name), 0o755)
    os.environ["PATH"] = b + os.pathsep + os.environ["PATH"].split(os.pathsep, 1)[-1] if os.environ.get("_FAKE") else b + os.pathsep + os.environ["PATH"]
    os.environ["_FAKE"] = "1"
    return log


REQ = {"id": 7, "symptom": "f returns the wrong value", "evidence": "f()==1, expected 2", "priority": 2}


def test_pool_code_worker_runs_in_its_own_worktree_and_returns_the_diff():
    r = repo(); log = fakes(agent_code=FIX)
    fx = H.RealFixer(r, tempfile.mkdtemp())
    fix = fx.attempt("pool_code", REQ)
    assert fix and fix["files"] == ["guest/opt/mgd/mod.py"], fix
    assert "return 2" in fix["diff"]
    called = open(log).read()
    assert "frank-agent" in called and r not in called.split()[1:] , called          # not in the owner's checkout
    assert open(os.path.join(r, "guest/opt/mgd/mod.py")).read().count("return 1") == 1   # owner's tree untouched


def test_no_change_means_no_fix():
    r = repo(); fakes()
    assert H.RealFixer(r, tempfile.mkdtemp()).attempt("pool_code", REQ) is None


def test_smallh_only_diagnoses():
    r = repo(); fakes(agent_code=FIX, claude_code=FIX)
    fx = H.RealFixer(r, tempfile.mkdtemp(), ask=lambda p: "smallH: it is mod.f")
    assert fx.attempt("smallh", REQ) is None and "mod.f" in fx.last_diagnosis


def test_claude_worker_is_claude_code_headless():
    r = repo(); log = fakes(claude_code=FIX)
    fix = H.RealFixer(r, tempfile.mkdtemp()).attempt("claude", REQ)
    assert fix and "claude" in open(log).read()


def test_gate_runs_the_tests_of_changed_files():
    r = repo(); fakes(agent_code=FIX)
    fx = H.RealFixer(r, tempfile.mkdtemp())
    assert fx.gate(fx.attempt("pool_code", REQ)) is True


def test_gate_fails_on_broken_code():
    r = repo(); fakes(agent_code=BREAK)
    fx = H.RealFixer(r, tempfile.mkdtemp())
    assert fx.gate(fx.attempt("pool_code", REQ)) is False


def test_gate_fails_when_a_changed_file_has_no_test():
    r = repo(); fakes(agent_code='open("guest/opt/mgd/other.py","w").write("X = 2\\n")')
    fx = H.RealFixer(r, tempfile.mkdtemp())
    assert fx.gate(fx.attempt("pool_code", REQ)) is False      # no test, no deploy


def test_deploy_needs_its_own_arm_file():
    r = repo(); fakes(agent_code=FIX)
    st = tempfile.mkdtemp()
    fx = H.RealFixer(r, st, dry=True)
    fix = fx.attempt("pool_code", REQ)
    try:
        fx.deploy(fix); raised = False
    except Exception:
        raised = True
    assert raised and fx.planned == []
    open(os.path.join(st, "ARMED_deploy"), "w").close()
    h = fx.deploy(fix)
    cmds = [" ".join(c) for c in fx.planned]
    assert any(c.endswith("mgd down") for c in cmds) and any("patch_image.py" in c and "/opt/mgd/mod.py" in c for c in cmds) and any(c.endswith("mgd up") for c in cmds), cmds
    assert "rollback" in h


def test_worktrees_are_removed_after_use():
    r = repo(); fakes(agent_code=FIX)
    fx = H.RealFixer(r, tempfile.mkdtemp())
    fx.gate(fx.attempt("pool_code", REQ))
    fx.cleanup()
    out = subprocess.run(["git", "worktree", "list"], cwd=r, capture_output=True, text=True).stdout
    assert len(out.strip().splitlines()) == 1, out


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_FIXER_OK" if rc == 0 else "IMMUNE_FIXER_FAIL"); sys.exit(rc)
