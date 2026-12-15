#!/usr/bin/env python3
"""mgd_db_migrate: move the host unified.db into the Machine God brain disk (hard move, owner order 2026-12-09).

Never touches the source: it reads through the sqlite3 backup API (consistent snapshot, WAL rows included), never a raw copy.
Every step works on files in a work dir and writes the result to a NEW path; live paths are refused.

  scan      --source DB                      count secret-like cells per table/column/pattern (never prints a value)
  snapshot  --source DB --out SNAP.db        consistent snapshot (backup API) + integrity + sha256
  migrate   --source DB --out OUT.db [--work DIR] [--carry GUEST.db] [--private keep|drop] [--immutable]
                                             snapshot -> carry guest-only rows -> secret filter (name + short hash) -> rt_* schema + FTS rebuild
                                             -> VACUUM INTO OUT.db (no free pages, so no secret bytes survive) -> per-table row counts + digests
                                             -> OUT.db.manifest.json; last line MIGRATE_OK or MIGRATE_FAILED
  verify    --source SNAP.db --target OUT.db recompute the expected digests from the source and compare (tamper check)
  fit       --db OUT.db --image brain.img    size the brain image, print the (not executed) resize steps
  image     --db OUT.db --out NEW.img --size 6G   build a NEW ext4 brain image (fakeroot mke2fs -d), never overwrites
  dump      --image IMG --inner /agentzero/unified.db --out FILE   read a file out of an image with debugfs (VM must be off)

Digest of a table = sum over rows of blake2b(repr(row)) mod 2^64 (order independent, works for WITHOUT ROWID and blobs).
The source side applies the same secret filter in flight, so "expected == actual" proves the target is exactly the filtered source."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RT_SCHEMA_PATH = os.path.join(ROOT, "guest", "opt", "mgd", "rt_schema.sql")
MASK = (1 << 64) - 1
# same family as sync/mgd_brain.py PRIVATE: only used with --private drop
PRIVATE = re.compile(r"^(kb_zugang|kb_konto|vault_|bank_|free_token|p2p_|phone_|f2_chatgpt_organ|star_telegram|raum_nachricht)")
SHADOW_SUFFIX = ("_data", "_idx", "_content", "_docsize", "_config")
ALWAYS_REBUILT = ("rt_fts",)

# live paths that must never be a target of this tool
PROTECTED = [os.path.expanduser("~/.local/share/agentzero/unified.db"), "/var/lib/entityos/data/unified.db", "/var/lib/entityos/unified.db",
             os.path.expanduser("~/mgd/brain.img")]

# ---------------------------------------------------------------- secret filter
_KV_VALUE = r"(?=[A-Za-z0-9_\-+/=.]*\d)(?=[A-Za-z0-9_\-+/=.]*[A-Za-z])[A-Za-z0-9_\-+/=.]{12,}"
PATTERNS = [  # (name, compiled, group holding the secret part or 0)
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), 0),
    ("sk_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"), 0),
    ("gsk_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}"), 0),
    ("nvapi_key", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}"), 0),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"), 0),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), 0),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"), 0),
    ("aws_key_id", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), 0),
    ("telegram_bot_token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b"), 0),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), 0),
    ("bearer", re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._\-]{20,})"), 1),
    ("cookie_value", re.compile(r"(?i)\b(?:set-cookie|cookie)\s*[:=]\s*([^\s;]{3,}=[^\s;]{16,})"), 1),
    ("kv_secret", re.compile(r"(?i)\b(?:api[_\-]?key|apikey|token|password|passwd|secret|authorization)[\"']?\s*[:=]\s*[\"']?(" + _KV_VALUE + ")"), 1),
]
# cheap prefilter: a cell runs the full patterns only when it contains one of these (case-insensitive)
_PRE = re.compile(r"sk-|gsk_|nvapi-|gh[pousr]_|github_pat_|AIza|xox[abprs]-|AKIA|eyJ|bearer|token|password|passwd|secret|api.?key|authorization|cookie|PRIVATE KEY|\d{8,10}:[A-Za-z0-9_\-]{35}", re.I)


def short_hash(s):
    return hashlib.sha256(s.encode("utf-8", "surrogatepass")).hexdigest()[:8]


def redact_text(text, counts=None):
    """Return text with every secret-like span replaced by [REDACTED:<sha256[:8]>]; the key name before = / : stays."""
    if not isinstance(text, str) or not _PRE.search(text):
        return text
    for name, rx, grp in PATTERNS:
        if not rx.search(text):
            continue

        def sub(m, grp=grp, name=name):
            if counts is not None:
                counts[name] = counts.get(name, 0) + 1
            if grp == 0:
                return "[REDACTED:%s]" % short_hash(m.group(0))
            s, e = m.span(grp)
            a = m.start()
            return m.group(0)[:s - a] + "[REDACTED:%s]" % short_hash(m.group(grp)) + m.group(0)[e - a:]
        text = rx.sub(sub, text)
    return text


def redact_row(row, counts=None):
    out = None
    for i, v in enumerate(row):
        if isinstance(v, str):
            n = redact_text(v, counts)
            if n is not v and n != v:
                if out is None:
                    out = list(row)
                out[i] = n
    return tuple(out) if out is not None else row


# ---------------------------------------------------------------- helpers
def _log(msg):
    print("[mgd_db_migrate] " + msg, file=sys.stderr, flush=True)


def _real(p):
    return os.path.realpath(os.path.expanduser(p))


def _refuse_if_live(path, source=None):
    r = _real(path)
    if source is not None and r == _real(source):
        raise ValueError("target is the source: " + path)
    for p in PROTECTED:
        if r == _real(p):
            raise ValueError("refusing live path: " + path)
        if r.startswith(os.path.dirname(_real(p)) + os.sep) and os.path.basename(r) in (os.path.basename(p), os.path.basename(p) + "-wal", os.path.basename(p) + "-shm"):
            raise ValueError("refusing live path: " + path)


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def _open_ro(path, immutable=False):
    return sqlite3.connect("file:%s?mode=ro%s" % (path, "&immutable=1" if immutable else ""), uri=True)


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                return h.hexdigest()
            h.update(b)


def _rm_db(path):
    for suf in ("", "-wal", "-shm", "-journal"):
        try:
            os.remove(path + suf)
        except FileNotFoundError:
            pass


def schema_info(conn):
    """tables: name -> dict(sql, virtual, rowid(bool), cols(list, no generated), pk(list)); plus vt shadow map."""
    rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'").fetchall()
    virtual = {n: s for n, s in rows if s and s.upper().startswith("CREATE VIRTUAL")}
    shadow = {}
    for n, _ in rows:
        for v in virtual:
            if n.startswith(v) and n[len(v):] in SHADOW_SUFFIX:
                shadow[n] = v
    tabs = {}
    for n, s in rows:
        if n in virtual:
            continue
        info = conn.execute("PRAGMA table_info(%s)" % _qi(n)).fetchall()
        tabs[n] = dict(sql=s or "", rowid=not re.search(r"WITHOUT\s+ROWID", s or "", re.I), cols=[r[1] for r in info],
                       pk=[r[1] for r in sorted(info, key=lambda r: r[5]) if r[5] > 0])
    return tabs, virtual, shadow


def _vt_content(sql):
    m = re.search(r"content\s*=\s*'([^']*)'", sql or "", re.I)
    return None if not m else m.group(1)          # None = own content, '' = contentless, else external table


def digest_table(conn, name, cols, filtered=True, counts=None):
    cur = conn.execute("SELECT %s FROM %s" % (", ".join(_qi(c) for c in cols), _qi(name)))
    n = acc = 0
    for row in cur:
        if filtered:
            row = redact_row(row, counts)
        acc = (acc + int.from_bytes(hashlib.blake2b(repr(row).encode("utf-8", "surrogatepass"), digest_size=8).digest(), "big")) & MASK
        n += 1
    return n, "%016x" % acc


# ---------------------------------------------------------------- snapshot
def snapshot(src, dst, immutable=False):
    """Consistent snapshot through sqlite3.Connection.backup in ONE read transaction (WAL rows included). Never a file copy."""
    _refuse_if_live(dst, src)
    os.makedirs(os.path.dirname(_real(dst)), exist_ok=True)
    _rm_db(dst)
    s = _open_ro(src, immutable)
    d = sqlite3.connect(dst)
    try:
        s.backup(d, pages=-1)
        d.commit()
        d.execute("PRAGMA journal_mode=DELETE")
        integ = d.execute("PRAGMA integrity_check").fetchone()[0]
        ntab = d.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    finally:
        d.close()
        s.close()
    _rm_db(dst + "-wal") if os.path.exists(dst + "-wal") and os.path.getsize(dst + "-wal") == 0 else None
    return dict(path=dst, bytes=os.path.getsize(dst), sha256=sha256_file(dst), integrity=integ, tables=ntab)


# ---------------------------------------------------------------- scan
def scan(src, immutable=False, tables_only=None):
    conn = _open_ro(src, immutable)
    tabs, virtual, shadow = schema_info(conn)
    res = {}
    for n, t in tabs.items():
        if n in shadow and not n.endswith("_content"):
            continue
        counts = {}
        cells = rows = 0
        for row in conn.execute("SELECT %s FROM %s" % (", ".join(_qi(c) for c in t["cols"]), _qi(n))):
            for v in row:
                if isinstance(v, str) and _PRE.search(v):
                    k = {}
                    if redact_text(v, k) != v:
                        cells += 1
                        for a, b in k.items():
                            counts[a] = counts.get(a, 0) + b
            rows += 1
        res[n] = dict(rows=rows, cells=cells, patterns=counts)
    conn.close()
    return res


# ---------------------------------------------------------------- transform steps
def _suspend_triggers(conn, table):
    saved = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name NOT LIKE 'rt\\_%' ESCAPE '\\'", (table,)).fetchall()
    for n, _ in saved:
        conn.execute("DROP TRIGGER %s" % _qi(n))
    return saved


def _restore_triggers(conn, saved):
    for _, sql in saved:
        conn.execute(sql)


def _meta_compat(conn):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(meta)")]
    if not cols:
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        cols = ["key", "value"]
    hidden = {r[1] for r in conn.execute("PRAGMA table_xinfo(meta)")}
    if "key" in cols and "value" in cols:        # host shape; rl2 reads (k, v)
        if "k" not in hidden:
            conn.execute('ALTER TABLE meta ADD COLUMN k TEXT GENERATED ALWAYS AS ("key") VIRTUAL')
        if "v" not in hidden:
            conn.execute('ALTER TABLE meta ADD COLUMN v TEXT GENERATED ALWAYS AS ("value") VIRTUAL')
        return ("key", "value")
    if "k" in cols and "v" in cols:              # stick shape; host tools read (key, value)
        if "key" not in hidden:
            conn.execute('ALTER TABLE meta ADD COLUMN "key" TEXT GENERATED ALWAYS AS (k) VIRTUAL')
        if "value" not in hidden:
            conn.execute('ALTER TABLE meta ADD COLUMN "value" TEXT GENERATED ALWAYS AS (v) VIRTUAL')
        return ("k", "v")
    raise RuntimeError("meta has an unknown shape: %s" % cols)


def _apply_rt_schema(conn):
    conn.executescript(open(RT_SCHEMA_PATH).read())


def _rebuild_rt_fts(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='durable_memory'").fetchone():
        return 0
    # drop + recreate from the schema file: DELETE FROM would leave delete-markers and old segments in the FTS5 index (+10 % size on a re-run)
    conn.execute("DROP TABLE IF EXISTS rt_vocab")
    conn.execute("DROP TABLE IF EXISTS rt_fts")
    _apply_rt_schema(conn)
    conn.execute("INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) SELECT d.rowid, d.subject, d.value, d.kind, "
                 "COALESCE((SELECT text FROM rt_exp WHERE memory_id = d.memory_id), ''), d.memory_id FROM durable_memory d")
    return conn.execute("SELECT count(*) FROM rt_fts").fetchone()[0]


def _natural_key(conn, schema, table):
    """(key columns, pk columns, pk_is_rowid_alias). Natural key = first UNIQUE index, else the primary key."""
    info = conn.execute("PRAGMA %s.table_info(%s)" % (schema, _qi(table))).fetchall()
    pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5] > 0]
    alias = len(pk) == 1 and [r[2].upper() for r in info if r[1] == pk[0]] == ["INTEGER"]
    for idx in conn.execute("PRAGMA %s.index_list(%s)" % (schema, _qi(table))).fetchall():
        if idx[2] and idx[3] == "u":
            cols = [r[2] for r in conn.execute("PRAGMA %s.index_info(%s)" % (schema, _qi(idx[1]))).fetchall()]
            if cols and not (alias and cols == pk):
                return cols, pk, alias
    return pk, pk, alias


def _keep_conflicts(conn, table, cols, ins_cols, key, cond, same, added):
    """Guest rows that lose against a host row with the same natural key are not thrown away: they go (secret-filtered, as JSON) into
    mgd_carry_conflict for a human to look at. Nothing the guest learned disappears silently."""
    conn.execute("CREATE TABLE IF NOT EXISTS mgd_carry_conflict (tbl TEXT NOT NULL, key_json TEXT NOT NULL, guest_json TEXT NOT NULL, PRIMARY KEY (tbl, key_json))")
    sel = "SELECT %s FROM g.%s AS g2 JOIN main.%s AS m ON %s WHERE NOT (%s)" % (", ".join("g2." + _qi(c) for c in cols), _qi(table), _qi(table), cond, same)
    a = added.setdefault("mgd_carry_conflict", [0, 0, ["tbl", "key_json", "guest_json"]])
    for row in conn.execute(sel).fetchall():
        row = redact_row(row)
        d = dict(zip(cols, [(v if not isinstance(v, bytes) else "blob:%d" % len(v)) for v in row]))
        kj = json.dumps([d.get(k) for k in key], ensure_ascii=False, default=str)
        gj = json.dumps(d, ensure_ascii=False, default=str, sort_keys=True)
        cur = conn.execute("INSERT OR IGNORE INTO mgd_carry_conflict VALUES (?,?,?)", (table, kj, gj))
        if cur.rowcount:
            a[0] += 1
            a[1] = (a[1] + int.from_bytes(hashlib.blake2b(repr((table, kj, gj)).encode("utf-8", "surrogatepass"), digest_size=8).digest(), "big")) & MASK


def _carry(conn, guest_path, added):
    """INSERT guest-only rows. A row is 'already there' when its natural key (UNIQUE columns, else primary key) exists in the host data: the host
    row wins and the clash is counted (and counted again when the content differs). An INTEGER id that only identifies the row (artikel_suchtext.id)
    is NOT used as the key; such a row gets a fresh id. A table without any key uses the whole row as the key (identical rows are not doubled); only a table with no
    common columns is reported as skipped."""
    out = dict(rows={}, skipped={}, conflicts={}, conflicts_differing={}, remapped={})
    if not os.path.isfile(guest_path):
        raise FileNotFoundError("carry source missing (ATTACH would silently create an empty DB): " + guest_path)
    conn.execute("ATTACH DATABASE ? AS g", (guest_path,))
    try:
        qc = conn.execute("PRAGMA g.quick_check").fetchone()[0]
        if qc != "ok":
            raise RuntimeError("carry source is not a consistent database (dumped while the VM was running?): " + qc[:80])
        gtabs = {r[0]: r[1] for r in conn.execute("SELECT name, sql FROM g.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")}
        gvirt = {n for n, s in gtabs.items() if (s or "").upper().startswith("CREATE VIRTUAL")}
        gshadow = {n for n in gtabs for v in gvirt if n.startswith(v) and n[len(v):] in SHADOW_SUFFIX}
        for n, sql in gtabs.items():
            if n in gvirt or n in gshadow or n.startswith("rt_fts") or n == "meta":
                continue
            if not conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", (n,)).fetchone():
                conn.execute(sql)                                      # a table only the guest has
            mcols = [r[1] for r in conn.execute("PRAGMA main.table_info(%s)" % _qi(n))]
            gcols = [r[1] for r in conn.execute("PRAGMA g.table_info(%s)" % _qi(n))]
            cols = [c for c in mcols if c in gcols]
            key, pk, alias = _natural_key(conn, "main", n)
            total = conn.execute("SELECT count(*) FROM g.%s" % _qi(n)).fetchone()[0]
            if not key and cols and not any(r[2] for r in conn.execute("PRAGMA main.index_list(%s)" % _qi(n))):
                key, pk, alias = list(cols), [], False                    # keyless table (time series such as f3_strain_state): a guest row is "already there" only when ALL columns are identical
            if not key or any(k not in cols for k in key):
                if total:
                    out["skipped"][n] = "no usable key"
                continue
            remap = alias and key != pk                                   # the id is only an id: leave it out, the host assigns a fresh one
            ins_cols = [c for c in cols if not (remap and c == pk[0])]
            cond = " AND ".join("m.%s IS g2.%s" % (_qi(k), _qi(k)) for k in key)
            sel = "SELECT %s FROM g.%s AS g2 WHERE NOT EXISTS (SELECT 1 FROM main.%s AS m WHERE %s)" % (", ".join("g2." + _qi(c) for c in ins_cols), _qi(n), _qi(n), cond)
            new = conn.execute(sel).fetchall()
            if total - len(new):
                out["conflicts"][n] = total - len(new)
                same = " AND ".join("m.%s IS g2.%s" % (_qi(c), _qi(c)) for c in ins_cols)
                diff = conn.execute("SELECT count(*) FROM g.%s AS g2 JOIN main.%s AS m ON %s WHERE NOT (%s)" % (_qi(n), _qi(n), cond, same)).fetchone()[0]
                if diff:
                    out["conflicts_differing"][n] = diff
                    _keep_conflicts(conn, n, cols, ins_cols, key, cond, same, added)
            if new:
                conn.executemany("INSERT INTO main.%s (%s) VALUES (%s)" % (_qi(n), ", ".join(_qi(c) for c in ins_cols), ",".join("?" * len(ins_cols))), new)
                if remap:
                    out["remapped"][n] = len(new)
                    # the new ids are not known to the digest: compare these tables on content without the id column
                a = added.setdefault(n, [0, 0, ins_cols])
                for row in new:
                    r = redact_row(row)
                    a[0] += 1
                    a[1] = (a[1] + int.from_bytes(hashlib.blake2b(repr(r).encode("utf-8", "surrogatepass"), digest_size=8).digest(), "big")) & MASK
                out["rows"][n] = len(new)
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE g")
    return out


def _redact_db(conn, tabs, shadow, skip):
    """UPDATE every secret-like text cell in place (immutable triggers suspended and restored in the same transaction)."""
    by_table, by_pattern = {}, {}
    for n, t in tabs.items():
        if n in skip or (n in shadow and not n.endswith("_content")):
            continue
        cols = t["cols"]
        keycols = ["rowid"] if t["rowid"] else t["pk"]
        if not keycols:
            continue
        sel = "SELECT %s, %s FROM %s" % (", ".join(_qi(k) if k != "rowid" else "rowid" for k in keycols), ", ".join(_qi(c) for c in cols), _qi(n))
        todo = []
        for row in conn.execute(sel):
            keys, vals = row[:len(keycols)], row[len(keycols):]
            new = redact_row(vals, by_pattern)
            if new is not vals:
                todo.append((keys, [(c, v) for c, v, o in zip(cols, new, vals) if v != o]))
        if not todo:
            continue
        saved = _suspend_triggers(conn, n)
        try:
            for keys, sets in todo:
                where = " AND ".join("%s = ?" % (_qi(k) if k != "rowid" else "rowid") for k in keycols)
                conn.execute("UPDATE %s SET %s WHERE %s" % (_qi(n), ", ".join("%s = ?" % _qi(c) for c, _ in sets), where), [v for _, v in sets] + list(keys))
        finally:
            _restore_triggers(conn, saved)
        by_table[n] = sum(len(s) for _, s in todo)
    conn.commit()
    return by_table, by_pattern


def _fts_maintenance(conn, virtual, redacted_tables):
    """Rebuild every FTS5 table that sits on a redacted table, and every external-content one whose index disagrees with its content table
    (a stale index is a source defect; the content table is the truth). Never rebuild a contentless one: that would empty it."""
    rebuilt, stale_fixed, kept_stale = [], [], []
    for vt, sql in virtual.items():
        if "fts5" not in sql.lower() or "fts5vocab" in sql.lower():
            continue
        c = _vt_content(sql)
        if c == "":
            if (vt + "_data") in redacted_tables:
                kept_stale.append(vt)
            continue
        base = vt + "_content" if c is None else c
        need = base in redacted_tables or vt in ALWAYS_REBUILT
        if not need and c:
            try:
                conn.execute("INSERT INTO %s(%s, rank) VALUES('integrity-check', 1)" % (_qi(vt), _qi(vt)))
            except sqlite3.Error:
                need = True
                stale_fixed.append(vt)
        if need:
            conn.execute("INSERT INTO %s(%s) VALUES('rebuild')" % (_qi(vt), _qi(vt)))
            rebuilt.append(vt)
    conn.commit()
    return rebuilt, stale_fixed


def _fts_integrity(conn, virtual):
    res = {}
    for vt, sql in virtual.items():
        if "fts5" not in sql.lower() or "fts5vocab" in sql.lower():
            continue
        try:
            conn.execute("INSERT INTO %s(%s) VALUES('integrity-check')" % (_qi(vt), _qi(vt)))
            if _vt_content(sql):
                conn.execute("INSERT INTO %s(%s, rank) VALUES('integrity-check', 1)" % (_qi(vt), _qi(vt)))
            res[vt] = "ok"
        except sqlite3.Error as e:
            res[vt] = "error: " + str(e)[:80]
    return res


def _drop_private(conn, tabs):
    dropped = [n for n in tabs if PRIVATE.match(n)]
    for n in dropped:
        for (vn, vs) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type IN ('view','trigger') AND sql LIKE ?", ("%" + n + "%",)).fetchall():
            conn.execute("DROP %s IF EXISTS %s" % ("VIEW" if vs.upper().startswith("CREATE VIEW") else "TRIGGER", _qi(vn)))
        conn.execute("DROP TABLE %s" % _qi(n))
    conn.commit()
    return dropped


# ---------------------------------------------------------------- compare
def _digest_plan(conn, private):
    tabs, virtual, shadow = schema_info(conn)
    return tabs, virtual, shadow


def _compare(src_conn, dst_conn, private, added, touched_vts, counts_out=None):
    stabs, svirt, sshadow = schema_info(src_conn)
    dtabs, dvirt, dshadow = schema_info(dst_conn)
    res, ok, mismatch = {}, True, []
    skip_shadow = {n for n, v in {**sshadow, **dshadow}.items() if v in touched_vts or v in ALWAYS_REBUILT}
    for n, t in stabs.items():
        if n in skip_shadow:
            res[n] = dict(status="skipped_rebuilt", rows_src=None, rows_dst=None)
            continue
        if private == "drop" and PRIVATE.match(n):
            res[n] = dict(status="dropped_private", rows_src=src_conn.execute("SELECT count(*) FROM %s" % _qi(n)).fetchone()[0], rows_dst=None)
            if n in dtabs:
                ok = False
                mismatch.append(n)
            continue
        if n in ALWAYS_REBUILT or any(n == r + s for r in ALWAYS_REBUILT for s in SHADOW_SUFFIX):
            res[n] = dict(status="skipped_rebuilt", rows_src=None, rows_dst=None)
            continue
        if n not in dtabs:
            res[n] = dict(status="missing_in_target", rows_src=None, rows_dst=None)
            ok = False
            mismatch.append(n)
            continue
        cols = t["cols"]
        extra = added.get(n)
        if extra and extra[2] and set(extra[2]) < set(cols):       # carried rows got fresh ids: compare the content columns only
            cols = [c for c in cols if c in extra[2]]
        rs, ds = digest_table(src_conn, n, cols, True)
        rd, dd = digest_table(dst_conn, n, cols, False)
        exp_rows = rs + (extra[0] if extra else 0)
        exp_dig = "%016x" % ((int(ds, 16) + (extra[1] if extra else 0)) & MASK)
        good = (rd == exp_rows and dd == exp_dig)
        res[n] = dict(status="compared", rows_src=rs, rows_dst=rd, rows_added=extra[0] if extra else 0, digest_expected=exp_dig, digest_dst=dd, match=good)
        if not good:
            ok = False
            mismatch.append(n)
    for n, t in dtabs.items():                                   # tables the tool or the guest added
        if n in res or n in dshadow and (dshadow[n] in touched_vts or dshadow[n] in ALWAYS_REBUILT):
            continue
        if n in dshadow or n in ALWAYS_REBUILT:
            continue
        rd, dd = digest_table(dst_conn, n, t["cols"], False)
        extra = added.get(n)
        good = (extra is None and rd == 0) or (extra is not None and rd == extra[0] and dd == "%016x" % extra[1])
        if n.startswith("rt_") and extra is None:
            good = True                                          # schema-only additions of the retrieval ledger start empty or learned
        res[n] = dict(status="added", rows_src=0, rows_dst=rd, digest_dst=dd, digest_expected=("%016x" % extra[1]) if extra else None, match=good)
        if not good:
            ok = False
            mismatch.append(n)
    return res, ok, mismatch


def verify(source, target, manifest=None, private=None, immutable=False):
    """Recompute the expected digests from SOURCE (filter applied in flight) and compare them with TARGET."""
    mpath = manifest or (target + ".manifest.json")
    added, touched = {}, set()
    if private is None:
        private = "keep"
    if os.path.exists(mpath):
        m = json.load(open(mpath))
        private = m.get("private", private)
        added = {k: [v["rows"], int(v["digest"], 16), v.get("cols")] for k, v in m.get("added", {}).items()}
        touched = set(m.get("rebuilt_fts", []))
    else:
        # default addition the tool always makes
        added = {}
    s, d = _open_ro(source, immutable), _open_ro(target)
    try:
        res, ok, mismatch = _compare(s, d, private, added, touched)
        integ = d.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        s.close()
        d.close()
    return dict(ok=ok and integ == "ok", integrity=integ, mismatch=mismatch, tables=res)


# ---------------------------------------------------------------- migrate
def migrate(source, out, work=None, carry=None, private="keep", immutable=False, keep_work=False):
    """All files this tool creates are 0600 (the snapshot holds everything the host DB holds), work dir 0700."""
    old = os.umask(0o077)
    w = os.path.abspath(work or os.path.abspath(out) + ".work")
    try:
        return _migrate(source, out, work, carry, private, immutable, keep_work)
    except BaseException:
        for f in ("snapshot.db", "stage.db"):                     # a failed run must not leave an unfiltered copy behind
            _rm_db(os.path.join(w, f))
        _rm_db(os.path.abspath(out) + ".tmp")
        try:
            os.rmdir(w)
        except OSError:
            pass
        raise
    finally:
        os.umask(old)


def _migrate(source, out, work, carry, private, immutable, keep_work):
    if private not in ("keep", "drop"):
        raise ValueError("private must be keep or drop")
    _refuse_if_live(out, source)
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    work = os.path.abspath(work or out + ".work")
    os.makedirs(work, mode=0o700, exist_ok=True)
    t0 = time.time()
    snap_path = os.path.join(work, "snapshot.db")
    stage = os.path.join(work, "stage.db")
    tmp_out = out + ".tmp"
    _rm_db(tmp_out)
    _log("snapshot (backup API) of %s" % source)
    sinfo = snapshot(source, snap_path, immutable)
    if sinfo["integrity"] != "ok":
        raise RuntimeError("snapshot integrity: " + sinfo["integrity"])
    # stage = second backup-API copy of the snapshot; digests of the source side are taken from the untouched snapshot
    _rm_db(stage)
    a = sqlite3.connect(snap_path)
    b = sqlite3.connect(stage)
    a.backup(b, pages=-1)
    b.commit()
    a.close()
    stab, svirt, sshadow = schema_info(b)
    added, notes = {}, []
    carried = {}
    # 1. private tables (only with --private drop)
    dropped = _drop_private(b, stab) if private == "drop" else []
    # 2. schema: retrieval ledger + meta compat
    _meta_compat(b)
    _apply_rt_schema(b)
    # 3. guest-only rows
    cinfo = _carry(b, carry, added) if carry else dict(rows={}, skipped={}, conflicts={}, conflicts_differing={}, remapped={})
    carried = cinfo["rows"]
    # 4. secret filter on everything that is left
    tabs, virtual, shadow = schema_info(b)
    skip = set()
    _log("secret filter")
    redacted_by_table, by_pattern = _redact_db(b, tabs, shadow, skip)
    # 5. FTS maintenance + rt_fts rebuild
    rebuilt, stale_fixed = _fts_maintenance(b, virtual, set(redacted_by_table))
    rt_rows = _rebuild_rt_fts(b)
    row = b.execute("SELECT 1 FROM meta WHERE \"key\" = 'rt_version'").fetchone()
    if not row:
        b.execute("INSERT INTO meta (\"key\", \"value\") VALUES ('rt_version', '1')")
        added.setdefault("meta", [0, 0, ["key", "value"]])
        added["meta"][0] += 1
        added["meta"][1] = (added["meta"][1] + int.from_bytes(hashlib.blake2b(repr(("rt_version", "1")).encode(), digest_size=8).digest(), "big")) & MASK
    b.commit()
    # 6. VACUUM INTO: a fresh file without free pages, so replaced secret bytes are gone
    _log("vacuum into %s" % tmp_out)
    b.execute("VACUUM INTO ?", (tmp_out,))
    b.close()
    d = sqlite3.connect(tmp_out)
    d.execute("PRAGMA journal_mode=WAL")
    d.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    d.close()
    # 7. verify against the untouched snapshot
    _log("verify counts and digests")
    s = _open_ro(snap_path, True)
    d = _open_ro(tmp_out)
    try:
        touched = set(rebuilt)
        res, ok, mismatch = _compare(s, d, private, added, touched)
        integ = d.execute("PRAGMA integrity_check").fetchone()[0]
        _, dvirt, _ = schema_info(d)
        fc = sqlite3.connect(tmp_out)
        try:
            fts_ok = _fts_integrity(fc, dvirt)
            fc.rollback()
        finally:
            fc.close()
        rows_total = sum(e["rows_dst"] or 0 for e in res.values())
    finally:
        s.close()
        d.close()
    for n in dropped:
        res.setdefault(n, dict(status="dropped_private", rows_src=None, rows_dst=None))
    for n in list(stab):
        if n in dropped:
            res[n] = dict(status="dropped_private", rows_src=res.get(n, {}).get("rows_src"), rows_dst=None)
    ok = ok and integ == "ok" and all(v == "ok" for k, v in fts_ok.items() if k in rebuilt)
    for n in dropped:
        if res[n]["status"] != "dropped_private":
            ok = False
    # ok must not be spoiled by the entries we marked as dropped
    if private == "drop":
        mismatch = [m for m in mismatch if m not in dropped]
        ok = integ == "ok" and not mismatch
    manifest = dict(ok=bool(ok), integrity=integ, tool="mgd_db_migrate", ts=time.time(), seconds=round(time.time() - t0, 1), private=private,
                    source=os.path.basename(source), source_sha256=sinfo["sha256"], source_bytes=sinfo["bytes"], out_bytes=os.path.getsize(tmp_out),
                    out_sha256=sha256_file(tmp_out), rows_total=rows_total, redacted_cells=sum(redacted_by_table.values()), redacted_by_table=redacted_by_table,
                    redacted_by_pattern=by_pattern, rebuilt_fts=rebuilt, fts_stale_in_source_rebuilt=stale_fixed, fts_integrity=fts_ok, rt_fts_rows=rt_rows, carried=carried, carry_skipped=cinfo["skipped"],
                    carry_conflicts=cinfo["conflicts"], carry_conflicts_differing=cinfo["conflicts_differing"], carry_remapped=cinfo["remapped"], dropped_private=dropped, mismatch=mismatch,
                    added={k: dict(rows=v[0], digest="%016x" % v[1], cols=v[2]) for k, v in added.items()}, tables=res)
    if not os.path.exists(tmp_out + "-wal") or os.path.getsize(tmp_out + "-wal") == 0:   # empty after the TRUNCATE checkpoint, all connections closed
        for suf in ("-wal", "-shm"):
            if os.path.exists(tmp_out + suf):
                os.remove(tmp_out + suf)
    if ok:
        os.replace(tmp_out, out)
        mf = out + ".manifest.json"
    else:
        rej = out + ".rejected"
        os.replace(tmp_out, rej)
        mf = rej + ".manifest.json"
    with open(mf, "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
    if not keep_work:
        for p in (snap_path, stage):
            _rm_db(p)
        try:
            os.rmdir(work)
        except OSError:
            pass
    return manifest


# ---------------------------------------------------------------- image sizing and building (offline steps, the cutover runs them)
def fit(db_bytes, image_bytes, growth_bytes_per_day=20_000_000, horizon_days=180, fs_overhead=0.07):
    """Space plan: content (+15 % rt_fts/indexes) twice (a VACUUM INTO / backup needs a full second copy), WAL headroom, growth, ext4 overhead."""
    content = int(db_bytes * 1.15)
    wal = int(db_bytes * 0.25)
    growth = int(growth_bytes_per_day * horizon_days)
    need = int((content * 2 + wal + growth) / (1 - fs_overhead))
    gib = 1 << 30
    rec = max(-(-need // gib) * gib, image_bytes if image_bytes >= need else 0)
    fits = image_bytes >= need
    steps = []
    if not fits:
        steps = [
            "# VM must be OFF (mgd down); brain.img backup first: cp --reflink=auto ~/mgd/brain.img ~/mgd/brain.img.vor-umzug",
            "truncate -s %d ~/mgd/brain.img            # sparse, costs nothing until used" % rec,
            "e2fsck -fn ~/mgd/brain.img && e2fsck -fy ~/mgd/brain.img   # resize2fs insists on a checked fs",
            "resize2fs ~/mgd/brain.img                  # grows the ext4 to the new file size",
            "e2fsck -fn ~/mgd/brain.img                 # must exit 0",
        ]
    return dict(db_bytes=db_bytes, image_bytes=image_bytes, need_bytes=need, recommended_bytes=rec, fits=fits, resize_needed=not fits, steps=steps,
                growth_bytes_per_day=growth_bytes_per_day, horizon_days=horizon_days)


def build_image(db, out_img, size_bytes, label="mgbrain", uid=1000):
    """NEW ext4 brain image with agentzero/unified.db (+ empty rl2/). Rootless: fakeroot + mke2fs -d. Never overwrites."""
    if os.path.exists(out_img):
        raise FileExistsError(out_img)
    _refuse_if_live(out_img)
    tree = tempfile.mkdtemp(prefix="brain-tree-", dir=os.path.dirname(os.path.abspath(out_img)))
    try:
        os.makedirs(os.path.join(tree, "agentzero"))
        os.makedirs(os.path.join(tree, "rl2"))
        shutil.copyfile(db, os.path.join(tree, "agentzero", "unified.db"))
        with open(out_img, "wb") as f:
            f.truncate(size_bytes)
        os.chmod(out_img, 0o600)                                   # the image holds the whole brain
        p = subprocess.run(["fakeroot", "sh", "-c", 'chown -R %d:%d "$T" && mke2fs -q -t ext4 -m 1 -L %s -d "$T" "$I"' % (uid, uid, label)],
                           env=dict(os.environ, T=tree, I=out_img), capture_output=True, text=True)
        e = subprocess.run(["e2fsck", "-fn", out_img], capture_output=True, text=True)
        ok = p.returncode == 0 and e.returncode == 0
        if not ok:
            os.remove(out_img)
        return dict(ok=ok, image=out_img, bytes=size_bytes, mke2fs=(p.stderr or p.stdout)[-200:], e2fsck_rc=e.returncode)
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def dump_from_image(img, inner, out, catastrophic=False, with_wal=False):
    """debugfs opens read-only. Only consistent when the VM that owns the image is OFF; a hot image fails the bitmap checksum, and
    catastrophic=True (-c) reads it anyway: then the result must pass quick_check before it is used (the carry step checks)."""
    if os.path.exists(out):
        raise FileExistsError(out)
    old = os.umask(0o077)
    try:
        p = subprocess.run(["debugfs"] + (["-c"] if catastrophic else []) + ["-R", "dump %s %s" % (inner, out), img], capture_output=True, text=True)
    finally:
        os.umask(old)
    if not os.path.exists(out) or os.path.getsize(out) == 0:
        raise RuntimeError("debugfs dump failed: " + (p.stderr or p.stdout)[-200:])
    if with_wal:
        # the guest DB is in WAL mode: committed rows may sit only in <db>-wal. Dump it next to the copy, let SQLite recover it, fold it in (checkpoint TRUNCATE).
        old = os.umask(0o077)
        try:
            subprocess.run(["debugfs"] + (["-c"] if catastrophic else []) + ["-R", "dump %s-wal %s-wal" % (inner, out), img], capture_output=True, text=True)
        finally:
            os.umask(old)
        if os.path.exists(out + "-wal"):
            c = sqlite3.connect(out)
            try:
                r = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if r[0] != 0:
                    raise RuntimeError("guest WAL checkpoint incomplete: %r" % (r,))
            finally:
                c.close()
            for side in ("-wal", "-shm"):
                if os.path.exists(out + side):
                    os.remove(out + side)
    return out


# ---------------------------------------------------------------- cli
def _parse_size(s):
    m = re.fullmatch(r"(\d+)([KMGT]?)", s.strip(), re.I)
    return int(m.group(1)) * {"": 1, "K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}[m.group(2).upper()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("--source", required=True)
    p.add_argument("--immutable", action="store_true")
    p = sub.add_parser("snapshot")
    p.add_argument("--source", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--immutable", action="store_true")
    p = sub.add_parser("migrate")
    p.add_argument("--source", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--work")
    p.add_argument("--carry")
    p.add_argument("--private", default="keep", choices=("keep", "drop"))
    p.add_argument("--immutable", action="store_true")
    p.add_argument("--keep-work", action="store_true")
    p = sub.add_parser("verify")
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--immutable", action="store_true")
    p = sub.add_parser("fit")
    p.add_argument("--db", required=True)
    p.add_argument("--image", required=True)
    p.add_argument("--growth-per-day", type=int, default=20_000_000)
    p = sub.add_parser("image")
    p.add_argument("--db", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--size", required=True)
    p = sub.add_parser("dump")
    p.add_argument("--catastrophic", action="store_true", help="debugfs -c: read a HOT image anyway (result may be torn)")
    p.add_argument("--with-wal", action="store_true", help="also dump <inner>-wal and fold it into the copy (guest DB is WAL mode)")
    p.add_argument("--image", required=True)
    p.add_argument("--inner", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "scan":
        r = scan(a.source, a.immutable)
        for n, e in sorted(r.items(), key=lambda kv: -kv[1]["cells"]):
            if e["cells"]:
                print("%-34s rows=%-8d secret_cells=%-6d %s" % (n, e["rows"], e["cells"], json.dumps(e["patterns"], sort_keys=True)))
        print("tables=%d tables_with_hits=%d cells=%d" % (len(r), sum(1 for e in r.values() if e["cells"]), sum(e["cells"] for e in r.values())))
        print("SCAN_DONE")
    elif a.cmd == "snapshot":
        i = snapshot(a.source, a.out, a.immutable)
        print(json.dumps(i))
        print("SNAPSHOT_OK" if i["integrity"] == "ok" else "SNAPSHOT_FAILED")
        return 0 if i["integrity"] == "ok" else 1
    elif a.cmd == "migrate":
        m = migrate(a.source, a.out, work=a.work, carry=a.carry, private=a.private, immutable=a.immutable, keep_work=a.keep_work)
        cmp_ = [e for e in m["tables"].values() if e["status"] == "compared"]
        print("tables=%d compared=%d rows_total=%d redacted_cells=%d (%s) rebuilt_fts=%s rt_fts_rows=%d out_bytes=%d seconds=%s"
              % (len(m["tables"]), len(cmp_), m["rows_total"], m["redacted_cells"], ",".join("%s:%d" % kv for kv in sorted(m["redacted_by_table"].items())),
                 m["rebuilt_fts"], m["rt_fts_rows"], m["out_bytes"], m["seconds"]))
        if m["mismatch"]:
            print("MISMATCH " + ",".join(m["mismatch"]))
        print("MIGRATE_OK" if m["ok"] else "MIGRATE_FAILED")
        return 0 if m["ok"] else 1
    elif a.cmd == "verify":
        r = verify(a.source, a.target, immutable=a.immutable)
        print("integrity=%s mismatch=%s" % (r["integrity"], ",".join(r["mismatch"]) or "-"))
        print("VERIFY_OK" if r["ok"] else "VERIFY_FAILED")
        return 0 if r["ok"] else 1
    elif a.cmd == "fit":
        f = fit(os.path.getsize(a.db), os.path.getsize(a.image), a.growth_per_day)
        print(json.dumps({k: v for k, v in f.items() if k != "steps"}))
        print("\n".join(f["steps"]) or "# image is big enough, no resize step")
    elif a.cmd == "image":
        r = build_image(a.db, a.out, _parse_size(a.size))
        print(json.dumps(r))
        print("IMAGE_OK" if r["ok"] else "IMAGE_FAILED")
        return 0 if r["ok"] else 1
    elif a.cmd == "dump":
        print(dump_from_image(a.image, a.inner, a.out, a.catastrophic, a.with_wal))
    return 0


if __name__ == "__main__":
    sys.exit(main())
