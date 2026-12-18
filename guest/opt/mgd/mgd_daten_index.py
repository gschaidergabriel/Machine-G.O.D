#!/usr/bin/env python3
"""mgd_daten_index: incremental SQLite-FTS5 index of Andreas' files (stdlib only).

Index(db_path, roots).update(budget_s) / .search(q, n) / .read(path, max_chars) / .status()
CLI: update [--budget S] | suche WORDS... [--json] [-n N] | lies PATH [--max N] | status [--json]
Env: MGD_DATEN_DB (default ~/.local/share/mgd-daten/index.db), MGD_DATEN_ROOTS (os.pathsep list, default ~/ANDREAS_PC).

Secrets (.env, keys, passwords, tokens, ...) are never indexed, not even by name, and never readable via read().
Symlinks are not followed. Text is capped at 200 KB per file. A pass resumes from a cursor, so a budgeted
update can be repeated until the whole tree has been seen.
"""
import fnmatch
import html
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import zipfile

TEXT_CAP = 200 * 1024
MAX_FILE = 2 * 1024 ** 3
TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".xml", ".log", ".py", ".sh", ".yaml", ".yml",
            ".ini", ".conf", ".cfg", ".tex", ".rst", ".eml", ".sql", ".service", ".js", ".ts", ".toml", ".rtf"}
ZIP_XML = {".docx": ["word/document.xml"], ".odt": ["content.xml"], ".ods": ["content.xml"], ".odp": ["content.xml"]}
SKIP_DIRS = {"node_modules", "__pycache__"}
SECRET_GLOBS = [".env", ".env.*", "*.env", "*.key", "*.pem", "*.p12", "*.pfx", "*.kdbx", "id_rsa*", "id_ed25519*",
                "id_ecdsa*", "id_dsa*", "*passw*", "*kennwort*", "*secret*", "*token*", "*credential*", ".netrc",
                "keys.env", "*.gpg", "*.asc", "*.ovpn", "*apikey*", "*api_key*"]
SECRET_DIRS = {".ssh", ".gnupg", ".aws"}


def is_secret_name(name):
    n = name.lower()
    return any(fnmatch.fnmatch(n, g) for g in SECRET_GLOBS)


def _secret_path(path):
    parts = path.replace("\\", "/").split("/")
    return any(p in SECRET_DIRS for p in parts[:-1]) or is_secret_name(parts[-1])


