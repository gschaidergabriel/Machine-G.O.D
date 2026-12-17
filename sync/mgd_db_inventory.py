#!/usr/bin/env python3
"""mgd_db_inventory: who reads/writes the host unified.db? Read-only measurement, changes nothing.

  sample  --seconds N          poll /proc/*/fd every 50 ms; count how often each command line holds the DB open (catches short-lived hooks too)
  tables  --seconds N          row counts of every table now and after N seconds, rows/minute per table (inserts only; updates are invisible here)
  static                       entry scripts (settings.json hooks, systemd --user units incl. timers, running processes) and whether the script
                               or a local module it imports (2 levels) references the DB / writes tables (INSERT/UPDATE/DELETE regex, heuristic)
  all --seconds N              the three above, one JSON document on stdout

The static part is a lower bound: a writer reached through a shared library outside the 2 import levels or through a shell `sqlite3` call is
only found by `sample`. Treat `sample` as the truth for "touches it at all", `tables` for "what grows", `static` for "which file to change"."""
import argparse
import collections
import json
import os
import re
import sqlite3
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
DB = "/var/lib/entityos/data/unified.db"
# the same file is seen as /var/lib/entityos/unified.db inside the EntityOS container (nspawn bind), so match by inode, not by name
DB_INODES = set()
for _s in ("", "-wal", "-shm"):
    try:
        _st = os.stat(DB + _s)
        DB_INODES.add((_st.st_dev, _st.st_ino))
    except OSError:
        pass


def sample(seconds, step=0.05):
    seen = collections.Counter()
    t0 = time.time()
    wal = DB + "-wal"
    last = None
    wal_changes = 0
    while time.time() - t0 < seconds:
        try:
            m = os.stat(wal).st_mtime_ns
            if last is not None and m != last:
                wal_changes += 1
            last = m
        except OSError:
            pass
        for p in os.listdir("/proc"):
            if not p.isdigit() or int(p) == os.getpid():
                continue
            try:
                fd = "/proc/%s/fd" % p
                hit = False
                for f in os.listdir(fd):
                    try:
                        t = os.readlink(fd + "/" + f)
                        if "unified.db" not in t:
                            continue
                        st = os.stat(fd + "/" + f)
                    except OSError:
                        continue
                    if (st.st_dev, st.st_ino) in DB_INODES:
                        hit = True
                        break
                if hit:
                    seen[open("/proc/%s/cmdline" % p, "rb").read().replace(b"\0", b" ").decode(errors="replace")[:160]] += 1
            except OSError:
                pass
        time.sleep(step)
    return dict(seconds=seconds, wal_mtime_changes=wal_changes, holders=[dict(cmd=c, polls=n) for c, n in seen.most_common()])


def _counts():
    c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    out = {}
    for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        try:
            out[n] = c.execute('SELECT count(*) FROM "%s"' % n).fetchone()[0]
        except sqlite3.Error:
            out[n] = None
    c.close()
    return out


def tables(seconds):
    t0 = time.time()
    a = _counts()
    time.sleep(max(0, seconds))
    b = _counts()
    dt = time.time() - t0
    rows = [dict(table=n, delta=b[n] - a[n], total=b[n], per_min=round((b[n] - a[n]) / dt * 60, 1)) for n in b if a.get(n) is not None and b[n] is not None and b[n] != a[n]]
    rows.sort(key=lambda r: -abs(r["delta"]))
    return dict(seconds=round(dt), tables=len(b), empty=sum(1 for v in b.values() if v == 0), rows_total=sum(v or 0 for v in b.values()), growing=rows)


_IMP = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.M)
_REF = re.compile(r"unified[._]?db|UNIFIED_DB|agentzero/unified|FRANK3_DATA|_udb|udb_", re.I)
_WR = re.compile(r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO|CREATE\s+TABLE)\s+[\"`]?(\w+)", re.I)
_NOISE = {"set", "the", "from", "into", "values", "where", "or", "if", "a", "an", "of", "in", "to", "je", "bei", "on"}


def _scan(path, depth=2, seen=None):
    seen = seen if seen is not None else set()
    if path in seen or not os.path.isfile(path):
        return set(), set()
    seen.add(path)
    try:
        t = open(path, errors="ignore").read()
    except OSError:
        return set(), set()
    refs = {path} if _REF.search(t) else set()
    tabs = {m.group(1).lower() for m in _WR.finditer(t)} - _NOISE
    if depth:
        for m in _IMP.finditer(t):
            c = os.path.join(os.path.dirname(path), m.group(1) + ".py")
            if os.path.isfile(c):
                r, w = _scan(c, depth - 1, seen)
                refs |= r
                tabs |= w
    return refs, tabs


def _sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout


def static():
    entries = {}

    def add(p, label):
        p = os.path.expanduser(p.replace("%h", HOME))
        if os.path.isfile(p):
            entries.setdefault(p, set()).add(label)
    s = json.load(open(os.path.join(HOME, ".claude", "settings.json")))
    for ev, groups in s.get("hooks", {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                for t in re.findall(r"(%s/[^\s'\"]+\.(?:py|sh))" % re.escape(HOME), h.get("command", "")):
                    add(t, "hook:" + ev)
    running = set(_sh("systemctl --user list-units --type=service --state=running --no-legend | awk '{print $1}'").split())
    timers = set(re.findall(r"[\w@.\-]+\.timer", _sh("systemctl --user list-timers --all --no-legend")))
    for u in _sh("systemctl --user list-unit-files --type=service --no-legend | awk '{print $1}'").split():
        text = _sh("systemctl --user cat %s 2>/dev/null" % u)
        lab = "unit:" + u + (" [running]" if u in running else "") + (" [timer]" if u[:-8] + ".timer" in timers else "")
        for m in re.finditer(r"^Exec\w*=(.*)$", text, re.M):
            for t in re.findall(r"((?:%s|%%h)/[^\s'\"]+\.(?:py|sh))" % re.escape(HOME), m.group(1)):
                add(t, lab)
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                for a in open("/proc/%s/cmdline" % p, "rb").read().decode(errors="replace").split("\0"):
                    if a.startswith(HOME + "/") and a.endswith((".py", ".sh")):
                        add(a, "proc")
            except OSError:
                pass
    for root in ("/opt/entityos",):                     # EntityOS container payload (dashboard, cognition, syncthing glue)
        for dp, _, fs in os.walk(root):
            if "node_modules" in dp or "venv" in dp or "__pycache__" in dp:
                continue
            for f in fs:
                if f.endswith((".py", ".sh")):
                    add(os.path.join(dp, f), "opt-entityos")
    out = []
    for p, labels in sorted(entries.items()):
        refs, tabs = _scan(p, 0 if "opt-entityos" in labels else 2)
        out.append(dict(path=p.replace(HOME, "~"), labels=sorted(labels), touches_db=bool(refs), writes_tables=sorted(tabs)[:30]))
    return dict(entry_scripts=len(out), touching_db=sum(1 for e in out if e["touches_db"]), scripts=[e for e in out if e["touches_db"]])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("sample", "tables", "all"):
        p = sub.add_parser(n)
        p.add_argument("--seconds", type=float, default=60)
    sub.add_parser("static")
    a = ap.parse_args(argv)
    if a.cmd == "sample":
        r = sample(a.seconds)
    elif a.cmd == "tables":
        r = tables(a.seconds)
    elif a.cmd == "static":
        r = static()
    else:
        r = dict(static=static(), sample=sample(a.seconds), tables=tables(0))
    print(json.dumps(r, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
