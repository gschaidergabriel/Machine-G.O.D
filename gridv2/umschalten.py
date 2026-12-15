#!/usr/bin/env python3
"""gridv2/umschalten.py -- switch GRIDv2 lane shadow -> active (+ engine v2 -> v2x) with backup and rollback, on ANY sqlite file that has star_konfig(schluessel,wert).
NEVER run against the live VM DB from this agent; the supervisor does that. Default is a dry run (prints the statements).
  umschalten.py plan  DB                 show current values and what apply would do
  umschalten.py apply DB --yes [--engine v2x|v2xd]   backup old values into star_konfig rows `<key>.vor-gridv2`, then set mode=active, engine=v2x (GRIDV2b: or v2xd; also saves f3_grid_v2_state)
                                         Vorher `python3 ab_auswerten.py` -- nur bei Entscheidung ACTIVATE_CANDIDATE (siehe GRIDV2.md, GRIDV2b)
  umschalten.py rollback DB --yes        restore old values (mode, engine) and the saved state; removes the backup rows
  umschalten.py selftest                 round trip on a temp DB (apply -> rollback -> identical)"""
import os, sqlite3, sys, tempfile

KEYS = ("frank3.grid_v2.mode", "frank3.grid_v2.engine")
NEW = {"frank3.grid_v2.mode": "active", "frank3.grid_v2.engine": "v2x"}
ABSENT = "\x00absent"


def get(c, k):
    r = c.execute("select wert from star_konfig where schluessel=?", (k,)).fetchone()
    return r[0] if r else None


def plan(c):
    return [(k, get(c, k), NEW[k]) for k in KEYS]


def apply(c):
    if get(c, KEYS[0] + ".vor-gridv2") is not None:
        raise SystemExit("backup rows already exist: already switched (run rollback first)")
    for k in KEYS:
        old = get(c, k)
        c.execute("insert into star_konfig(schluessel,wert) values(?,?)", (k + ".vor-gridv2", ABSENT if old is None else old))
        c.execute("insert or replace into star_konfig(schluessel,wert) values(?,?)", (k, NEW[k]))
    if c.execute("select 1 from sqlite_master where name='f3_grid_v2_state'").fetchone():
        c.execute("create table if not exists f3_grid_v2_state_vor_gridv2 as select * from f3_grid_v2_state")
    c.commit()


def rollback(c):
    for k in KEYS:
        old = get(c, k + ".vor-gridv2")
        if old is None:
            raise SystemExit("no backup for " + k)
        if old == ABSENT:
            c.execute("delete from star_konfig where schluessel=?", (k,))
        else:
            c.execute("insert or replace into star_konfig(schluessel,wert) values(?,?)", (k, old))
        c.execute("delete from star_konfig where schluessel=?", (k + ".vor-gridv2",))
    if c.execute("select 1 from sqlite_master where name='f3_grid_v2_state_vor_gridv2'").fetchone():
        c.execute("delete from f3_grid_v2_state")
        c.execute("insert into f3_grid_v2_state select * from f3_grid_v2_state_vor_gridv2")
        c.execute("drop table f3_grid_v2_state_vor_gridv2")
    c.commit()


def snapshot(c):
    d = {k: get(c, k) for k in KEYS}
    if c.execute("select 1 from sqlite_master where name='f3_grid_v2_state'").fetchone():
        d["state"] = c.execute("select singleton,j,updated from f3_grid_v2_state").fetchall()
    return d


def selftest():
    p = os.path.join(tempfile.mkdtemp(prefix="gv2sw-"), "t.db")
    c = sqlite3.connect(p)
    c.execute("create table star_konfig(schluessel text primary key, wert text)")
    c.execute("create table f3_grid_v2_state(singleton integer primary key, j text, updated real)")
    c.execute("insert into star_konfig values('frank3.grid_v2.mode','shadow')")
    c.execute("insert into f3_grid_v2_state values(1,'{\"init\":true}',1.0)")
    c.commit()
    before = snapshot(c)
    apply(c)
    mid = snapshot(c)
    assert mid["frank3.grid_v2.mode"] == "active" and mid["frank3.grid_v2.engine"] == "v2x", mid
    c.execute("update f3_grid_v2_state set j='{\"init\":false,\"x\":1}'"); c.commit()  # state changed while active
    rollback(c)
    after = snapshot(c)
    assert after == before, (before, after)
    assert c.execute("select count(*) from star_konfig where schluessel like '%vor-gridv2'").fetchone()[0] == 0
    print("selftest PASS: apply -> rollback restores mode=%r, engine=%r (absent), state row identical" % (after[KEYS[0]], after[KEYS[1]]))


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--engine" in a:
        eng = a[a.index("--engine") + 1]
        if eng not in ("v2x", "v2xd"):
            raise SystemExit("--engine must be v2x or v2xd")
        NEW["frank3.grid_v2.engine"] = eng
    if not a or a[0] == "selftest":
        selftest()
    else:
        c = sqlite3.connect(a[1])
        if a[0] == "plan":
            for k, old, new in plan(c):
                print("%-26s %r -> %r" % (k, old, new))
        elif a[0] == "apply" and "--yes" in a:
            apply(c); print("applied")
        elif a[0] == "rollback" and "--yes" in a:
            rollback(c); print("rolled back")
        else:
            print("dry run only; add --yes"); print(__doc__)
