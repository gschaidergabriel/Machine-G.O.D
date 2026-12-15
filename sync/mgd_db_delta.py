#!/usr/bin/env python3
"""mgd_db_delta: carry the rows that were written to the host unified.db AFTER a snapshot over into the migrated DB, without losing any of them.

The host DB is written all the time (Claude hooks of every session, daemons, the container), so "freeze and hope nothing changes" cannot work. Instead:

  delta   = rows of snapshot NEW minus snapshot BASE, per table: inserted / updated / deleted (key = primary key, or the whole row for tables without a key)
  apply   = 3-way, idempotent, conflict-aware: an update/delete only hits a row that still equals its BASE state; a row that already equals the NEW state counts as
            "already there"; everything else is a CONFLICT that is counted, written to the target table mgd_delta_conflict (both versions) and reported - never dropped silently.
            An insert whose primary key is taken by a different row (an id counter that ran in two places) is kept: pure integer ids get a fresh id ("remapped"),
            the audit row says so.
  secret filter is applied to every delta row exactly as the migration does (mgd_db_migrate.redact_row), so the filtered target never receives a secret.
  FTS: external-content indexes are rebuilt when their content table changed; contentless indexes cannot be read back, so removed rows are deleted from them and the
            owning pipeline is told to re-index the added ones (mem_doc.fts=0, uu_fts_doc rows left out); each case is counted in the report.
  Triggers (non-rt_) are suspended around the apply: their effects are rows of the delta themselves and must not be doubled.

Targets: a local sqlite file (phase 1: delta into the new DB before the image is built; one transaction, rolled back when a limit is hit) or the VM bridge
(phase 2, after the swap: delta of the host file since the last snapshot into the VM DB; chunks are exactly-once through the bridge replay key).

  mgd_db_delta.py nachspielen --base S1 --new S2 --target N1 [--manifest N1.manifest.json] [--max-pct 5] [--max-seconds 60] [--report F] [--full-verify]
  mgd_db_delta.py nachfuehren --live HOSTDB --base S2 --work DIR --url URL --token-file F [--rounds 3] [--report F]
Last line DELTA_OK / DELTA_FAILED, or CATCHUP_OK / CATCHUP_FAILED."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_db_migrate as M  # noqa: E402

_qi = M._qi
SKIP_PREFIX = ("sqlite_", "rt_", "mgd_")
CONFLICT_DDL = ("CREATE TABLE IF NOT EXISTS mgd_delta_conflict (phase TEXT NOT NULL, ts REAL NOT NULL, tbl TEXT NOT NULL, op TEXT NOT NULL, key_json TEXT NOT NULL, "
                "base_json TEXT, theirs_json TEXT, ours_json TEXT, note TEXT, UNIQUE (phase, tbl, op, key_json, theirs_json))")
# contentless FTS: how the owning pipeline gets the added rows back (index table -> (content table, id column, flag column))
REINDEX_FLAG = {"mem_fts": ("mem_doc", "doc_id", "fts")}
LEAVE_OUT_DOC_ROWS = {"uu_fts": ("uu_fts_doc", "fts_rowid")}      # uu-sync indexes every durable_memory row that has no uu_fts_doc row
MAX_CHUNK_ROWS = 400
MAX_CHUNK_BYTES = 1_500_000          # the bridge refuses request bodies over 8 MB (JSON, blobs as base64): stay well below
EMPTY_RES = dict(inserted=0, updated=0, deleted=0, already=0, remapped=0, conflicts=0)


class DeltaError(Exception):
    pass


class SchemaChanged(DeltaError):
    pass


class TooBig(DeltaError):
    pass


def _log(msg):
    print("[mgd_db_delta] " + msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- schema helpers
def _skip(name):
    return name.startswith(SKIP_PREFIX)


class TI:
    """What the delta needs to know about one table."""
    def __init__(self, name, cols, pk, rowid, alias, uniques, kind="table"):
        self.name, self.cols, self.pk, self.rowid, self.alias, self.uniques, self.kind = name, cols, pk, rowid, alias, uniques, kind
        self.keyless = kind == "table" and not pk and rowid
        self.key = pk
        self.nonkey = [c for c in cols if c not in pk]


def table_info(conn, schema, name, sql, kind="table"):
    info = conn.execute("PRAGMA %s.table_info(%s)" % (schema, _qi(name))).fetchall()
    cols = [r[1] for r in info]
    if kind == "ownfts":
        return TI(name, ["rowid"] + cols, ["rowid"], True, False, [], kind)
    pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5] > 0]
    rowid = not re.search(r"WITHOUT\s+ROWID", sql or "", re.I)
    types = {r[1]: (r[2] or "").upper() for r in info}
    alias = rowid and len(pk) == 1 and types.get(pk[0]) == "INTEGER"
    uniques = []
    for idx in conn.execute("PRAGMA %s.index_list(%s)" % (schema, _qi(name))).fetchall():
        if idx[2] and idx[3] != "pk" and not idx[4]:
            uniques.append([r[2] for r in conn.execute("PRAGMA %s.index_info(%s)" % (schema, _qi(idx[1]))).fetchall()])
    return TI(name, cols, pk, rowid, alias, uniques)


def classify(conn, schema="main"):
    """(tables name -> TI, ext-content fts vt -> content table, contentless fts vt -> contentless_delete?, master name -> (type, tbl, sql), shadow names)."""
    master = {r[0]: (r[1], r[2], r[3]) for r in conn.execute("SELECT name, type, tbl_name, sql FROM %s.sqlite_master" % schema)}
    virtual = {n: v[2] for n, v in master.items() if v[0] == "table" and (v[2] or "").upper().startswith("CREATE VIRTUAL")}
    shadow = set()
    for n in master:
        for vt in virtual:
            if n != vt and n.startswith(vt) and n[len(vt):] in M.SHADOW_SUFFIX:
                shadow.add(n)
    tabs, ext, contentless = {}, {}, {}
    for vt, sql in virtual.items():
        if _skip(vt):
            continue
        low = sql.lower()
        if "fts5vocab" in low:
            continue
        if "fts5" not in low:
            raise SchemaChanged("virtual table %s is not FTS5: not supported" % vt)
        c = M._vt_content(sql)
        if c is None:
            tabs[vt] = table_info(conn, schema, vt, sql, "ownfts")
        elif c == "":
            contentless[vt] = "contentless_delete=1" in low.replace(" ", "")
        else:
            ext[vt] = c
    for n, v in master.items():
        if v[0] == "table" and n not in virtual and n not in shadow and not _skip(n):
            tabs[n] = table_info(conn, schema, n, v[2])
    return tabs, ext, contentless, master, shadow


def _schema_diff(m1, m2, sh1, sh2):
    """(new ordinary tables, other changes). Brand-new tables and their indexes can be carried over, nothing else."""
    new_tables, changes = [], []
    for n in sorted(set(m1) | set(m2)):
        if _skip(n) or n in sh1 or n in sh2 or n.startswith("sqlite_"):
            continue
        a, b = m1.get(n), m2.get(n)
        if a is None:
            if b[0] == "table" and not (b[2] or "").upper().startswith("CREATE VIRTUAL"):
                new_tables.append(n)
            else:
                changes.append((b[0], n, b[1], "new"))
        elif b is None:
            changes.append((a[0], n, a[1], "dropped"))
        elif (a[2] or "") != (b[2] or ""):
            changes.append((a[0], n, a[1], "changed"))
    ns = set(new_tables)
    out = [("%s %s %s" % (k, t, n)) for (t, n, tbl, k) in changes if not (k == "new" and t == "index" and tbl in ns)]
    return new_tables, out


# ---------------------------------------------------------------- the delta
class TD:
    def __init__(self, ti):
        self.ti = ti
        self.ins, self.upd, self.dele = [], [], []
        self.kl_add, self.kl_del = {}, {}          # keyless: row -> (count_before, count_after)
        self.new_sql = []                          # CREATE statements of a table that only exists in the new snapshot

    def n(self):
        return len(self.ins) + len(self.upd) + len(self.dele) + sum(b - a for a, b in self.kl_add.values()) + sum(a - b for a, b in self.kl_del.values())


class Delta:
    def __init__(self):
        self.tables = {}          # name -> TD (only tables with changes)
        self.ext_fts = {}         # vt -> content table
        self.contentless = {}     # vt -> dict(added, removed, deletable)
        self.sequence = {}        # AUTOINCREMENT counters of the new side
        self.rows_total = 0
        self.ops = 0
        self.seconds = 0.0
        self.schema_changes = []
        self.new_tables = []

    def stats(self):
        t = {n: dict(ins=len(td.ins), upd=len(td.upd), dele=len(td.dele), kl_add=sum(b - a for a, b in td.kl_add.values()), kl_del=sum(a - b for a, b in td.kl_del.values()))
             for n, td in self.tables.items()}
        return dict(tables_changed=len(t), ops=self.ops, rows_total=self.rows_total, pct=round(100.0 * self.ops / max(1, self.rows_total), 4),
                    seconds=round(self.seconds, 2), per_table=t, new_tables=self.new_tables, schema_changes=self.schema_changes,
                    contentless={k: dict(added=len(v["added"]), removed=len(v["removed"])) for k, v in self.contentless.items()})


def _cmp_cols(cols, a, b):
    return " AND ".join("%s.%s IS %s.%s" % (a, _qi(c), b, _qi(c)) for c in cols)


def _sel(cols, alias):
    return ", ".join("%s.%s" % (alias, _qi(c)) if c != "rowid" else "%s.rowid" % alias for c in cols)


def compute(base, new, max_pct=5.0, on_schema="raise"):
    """Delta BASE -> NEW (two sqlite files, read only). Raises TooBig past max_pct percent of all rows and SchemaChanged for anything but new tables."""
    t0 = time.time()
    conn = sqlite3.connect("file::memory:", uri=True)
    conn.execute("ATTACH DATABASE ? AS a", ("file:%s?mode=ro&immutable=1" % os.path.abspath(base),))
    conn.execute("ATTACH DATABASE ? AS b", ("file:%s?mode=ro&immutable=1" % os.path.abspath(new),))
    d = Delta()
    try:
        t1, ext1, cl1, m1, sh1 = classify(conn, "a")
        t2, ext2, cl2, m2, sh2 = classify(conn, "b")
        new_tables, changes = _schema_diff(m1, m2, sh1, sh2)
        d.new_tables, d.schema_changes = new_tables, changes
        if changes and on_schema == "raise":
            raise SchemaChanged("schema changed between the snapshots (not carried over): " + "; ".join(changes[:8]))
        d.ext_fts = dict(ext2)
        for n in t2:
            if n in t1 or n in new_tables:
                d.rows_total += conn.execute("SELECT count(*) FROM b.%s" % _qi(n)).fetchone()[0]
        for n, ti in t2.items():
            if n not in t1 and n not in new_tables:
                continue
            td = TD(ti)
            if n in new_tables:
                td.new_sql = [m2[n][2]] + [v[2] for k, v in m2.items() if v[0] == "index" and v[1] == n and v[2]]
                td.ins = [tuple(r) for r in conn.execute("SELECT %s FROM b.%s AS n" % (_sel(ti.cols, "n"), _qi(n)))]
            elif ti.keyless:
                _diff_keyless(conn, td)
            else:
                _diff_keyed(conn, td)
            _filter_td(td)
            if td.n() or td.new_sql:
                d.tables[n] = td
        for vt, deletable in cl2.items():
            if vt not in cl1:
                continue
            s1 = {r[0]: r[1] for r in conn.execute("SELECT id, sz FROM a.%s" % _qi(vt + "_docsize"))}
            s2 = {r[0]: r[1] for r in conn.execute("SELECT id, sz FROM b.%s" % _qi(vt + "_docsize"))}
            added = sorted(i for i, v in s2.items() if i not in s1 or s1[i] != v)
            removed = sorted(i for i in s1 if i not in s2)
            if added or removed:
                d.contentless[vt] = dict(added=added, removed=removed, deletable=deletable)
        for vt, (dt, idc) in LEAVE_OUT_DOC_ROWS.items():      # doc rows that point at index entries we cannot copy are left out: uu-sync re-indexes them
            if vt in d.contentless and dt in d.tables:
                td, ids = d.tables[dt], set(d.contentless[vt]["added"])
                ci = td.ti.cols.index(idc)
                td.ins = [r for r in td.ins if r[ci] not in ids]
                td.upd = [p for p in td.upd if p[1][ci] not in ids]
                if not td.n() and not td.new_sql:
                    del d.tables[dt]
        if conn.execute("SELECT 1 FROM b.sqlite_master WHERE name='sqlite_sequence'").fetchone():
            d.sequence = {r[0]: r[1] for r in conn.execute("SELECT name, seq FROM b.sqlite_sequence")}
    finally:
        conn.close()
    d.ops = sum(td.n() for td in d.tables.values())
    d.seconds = time.time() - t0
    if d.ops > d.rows_total * max_pct / 100.0:
        raise TooBig("delta too big: %d operations = %.2f %% of %d rows (limit %.1f %%)" % (d.ops, 100.0 * d.ops / max(1, d.rows_total), d.rows_total, max_pct))
    return d


def _diff_keyed(conn, td):
    ti = td.ti
    n = _qi(ti.name)
    kc = _cmp_cols(ti.key, "o", "n")
    cols_n, cols_o = _sel(ti.cols, "n"), _sel(ti.cols, "o")
    td.ins = [tuple(r) for r in conn.execute("SELECT %s FROM b.%s AS n WHERE NOT EXISTS (SELECT 1 FROM a.%s AS o WHERE %s)" % (cols_n, n, n, kc))]
    td.dele = [tuple(r) for r in conn.execute("SELECT %s FROM a.%s AS o WHERE NOT EXISTS (SELECT 1 FROM b.%s AS n WHERE %s)" % (cols_o, n, n, kc))]
    if ti.nonkey:
        neq = " AND ".join("o.%s IS n.%s" % (_qi(c), _qi(c)) for c in ti.nonkey)
        k = len(ti.cols)
        td.upd = [(tuple(r[:k]), tuple(r[k:])) for r in conn.execute("SELECT %s, %s FROM a.%s AS o JOIN b.%s AS n ON %s WHERE NOT (%s)" % (cols_o, cols_n, n, n, kc, neq))]


def _diff_keyless(conn, td):
    ti = td.ti
    n = _qi(ti.name)
    cl = ", ".join(_qi(c) for c in ti.cols)
    win = "SELECT %s, row_number() OVER (PARTITION BY %s ORDER BY rowid) AS k__ FROM %%s.%s" % (cl, cl, n)
    nc = len(ti.cols)
    for r in conn.execute("SELECT * FROM (%s) EXCEPT SELECT * FROM (%s)" % (win % "b", win % "a")).fetchall():
        row, k = tuple(r[:nc]), r[nc]
        a, b = td.kl_add.get(row, (k - 1, k))
        td.kl_add[row] = (min(a, k - 1), max(b, k))
    for r in conn.execute("SELECT * FROM (%s) EXCEPT SELECT * FROM (%s)" % (win % "a", win % "b")).fetchall():
        row, k = tuple(r[:nc]), r[nc]
        a, b = td.kl_del.get(row, (k, k - 1))
        td.kl_del[row] = (max(a, k), min(b, k - 1))


def _filter_td(td):
    """The migration's secret filter on every delta row. An update whose filtered rows are equal is a no-op."""
    td.ins = [M.redact_row(r) for r in td.ins]
    td.dele = [M.redact_row(r) for r in td.dele]
    td.upd = [(o, n) for o, n in ((M.redact_row(o), M.redact_row(n)) for o, n in td.upd) if o != n]
    td.kl_add = {M.redact_row(r): v for r, v in td.kl_add.items()}
    td.kl_del = {M.redact_row(r): v for r, v in td.kl_del.items()}


