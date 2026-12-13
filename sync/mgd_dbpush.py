#!/usr/bin/env python3
"""Push new host aktion_log rows into the VM unified.db through the DB gateway (one way, idempotent: INSERT OR IGNORE on the unique eid).
Reads the host DB read-only; state = last pushed host id in ~/.local/share/mgd-dbclient/push.state. Never prints the key.
usage: mgd_dbpush.py [--limit N]   (exit 0 = ok, 2 = gateway down, rows stay for the next run)"""
import os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["MGD_DBGW_SPOOL"] = os.path.expanduser("~/.local/share/mgd-dbclient/push-spool.jsonl")  # isolated: a failed push is retried from state, never replayed blindly
import mgd_dbclient as C

HOST_DB = os.environ.get("MGD_DBGW_FALLBACK", os.path.expanduser("~/.local/share/agentzero/unified.db"))
STATE = os.path.expanduser("~/.local/share/mgd-dbclient/push.state")
COLS = "eid,ts,day,sid,ev,tool,ok,cwd,inp,rh,rl,rs"
SQL = "INSERT OR IGNORE INTO aktion_log(%s) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)" % COLS


def main(argv):
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 2000
    last = int(open(STATE).read().strip()) if os.path.exists(STATE) else -1
    if last < 0:  # first run: start at the VM's newest ts, so the merged history is not pushed twice
        c0 = C.connect()
        r = c0.execute("SELECT max(ts) FROM aktion_log").fetchone()
        h = sqlite3.connect("file:%s?mode=ro" % HOST_DB, uri=True)
        last = h.execute("SELECT coalesce(max(id),0) FROM aktion_log WHERE ts<=?", (r[0] or 0,)).fetchone()[0]
        h.close()
    h = sqlite3.connect("file:%s?mode=ro" % HOST_DB, uri=True, timeout=5)
    rows = h.execute("SELECT id,%s FROM aktion_log WHERE id>? ORDER BY id LIMIT ?" % COLS, (last, limit)).fetchall()
    h.close()
    if not rows:
        print("pushed 0 (up to date at host id %d)" % last)
        return 0
    c = C.connect()
    c.degraded = False
    try:
        for i in range(0, len(rows), 200):
            c.executemany(SQL, [r[1:] for r in rows[i:i + 200]])
            if c.degraded:
                break
    except Exception as e:  # noqa: BLE001
        print("gateway error: %s" % type(e).__name__, file=sys.stderr)
        return 2
    if c.degraded:
        try:
            os.remove(C.os.environ["MGD_DBGW_SPOOL"])
        except OSError:
            pass
        print("gateway down or refused - state not advanced", file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    open(STATE, "w").write(str(rows[-1][0]))
    print("pushed %d, host id now %d" % (len(rows), rows[-1][0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
