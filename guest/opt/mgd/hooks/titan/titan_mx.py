#!/usr/bin/env python3
"""Titan-MX launcher for the VM (replaces `python3 -I ~/.claude/star/titan_claude/hook.py`).
Titan-MX is a deterministic context compiler (activation vector, organ layer, token budget, ledger): it makes NO model call and loads NO model. The host only
looked like it did because native.py's unit-name regex listed the names of local model runtimes (a systemctl filter, never a call); the ported native.py (titan/native.py) lists only guest-neutral words.
Where a model verdict is ever wanted ('Modell ueber Omnipool'), it goes through /opt/mgd/mgd_omni.py (one http call to the omnipool), never a local runtime.
This launcher: (1) points TC_SOURCES at the guest source list (only hooks that exist in the VM), (2) preloads the patched native module, (3) runs the staged
star/titan_claude/hook.py unchanged. Fail-open: any problem prints {} and exits 0 (the turn is never blocked)."""
import json, os, runpy, sys
HOOKS = os.environ.get("MGD_HOOKS_DIR", "/opt/mgd/hooks")
STAR_TC = os.environ.get("MGD_TITAN_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "star", "titan_claude")
try:
    sys.path.insert(0, HOOKS)
    import mgd_hookenv  # noqa: F401
    if "TC_SOURCES" not in os.environ:       # sources.json names /opt/mgd/hooks and /home/mg; map both when the hooks run from elsewhere (tests, other HOME)
        src = open(os.path.join(HOOKS, "titan", "sources.json"), encoding="utf-8").read()
        if HOOKS != "/opt/mgd/hooks" or os.path.expanduser("~") != "/home/mg":
            import tempfile
            src = src.replace("/opt/mgd/hooks", HOOKS).replace("/home/mg", os.path.expanduser("~"))
            fd, tmp = tempfile.mkstemp(prefix="titan-sources-", suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(src)
            os.environ["TC_SOURCES"] = tmp
        else:
            os.environ["TC_SOURCES"] = os.path.join(HOOKS, "titan", "sources.json")
    hook = os.path.join(STAR_TC, "hook.py")
    if not os.path.isfile(hook):
        raise FileNotFoundError(hook)
    sys.path.insert(0, STAR_TC)
    import importlib.util
    spec = importlib.util.spec_from_file_location("native", os.path.join(HOOKS, "titan", "native.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["native"] = mod
    spec.loader.exec_module(mod)
    sys.argv = [hook]
    runpy.run_path(hook, run_name="__main__")
except SystemExit:
    raise
except BaseException as e:  # noqa: BLE001
    sys.stderr.write("titan_mx: %s: %s\n" % (type(e).__name__, str(e)[:120]))
    print(json.dumps({}))
    sys.exit(0)