# ---------------------------------------------------------------- targets
class LocalTarget:
    def __init__(self, path):
        self.path = path
        self.c = sqlite3.connect(path, timeout=60, isolation_level=None)
        self.c.execute("PRAGMA busy_timeout=60000")
        self._atomic = False

    def query(self, sql, params=()):
        return [tuple(r) for r in self.c.execute(sql, tuple(params)).fetchall()]

    def begin(self):
        self.c.execute("BEGIN IMMEDIATE")
        self._atomic = True

    def commit(self):
        self.c.execute("COMMIT")
        self._atomic = False

    def rollback(self):
        if self.c.in_transaction:
            self.c.execute("ROLLBACK")
        self._atomic = False

    def tx(self, stmts, key=None):
        own = not self._atomic
        if own:
            self.c.execute("BEGIN IMMEDIATE")
        out = []
        try:
            for st in stmts:
                if "many" in st:
                    out.append(self.c.executemany(st["sql"], st["many"]).rowcount)
                else:
                    out.append(self.c.execute(st["sql"], tuple(st.get("params", ()))).rowcount)
            if own:
                self.c.execute("COMMIT")
        except BaseException:
            if own and self.c.in_transaction:
                self.c.execute("ROLLBACK")
            raise
        return out

    def close(self):
        try:
            if self.c.in_transaction:
                self.c.execute("ROLLBACK")
            self.c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self.c.close()


