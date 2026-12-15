#!/usr/bin/env python3
"""mgd_delta_lastschreiber: continuous test writer + oracle for the delta follow-up (sync/mgd_db_delta.py). ONLY for a SANDBOX copy of the host DB.

  run     --db SANDBOX_HOST_DB --log PROTOCOL.jsonl --stop-file F [--redirect-file F --url URL --token-file T] [--profile echt|mini] [--rate 20] [--straggler 4]
          [--konflikt-key KEY]
          Writes to the sandbox host DB (insert / update / delete, one long-lived handle like a daemon) until --stop-file exists. When --redirect-file appears
          ("the writers were switched to the bridge") it writes to the VM DB through the bridge instead; --straggler N keeps ONE extra handle inserting into the
          old host file for N more seconds (a writer that still holds the old file open). --konflikt-key: right after the redirect the same key is written on the
          host (HOST-<run>) and on the VM (VM-<run>): a deliberate conflict. Refuses every path that is not under /var/tmp/ or /tmp/.
  pruefen --log PROTOCOL.jsonl --db VM_RESULT_DB    every protocol operation must have left its trace: inserts present (found by their marker, ids may have been
          renumbered), last update per key equals the stored value, deletes absent; the deliberate conflict must be in mgd_delta_conflict with both versions.
          Prints a table of numbers and PRUEFUNG_OK / PRUEFUNG_FAILED."""
import argparse
import json
import os
import random
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PROFILES = {
    "echt": dict(
        ins=[("raum_aktivitaet", "text"), ("turns", "content"), ("effects", "outcome")],
        upd=[("star_konfig", "schluessel", "wert"), ("sessions", "session_id", "terminal_name")],
        pre_del=("raum_aktivitaet", "id", "text"),
        konflikt=("star_konfig", "schluessel", "wert")),
    "mini": dict(
        ins=[("raum_nachricht", "text"), ("durable_memory", "value")],
        upd=[("durable_memory", "memory_id", "value")],
        pre_del=("raum_nachricht", "id", "text"),
        konflikt=("durable_memory", "memory_id", "value")),
}


def _sandbox_only(path):
    p = os.path.realpath(path)
    if not (p.startswith("/var/tmp/") or p.startswith("/tmp/")):
        raise SystemExit("refusing: %s is not under /var/tmp or /tmp (sandbox copies only)" % path)
    return p


def do_insert(c, table, seq, run):
    m = "LW%s-%d" % (run, seq)
    now = time.time()
    if table == "raum_aktivitaet":
        c.execute("INSERT INTO raum_aktivitaet(ts, session_id, mensch, art, text, datei) VALUES (?,?,?,?,?,?)", (now, "lw-" + run, "lw", "test", m, None))
    elif table == "turns":
        c.execute("INSERT INTO turns(turn_id, session_id, user_id, ordinal, ts, role, content) VALUES (?,?,?,?,?,?,?)", ("lw-%s-%d" % (run, seq), "lw-" + run, "lw", seq, now, "user", m))
    elif table == "effects":
        c.execute("INSERT INTO effects(effect_id, user_id, capability, target, requested_generation, status, outcome, ts) VALUES (?,?,?,?,?,?,?,?)",
                  ("lw-%s-%d" % (run, seq), "lw", "test", "t", 0, "ok", m, now))
    elif table == "raum_nachricht":
        c.execute("INSERT INTO raum_nachricht(text) VALUES (?)", (m,))
    elif table == "durable_memory":
        c.execute("INSERT INTO durable_memory(memory_id, kind, subject, value, ts) VALUES (?,?,?,?,?)", (m, "fact", "lw", m, now))
    else:
        raise SystemExit("unknown table " + table)
    return m


def do_update(c, table, keycol, valcol, key, value):
    extra = ", geaendert = %r" % time.time() if table == "star_konfig" else ""
    cur = c.execute("UPDATE %s SET %s = ?%s WHERE %s = ?" % (table, valcol, extra, keycol), (value, key))
    return cur.rowcount


