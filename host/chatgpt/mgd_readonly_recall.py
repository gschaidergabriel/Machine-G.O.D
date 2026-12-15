#!/usr/bin/env python3
"""mgd_readonly_recall: the read-only knowledge window for ChatGPT (direction ChatGPT -> Machine God / FranKenstein). Python 3 stdlib only.
Searches `durable_memory` (decisions, facts, notes) of a unified.db SNAPSHOT: the host DB today, a snapshot of the VM brain disk after the cutover (`sync/mgd_db_migrate.py snapshot`).
Read-only by construction: the connection is opened `mode=ro` (a missing file is an empty result, never created), nothing is written, no tool here sends or changes anything.
Private rows are skipped (kinds/subjects about vaults, banks, tokens, passwords, mail, chats, Retina, cameras, guests, phones) and so is any row whose text is shaped like raw mail, chat, Retina or
camera material; secret shapes and e-mail addresses in what is returned are replaced. Used by a connector tool set profile (host/chatgpt/readonly-tools.json), never by itself exposed to the internet.
Spec: docs/umzug/chatgpt-bruecke.md. Tests: tests/chatgpt_readonly_check.py."""
import json, os, re, sqlite3, sys

SNIPPET = 400
ITEM = 3000
MAX_K = 12
PRIVATE_KIND = re.compile(r"vault|bank|token|secret|passw|zugang|konto|telegram|whatsapp|retina|okulus|kamera|camera|mail|gast|guest|phone|telefon|p2p|iban|\bpin\b|sms|kontakt|profile", re.I)
PRIVATE_TEXT = re.compile(r"\[retina|retina[:_-](?:screen|frame|lesung|kamera|ton|sicht)|\bokulus[ _-]?(?:frame|clip|lesung|bild)|\bcam_id\b|\bkamera[ _-]?clip|whatsapp.{0,12}(?:chat|verlauf|export)"
                          r"|\[\d{1,2}\.\d{1,2}\.(?:\d{2,4})?,? \d{1,2}:\d{2}(?::\d{2})?\]", re.I)
MAIL_HDR = re.compile(r"^(?:From|To|Cc|Bcc|Subject|Received|Message-ID|Date|Return-Path):", re.I | re.M)
SECRET = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[redacted-private-key]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[redacted-jwt]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}"), "Bearer [redacted]"),
    (re.compile(r"\b(?:sk|pk|rk|gsk|nvapi|xai|hf|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{16,}"), "[redacted-key]"),
    (re.compile(r"(?i)\b(password|passwort|passwd|pwd|secret|token|api[_-]?key|apikey|authorization)(\s*[=:]\s*)(?!\[redacted)\S+"), r"\1\2[redacted]"),
    (re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b"), "[redacted-iban]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[redacted-email]"),
)


def default_db():
    return os.environ.get("MGD_RECALL_DB") or os.path.expanduser("~/.local/share/agentzero/unified.db")


def open_ro(path):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)
    c.execute("pragma query_only=1")
    return c


def clean(text):
    out = str(text or "")
    for rx, rep in SECRET:
        out = rx.sub(rep, out)
    return out


def _private(kind, subject, value):
    return bool(PRIVATE_KIND.search(kind or "") or PRIVATE_KIND.search(subject or "") or PRIVATE_TEXT.search(value or "") or len(MAIL_HDR.findall(value or "")) >= 2)


def recall(db, query, k=6):
    """{"hits": [{id, kind, subject, snippet, ts}]} best first; subject hits count double"""
    toks = [t for t in re.findall(r"\w{3,}", str(query or "").lower())][:8]
    k = max(1, min(int(k or 6), MAX_K))
    if not toks or not os.path.isfile(db):
        return {"hits": []}
    try:
        c = open_ro(db)
    except sqlite3.Error:
        return {"hits": []}
    try:
        cond = " or ".join("(lower(subject) like ? or lower(value) like ?)" for _ in toks)
        args = [x for t in toks for x in ("%" + t + "%", "%" + t + "%")]
        rows = c.execute("select memory_id, kind, subject, value, ts from durable_memory where %s order by ts desc limit 400" % cond, args).fetchall()
    except sqlite3.Error:
        return {"hits": []}
    finally:
        c.close()
    scored = []
    for mid, kind, subject, value, ts in rows:
        if _private(kind, subject, value):
            continue
        s, v = (subject or "").lower(), (value or "").lower()
        score = sum(2 for t in toks if t in s) + sum(1 for t in toks if t in v)
        scored.append((score, ts or 0, mid, kind, subject, value))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return {"hits": [{"id": str(m), "kind": clean(kd), "subject": clean(sj)[:120], "snippet": clean(vl)[:SNIPPET], "ts": ts} for _, ts, m, kd, sj, vl in scored[:k]]}


def recall_item(db, item_id):
    """one row in full (capped), same privacy rules; {"error": "not_found"} for anything unknown or private"""
    if not os.path.isfile(db) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", str(item_id or "")):
        return {"error": "not_found"}
    try:
        c = open_ro(db)
        try:
            r = c.execute("select memory_id, kind, subject, value, ts from durable_memory where memory_id=?", (str(item_id),)).fetchone()
        finally:
            c.close()
    except sqlite3.Error:
        return {"error": "not_found"}
    if not r or _private(r[1], r[2], r[3]):
        return {"error": "not_found"}
    return {"id": str(r[0]), "kind": clean(r[1]), "subject": clean(r[2])[:120], "text": clean(r[3])[:ITEM], "ts": r[4]}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) >= 2 and a[0] == "recall":
        print(json.dumps(recall(default_db(), " ".join(a[1:])), ensure_ascii=False, indent=1))
        return 0
    if len(a) == 2 and a[0] == "item":
        print(json.dumps(recall_item(default_db(), a[1]), ensure_ascii=False, indent=1))
        return 0
    print("usage: mgd_readonly_recall.py recall <query> | item <id>   (env MGD_RECALL_DB = snapshot path)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