class BridgeTarget:
    def __init__(self, url, token_file=None, timeout=300):
        import mgd_dbclient as C
        self.C = C
        if token_file:
            os.environ["MGD_DB_BRIDGE_TOKEN_FILE"] = token_file
        self.con = C.Connection(None, url=url, timeout=timeout)

    def query(self, sql, params=()):
        return [tuple(r) for r in self.con.execute(sql, tuple(params)).fetchall()]

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def tx(self, stmts, key=None):
        enc = []
        for st in stmts:
            if "many" in st:
                enc.append(dict(sql=st["sql"], many=[self.C._params(p) for p in st["many"]]))
            else:
                enc.append(dict(sql=st["sql"], params=self.C._params(st.get("params", ()))))
        r = self.con._post("/v1/tx", dict(key=key, statements=enc))
        if r.get("duplicate"):
            return [-1] * len(stmts)                       # this chunk was applied by an earlier run: the caller reads the state back
        return [x.get("rowcount", -1) for x in r["results"]]

    def close(self):
        self.con.close()


# ---------------------------------------------------------------- statements
def _col(c):
    return _qi(c) if c != "rowid" else "rowid"


def _insert_sql(ti):
    t = _qi(ti.name)
    conds = ["NOT EXISTS (SELECT 1 FROM %s WHERE %s)" % (t, " AND ".join("%s IS ?" % _col(k) for k in ti.key))]
    for u in ti.uniques:
        conds.append("NOT EXISTS (SELECT 1 FROM %s WHERE %s)" % (t, " AND ".join("%s = ?" % _qi(c) for c in u)))
    return "INSERT INTO %s (%s) SELECT %s WHERE %s" % (t, ", ".join(_col(c) for c in ti.cols), ", ".join("?" * len(ti.cols)), " AND ".join(conds))


