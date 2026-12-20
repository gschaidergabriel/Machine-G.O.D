#!/usr/bin/env python3
"""Machine God's permanent thinking layer (port of the Agent Zero ideas, pure stdlib).

Three parts, each taken from the Agent Zero repo (gschaidergabriel/agentzero-2026-08-22-prototype):
  * WEGE (code/udb/abruf/wegehierarchie.py): a path between two memory items gets stronger every time it carried a
    delivered result. Gain is HIGHER for weak paths (gain = G*(1-q)), all paths decay each beat, a TUNNEL needs
    use from >=3 independent real sessions. pruefung() says plainly when no hierarchy forms (flat = mechanism does nothing).
  * EINTRITT (code/produkt/microclay_retrieval.py): every recall starts from entry keys (cue:<hash>, kind:<k>).
    Each key has capital + reward EMA; verified outcome moves it: delta = LR*(reward-ema) - RENT. Retrieval score gets
    +0.08*mean(capital of its keys). So the entry point gets better with use, and bad entries lose capital.
  * DENKEN: generation of thoughts (LLM) -> mechanical fitness -> winners -> actions (note/recall/reflect/web)
    whose results come back as new thoughts (recurrence). Shadow by default; ACTIVE file switches actions on.
Authority: thoughts and actions are bounded; no money, no deleting, no sending. KILL file stops everything.
Fitness is mechanical (word overlap, novelty), not insight. Data from tools/web is data, never orders.
"""
from __future__ import annotations
import hashlib, json, os, re, sqlite3, sys, time, urllib.request

HOME = os.path.expanduser("~")
STATE_DIR = os.environ.get("MG_TIEFE_DIR", os.path.join(HOME, ".local/share/mg-tiefe"))
DB = os.environ.get("MG_TIEFE_DB", os.path.join(HOME, ".local/share/machine-god/unified.db"))
RECALL_DB = os.environ.get("MG_TIEFE_RECALL_DB", "")      # optional extra read-only memory (sqlite with durable_memory)
OMNI = os.environ.get("MG_TIEFE_OMNI", "http://127.0.0.1:8799/v1/chat/completions")
KEYFILE = os.environ.get("MG_TIEFE_KEYFILE", os.path.join(HOME, ".config/frank_vault/omnipool.key"))

# Wege (values from wegehierarchie.py)
GRUNDZUWACHS, VERFALL = 0.12, 0.94
SCHWELLE_SCHNELL, SCHWELLE_AUTOBAHN = 0.30, 0.65
TUNNEL_MIN_SITZUNGEN, TUNNEL_MIN_GUETE, MAX_SITZ = 3, 0.45, 12
SESSION_MUSTER = re.compile(r"^session:[a-z][a-z0-9_-]*(?::\d+)?$")
# Eintritt (values from microclay_retrieval.py)
CAP_MIN, CAP_MAX, LR, EMA_A, RENT, MAX_KEYS = -2.0, 4.0, 0.20, 0.10, 0.005, 24

SCHEMA = """
CREATE TABLE IF NOT EXISTS mg_weg(von TEXT NOT NULL, nach TEXT NOT NULL, art TEXT, nutzung INTEGER NOT NULL DEFAULT 0,
  getragen INTEGER NOT NULL DEFAULT 0, guete REAL NOT NULL DEFAULT 0, sitzungen TEXT, tunnel INTEGER NOT NULL DEFAULT 0,
  erste_nutzung REAL NOT NULL, letzte_nutzung REAL NOT NULL, PRIMARY KEY(von,nach));
CREATE TABLE IF NOT EXISTS mg_eintritt(entry_key TEXT PRIMARY KEY, capital REAL NOT NULL DEFAULT 0, reward_ema REAL NOT NULL DEFAULT 0,
  pulls INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS mg_gedanke(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, gen INTEGER, text TEXT, kind TEXT, action TEXT,
  arg TEXT, fitness REAL, state TEXT, parent INTEGER, src TEXT, items TEXT, hash TEXT, prev_hash TEXT);
CREATE TABLE IF NOT EXISTS mg_aktion(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, thought_id INTEGER, action TEXT, mode TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS mg_state(k TEXT PRIMARY KEY, v TEXT);
"""
ACTIONS = {"note": "keep the thought as a durable note", "recall": "ask own memory (entry-key retrieval)",
           "reflect": "deeper pass with a reasoning model", "web": "short plain-words web lookup (arg)", "none": "nothing"}
