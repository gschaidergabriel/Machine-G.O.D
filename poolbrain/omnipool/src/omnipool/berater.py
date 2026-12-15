"""Advisor organ: the Pool Brain asks one of its own free models what the keys could do, and stores proposals for Machine God, FranKenstein and the user."""
import hashlib
import json
import os
import sqlite3
import time

from . import identitaet

BERATER_PRO_TAG = 6
ZIELE = ("machine-god", "frankenstein", "user")


def _schema(c):
    c.executescript("""
CREATE TABLE IF NOT EXISTS vorschlag(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, fuer TEXT, faehigkeit TEXT, idee TEXT, schritt TEXT, modell TEXT, hash TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS berater_lauf(tag TEXT PRIMARY KEY, n INTEGER);""")


def inventar(c):
    """what the brain knows about its keys, without any key value"""
    from . import sinne
    ok = c.execute("SELECT COALESCE(faehigkeit,'chat'), provider, COUNT(*) FROM modell WHERE status='ok' AND gone<3 GROUP BY 1, 2").fetchall()
    keys = c.execute("SELECT provider, status, COUNT(*) FROM key GROUP BY 1, 2").fetchall()
    use = c.execute("SELECT klasse, COUNT(*), SUM(ok) FROM anfrage WHERE ts>? GROUP BY 1", (time.time() - 86400,)).fetchall()
    fuehlen = sinne.zustand().get("fuehlen", {})
    koerper = {k: fuehlen.get(k) for k in ("spannung", "grund", "temp_c", "mem_avail_frac") if k in fuehlen}
    return json.dumps({"ok_models": [{"faehigkeit": f, "provider": p, "n": n} for f, p, n in ok],
                       "keys": [{"provider": p, "status": s, "n": n} for p, s, n in keys],
                       "usage_24h": [{"klasse": k, "n": n, "ok": o} for k, n, o in use],
                       "koerper": koerper})


def _heute(c, tag):
    return [dict(zip(("id", "ts", "fuer", "faehigkeit", "idee", "schritt", "modell", "hash"), r)) for r in
            c.execute("SELECT id, ts, fuer, faehigkeit, idee, schritt, modell, hash FROM vorschlag WHERE ts>=? ORDER BY id", (tag,))]


def _parse(text):
    a, b = text.find("["), text.rfind("]")
    try:
        items = json.loads(text[a:b + 1]) if 0 <= a < b else []
    except ValueError:
        return []
    return [i for i in items if isinstance(i, dict) and i.get("fuer") in ZIELE and all(str(i.get(k) or "").strip() for k in ("faehigkeit", "idee", "schritt"))]


def vorschlaege(c, ask, jetzt=None):
    """ask(body, klasse) -> (text, model); at most BERATER_PRO_TAG model calls per UTC day -> the new proposals (or today's stored ones over the cap)"""
    _schema(c)
    jetzt = jetzt or time.time()
    day = time.strftime("%Y-%m-%d", time.gmtime(jetzt))
    t0 = jetzt - jetzt % 86400
    n = (c.execute("SELECT n FROM berater_lauf WHERE tag=?", (day,)).fetchone() or (0,))[0]
    if n >= BERATER_PRO_TAG:
        return _heute(c, t0)
    c.execute("INSERT OR REPLACE INTO berater_lauf(tag, n) VALUES(?,?)", (day, n + 1))
    c.commit()
    body = {"messages": [{"role": "system", "content": identitaet.prompt("berater")},
                         {"role": "user", "content": "Inventory:\n" + inventar(c) + ("\nReturn a JSON array of at most 6 proposals with the fields fuer, faehigkeit, idee, schritt. Write in English. Be concrete: use only capabilities that appear as ok in the inventory, "
                                                                       "name the provider and the endpoint (for example POST /v1/embeddings, POST /v1/audio/transcriptions, POST /v1/chat/completions), "
                                                                       "and give a use that helps Machine God (memory, retrieval, voice), FranKenstein (recall, voice notes, vision) or the user (which key to add next). No generic tests.")}],
            "max_tokens": 900, "temperature": 0.3}
    text, modell = ask(body, "reason")
    out = []
    for i in _parse(text or ""):
        h = hashlib.sha256(("%s|%s|%s" % (i["fuer"], i["faehigkeit"], i["idee"])).encode()).hexdigest()[:16]
        cur = c.execute("INSERT OR IGNORE INTO vorschlag(ts, fuer, faehigkeit, idee, schritt, modell, hash) VALUES(?,?,?,?,?,?,?)",
                        (jetzt, i["fuer"], str(i["faehigkeit"]), str(i["idee"]), str(i["schritt"]), modell, h))
        if cur.rowcount:
            out.append({"fuer": i["fuer"], "faehigkeit": i["faehigkeit"], "idee": i["idee"], "schritt": i["schritt"], "modell": modell, "hash": h})
    c.commit()
    return out


def liste(c, n=50):
    _schema(c)
    return [dict(zip(("id", "ts", "fuer", "faehigkeit", "idee", "schritt", "modell"), r)) for r in
            c.execute("SELECT id, ts, fuer, faehigkeit, idee, schritt, modell FROM vorschlag ORDER BY id DESC LIMIT ?", (n,))]


def export_unified(c, udb_path):
    """mirror the proposals into FranKenstein's unified.db so Machine God and FranKenstein can read them; idempotent, no-op when the file is missing"""
    if not os.path.exists(udb_path):
        return
    _schema(c)
    u = sqlite3.connect(udb_path, timeout=30)
    try:
        u.execute("CREATE TABLE IF NOT EXISTS pool_vorschlaege(hash TEXT PRIMARY KEY, ts REAL, fuer TEXT, faehigkeit TEXT, idee TEXT, schritt TEXT, modell TEXT)")
        u.executemany("INSERT OR IGNORE INTO pool_vorschlaege VALUES(?,?,?,?,?,?,?)",
                      c.execute("SELECT hash, ts, fuer, faehigkeit, idee, schritt, modell FROM vorschlag").fetchall())
        u.commit()
    finally:
        u.close()