def _insert_params(ti, row):
    idx = {c: i for i, c in enumerate(ti.cols)}
    p = list(row) + [row[idx[k]] for k in ti.key]
    for u in ti.uniques:
        p += [row[idx[c]] for c in u]
    return tuple(p)


def _where(ti, row, cols):
    idx = {c: i for i, c in enumerate(ti.cols)}
    return " AND ".join("%s IS ?" % _col(c) for c in cols), [row[idx[c]] for c in cols]


def _update_stmt(ti, base, new):
    idx = {c: i for i, c in enumerate(ti.cols)}
    kw, kp = _where(ti, base, ti.key)
    bw, bp = _where(ti, base, ti.nonkey)
    return "UPDATE %s SET %s WHERE %s AND %s" % (_qi(ti.name), ", ".join("%s = ?" % _qi(c) for c in ti.nonkey), kw, bw), [new[idx[c]] for c in ti.nonkey] + kp + bp


def _delete_stmt(ti, base):
    kw, kp = _where(ti, base, ti.key)
    if ti.nonkey:
        bw, bp = _where(ti, base, ti.nonkey)
        return "DELETE FROM %s WHERE %s AND %s" % (_qi(ti.name), kw, bw), kp + bp
    return "DELETE FROM %s WHERE %s" % (_qi(ti.name), kw), kp


def _kl_insert(ti, row, k):
    """insert instance number k of this row unless k identical rows are already there"""
    t = _qi(ti.name)
    w = " AND ".join("%s IS ?" % _qi(c) for c in ti.cols)
    return ("INSERT INTO %s (%s) SELECT %s WHERE (SELECT count(*) FROM %s WHERE %s) < ?" % (t, ", ".join(_qi(c) for c in ti.cols), ", ".join("?" * len(ti.cols)), t, w),
            list(row) + list(row) + [k])


def _kl_delete(ti, row, k):
    """delete instance number k of this row when at least k identical rows are there"""
    t = _qi(ti.name)
    w = " AND ".join("%s IS ?" % _qi(c) for c in ti.cols)
    return ("DELETE FROM %s WHERE rowid IN (SELECT rowid FROM %s WHERE %s LIMIT 1) AND (SELECT count(*) FROM %s WHERE %s) >= ?" % (t, t, w, t, w), list(row) + list(row) + [k])


def _slices(items, weight=lambda x: len(repr(x))):
    """consecutive slices of at most MAX_CHUNK_ROWS items and about MAX_CHUNK_BYTES of payload (a single huge item travels alone)"""
    cur, size = [], 0
    for it in items:
        w = weight(it)
        if cur and (len(cur) >= MAX_CHUNK_ROWS or size + w > MAX_CHUNK_BYTES):
            yield cur
            cur, size = [], 0
        cur.append(it)
        size += w
    if cur:
        yield cur


def _jsonable(v):
    return "blob:%d" % len(v) if isinstance(v, (bytes, bytearray)) else v


def _j(row):
    return None if row is None else json.dumps([_jsonable(v) for v in row], ensure_ascii=False, default=str)