CAPS = {"reflect": int(os.environ.get("MG_TIEFE_REFLECT_CAP", "24")), "web": int(os.environ.get("MG_TIEFE_WEB_CAP", "12"))}
MONEY = re.compile(r"\b(bitcoin|btc|eth|binance|krypto|crypto|wallet|trade|trading|kaufen|verkaufen|buy|sell|order|ueberweis|transfer|passwort|password|token|api[_ -]?key|secret)\b", re.I)
WEBQ_OK = re.compile(r"^[\w \-?.,'äöüÄÖÜß]{4,80}$")
STOP = set("the a an of to and in is it for on with as by at from that this are be or not no we you i der die das und ein eine zu mit von im ist nicht auf den dem des es".split())


def words(t): return {w for w in re.findall(r"[a-zäöüß0-9_]{3,}", t.lower()) if w not in STOP}


def connect(path=None):
    c = sqlite3.connect(path or DB, timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000"); c.execute("PRAGMA journal_mode=WAL"); c.executescript(SCHEMA); return c


def killed(): return os.path.exists(os.path.join(STATE_DIR, "KILL"))
def active(): return os.path.exists(os.path.join(STATE_DIR, "ACTIVE"))


# ---------------------------------------------------------------- Wege
def ist_echte_sitzung(s): return isinstance(s, str) and bool(SESSION_MUSTER.match(s))


def rang(guete, tunnel):
    return "tunnel" if tunnel else "autobahn" if guete >= SCHWELLE_AUTOBAHN else "schnellstrasse" if guete >= SCHWELLE_SCHNELL else "langsame strasse"


def befahren(c, wege, sitzung):
    """Strengthen paths that carried a DELIVERED result. wege = [(von, nach, art)]."""
    now, neu, tn = time.time(), 0, 0
    for von, nach, art in wege:
        if not von or not nach or von == nach: continue
        r = c.execute("SELECT guete,sitzungen,tunnel FROM mg_weg WHERE von=? AND nach=?", (von, nach)).fetchone()
        if r is None:
            c.execute("INSERT INTO mg_weg VALUES(?,?,?,1,1,?,?,0,?,?)", (von, nach, art, GRUNDZUWACHS, json.dumps([sitzung]), now, now)); neu += 1; continue
        sz = json.loads(r["sitzungen"] or "[]")
        if sitzung not in sz: sz.append(sitzung)
        sz = sz[-MAX_SITZ:]
        g = min(1.0, r["guete"] + GRUNDZUWACHS * (1.0 - r["guete"]))
        t = int(len({s for s in sz if ist_echte_sitzung(s)}) >= TUNNEL_MIN_SITZUNGEN and g >= TUNNEL_MIN_GUETE)
        tn += int(t and not r["tunnel"])
        c.execute("UPDATE mg_weg SET nutzung=nutzung+1,getragen=getragen+1,guete=?,sitzungen=?,tunnel=?,letzte_nutzung=? WHERE von=? AND nach=?", (g, json.dumps(sz), t, now, von, nach))
    c.commit(); return {"befahren": len(wege), "neu": neu, "tunnel_neu": tn}


def verfallen(c):
    c.execute("UPDATE mg_weg SET guete=guete*?", (VERFALL,))
    n = c.execute("DELETE FROM mg_weg WHERE guete<0.02 AND getragen<2").rowcount
    c.execute("UPDATE mg_weg SET tunnel=0 WHERE tunnel=1 AND guete<?", (TUNNEL_MIN_GUETE,)); c.commit(); return {"entfernt": n}


def pruefung(c):
    """Does a hierarchy form? Heavy-tailed = yes; flat = the mechanism does nothing. <10 paths = no verdict."""
    g = sorted((r[0] for r in c.execute("SELECT guete FROM mg_weg")), reverse=True); n = len(g)
    if n < 10: return {"wege": n, "urteil": "zu wenige Wege fuer ein Urteil"}
    tot = sum(g) or 1e-9; top = sum(g[:max(1, n // 10)]) / tot
    ranks = {}
    for r in c.execute("SELECT guete,tunnel FROM mg_weg"): ranks[rang(r[0], r[1])] = ranks.get(rang(r[0], r[1]), 0) + 1
    return {"wege": n, "oberes_zehntel": round(top, 3), "gleichverteilung": 0.1, "raenge": ranks,
            "urteil": "HIERARCHIE (schwerschwaenzig)" if top > 0.2 else "GLEICHVERTEILT -- es bildet sich keine Hierarchie, der Mechanismus tut nichts"}


# ---------------------------------------------------------------- Eintritt
def entry_keys(kind, subject, query_words, value_words):
    ks = ["kind:" + (kind or "?")]
    for w in sorted(query_words & value_words)[:MAX_KEYS - 2]:
        ks.append("cue:" + hashlib.sha256(w.encode()).hexdigest()[:16])
    return ks


def capitals(c): return {r[0]: r[1] for r in c.execute("SELECT entry_key,capital FROM mg_eintritt")}


def credit(c, keys, reward):
    """Verified outcome (reward in [-1,1]) moves the capital of every entry key that led there."""
    v, now = max(-1.0, min(1.0, float(reward))), time.time()
    for k in keys:
        r = c.execute("SELECT capital,reward_ema,pulls FROM mg_eintritt WHERE entry_key=?", (k,)).fetchone()
        cap, ema, pulls = (r["capital"], r["reward_ema"], r["pulls"]) if r else (0.0, 0.0, 0)
        new_ema = (1 - EMA_A) * ema + EMA_A * v
        new_cap = max(CAP_MIN, min(CAP_MAX, cap + LR * (v - ema) - RENT))
        c.execute("INSERT INTO mg_eintritt VALUES(?,?,?,?,?) ON CONFLICT(entry_key) DO UPDATE SET capital=excluded.capital,reward_ema=excluded.reward_ema,pulls=excluded.pulls,updated_at=excluded.updated_at", (k, new_cap, new_ema, pulls + 1, now))
    c.commit()


def memory_rows(c, limit=400):
    rows = [(r["memory_id"], r["kind"], r["subject"] or "", r["value"] or "") for r in c.execute("SELECT memory_id,kind,subject,value FROM durable_memory ORDER BY ts DESC LIMIT ?", (limit,))] if _has(c, "durable_memory") else []
    if RECALL_DB and os.path.exists(RECALL_DB):
        try:
            e = sqlite3.connect("file:%s?mode=ro" % RECALL_DB, uri=True, timeout=3)
            rows += [("x:" + a, b, s or "", v or "") for a, b, s, v in e.execute("SELECT memory_id,kind,subject,value FROM durable_memory ORDER BY ts DESC LIMIT ?", (limit,))]; e.close()
        except Exception: pass
    return rows


def _has(c, t): return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone())


def retrieve(c, text, k=3):
    """Entry-key retrieval: lexical baseline + 0.08*mean capital of the item's entry keys. Returns [(id, kind, snippet, keys)]."""
    q, cap, out = words(text), capitals(c), []
    for mid, kind, subj, val in memory_rows(c):
        vw = words(subj + " " + val)
        lex = len(q & vw) / (len(q) or 1)
        if lex <= 0: continue
        ks = entry_keys(kind, subj, q, vw)
        learned = sum(max(CAP_MIN, min(CAP_MAX, cap.get(x, 0.0))) for x in ks) / max(1, len(ks))
        out.append((lex + 0.08 * learned, mid, kind, (subj + ": " + val)[:120], ks))
    out.sort(key=lambda x: -x[0])
    return [(m, kd, sn, ks) for _, m, kd, sn, ks in out[:k]]


# ---------------------------------------------------------------- Denken
def fitness(text, action, ctx, recent):
    tw, cw = words(text), words(ctx)
    grounded = len(tw & cw) / (len(tw) or 1)
    nov = 1.0 - max([len(tw & words(r)) / (len(tw | words(r)) or 1) for r in recent[:50]] or [0.0])
    f = 0.35 * min(1.0, grounded * 2) + 0.35 * nov + 0.15 * (action in ACTIONS and action != "none") + 0.15 * (30 <= len(text) <= 300)
    return 0.0 if MONEY.search(text) else round(f, 4)


def parse(raw):
    out = []
    for ln in (raw or "").splitlines():
        ln = ln.strip().rstrip(",")
        if not ln.startswith("{"): continue
        try: o = json.loads(ln)
        except Exception: continue
        t = str(o.get("text", "")).strip()
        if len(t) < 12: continue
        a = str(o.get("action", "none")).strip().lower()
        out.append({"text": t[:300], "kind": str(o.get("kind", "thought"))[:20], "action": a if a in ACTIONS else "none", "arg": str(o.get("arg", ""))[:100]})
    return out


def llm(prompt, model="omnipool-auto", max_tokens=700, timeout=90):
    key = open(KEYFILE).read().strip()
    rq = urllib.request.Request(OMNI, json.dumps({"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}).encode(),
                                {"Content-Type": "application/json", "Authorization": "Bearer " + key, "X-Omnipool": "1"})
    return json.load(urllib.request.urlopen(rq, timeout=timeout))["choices"][0]["message"]["content"]


def web_search(q):
    if not WEBQ_OK.match(q) or MONEY.search(q): return ""
    key = [l.split("=", 1)[1].strip().strip('"') for l in open(os.path.join(HOME, ".config/frank_vault/keys.env")) if l.startswith("TAVILY_API_KEY=")][0]
    rq = urllib.request.Request("https://api.tavily.com/search", json.dumps({"api_key": key, "query": q, "max_results": 3, "search_depth": "basic"}).encode(), {"Content-Type": "application/json"})
    res = json.load(urllib.request.urlopen(rq, timeout=30)).get("results", [])
    return " | ".join("%s: %s" % (r.get("title", "")[:60], re.sub(r"\s+", " ", r.get("content", ""))[:160]) for r in res[:3])


def cap_ok(c, a):
    if a not in CAPS: return True
    k = "cap:%s:%s" % (a, time.strftime("%Y-%m-%d")); r = c.execute("SELECT v FROM mg_state WHERE k=?", (k,)).fetchone()
    if r and int(r[0]) >= CAPS[a]: return False
    c.execute("INSERT INTO mg_state VALUES(?,'1') ON CONFLICT(k) DO UPDATE SET v=CAST(v AS INTEGER)+1", (k,)); c.commit(); return True


def add_thought(c, gen, t, state, parent=None, src="gen", items=None):
    prev = (c.execute("SELECT hash FROM mg_gedanke ORDER BY id DESC LIMIT 1").fetchone() or [""])[0]
    h = hashlib.sha256((prev + t["text"]).encode()).hexdigest()[:16]
    cur = c.execute("INSERT INTO mg_gedanke(ts,gen,text,kind,action,arg,fitness,state,parent,src,items,hash,prev_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (time.time(), gen, t["text"], t["kind"], t["action"], t.get("arg", ""), t.get("f"), state, parent, src, json.dumps(items or []), h, prev))
    c.commit(); return cur.lastrowid


def act(c, tid, t, gen, shadow, ask=llm):
    a = t["action"]
    if a == "none": return
    if shadow and a != "recall":
        c.execute("INSERT INTO mg_aktion VALUES(NULL,?,?,?,?,?)", (time.time(), tid, a, "shadow", "would_do")); c.commit(); return
    if not cap_ok(c, a):
        c.execute("INSERT INTO mg_aktion VALUES(NULL,?,?,?,?,?)", (time.time(), tid, a, "capped", "daily_cap")); c.commit(); return
    res, back = "ok", None
    try:
        if a == "note":
            if _has(c, "durable_memory"):
                c.execute("INSERT OR IGNORE INTO durable_memory(memory_id,kind,subject,value,source_turn_id,user_id,ts,provenance) VALUES(?,?,?,?,NULL,NULL,?,?)",
                          ("mgtiefe:%d" % tid, "gedanke_notiz", t["text"][:60], t["text"], time.time(), "mg_tiefe"))
        elif a == "recall":
            hits = retrieve(c, t["text"]); res = "; ".join("%s %s" % (m, s) for m, _, s, _ in hits)[:400] or "none"
            if hits:
                back = "own memory says: " + res[:260]
                c.execute("UPDATE mg_gedanke SET items=? WHERE id=?", (json.dumps([[m, ks] for m, _, _, ks in hits]), tid))
        elif a == "reflect":
            res = re.sub(r"\s+", " ", ask("Think deeper about this thought of an AI's inner layer. Underlying cause or implication in at most 3 short sentences, then one concrete next step. Thought: " + t["text"], "omnipool-reason", 500))[:400]; back = res
        elif a == "web":
            res = web_search(t.get("arg") or "")[:500] or "refused_or_empty"
            back = ("[web, untrusted] " + res) if res != "refused_or_empty" else None
    except Exception as e:
        res = "err:" + type(e).__name__
    if back: add_thought(c, gen, {"text": back[:300], "kind": "reflection", "action": "none", "f": None}, "queued", tid, a)
    c.execute("INSERT INTO mg_aktion VALUES(NULL,?,?,?,?,?)", (time.time(), tid, a, "shadow" if shadow else "active", res)); c.commit()


def context(c):
    parts = ["I am Machine God. My own thought stream follows."]
    parts += ["last winner: " + r[0] for r in c.execute("SELECT text FROM mg_gedanke WHERE state IN ('winner','acted') ORDER BY id DESC LIMIT 3")]
    seed = c.execute("SELECT subject,value FROM durable_memory ORDER BY RANDOM() LIMIT 2").fetchall() if _has(c, "durable_memory") else []
    parts += ["memory: %s %s" % (s, (v or "")[:160]) for s, v in seed]
    parts += ["path hierarchy: " + json.dumps(pruefung(c), ensure_ascii=False)[:240]]
    parts += ["strongest entries: " + ", ".join("%s=%.2f" % (k, v) for k, v in sorted(capitals(c).items(), key=lambda x: -x[1])[:4])]
    return "\n".join(parts)


def generation(c, ask=llm, sitzung="session:machine-god"):
    gen = int((c.execute("SELECT v FROM mg_state WHERE k='gen'").fetchone() or ["0"])[0]) + 1
    c.execute("INSERT INTO mg_state VALUES('gen',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (str(gen),)); c.commit()
    ctx, shadow = context(c), not active()
    recent = [r[0] for r in c.execute("SELECT text FROM mg_gedanke WHERE state!='queued' ORDER BY id DESC LIMIT 50")]
    queued = c.execute("SELECT id,text,kind,src FROM mg_gedanke WHERE state='queued' ORDER BY id LIMIT 6").fetchall()
    c.execute("UPDATE mg_gedanke SET state='consumed' WHERE state='queued'"); c.commit()
    pop = parse(ask("You are the permanent inner thought layer of Machine God. Write 6 short thoughts as JSON lines "
                    '{"text":..,"kind":"observation|hypothesis|plan|reaction|reflection","action":"%s","arg":""}. note keeps it, recall asks own memory, reflect = deeper reasoning pass, web needs a short plain-words query in arg. '
                    "Build on what returned from earlier actions. No secrets, no money, no deleting.\n\nCONTEXT:\n%s" % ("|".join(ACTIONS), ctx)))
    for q in queued: pop.append({"text": q["text"], "kind": q["kind"], "action": "none", "arg": "", "src": q["src"]})
    for t in pop: t["f"] = fitness(t["text"], t["action"], ctx, recent)
    pop.sort(key=lambda t: -t["f"]); winners = [t for t in pop if t["f"] >= 0.45][:2]
    for t in pop:
        w = t in winners
        tid = add_thought(c, gen, t, "winner" if w else "loser", src=t.get("src", "gen"))
        if w: act(c, tid, t, gen, shadow, ask)
    # Eintritt lernt aus Ergebnissen: ein Gewinner, der von einem erinnerten Item getragen wird, belohnt dessen Eintrittsschluessel und baut Wege
    for r in c.execute("SELECT id,text,items,fitness FROM mg_gedanke WHERE gen=? AND state='winner' AND items!='[]'", (gen,)).fetchall():
        its = json.loads(r["items"]); ids = [i for i, _ in its]
        for _, ks in its: credit(c, ks, 2 * r["fitness"] - 1)
        befahren(c, [(a, b, "co_recall") for a in ids for b in ids if a < b], sitzung)
    verfallen(c)
    return {"gen": gen, "candidates": len(pop), "winners": len(winners), "mode": "shadow" if shadow else "active"}


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"; os.makedirs(STATE_DIR, exist_ok=True); c = connect()
    if cmd == "once":
        if killed(): print("KILL"); return 3
        print(json.dumps(generation(c))); return 0
    if cmd == "run":
        iv = int(os.environ.get("MG_TIEFE_INTERVAL", "900")); daily = int(os.environ.get("MG_TIEFE_DAILY_CALLS", "200"))
        while not killed():
            k = "calls:" + time.strftime("%Y-%m-%d"); n = int((c.execute("SELECT v FROM mg_state WHERE k=?", (k,)).fetchone() or ["0"])[0])
            if n < daily:
                c.execute("INSERT INTO mg_state VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(n + 1))); c.commit()
                try: print(json.dumps(generation(c)), flush=True)
                except Exception as e: print("gen err", type(e).__name__, flush=True)
            time.sleep(iv)
        return 0
    print(json.dumps({"mode": "active" if active() else "shadow", "killed": killed(), "pruefung": pruefung(c),
                      "eintritte": c.execute("SELECT COUNT(*) FROM mg_eintritt").fetchone()[0],
                      "gedanken": dict(c.execute("SELECT state,COUNT(*) FROM mg_gedanke GROUP BY state").fetchall())}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