def run(a):
    _sandbox_only(a.db)
    prof = PROFILES[a.profile]
    runid = "%x" % int(time.time())
    host = sqlite3.connect(a.db, timeout=30, isolation_level=None)
    host.execute("PRAGMA busy_timeout=30000")
    host.execute("PRAGMA journal_mode=WAL")                              # the real host DB is a WAL database; the sandbox copy is switched to the same mode
    log = open(a.log, "a")
    seq = 0
    vm = None
    redirected = False
    stragg, stragg_until = None, 0.0
    if a.straggler:                                                     # a second handle that stays open on the old file (like a daemon the redirect did not reach)
        stragg = sqlite3.connect(a.db, timeout=30, isolation_level=None)
        stragg.execute("PRAGMA busy_timeout=30000")
    pool = {}
    for (t, kc, vc) in prof["upd"]:
        pool[t] = [r[0] for r in host.execute("SELECT %s FROM %s ORDER BY random() LIMIT 25" % (kc, t))]
    pt, pk, pv = prof["pre_del"]
    del_ids = [r[0] for r in host.execute("SELECT %s FROM %s ORDER BY %s LIMIT 60" % (pk, pt, pk))]
    rnd = random.Random(7)
    konflikt_done = False
    t_end_check = 0

    def emit(**kw):
        nonlocal seq
        seq += 1
        kw.update(seq=seq, t=round(time.time(), 3), run=runid)
        log.write(json.dumps(kw) + "\n")
        log.flush()

    if a.konflikt_key:
        kt, kk, kv = prof["konflikt"]
    while not os.path.exists(a.stop_file):
        if not redirected and a.redirect_file and os.path.exists(a.redirect_file):
            import mgd_dbclient as C
            if a.token_file:
                os.environ["MGD_DB_BRIDGE_TOKEN_FILE"] = a.token_file
            vm = C.Connection(None, url=a.url, timeout=30)
            redirected = True
            emit(op="redirect")
            stragg_until = time.time() + a.straggler
            if a.konflikt_key and not konflikt_done:
                konflikt_done = True
                hv, vv = "HOST-" + runid, "VM-" + runid
                n = do_update(host, kt, kk, kv, a.konflikt_key, hv)
                emit(op="update", side="host", table=kt, key=a.konflikt_key, value=hv, rows=n, konflikt=True)
                n = do_update(vm, kt, kk, kv, a.konflikt_key, vv)
                vm.commit()
                emit(op="update", side="vm", table=kt, key=a.konflikt_key, value=vv, rows=n, konflikt=True)
        side = "vm" if redirected else "host"
        con = vm if redirected else host
        r = rnd.random()
        try:
            if r < 0.70:
                t = rnd.choice(prof["ins"])[0]
                m = do_insert(con, t, seq + 1, runid)
                if redirected:
                    con.commit()
                emit(op="insert", side=side, table=t, marker=m, col=dict(prof["ins"])[t])
            elif r < 0.93:
                t, kc, vc = rnd.choice(prof["upd"])
                key = rnd.choice(pool[t])
                if a.konflikt_key and t == kt and key == a.konflikt_key:
                    continue                                                         # the conflict key is written by the injector only
                v = "LWU%s-%d" % (runid, seq + 1)
                n = do_update(con, t, kc, vc, key, v)
                if redirected:
                    con.commit()
                emit(op="update", side=side, table=t, key=key, value=v, rows=n)
            elif del_ids and not redirected and r < 0.96:
                i = del_ids.pop(0)
                con.execute("DELETE FROM %s WHERE %s = ?" % (pt, pk), (i,))
                emit(op="delete", side=side, table=pt, key=i)
            elif del_ids and redirected and r < 0.96:
                i = del_ids.pop(0)
                con.execute("DELETE FROM %s WHERE %s = ?" % (pt, pk), (i,))
                con.commit()
                emit(op="delete", side=side, table=pt, key=i)
        except sqlite3.OperationalError as e:
            emit(op="error", side=side, msg=str(e)[:80])
        if stragg is not None and redirected:
            if time.time() < stragg_until:
                t = rnd.choice(prof["ins"])[0]
                m = do_insert(stragg, t, seq + 1, runid + "s")
                emit(op="insert", side="host-straggler", table=t, marker=m, col=dict(prof["ins"])[t])
            else:
                stragg.close()
                stragg = None
        time.sleep(1.0 / max(1, a.rate))
    emit(op="stop")
    log.close()
    return 0