# ---------------------------------------------------------------- apply
class Applier:
    def __init__(self, target, phase, delta, max_seconds=None):
        self.t, self.phase, self.d = target, phase, delta
        self.max_seconds = max_seconds
        self.t0 = time.time()
        self.res = dict(EMPTY_RES, per_table={}, fts_rebuilt=[], fts_deleted=0, fts_reindex_marked=0, fts_reindex_missing=0)
        self.exempt = {}          # table -> keys explained by a recorded conflict / remap
        h = hashlib.sha256()
        for n in sorted(delta.tables):
            td = delta.tables[n]
            h.update(repr((n, td.ins, td.upd, td.dele, sorted(td.kl_add.items(), key=repr), sorted(td.kl_del.items(), key=repr))).encode("utf-8", "surrogatepass"))
        self.key = "delta-%s-%s" % (phase, h.hexdigest()[:20])
        self.chunk_no = 0
        self.trig = {}

    def _check_time(self):
        if self.max_seconds is not None and time.time() - self.t0 > self.max_seconds:
            raise TooBig("apply took longer than %s s" % self.max_seconds)

    def _bump(self):
        self.chunk_no += 1
        return self.chunk_no

    def _tx(self, table, stmts):
        """One transaction with the table's own triggers suspended. Returns the rowcounts of the payload statements."""
        if table not in self.trig:
            self.trig[table] = self.t.query("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name NOT LIKE 'rt\\_%' ESCAPE '\\'", (table,))
        pre = [dict(sql="DROP TRIGGER IF EXISTS %s" % _qi(n)) for n, _ in self.trig[table]]
        post = [dict(sql=s) for _, s in self.trig[table]]
        rc = self.t.tx(pre + stmts + post, key="%s-%d" % (self.key, self._bump()))
        return rc[len(pre):len(pre) + len(stmts)]

    def _keyjson(self, ti, row):
        idx = {c: i for i, c in enumerate(ti.cols)}
        return json.dumps([_jsonable(row[idx[k]]) for k in ti.key], default=str)

    def get_row(self, ti, row):
        w, p = _where(ti, row, ti.key)
        r = self.t.query("SELECT %s FROM %s WHERE %s LIMIT 1" % (", ".join(_col(c) for c in ti.cols), _qi(ti.name), w), p)
        return tuple(r[0]) if r else None

    def _note(self, ti, op, row, base, theirs, ours, note):
        kj = self._keyjson(ti, row)
        self.t.tx([dict(sql=CONFLICT_DDL),
                   dict(sql="INSERT OR IGNORE INTO mgd_delta_conflict (phase, ts, tbl, op, key_json, base_json, theirs_json, ours_json, note) VALUES (?,?,?,?,?,?,?,?,?)",
                        params=(self.phase, time.time(), ti.name, op, kj, _j(base), _j(theirs), _j(ours), note))], key="%s-n-%d" % (self.key, self._bump()))
        self.exempt.setdefault(ti.name, set()).add(kj)

    def _remap_noted(self, ti, row):
        try:
            return bool(self.t.query("SELECT 1 FROM mgd_delta_conflict WHERE phase=? AND tbl=? AND op='insert-remap' AND key_json=?", (self.phase, ti.name, self._keyjson(ti, row))))
        except Exception:                                           # the audit table does not exist yet
            return False

    def _classify(self, td, op, row, base=None):
        """The operation changed nothing in the target: why? -> 'match' (target already has the wanted state), 'remapped', 'conflict'."""
        ti = td.ti
        cur = self.get_row(ti, row)
        if op == "ins":
            if cur is not None and cur == tuple(row):
                return "match"
            if cur is not None and ti.alias:
                if self._remap_noted(ti, row):                    # an earlier run already gave this row a fresh id
                    self.exempt.setdefault(ti.name, set()).add(self._keyjson(ti, row))
                    return "match"
                idx = {c: i for i, c in enumerate(ti.cols)}
                ni = [c for c in ti.cols if c != ti.key[0]]
                clash = any(self.t.query("SELECT 1 FROM %s WHERE %s LIMIT 1" % (_qi(ti.name), " AND ".join("%s = ?" % _qi(c) for c in u)), [row[idx[c]] for c in u]) for u in ti.uniques)
                if not clash:
                    rc = self._tx(ti.name, [dict(sql="INSERT INTO %s (%s) VALUES (%s)" % (_qi(ti.name), ", ".join(_qi(c) for c in ni), ", ".join("?" * len(ni))),
                                                 params=[row[idx[c]] for c in ni])])
                    if rc[0] == 1:
                        self._note(ti, "insert-remap", row, None, row, cur, "id taken by a different row: inserted with a fresh id")
                        return "remapped"
            self._note(ti, "insert", row, None, row, cur, "a different row holds a UNIQUE value of this row" if cur is None else "key taken by a different row: new row not inserted")
            return "conflict"
        if op == "upd":
            if cur is not None and cur == tuple(row):
                return "match"
            self._note(ti, "update", row, base, row, cur, "target row missing" if cur is None else "target row changed independently: kept")
            return "conflict"
        if cur is None:
            return "match"
        self._note(ti, "delete", row, row, None, cur, "target row changed independently: kept")
        return "conflict"

    def _bucket(self, ti, kind, c):
        pt = self.res["per_table"].setdefault(ti.name, dict(EMPTY_RES))
        f = {"match": "already", "remapped": "remapped", "conflict": "conflicts"}[c]
        self.res[f] += 1
        pt[f] += 1

    def _applied(self, ti, kind, n):
        f = {"ins": "inserted", "upd": "updated", "del": "deleted"}[kind]
        self.res[f] += n
        self.res["per_table"].setdefault(ti.name, dict(EMPTY_RES))[f] += n

    def run(self):
        d = self.d
        for n in d.new_tables:
            td = d.tables.get(n)
            if td:
                self.t.tx([dict(sql=s) for s in td.new_sql], key="%s-c-%s" % (self.key, n))
        for n in sorted(d.tables):
            td = d.tables[n]
            ti = td.ti
            if ti.kind != "ownfts":
                got = {r[1] for r in self.t.query("PRAGMA table_info(%s)" % _qi(n))}
                if set(ti.cols) - got:
                    raise SchemaChanged("target table %s lacks columns %s" % (n, sorted(set(ti.cols) - got)))
            if ti.keyless:
                self._run_keyless(td)
                continue
            for part in _slices(td.dele, lambda r: 2 * len(repr(r))):
                rcs = self._tx(n, [dict(sql=s, params=p) for s, p in (_delete_stmt(ti, r) for r in part)])
                self._applied(ti, "del", sum(1 for c in rcs if c == 1))
                for r, c in zip(part, rcs):
                    if c != 1:
                        self._bucket(ti, "del", self._classify(td, "del", r))
            for part in _slices(td.upd, lambda p: 2 * len(repr(p))):
                rcs = self._tx(n, [dict(sql=s, params=p) for s, p in (_update_stmt(ti, o, nw) for o, nw in part)])
                self._applied(ti, "upd", sum(1 for c in rcs if c == 1))
                for (o, nw), c in zip(part, rcs):
                    if c != 1:
                        self._bucket(ti, "upd", self._classify(td, "upd", nw, o))
            for part in _slices(td.ins, lambda r: 2 * len(repr(r))):
                rc = self._tx(n, [dict(sql=_insert_sql(ti), many=[_insert_params(ti, r) for r in part])])[0]
                if rc == len(part):
                    self._applied(ti, "ins", rc)
                else:
                    cl = [self._classify(td, "ins", r) for r in part]
                    match = cl.count("match")
                    done = min(max(rc, 0), match)                 # rows this very statement inserted show up as "match" afterwards
                    self._applied(ti, "ins", done)
                    for c in cl:
                        if c == "match":
                            continue
                        self._bucket(ti, "ins", c)
                    for _ in range(match - done):
                        self._bucket(ti, "ins", "match")
            self._check_time()
        self._after()
        return self.res

    def _run_keyless(self, td):
        ti = td.ti
        stmts, kinds = [], []
        for row, (a, b) in td.kl_add.items():
            for k in range(a + 1, b + 1):
                s, p = _kl_insert(ti, row, k)
                stmts.append(dict(sql=s, params=p))
                kinds.append("ins")
        for row, (a, b) in td.kl_del.items():
            for k in range(a, b, -1):
                s, p = _kl_delete(ti, row, k)
                stmts.append(dict(sql=s, params=p))
                kinds.append("del")
        pos = 0
        for part in _slices(stmts, lambda st: len(repr(st["params"]))):
            rcs = self._tx(ti.name, part)
            for kd, c in zip(kinds[pos:pos + len(part)], rcs):
                if c == 1:
                    self._applied(ti, kd, 1)
                else:
                    self._bucket(ti, kd, "match")
            pos += len(part)
        self._check_time()

    def _after(self):
        d, res, t = self.d, self.res, self.t
        if d.sequence and t.query("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'"):     # AUTOINCREMENT counters never go back
            for name, seq in d.sequence.items():
                t.tx([dict(sql="UPDATE sqlite_sequence SET seq = ? WHERE name = ? AND seq < ?", params=(seq, name, seq)),
                      dict(sql="INSERT INTO sqlite_sequence (name, seq) SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = ?)", params=(name, seq, name))],
                     key="%s-s-%s" % (self.key, name))
        for vt, content in d.ext_fts.items():                                                        # external-content indexes follow their content table
            if content in d.tables and t.query("SELECT 1 FROM sqlite_master WHERE name=?", (vt,)):
                t.tx([dict(sql="INSERT INTO %s(%s) VALUES('rebuild')" % (_qi(vt), _qi(vt)))], key="%s-f-%s" % (self.key, vt))
                res["fts_rebuilt"].append(vt)
        for vt, info in d.contentless.items():                                                       # contentless: delete what is gone, mark what must be re-indexed
            if not t.query("SELECT 1 FROM sqlite_master WHERE name=?", (vt,)):
                continue
            if info["removed"] and info["deletable"]:
                t.tx([dict(sql="DELETE FROM %s WHERE rowid = ?" % _qi(vt), many=[(i,) for i in info["removed"]])], key="%s-fd-%s" % (self.key, vt))
                res["fts_deleted"] += len(info["removed"])
            elif info["removed"]:
                res["fts_reindex_missing"] += len(info["removed"])
            hint = REINDEX_FLAG.get(vt)
            if info["added"] and hint:
                tbl, idc, flag = hint
                if t.query("SELECT 1 FROM pragma_table_info(?) WHERE name = ?", (tbl, flag)):
                    rc = t.tx([dict(sql="UPDATE %s SET %s = 0 WHERE %s = ?" % (_qi(tbl), _qi(flag), _qi(idc)), many=[(i,) for i in info["added"]])], key="%s-fh-%s" % (self.key, vt))
                    res["fts_reindex_marked"] += max(rc[0], 0)
                    self.exempt.setdefault(tbl, set()).update(json.dumps([i]) for i in info["added"])      # these rows differ from the delta row on purpose (flag reset)
                else:
                    res["fts_reindex_missing"] += len(info["added"])
            elif info["added"] and vt not in LEAVE_OUT_DOC_ROWS:
                res["fts_reindex_missing"] += len(info["added"])

    def losses(self, limit=300000):
        """Read every operation back. A loss is an operation that left no trace: neither applied, nor a recorded conflict/remap, nor overtaken by a LATER write of a live
        writer (the target row equals neither the delta's row nor its old state). Returns the list of losses; self.changed_later counts the overtaken ones."""
        bad, n = [], 0
        self.changed_later = 0
        for name, td in self.d.tables.items():
            ti, ex = td.ti, self.exempt.get(name, set())
            if ti.keyless:
                for row, (a, b) in td.kl_add.items():
                    w = " AND ".join("%s IS ?" % _qi(c) for c in ti.cols)
                    if self.t.query("SELECT count(*) FROM %s WHERE %s" % (_qi(name), w), list(row))[0][0] < b:
                        bad.append((name, "ins", repr(row)[:80]))
                for row, (a, b) in td.kl_del.items():
                    w = " AND ".join("%s IS ?" % _qi(c) for c in ti.cols)
                    if self.t.query("SELECT count(*) FROM %s WHERE %s" % (_qi(name), w), list(row))[0][0] > b:
                        bad.append((name, "del", repr(row)[:80]))
                continue
            for kind, rows in (("ins", td.ins), ("upd", td.upd), ("del", td.dele)):
                for item in rows:
                    n += 1
                    if n > limit:
                        return bad
                    old, row = (item if kind == "upd" else (None, item))
                    kj = self._keyjson(ti, row)
                    if kj in ex:
                        continue
                    cur = self.get_row(ti, row)
                    if kind == "del":
                        if cur is None:
                            continue
                        if cur == tuple(row):
                            bad.append((name, kind, kj))                # still there, unchanged: the delete never happened
                        else:
                            self.changed_later += 1                     # re-created or changed by a live writer since
                    elif cur == tuple(row):
                        continue
                    elif cur is None:
                        bad.append((name, kind, kj))                    # inserted/updated row is gone: nothing but a delete could do that, and we saw none
                    elif kind == "upd" and cur == tuple(old):
                        bad.append((name, kind, kj))                    # still the old state: the update never happened
                    else:
                        self.changed_later += 1
        return bad


