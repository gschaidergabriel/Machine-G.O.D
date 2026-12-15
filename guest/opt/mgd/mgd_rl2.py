"""mgd_rl2.py: the guest's retrieval. FTS5 ledger over durable_memory (rt_* tables, see rt_schema.sql) plus the small scan over the other sources.
Commands (always exit 0, never raise, never print a traceback):
  q PROMPT        up to 3 lines 'PASS #id | snippet | [kind]'; logs one rt_log row when the DB is writable
  fb ID good|bad  feedback on a PASS id (OK / NOLOG)
  rebuild         refill rt_fts from durable_memory + rt_exp (REBUILT n)
  seed-gold       rt_gold from every memory subject (GOLD n)
  eval            gold queries -> rt_eval row + one JSON line, accepted unless MRR regressed
Spec: docs/MGD_DB_SPEC.md. Tests: test_mgd_db.py, test_mgd_rl2.py."""
import glob
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
STOP = set("the and for are but not you all any can had her was one our out day get has him his how its may new now old see two who did does this that with from have they will your what when where which there their about into than then them these those been were would could should also just only very more most some such each other over under after before while".split())
SECRET_RE = re.compile(r'(sk-[a-zA-Z0-9]{20,}|gsk_[a-zA-Z0-9]{20,}|nvapi-[a-zA-Z0-9_-]{20,}|bearer\s+[a-zA-Z0-9._-]{20,}|(api[_\-]?key|token|password|secret)\s*=\s*\S+)', re.I)
WORD_RE = re.compile(r'[a-zäöüß0-9_]{4,}')
TERM_RE = re.compile(r'[a-zäöüß0-9_]{3,}')
K = 3
BM25 = "bm25(rt_fts, 4.0, 1.0, 0.5, 2.0, 0.0)"


def extract_words(text):
    return [w for w in WORD_RE.findall(text.lower()) if w not in STOP]


def terms_of(text):
    return [w for w in dict.fromkeys(TERM_RE.findall(SECRET_RE.sub(" ", text).lower())) if w not in STOP]


def doc_id(kind, key):
    return int(hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:7], 16)


def fts_query(terms):
    return " OR ".join('"%s"*' % t if len(t) >= 4 else '"%s"' % t for t in terms)


def open_db(path):
    """(connection, writable) or (None, False). Never creates a file."""
    if not path or not os.path.isfile(path):
        return None, False
    try:
        c = sqlite3.connect(path, timeout=2)
        c.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return c, os.access(path, os.W_OK)
    except sqlite3.Error:
        return None, False


