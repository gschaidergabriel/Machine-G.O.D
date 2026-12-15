"""wissen: unified.db context for every smallH call. Read-only, bounded (3 items, 1 s), secrets-redacted, only safe memory kinds. Fail-silent: no hit = no change."""
import os, re, sqlite3, time

DB = os.environ.get("UNIFIED_DB", os.path.expanduser("~/.local/share/agentzero/unified.db"))
KINDS = ("tat", "lehre", "projekt", "agent_wissen", "grundfakt", "forschung")      # never zugang/person/turn_log/chat content
AUS = os.path.expanduser("~/.local/share/omnipool/WISSEN_AUS")
STAT = {"calls": 0, "hits": 0, "empty": 0, "err": 0}
_STOP = set("the a an and or of to in is it for on with that this was are be as at by from how what why please you your und der die das ein eine ist nicht mit fuer von zu den dem des auf im".split())
_SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|nvapi-[A-Za-z0-9_\-]{12,}|gsk_[A-Za-z0-9]{12,}|[A-Za-z0-9+/=_\-]{40,}|(?i:(api[_ -]?key|token|passwort|password|secret)\s*[:=]\s*\S+))")


def _terms(text):
    ws = [w for w in re.findall(r"[A-Za-z0-9_äöüÄÖÜß]{4,}", text[:600]) if w.lower() not in _STOP]
    seen, out = set(), []
    for w in sorted(ws, key=len, reverse=True):
        if w.lower() not in seen:
            seen.add(w.lower()); out.append('"%s"' % w.replace('"', ""))
    return out[:6]


def holen(text, limit=3):
    """-> list of 'kind: subject - value' strings (redacted, <=280 chars each)."""
    STAT["calls"] += 1
    if os.path.exists(AUS) or not os.path.exists(DB):
        return []
    q = _terms(text)
    if not q:
        STAT["empty"] += 1
        return []
    try:
        c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=1)
        t0 = time.time()
        c.set_progress_handler(lambda: 1 if time.time() - t0 > 1.0 else 0, 20000)
        rows = c.execute("SELECT kind, subject, value FROM rt_fts WHERE rt_fts MATCH ? AND kind IN (%s) ORDER BY bm25(rt_fts) LIMIT ?" % ",".join("?" * len(KINDS)),
                         (" OR ".join(q), *KINDS, limit)).fetchall()
        c.close()
    except Exception:  # noqa: BLE001
        STAT["err"] += 1
        return []
    out = [_SECRET.sub("[redacted]", "%s: %s - %s" % (k, s, v)).replace("\n", " ")[:280] for k, s, v in rows]
    STAT["hits" if out else "empty"] += 1
    return out


def einpraegen(ob, last):
    """Add a 'Known system facts' block to the system message (after the role line). Returns ob unchanged without hits."""
    facts = holen(last)
    msgs = list(ob.get("messages") or [])
    if not facts or not msgs:
        return ob
    blk = "System memory (unified.db, may be stale, verify before relying):\n" + "\n".join("- " + f for f in facts)
    if msgs[0].get("role") == "system" and isinstance(msgs[0].get("content"), str):
        if blk in msgs[0]["content"]:
            return ob
        msgs[0] = {**msgs[0], "content": msgs[0]["content"] + "\n\n" + blk}
    else:
        msgs.insert(0, {"role": "system", "content": blk})
    return {**ob, "messages": msgs}