def apply_delta(target, delta, phase, max_seconds=None, atomic=False, check=True):
    ap = Applier(target, phase, delta, max_seconds)
    if atomic:
        target.begin()
    try:
        res = ap.run()
        res["losses"] = ap.losses() if check else []
        if atomic:
            target.commit()
    except BaseException:
        if atomic:
            target.rollback()
        raise
    res["seconds"] = round(time.time() - ap.t0, 2)
    res["changed_later"] = getattr(ap, "changed_later", 0)
    res["exempt"] = {k: len(v) for k, v in ap.exempt.items()}
    return res, ap


# ---------------------------------------------------------------- verification of the migrated DB against snapshot S2
def verify_target(new_snap, target_path, delta, manifest_path=None, full=False):
    """Row counts of EVERY table and digests of every table the delta touched (all with full=True), against S2 with the secret filter applied in flight.
    Known deviations: rows the migration carried from the guest (manifest 'added'), rt_*/mgd_* tables, FTS shadow tables; tables with recorded conflicts only get the
    count check and are listed under 'explained'."""
    added = {}
    if manifest_path and os.path.exists(manifest_path):
        added = {k: [v["rows"], int(v["digest"], 16), v.get("cols")] for k, v in json.load(open(manifest_path)).get("added", {}).items()}
    s, t = M._open_ro(new_snap, True), M._open_ro(target_path)
    out = dict(ok=True, mismatch=[], explained=[], compared=0, digested=0)
    try:
        stabs, _, sshadow = M.schema_info(s)
        dtabs, _, _ = M.schema_info(t)
        conf = {r[0]: r[1] for r in t.execute("SELECT tbl, count(*) FROM mgd_delta_conflict GROUP BY tbl")} if "mgd_delta_conflict" in dtabs else {}
        for n, ti in stabs.items():
            if n in sshadow or _skip(n):
                continue
            if n not in dtabs:
                out["mismatch"].append(n + " (missing)")
                continue
            extra = added.get(n)
            cols = ti["cols"]
            if extra and extra[2] and set(extra[2]) < set(cols):
                cols = [c for c in cols if c in extra[2]]
            out["compared"] += 1
            rs = s.execute("SELECT count(*) FROM %s" % _qi(n)).fetchone()[0]
            rd = t.execute("SELECT count(*) FROM %s" % _qi(n)).fetchone()[0]
            exp_rows = rs + (extra[0] if extra else 0)
            if rd != exp_rows:
                (out["explained"] if n in conf else out["mismatch"]).append("%s rows %d expected %d" % (n, rd, exp_rows))
                continue
            if n in conf:
                out["explained"].append("%s: %d recorded conflicts/remaps, counts equal" % (n, conf[n]))
                continue
            if n in delta.tables or full:
                out["digested"] += 1
                _, ds = M.digest_table(s, n, cols, True)
                _, dd = M.digest_table(t, n, cols, False)
                if dd != "%016x" % ((int(ds, 16) + (extra[1] if extra else 0)) & M.MASK):
                    out["mismatch"].append("%s digest" % n)
        for vt, content in delta.ext_fts.items():
            if content in delta.tables:
                fc = sqlite3.connect(target_path)
                try:
                    fc.execute("INSERT INTO %s(%s) VALUES('integrity-check')" % (_qi(vt), _qi(vt)))
                    fc.execute("INSERT INTO %s(%s, rank) VALUES('integrity-check', 1)" % (_qi(vt), _qi(vt)))
                except sqlite3.Error as e:
                    out["mismatch"].append("fts %s: %s" % (vt, str(e)[:60]))
                finally:
                    fc.close()
        out["integrity"] = t.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        s.close()
        t.close()
    out["ok"] = not out["mismatch"] and out.get("integrity") == "ok"
    return out