def pruefen(a):
    db = sqlite3.connect("file:%s?mode=ro" % a.db, uri=True)
    ops = [json.loads(x) for x in open(a.log) if x.strip()]
    errors = [o for o in ops if o["op"] == "error"]
    ins = [o for o in ops if o["op"] == "insert"]
    deleted = {(o["table"], o["key"]) for o in ops if o["op"] == "delete"}
    prof = PROFILES[a.profile]
    pt, pk, _ = prof["pre_del"]
    lost, found = [], 0
    for o in ins:
        n = db.execute("SELECT count(*) FROM %s WHERE %s = ?" % (o["table"], o["col"]), (o["marker"],)).fetchone()[0]
        if n == 1:
            found += 1
        else:
            lost.append((o["table"], o["marker"], n))
    last = {}
    for o in ops:
        if o["op"] == "update" and not o.get("konflikt") and o.get("rows"):
            last[(o["table"], o["key"])] = o
    upd_lost = []
    cols = {t: (kc, vc) for (t, kc, vc) in prof["upd"]}
    for (t, k), o in last.items():
        kc, vc = cols[t]
        v = db.execute("SELECT %s FROM %s WHERE %s = ?" % (vc, t, kc), (k,)).fetchone()
        if not v or v[0] != o["value"]:
            upd_lost.append((t, k, o["value"], v))
    del_lost = [(t, k) for (t, k) in deleted if db.execute("SELECT count(*) FROM %s WHERE %s = ?" % (t, pk), (k,)).fetchone()[0]]
    konf = [o for o in ops if o.get("konflikt")]
    konf_ok = True
    konf_info = "kein Konfliktfall"
    if konf:
        host_v = [o["value"] for o in konf if o["side"] == "host"][0]
        vm_v = [o["value"] for o in konf if o["side"] == "vm"][0]
        t, k = konf[0]["table"], konf[0]["key"]
        kc, vc = cols[t]
        cur = db.execute("SELECT %s FROM %s WHERE %s = ?" % (vc, t, kc), (k,)).fetchone()
        rows = []
        try:
            rows = db.execute("SELECT theirs_json, ours_json, note FROM mgd_delta_conflict WHERE tbl = ? AND op = 'update'", (t,)).fetchall()
        except sqlite3.OperationalError:
            pass
        both = [r for r in rows if host_v in (r[0] or "") and vm_v in (r[1] or "")]
        konf_ok = bool(cur) and cur[0] == vm_v and bool(both)
        konf_info = "Konflikt %s.%s: Endwert %s (erwartet VM-Wert), Audit-Zeile mit beiden Staenden: %s" % (t, k, cur[0] if cur else None, "ja" if both else "NEIN")
    sides = {}
    for o in ins:
        sides[o["side"]] = sides.get(o["side"], 0) + 1
    print("Protokoll: %d Operationen, Einfuegungen %d (%s), Updates (letzte je Schluessel) %d, Loeschungen %d, Schreibfehler %d" %
          (len(ops), len(ins), ", ".join("%s %d" % kv for kv in sorted(sides.items())), len(last), len(deleted), len(errors)))
    print("Ergebnis-DB: Einfuegungen gefunden %d von %d, verlorene Zeilen %d, falsche Update-Endwerte %d, nicht geloeschte Zeilen %d" % (found, len(ins), len(lost), len(upd_lost), len(del_lost)))
    print(konf_info)
    for x in (lost[:5] + upd_lost[:5] + del_lost[:5]):
        print("  VERLUST:", x)
    ok = not lost and not upd_lost and not del_lost and konf_ok and not errors
    print("PRUEFUNG_OK" if ok else "PRUEFUNG_FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--db", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--stop-file", required=True)
    p.add_argument("--redirect-file")
    p.add_argument("--url")
    p.add_argument("--token-file")
    p.add_argument("--profile", default="echt", choices=PROFILES)
    p.add_argument("--rate", type=int, default=20)
    p.add_argument("--straggler", type=float, default=0.0)
    p.add_argument("--konflikt-key")
    p = sub.add_parser("pruefen")
    p.add_argument("--log", required=True)
    p.add_argument("--db", required=True)
    p.add_argument("--profile", default="echt", choices=PROFILES)
    a = ap.parse_args(argv)
    return run(a) if a.cmd == "run" else pruefen(a)


if __name__ == "__main__":
    sys.exit(main())