def has(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def refill(c):
    c.execute("DELETE FROM rt_fts")
    c.execute("INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) SELECT d.rowid, d.subject, d.value, d.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = d.memory_id), ''), d.memory_id FROM durable_memory d")
    c.commit()
    return c.execute("SELECT count(*) FROM rt_fts").fetchone()[0]


def ensure(c, writable):
    """True when rt_fts can be used. Applies the schema and syncs a stale index when the DB is writable."""
    try:
        if not has(c, "durable_memory"):
            return False
        if writable:
            if not has(c, "rt_fts"):
                with open(os.path.join(HERE, "rt_schema.sql")) as f:
                    c.executescript(f.read())
            if c.execute("SELECT count(*) FROM rt_fts").fetchone()[0] != c.execute("SELECT count(*) FROM durable_memory").fetchone()[0]:
                refill(c)
        return has(c, "rt_fts")
    except (sqlite3.Error, OSError):
        return False


def aliases(c, terms):
    out = {}
    try:
        for t in terms:
            for alt, w in c.execute("SELECT alt, COALESCE(weight, 1.0) FROM rt_alias WHERE term = ? AND status = 'on'", (t,)):
                alts = terms_of(alt or "")
                if alts:
                    out[tuple(alts)] = max(0.0, min(float(w), 2.0))
    except (sqlite3.Error, ValueError, TypeError):
        pass
    return out


def fts_scores(c, terms):
    """{memory_id: (score, rowid, subject, value, exp)}"""
    res = {}
    if not terms:
        return res
    for r in c.execute("SELECT memory_id, subject, value, rowid, -%s, exp FROM rt_fts WHERE rt_fts MATCH ?" % BM25, (fts_query(terms),)):
        res[r[0]] = (r[4], r[3], r[1] or "", r[2] or "", r[5] or "")
    return res


def memory_hits(c, prompt, feedback=True, limit=10):
    """Ranked [(score, kind, key, text)] for durable_memory via rt_fts (aliases + feedback prior)."""
    terms = terms_of(prompt)
    base = fts_scores(c, terms)
    via_alias = set()
    for alt, w in aliases(c, terms).items():
        for mid, (sc, rid, sub, val, exp) in fts_scores(c, list(alt)).items():
            old = base.get(mid)
            base[mid] = (sc * w + (old[0] if old else 0.0), rid, sub, val, exp)
            via_alias.add(mid)
    net = {}
    if feedback:
        try:
            for mid, n in c.execute("SELECT memory_id, SUM(CASE signal WHEN '+1' THEN 1 WHEN '-1' THEN -1 ELSE 0 END) FROM rt_feedback GROUP BY memory_id"):
                net[mid] = max(-3, min(3, n or 0))
        except sqlite3.Error:
            pass
    rows = []
    for mid, (sc, rid, sub, val, exp) in base.items():
        text = " ".join(("%s %s" % (sub, val)).split())
        if SECRET_RE.search(text):
            continue
        words = set(TERM_RE.findall((text + " " + exp).lower()))
        matched = [t for t in terms if any(w.startswith(t) for w in words)]
        # fail closed (as the old scan): one common word is no hit; one long rare word (8+ letters, in at most 2 documents) or a word only one document has is
        if mid not in via_alias and not (len(matched) >= 2 or (matched and len(base) == 1) or any(len(t) >= 8 and len(base) <= 2 for t in matched)):
            continue
        rows.append((sc * (1 + 0.1 * net.get(mid, 0)), rid, "memory", str(mid), text))
    rows.sort(key=lambda x: (-x[0], x[1]))
    return [(s, k, key, t) for s, _, k, key, t in rows[:limit]]


def legacy_docs(c, with_memory):
    docs = []
    tables = {
        'fehler': ('id', 'art', 'was_passiert', 'wie_vermieden', 'fehler'),
        'themen_status': ('thema_key', 'thema', 'status_text', '', 'thema'),
        'entityos_arbeitspaket': ('paket_id', 'auftrag', 'ergebnis', '', 'paket'),
        'artikel_suchtext': ('artikel_id', 'titel', 'substr(text,1,300)', '', 'artikel'),
    }
    if with_memory:
        tables['durable_memory'] = ('memory_id', 'subject', 'value', '', 'memory')
    if c is not None:
        for table, (id_col, *cols, kind) in tables.items():
            try:
                names = ','.join(x for x in cols if x)
                for row in c.execute(f"SELECT {id_col}, {names} FROM {table}").fetchall():
                    text = ' '.join(str(x) for x in row[1:] if x)
                    if text and not SECRET_RE.search(text):
                        docs.append((kind, str(row[0]), text))
            except sqlite3.Error:
                pass
    for md in glob.glob(os.path.join(os.path.expanduser("~/.claude/projects"), "*", "memory", "*.md")):
        try:
            with open(md, 'r', encoding='utf-8') as f:
                text = f.read(600)
            if text and not SECRET_RE.search(text):
                docs.append(('note', os.path.basename(md), text))
        except (OSError, UnicodeDecodeError):
            pass
    return docs


def legacy_hits(docs, prompt):
    pwords = set(extract_words(SECRET_RE.sub(" ", prompt)))
    if not pwords or not docs:
        return []
    df = Counter()
    for _, _, text in docs:
        df.update(set(extract_words(text)))
    idf = {w: math.log(1 + len(docs) / (1 + df[w])) for w in pwords if w in df}
    out = []
    for kind, key, text in docs:
        matched = pwords & set(extract_words(text))
        if matched and (len(matched) >= 2 or any(len(w) >= 8 and df[w] <= 2 for w in matched)):
            score = sum(idf.get(w, 0) for w in matched)
            if score > 0:
                out.append((score, kind, key, ' '.join(text.split())))
    return out


def search(c, usable, prompt, feedback=True, limit=K):
    hits = memory_hits(c, prompt, feedback, max(limit, 10)) if usable else []
    hits += legacy_hits(legacy_docs(c, not usable), prompt)
    hits.sort(key=lambda x: -x[0])
    return hits[:limit]


def render(hits):
    return [f"PASS #{doc_id(k, key)} | {text[:240]} | [{k}]" for _, k, key, text in hits]


def log_query(c, prompt, hits, lines, us):
    ver = 1
    try:
        if has(c, "meta"):
            r = c.execute("SELECT v FROM meta WHERE k='rt_version'").fetchone()
            ver = int(r[0]) if r else 1
    except (sqlite3.Error, ValueError, TypeError):
        pass
    c.execute("INSERT INTO rt_log (ts, asker, q, k, hits, n, top, us, chars, ver) VALUES (?,?,?,?,?,?,?,?,?,?)",
              (time.time(), os.environ.get("MGD_ASKER", ""), SECRET_RE.sub("[redacted]", prompt)[:500], K,
               json.dumps([f"{k}:{key}" for _, k, key, _ in hits]), len(hits), hits[0][0] if hits else 0.0, us, sum(len(x) for x in lines), ver))
    c.commit()


def cmd_q(c, writable, prompt):
    t0 = time.time()
    usable = c is not None and ensure(c, writable)
    hits = search(c, usable, prompt)
    lines = render(hits)
    if lines:
        print("\n".join(lines))
    if usable and writable and has(c, "rt_log"):
        try:
            log_query(c, prompt, hits, lines, int((time.time() - t0) * 1e6))
        except sqlite3.Error:
            pass


def cmd_fb(c, writable, did, word):
    if c is None or not writable or not has(c, "rt_log") or not has(c, "rt_feedback"):
        print("NOLOG")
        return
    sig = "+1" if word == "good" else "-1" if word == "bad" else None
    try:
        for lid, hits in c.execute("SELECT id, hits FROM rt_log ORDER BY id DESC LIMIT 200").fetchall():
            for h in json.loads(hits or "[]"):
                kind, _, key = h.partition(":")
                if sig and str(doc_id(kind, key)) == str(did):
                    c.execute("INSERT INTO rt_feedback (ts, log_id, memory_id, signal) VALUES (?,?,?,?)", (time.time(), lid, key, sig))
                    c.commit()
                    print("OK")
                    return
    except (sqlite3.Error, ValueError, TypeError):
        pass
    print("NOLOG")


def cmd_eval(c):
    gold = c.execute("SELECT q, memory_id FROM rt_gold").fetchall()
    rr, hit, empty, us, chars = [], [], [], [], []
    for q, mid in gold:
        t0 = time.time()
        hits = memory_hits(c, q, feedback=False, limit=10)
        us.append(int((time.time() - t0) * 1e6))
        ids = [key for _, _, key, _ in hits]
        pos = ids.index(mid) + 1 if mid in ids else 0
        rr.append(1.0 / pos if pos else 0.0)
        hit.append(1.0 if 0 < pos <= K else 0.0)
        empty.append(0.0 if hits else 1.0)
        chars.append(sum(len(x) for x in render(hits[:K])))
    n = len(gold)
    mean = lambda v: sum(v) / len(v) if v else 0.0  # noqa: E731
    mrr = mean(rr)
    best = c.execute("SELECT max(mrr) FROM rt_eval WHERE accepted = 1").fetchone()[0]
    accepted = 1 if best is None or mrr >= best - 0.0001 else 0
    note = "" if accepted else "regression: mrr %.4f < best accepted %.4f" % (mrr, best)
    out = {"variant": os.environ.get("MGD_VARIANT", "current"), "accepted": accepted, "rows": n, "n": n, "mrr": round(mrr, 4), "hit": round(mean(hit), 4),
           "empty": round(mean(empty), 4), "p50_us": sorted(us)[len(us) // 2] if us else 0, "chars": round(mean(chars), 1), "note": note}
    c.execute("INSERT INTO rt_eval (ts, variant, accepted, rows, n, mrr, hit, empty, p50_us, chars, note) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (time.time(), out["variant"], accepted, n, n, mrr, out["hit"], out["empty"], out["p50_us"], out["chars"], note))
    c.commit()
    print(json.dumps(out))


def main(argv):
    if not argv:
        return
    path = os.environ.get('MGD_UNIFIED_DB', os.path.expanduser('~/.local/share/agentzero/unified.db'))
    c, writable = open_db(path)
    cmd = argv[0]
    if cmd == "q":
        prompt = ' '.join(argv[1:])
        if prompt.strip():
            cmd_q(c, writable, prompt)
    elif cmd == "fb" and len(argv) >= 3:
        cmd_fb(c, writable, argv[1], argv[2])
    elif cmd in ("rebuild", "seed-gold", "eval"):
        if c is None or not writable or not ensure(c, True):
            return
        if cmd == "rebuild":
            print("REBUILT %d" % refill(c))
        elif cmd == "seed-gold":
            c.execute("INSERT OR IGNORE INTO rt_gold (q, memory_id, split, src) SELECT subject, memory_id, 'dev', 'subject' FROM durable_memory WHERE subject IS NOT NULL AND subject != ''")
            c.commit()
            print("GOLD %d" % c.execute("SELECT count(*) FROM rt_gold").fetchone()[0])
        else:
            cmd_eval(c)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception:
        pass