# ---------------------------------------------------------------- phase 1 + phase 2
def _write_report(path, obj):
    if path:
        with open(path, "w") as f:
            json.dump(obj, f, indent=1, default=str)
        os.chmod(path, 0o600)


def nachspielen(base, new, target, manifest=None, max_pct=5.0, max_seconds=60.0, report=None, full_verify=False):
    """Phase 1: delta BASE->NEW into the migrated local DB (one transaction: a limit or an error leaves the target untouched)."""
    d = compute(base, new, max_pct=max_pct)
    _log("delta: %s" % json.dumps({k: v for k, v in d.stats().items() if k != "per_table"}))
    tg = LocalTarget(target)
    try:
        res, _ = apply_delta(tg, d, "phase1", max_seconds=max_seconds, atomic=True)
    finally:
        tg.close()
    ver = verify_target(new, target, d, manifest, full=full_verify)
    out = dict(phase="phase1", delta=d.stats(), applied=res, verify=ver, ok=bool(ver["ok"] and not res["losses"]))
    _write_report(report, out)
    return out


def nachfuehren(live, base, work, url, token_file, rounds=3, report=None, max_pct=100.0, allow_open=False, pause=0.0):
    """Phase 2: host file -> VM DB over the bridge, in rounds until one finds nothing new (stragglers that still hold the old file).
    allow_open: the host file is still being written (pre-redirect round): ending without an empty round is fine."""
    old_umask = os.umask(0o077)                                # the snapshots hold the whole DB
    try:
        return _nachfuehren(live, base, work, url, token_file, rounds, report, max_pct, allow_open, pause)
    finally:
        os.umask(old_umask)