def _strip_xml(s):
    s = re.sub(r"</(?:w:p|text:p|row|si)>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def extract_text(path):
    """Text of a file, capped. Unknown/binary/broken -> ''. Never raises."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in TEXT_EXT:
            with open(path, "rb") as f:
                t = f.read(TEXT_CAP).decode("utf-8", "replace")
            return _strip_xml(t) if ext in (".html", ".htm", ".xml") else t
        if ext in ZIP_XML:
            with zipfile.ZipFile(path) as z:
                return "\n".join(_strip_xml(z.read(n).decode("utf-8", "replace")[:TEXT_CAP * 2])
                                 for n in ZIP_XML[ext] if n in z.namelist())[:TEXT_CAP]
        if ext == ".xlsx":
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                out = []
                if "xl/sharedStrings.xml" in names:
                    out.append(_strip_xml(z.read("xl/sharedStrings.xml").decode("utf-8", "replace")[:TEXT_CAP * 2]))
                for n in sorted(x for x in names if x.startswith("xl/worksheets/sheet"))[:20]:
                    out.append(_strip_xml(z.read(n).decode("utf-8", "replace")[:TEXT_CAP]))
                return "\n".join(out)[:TEXT_CAP]
        if ext == ".pdf":
            r = subprocess.run(["pdftotext", "-q", "-l", "60", path, "-"], capture_output=True, timeout=20)
            return r.stdout[:TEXT_CAP * 2].decode("utf-8", "replace")[:TEXT_CAP] if r.returncode == 0 else ""
    except Exception:
        return ""
    return ""


def _variants(w):
    """Umlaut-tolerant spellings of one lower-cased word (the tokenizer already removes diacritics)."""
    v = {w}
    for a, b in (("ae", "a"), ("oe", "o"), ("ue", "u")):
        if a in w:
            v.add(w.replace(a, b))
    if "ss" in w:
        v.add(w.replace("ss", "ß"))
    return v


def fts_query(q, op="AND"):
    words = re.findall(r"\w+", (q or "").lower())[:12]
    groups = []
    for w in words:
        w = w[:64]
        star = "*" if len(w) >= 3 else ""
        groups.append("(" + " OR ".join('"%s"%s' % (v, star) for v in sorted(_variants(w))) + ")")
    return (" %s " % op).join(groups)


class Index:
    def __init__(self, db_path, roots):
        self.db_path = os.path.abspath(os.path.expanduser(db_path))
        self.roots = [os.path.realpath(os.path.expanduser(r)) for r in roots]
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.db = sqlite3.connect(self.db_path, timeout=60)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER, gen INTEGER);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(name, body, tokenize='unicode61 remove_diacritics 2');
        """)
        self.db.commit()

    def _get(self, k, d=None):
        r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else d

    def _set(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)", (k, str(v)))

    def _root_of(self, real):
        return next((r for r in self.roots if real == r or real.startswith(r + os.sep)), None)

    def _walk(self, cursor):
        """Yield file paths in sorted order, skipping everything <= cursor (resume)."""
        for root in self.roots:
            stack = [root]
            while stack:
                d = stack.pop()
                if cursor and d < cursor and not cursor.startswith(d + os.sep):
                    continue
                try:
                    ents = sorted(os.scandir(d), key=lambda e: e.name)
                except OSError:
                    continue
                subdirs = []
                for e in ents:
                    try:
                        if e.is_symlink() or e.name.startswith("."):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in SKIP_DIRS:
                                subdirs.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            if cursor and e.path <= cursor:
                                continue
                            if not is_secret_name(e.name):
                                yield e.path
                    except OSError:
                        continue
                stack.extend(reversed(subdirs))

    def update(self, budget_s=None):
        t0 = time.monotonic()
        st = {"indexed": 0, "unchanged": 0, "removed": 0, "truncated": False}
        gen = int(self._get("gen", 1))
        cursor = self._get("cursor", "")
        last, n = cursor, 0
        for p in self._walk(cursor):
            try:
                s = os.stat(p, follow_symlinks=False)
            except OSError:
                continue
            if s.st_size <= MAX_FILE:
                row = self.db.execute("SELECT id,mtime,size FROM files WHERE path=?", (p,)).fetchone()
                if row and row[1] == s.st_mtime and row[2] == s.st_size:
                    self.db.execute("UPDATE files SET gen=? WHERE id=?", (gen, row[0]))
                    st["unchanged"] += 1
                else:
                    self._store(p, s, row[0] if row else None, gen)
                    st["indexed"] += 1
            last = p
            n += 1
            if n % 200 == 0:
                self._set("cursor", last)
                self.db.commit()
            if budget_s is not None and time.monotonic() - t0 >= budget_s:
                st["truncated"] = True
                break
        if st["truncated"]:
            self._set("cursor", last)
        else:
            gone = self.db.execute("SELECT id FROM files WHERE gen<?", (gen,)).fetchall()
            for (i,) in gone:
                self.db.execute("DELETE FROM docs WHERE rowid=?", (i,))
                self.db.execute("DELETE FROM files WHERE id=?", (i,))
            st["removed"] = len(gone)
            self._set("cursor", "")
            self._set("gen", gen + 1)
        self._set("updated", int(time.time()))
        self.db.commit()
        return st

    def _store(self, p, s, fid, gen):
        body = extract_text(p)
        root = self._root_of(p) or os.path.dirname(p)
        name = os.path.relpath(p, root)
        if fid is None:
            fid = self.db.execute("INSERT INTO files(path,mtime,size,gen) VALUES(?,?,?,?)",
                                  (p, s.st_mtime, s.st_size, gen)).lastrowid
        else:
            self.db.execute("UPDATE files SET mtime=?,size=?,gen=? WHERE id=?", (s.st_mtime, s.st_size, gen, fid))
            self.db.execute("DELETE FROM docs WHERE rowid=?", (fid,))
        self.db.execute("INSERT INTO docs(rowid,name,body) VALUES(?,?,?)", (fid, name, body))

    def search(self, q, n=10):
        try:
            n = max(1, min(int(n), 100))
            for op in ("AND", "OR"):
                m = fts_query(q, op)
                if not m:
                    return []
                rows = self.db.execute(
                    "SELECT f.path,f.mtime,f.size,snippet(docs,1,'','','…',24),docs.name FROM docs "
                    "JOIN files f ON f.id=docs.rowid WHERE docs MATCH ? ORDER BY bm25(docs,4.0,1.0) LIMIT ?",
                    (m, n)).fetchall()
                if rows:
                    return [{"path": p, "snippet": (sn or nm).strip(), "mtime": mt, "size": sz}
                            for p, mt, sz, sn, nm in rows]
        except (sqlite3.Error, ValueError):
            return []
        return []

    def read(self, path, max_chars=20000):
        real = os.path.realpath(os.path.expanduser(path))
        root = self._root_of(real)
        if root is None or _secret_path(real) or any(
                x.startswith(".") for x in os.path.relpath(real, root).split(os.sep)):
            raise PermissionError("nicht erlaubt: " + path)
        return extract_text(real)[:max(0, int(max_chars))]

    def status(self):
        n = self.db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        return {"files": n, "updated": int(self._get("updated", 0)), "cursor": self._get("cursor", ""),
                "roots": self.roots}


def _default_index():
    db = os.environ.get("MGD_DATEN_DB") or "~/.local/share/mgd-daten/index.db"
    roots = [r for r in (os.environ.get("MGD_DATEN_ROOTS") or "~/ANDREAS_PC").split(os.pathsep) if r]
    return Index(db, roots)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, a = argv[0], argv[1:]
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]

    def opt(flag, default, cast=str):
        if flag in a:
            i = a.index(flag)
            v = cast(a[i + 1])
            del a[i:i + 2]
            return v
        return default
    ix = _default_index()
    if cmd == "update":
        print(json.dumps(ix.update(opt("--budget", None, float))))
        return 0
    if cmd == "suche":
        n = opt("-n", 10, int)
        res = ix.search(" ".join(a), n)
        if as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res:
                print("%s\n    %s" % (r["path"], r["snippet"].replace("\n", " ")[:200]))
        return 0 if res else 1
    if cmd == "lies":
        mx = opt("--max", 20000, int)
        try:
            sys.stdout.write(ix.read(" ".join(a), mx))
        except PermissionError as e:
            print(e, file=sys.stderr)
            return 3
        return 0
    if cmd == "status":
        st = ix.status()
        print(json.dumps(st) if as_json else "files=%d updated=%s" % (
            st["files"], time.strftime("%F %T", time.localtime(st["updated"]))))
        return 0
    print("unbekannter Befehl", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
