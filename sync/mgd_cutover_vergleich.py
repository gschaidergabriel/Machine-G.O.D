#!/usr/bin/env python3
"""mgd_cutover_vergleich: data for docs/umzug/db-cutover-vergleich.md. Read only; prints markdown fragments + writes a CSV (table, rows, bytes: names and numbers only, never a cell value).

  mgd_cutover_vergleich.py --host SNAP.db --vm NEW.db [--live LIVE.db] [--manifest M.json] --csv OUT.csv
host = the snapshot that was migrated, vm = migration result (or the VM copy), live = the running host DB (to count rows added since the snapshot)."""
import argparse
import csv
import json
import os
import sqlite3
import sys


def ro(path, immutable=False):
    return sqlite3.connect("file:%s?mode=ro%s" % (path, "&immutable=1" if immutable else ""), uri=True, timeout=30)


def tables(c):
    return [(n, t, s) for n, t, s in c.execute("SELECT name, type, sql FROM sqlite_master WHERE type IN ('table')")]


def counts(c):
    out = {}
    for n, t, s in tables(c):
        if s and s.upper().startswith("CREATE VIRTUAL TABLE") and "fts5" not in s.lower():
            continue
        try:
            out[n] = c.execute('SELECT count(*) FROM "%s"' % n.replace('"', '""')).fetchone()[0]
        except sqlite3.DatabaseError:
            out[n] = None
    return out


def sizes(c):
    try:
        return dict(c.execute("SELECT name, sum(pgsize) FROM dbstat GROUP BY name").fetchall())
    except sqlite3.DatabaseError:
        return {}


def schema(c):
    return {(t, n): s for n, t, s in c.execute("SELECT name, type, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--host", required=True)
    a.add_argument("--vm", required=True)
    a.add_argument("--live")
    a.add_argument("--manifest")
    a.add_argument("--csv", required=True)
    o = a.parse_args()
    h, v = ro(o.host, True), ro(o.vm, True)
    lv = ro(o.live) if o.live else None
    ch, cv = counts(h), counts(v)
    cl = counts(lv) if lv else {}
    sh, sv = sizes(h), sizes(v)
    with open(o.csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table", "host_snapshot_rows", "vm_rows", "host_live_rows_now", "added_since_snapshot", "host_bytes", "vm_bytes"])
        for n in sorted(set(ch) | set(cv)):
            add = (cl.get(n, 0) - ch.get(n, 0)) if lv and n in cl and ch.get(n) is not None and cl.get(n) is not None else ""
            w.writerow([n, ch.get(n, ""), cv.get(n, ""), cl.get(n, "") if lv else "", add, sh.get(n, ""), sv.get(n, "")])
    rows_h = sum(x for x in ch.values() if x)
    rows_v = sum(x for x in cv.values() if x)
    print("TABLES host=%d vm=%d rows host=%d vm=%d file bytes host=%d vm=%d" % (len(ch), len(cv), rows_h, rows_v, os.path.getsize(o.host), os.path.getsize(o.vm)))
    diff = [(n, ch.get(n), cv.get(n)) for n in sorted(set(ch) | set(cv)) if ch.get(n) != cv.get(n)]
    print("ROWDIFF host_snapshot -> vm (%d tables):" % len(diff))
    for n, x, y in diff:
        print("  %-40s %s -> %s" % (n, x, y))
    if lv:
        grown = [(n, cl[n] - ch[n]) for n in ch if n in cl and ch[n] is not None and cl[n] is not None and cl[n] != ch[n]]
        grown.sort(key=lambda x: -abs(x[1]))
        print("SINCE_SNAPSHOT live vs snapshot: %d tables changed, +%d rows total" % (len(grown), sum(g for _, g in grown)))
        for n, g in grown[:25]:
            print("  %-40s %+d" % (n, g))
    sch_h, sch_v = schema(h), schema(v)
    miss = sorted(k for k in sch_h if k not in sch_v)
    chg = sorted(k for k in sch_h if k in sch_v and sch_h[k] != sch_v[k])
    add = sorted(k for k in sch_v if k not in sch_h)
    print("SCHEMA host objects=%d vm objects=%d missing=%s changed=%s added=%d" % (len(sch_h), len(sch_v), miss, chg, len(add)))
    print("SCHEMA_ADDED " + ", ".join("%s:%s" % k for k in add))
    top = sorted(((sv.get(n, 0), n) for n in cv), reverse=True)[:12]
    print("TOP_VM_BYTES " + ", ".join("%s=%.1fMB" % (n, b / 1e6) for b, n in top))
    if o.manifest:
        m = json.load(open(o.manifest))
        print("MANIFEST ok=%s mismatch=%s carry_skipped=%s rt_fts_rows=%s redacted_cells=%s tables=%s compared=%s rows_total=%s seconds=%s" % tuple(m.get(k) for k in ("ok", "mismatch", "carry_skipped", "rt_fts_rows", "redacted_cells", "tables", "compared", "rows_total", "seconds")))
        print("MANIFEST_KEYS " + ",".join(sorted(m)))


if __name__ == "__main__":
    sys.exit(main())
