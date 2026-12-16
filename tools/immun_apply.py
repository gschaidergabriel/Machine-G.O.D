#!/usr/bin/env python3
"""immun_apply: put the immune-system hunks of the REPO files (guest/opt/mgd/mgd-immune.py, mgd-gui.py) onto ANY other version of those two files, idempotently.
Why: the live image is patched directly (patch_image.py) by several sessions and runs newer code than the repo (measured 15.12.: the live mgd-immune.py has the `mgd_immune_link` half
of the one immune entity, the repo copy does not; the live mgd-gui.py differs from the repo copy). Replacing the image files by the repo files would silently drop the others' work.
So the deployment takes the file FROM THE IMAGE, adds only these hunks, and writes it back.
usage: immun_apply.py immune|gui IN OUT      (IN = a version of the file, OUT = IN + hunks; exit 3 when an anchor is missing, nothing written)"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.join(ROOT, "guest", "opt", "mgd")


def between(text, start, end):
    a = text.index(start)
    b = text.index(end, a)
    return text[a:b]


def apply_immune(target, repo):
    if "def immun_once(" in target:
        return target
    block = between(repo, "# ---- the complete immune system (mgd_immun.py)", "class Supervisor:")
    t = target
    if t.count("class Supervisor:") != 1:
        raise KeyError("class Supervisor anchor")
    t = t.replace("class Supervisor:", block + "class Supervisor:", 1)
    a1 = re.search(r'        LOG\("immune system started \(%d units, mode %s\)" % \(len\(SERVICE_REGISTRY\), "armed" if os.path.exists\(ARMED\) else "shadow"\)\)\n', t)
    if not a1:
        raise KeyError("started-log anchor")
    t = t[:a1.end()] + "        immun_start(lambda: not self.running)\n" + t[a1.end():]
    a2 = '    elif arg == "status":\n        print(open(os.path.join(STATE, "status.json")).read())\n'
    if a2 not in t:
        raise KeyError("status-arg anchor")
    t = t.replace(a2, a2 + '    elif arg == "immun":\n        print(json.dumps(immun_once(), indent=1))\n', 1)
    for need in ("import threading", "import sys", "import time"):
        if need not in t:
            raise KeyError(need)
    return t


def apply_gui(target, repo):
    if "def immun_view(" in target:
        return target
    func = between(repo, "def immun_view(", "_okulus = _vorstufe = None")
    t = target
    if t.count("_okulus = _vorstufe = None\n") != 1:
        raise KeyError("okulus anchor")
    t = t.replace("_okulus = _vorstufe = None\n", func + "_okulus = _vorstufe = None\n", 1)
    g = '            elif u.path == "/api/immune":\n                self.reply(200, immune_status())\n'
    if g not in t:
        raise KeyError("GET anchor")
    t = t.replace(g, g + '            elif u.path == "/api/immun":\n                self.reply(*immun_view("GET", u.path, {}, self.headers))\n', 1)
    pp = '        if u.path in ("/api/gwt/immune/tick", "/api/gwt/immune/daily", "/api/gwt/immune/arm"):'
    if pp not in t:
        raise KeyError("POST anchor")
    t = t.replace(pp, '        if u.path.startswith("/api/immun/"):\n            body = self.json_body()\n            return None if body is None else self.reply(*immun_view("POST", u.path, body, self.headers))\n' + pp, 1)
    return t


def main(argv):
    if len(argv) != 4 or argv[1] not in ("immune", "gui"):
        print(__doc__)
        return 2
    kind, src, dst = argv[1:]
    repo = open(os.path.join(REPO, "mgd-immune.py" if kind == "immune" else "mgd-gui.py")).read()
    try:
        out = (apply_immune if kind == "immune" else apply_gui)(open(src).read(), repo)
    except (KeyError, ValueError) as e:
        print("ANCHOR_MISSING: %s" % e, file=sys.stderr)
        return 3
    compile(out, dst, "exec")
    open(dst, "w").write(out)
    print("APPLIED %s -> %s (%d bytes)" % (kind, dst, len(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
