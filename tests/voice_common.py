"""Shared helpers for the voice acceptance checks (stdlib only).

Each check imports a unit by file path, runs scripted cases and prints its marker
only when every case passed. A missing unit is a FAIL, never a skip.
"""
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CASES = [0]


def load(relpath, name):
    path = os.path.join(ROOT, relpath)
    if not os.path.isfile(path):
        print("FAIL missing unit file:", relpath)
        sys.exit(1)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def check(name, cond, detail=""):
    CASES[0] += 1
    if not cond:
        FAILS.append(name)
        print("FAIL", name, detail)


def tmpdir():
    return tempfile.mkdtemp(prefix="voicechk_")


def finish(marker, min_cases):
    if CASES[0] < min_cases:
        FAILS.append("only %d cases ran, need %d" % (CASES[0], min_cases))
    if FAILS:
        print("%s-FAIL: %s" % (marker.rsplit("-", 1)[0], ", ".join(FAILS)))
        sys.exit(1)
    print(marker, "cases=%d" % CASES[0])