def _nachfuehren(live, base, work, url, token_file, rounds, report, max_pct, allow_open, pause):
    os.makedirs(work, mode=0o700, exist_ok=True)
    tg = BridgeTarget(url, token_file)
    total = dict(rounds=[], nachgefuehrt=0, konflikte=0, umnummeriert=0, schon_da=0, verluste=0, ok=False)
    cur_base, empty = base, False
    try:
        for i in range(1, rounds + 1):
            snap = os.path.join(work, "catchup-%d-%d.db" % (os.getpid(), i))
            M._rm_db(snap)
            info = M.snapshot(live, snap)
            if info["integrity"] != "ok":
                raise DeltaError("snapshot of the host DB is not consistent: " + info["integrity"])
            d = compute(cur_base, snap, max_pct=max_pct, on_schema="warn")
            if not d.ops and not d.contentless:
                total["rounds"].append(dict(round=i, ops=0, schema_changes=d.schema_changes))
                cur_base, empty = snap, True
                break
            res, _ = apply_delta(tg, d, "phase2-r%d" % i)
            n = res["inserted"] + res["updated"] + res["deleted"]
            total["nachgefuehrt"] += n
            total["konflikte"] += res["conflicts"]
            total["umnummeriert"] += res["remapped"]
            total["schon_da"] += res["already"]
            total["verluste"] += len(res["losses"])
            total["rounds"].append(dict(round=i, ops=d.ops, applied=n, conflicts=res["conflicts"], remapped=res["remapped"], already=res["already"], losses=len(res["losses"]),
                                        seconds=res["seconds"], schema_changes=d.schema_changes, per_table=res["per_table"],
                                        fts={k: res[k] for k in ("fts_rebuilt", "fts_deleted", "fts_reindex_marked", "fts_reindex_missing")}))
            if cur_base != base:
                M._rm_db(cur_base)
            cur_base = snap
            if pause and i < rounds:
                time.sleep(pause)                               # give a writer that is still finishing a moment, then look again
    finally:
        tg.close()
    total["final_snapshot"] = cur_base
    total["offen"] = not empty
    total["ok"] = total["verluste"] == 0 and (empty or allow_open)
    _write_report(report, total)
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("nachspielen")
    p.add_argument("--base", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--manifest")
    p.add_argument("--max-pct", type=float, default=float(os.environ.get("MGD_DELTA_MAX_PCT", "5")))
    p.add_argument("--max-seconds", type=float, default=float(os.environ.get("MGD_DELTA_MAX_SECONDS", "60")))
    p.add_argument("--report")
    p.add_argument("--full-verify", action="store_true")
    p = sub.add_parser("nachfuehren")
    p.add_argument("--live", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--work", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--token-file")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--report")
    p.add_argument("--pause", type=float, default=float(os.environ.get("MGD_DELTA_ROUND_PAUSE", "0")), help="seconds to wait after a round that found something")
    p.add_argument("--allow-open", action="store_true", help="host file is still live: no empty round required")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "nachspielen":
            r = nachspielen(a.base, a.new, a.target, a.manifest, a.max_pct, a.max_seconds, a.report, a.full_verify)
            s, x, v = r["delta"], r["applied"], r["verify"]
            print("delta: %d Operationen (%.3f %% von %d Zeilen) in %d Tabellen, berechnet in %ss" % (s["ops"], s["pct"], s["rows_total"], s["tables_changed"], s["seconds"]))
            print("angewendet: neu %d, geaendert %d, geloescht %d, schon da %d, umnummeriert %d, KONFLIKTE %d, Verluste %d, in %ss" %
                  (x["inserted"], x["updated"], x["deleted"], x["already"], x["remapped"], x["conflicts"], len(x["losses"]), x["seconds"]))
            print("FTS: neu gebaut %s, aus contentless geloescht %d, zur Neuindizierung markiert %d, Luecken %d" %
                  (x["fts_rebuilt"] or "-", x["fts_deleted"], x["fts_reindex_marked"], x["fts_reindex_missing"]))
            print("verify gegen S2: tabellen=%d digest=%d mismatch=%s erklaert=%s integrity=%s" % (v["compared"], v["digested"], v["mismatch"] or "-", v["explained"] or "-", v.get("integrity")))
            if x["conflicts"]:
                print("WARNUNG KONFLIKTE %d: beide Staende stehen in mgd_delta_conflict der neuen DB" % x["conflicts"])
            print("DELTA_OK" if r["ok"] else "DELTA_FAILED")
            return 0 if r["ok"] else 1
        r = nachfuehren(a.live, a.base, a.work, a.url, a.token_file, a.rounds, a.report, allow_open=a.allow_open, pause=a.pause)
        print("nachgefuehrt %d, schon da %d, umnummeriert %d, Konflikte %d, Verluste %d (Operationen je Runde: %s)" %
              (r["nachgefuehrt"], r["schon_da"], r["umnummeriert"], r["konflikte"], r["verluste"], ",".join(str(x.get("ops")) for x in r["rounds"])))
        if r["offen"] and not a.allow_open:
            print("WARNUNG: auch die letzte Runde fand noch neue Zeilen (ein Schreiber haelt die alte Datei offen)")
        print("FINAL_SNAPSHOT=%s" % r["final_snapshot"])
        print("CATCHUP_OK" if r["ok"] else "CATCHUP_FAILED")
        return 0 if r["ok"] else 1
    except DeltaError as e:
        print("FEHLER: %s" % e)
        print("DELTA_FAILED" if a.cmd == "nachspielen" else "CATCHUP_FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())
