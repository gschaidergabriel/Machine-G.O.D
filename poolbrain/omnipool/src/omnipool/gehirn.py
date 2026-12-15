"""API-OMNI-BRAIN brain: the organs that make a set of scripts act like one system. Honest label: a well-made set of scripts and proto-AI parts (rules, bandits, a
judge model), not one learned mind. The organs interlock through the one store (omnipool.db):
  Sensor      core.scan_keys           which keys live, which are limited/dead
  Katalog     core.entdecke            which models each provider serves now (new / vanished)
  Sonden      core.sonde_modell        machine-checked tests per class (code json de reason long tool)
  Richter     core.judge_de            the strong NVIDIA model scores what a script cannot check
  Klassifikator  klassifiziere         what kind of request is this (rules)
  Wahl        kandidaten               Thompson sampling over probe + live evidence, minus latency, plus the provider preference
  Immunsystem breaker / key cooldown   a failing model or limited key rests, then returns
  Reflexion   lerne + drift            every real request feeds the class stats (half weight); a top model that starts failing is re-probed at once
  Planer      core.lauf + busy         unseen models first, then the oldest; not while the machine is busy"""
import json
import os
import random
import re
import threading
import time

from . import core, entitaet

_L = threading.Lock()
BREAKER = {}          # (provider, model) -> {"n": consecutive fails, "bis": ts, "grund": str}

# ---- capability tier parsing and ordering (for right model, not only most reliable)
_PARAM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([be]?b)", re.I)
_SIZE_WORDS = {"ultra": 3, "large": 2, "flash": 1, "mini": 1, "nano": 0, "bolt": 1}


def faehigkeit(model_name: str) -> int:
    """Return capability tier 0..3 from model name.
    Parameter counts: 550b->3, 70b->2, e4b/4b/8b->1, unknown=1.
    Size words: ultra=3, large=2, flash/mini/bolt=1, nano=0.
    """
    if not model_name:
        return 1
    name = model_name.lower()
    best = 1  # default for unknown or e4b/4b/8b
    # parameter count patterns like 550b, 70b, 4b, e4b, 8b - return maximum tier found
    for m in _PARAM_RE.finditer(name):
        val = float(m.group(1))
        unit = m.group(2).lower()
        if unit == "b":
            if val >= 100:
                best = max(best, 3)
            elif val >= 30:
                best = max(best, 2)
            else:
                best = max(best, 1)
    # size words can override if higher
    for w, t in _SIZE_WORDS.items():
        if w in name:
            best = max(best, t)
    return best


def mindest_tier(klasse: str, body: dict) -> int:
    """Minimum tier required for a class and request body.
    tools in body or class tool/reason/code -> 2, json/de -> 1.
    """
    if body.get("tools") or klasse in ("tool", "reason", "code"):
        return 2
    return 1


def nach_faehigkeit(cands, min_tier: int):
    """Stable reorder: candidates with tier >= min_tier first, others after.
    Never drops any candidate. cands is list of (provider, model, ...) tuples.
    """
    if min_tier <= 0:
        return cands
    strong = []
    weak = []
    for c in cands:
        model = c[1] if len(c) > 1 else ""
        tier = faehigkeit(model)
        if tier >= min_tier:
            strong.append(c)
        else:
            weak.append(c)
    return strong + weak


KEYCOOL = {}          # token hash -> ts until which this whole key rests
KEYMODEL = {}         # (token hash, model) -> ts until which this key rests for this model only
KEY429 = {}           # token hash -> [(ts, model)] recent rate-limit answers
CLASS_NAMES = {"omnipool-" + k: k for k in core.KLASSEN}
CLASS_NAMES["omnipool-auto"] = "auto"
DE_W = {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "mit", "für", "auf", "wie", "was", "ich", "du", "bitte", "kannst", "warum", "wird", "zu"}


def busy():
    """the machine is under pressure: no probing now (load per core > 0.6 or less than 3 GB available)"""
    try:
        load = float(open("/proc/loadavg").read().split()[0])
        cores = max(1, len([ln for ln in open("/proc/cpuinfo") if ln.startswith("processor")]))
        mem = next(int(ln.split()[1]) for ln in open("/proc/meminfo") if ln.startswith("MemAvailable")) / 1048576
        return load / cores > 0.6 or mem < 3.0
    except (OSError, StopIteration, ValueError):
        return False


def _text(c):
    return c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict))


def klassifiziere(body, standard="auto"):
    """-> (class, reason). Rules only (the trained router needle was removed 2026-11-30, see ~/archive/omnipool-analyst-needles-20261130)."""
    return _regel(body, standard)


def _regel(body, standard="auto"):
    """An explicit model name wins, then the app's preset, then tools, then what the last user message looks like."""
    k = CLASS_NAMES.get(str(body.get("model", "")))
    if k and k != "auto":
        return k, 'Model name'
    if standard not in ("auto", None, ""):
        return standard, 'Application default'
    if body.get("tools"):
        return "tool", 'Tools in call'
    msgs = body.get("messages") or []
    total = sum(len(_text(m.get("content"))) for m in msgs) + len(_text(body.get("system")))
    last = next((_text(m.get("content")) for m in reversed(msgs) if m.get("role") == "user"), "")
    if total > 24000:
        return "long", 'very long context'
    if re.search(r"```|\bdef \w+\(|\bfunction\b|\bclass \w+|traceback|stack ?trace|compile|refactor|\bbug\b|funktion|programmier|skript|code\b", last, re.I):
        return "code", 'Code signals'
    if re.search(r"\bjson\b|schema|als tabelle|strukturiert", last, re.I):
        return "json", 'JSON signals'
    words = re.findall(r"[a-zäöüß]+", last.lower())
    if words and (sum(w in DE_W for w in words) / len(words) > 0.12 or re.search(r"[äöüß]", last)):
        return "de", 'German text'
    return "reason", 'Default'


def frei(p, m):
    with _L:
        b = BREAKER.get((p, m))
        if b and b["bis"] <= time.time():
            b["bis"] = 0                                    # expired: free again, but "n" is kept until a success (gut) so repeat offenders escalate
            return True
        return not b or b["bis"] <= time.time()


def _bremse_datei():
    return os.path.join(core.DATA, "bremse.json")


def _bremse_sichern():
    """the breaker survives a restart (the service restarts every few hours; a 404/410 or a dead model must not be retried from scratch each time)"""
    try:
        now = time.time()
        with _L:
            snap = {"%s\t%s" % k: v for k, v in BREAKER.items() if v["bis"] > now}
        tmp = _bremse_datei() + ".tmp"
        with open(tmp, "w") as f:
            json.dump(snap, f)
        os.replace(tmp, _bremse_datei())
    except (OSError, ValueError):
        pass


def _bremse_laden():
    try:
        now = time.time()
        with open(_bremse_datei()) as f:
            saved = json.load(f)
        for k, v in saved.items():
            p, m = k.split("\t", 1)
            if v.get("bis", 0) > now:
                BREAKER[(p, m)] = {"n": int(v.get("n", 1)), "bis": float(v["bis"]), "grund": str(v.get("grund", ""))}
    except (OSError, ValueError, KeyError, TypeError):
        pass


def bremse(p, m, status):
    """Immunsystem: 404/410 rest for 6 h, 429 for 90 s, other failures 30 s doubling up to 10 min (1 h after 8 failures in a row without a success)"""
    with _L:
        b = BREAKER.setdefault((p, m), {"n": 0, "bis": 0, "grund": ""})
        b["n"] += 1
        if status in (404, 410):
            b["bis"], b["grund"] = time.time() + 6 * 3600, 'not available'
        elif status == 429:
            b["bis"], b["grund"] = time.time() + 90, "Limit"
        else:
            b["bis"], b["grund"] = time.time() + min(3600 if b["n"] >= 8 else 600, 30 * 2 ** (b["n"] - 1)), 'Error %s' % status
    _bremse_sichern()


def gut(p, m):
    with _L:
        had = BREAKER.pop((p, m), None)
    if had:
        _bremse_sichern()


def key_waehlen(p, m=None):
    """a token of provider p that is not resting (neither as a whole nor for model m); None if all rest"""
    from . import schluesselwart                      # autonomous key warden: ledger, learned caps, least-in-flight, persisted rests
    return schluesselwart.select(p, m)


def limit(p, m, tok, sek=90):
    """a 429: the model rests, the key rests for that model; only when the same key is limited on two different models within a minute is the whole key resting"""
    from . import schluesselwart
    schluesselwart.merke(tok, p, m, 429, "", sek)
    h, now = core.token_hash(tok), time.time()
    sek = max(1, min(300, sek))
    with _L:
        KEYMODEL[(h, m)] = now + sek
        recent = [x for x in KEY429.get(h, []) if now - x[0] < 60] + [(now, m)]
        KEY429[h] = recent
        if len({x[1] for x in recent}) >= 2:
            KEYCOOL[h] = now + sek
    bremse(p, m, 429)


def key_ruhe(tok, sek=90):
    from . import schluesselwart
    schluesselwart.ruhe(tok, sek, "auth" if sek >= 3600 else "ruhe")
    KEYCOOL[core.token_hash(tok)] = time.time() + sek


def pool(c, klasse, n=6):
    """Wahl: ranked [(score, provider, model, mean seconds, tries)] that are free and have a usable key, with fallbacks when a class has no evidence yet"""
    vorrang = core.settings().get("vorrang", {"nvidia": 0.1})
    kette = {"tool": ["tool", "code", "reason"], "code": ["code", "reason"], "json": ["json", "code"], "de": ["de", "reason"], "long": ["long", "reason"]}.get(klasse, [klasse, "reason"])
    out, seen = [], set()
    for k in kette:
        for p, m, pr, nn, lat in core.rangfolge(c, k, None, 40):
            if (p, m) in seen or not frei(p, m) or not core.tokens_of(p):
                continue
            seen.add((p, m))
            out.append((pr + vorrang.get(p, 0.0) + (0.0 if k == klasse else -0.15), p, m, lat, nn))
        if len(out) >= n:
            break
    out.sort(reverse=True)
    return out[:n]


def kandidaten(c, klasse, n=6):
    """Wahl: ranked (provider, model) pairs that are free, have a usable key, with fallbacks when a class has no evidence yet"""
    return [(p, m) for _s, p, m, _l, _n in pool(c, klasse, n)]


def lerne(c, app, klasse, p, m, ok, lat, tin=0, tout=0, status=200):
    """Reflexion: log the request; a real outcome counts half as much as a probe in the class stats"""
    c.execute("INSERT INTO anfrage VALUES(?,?,?,?,?,?,?,?,?,?)", (time.time(), app, klasse, p, m, int(ok), lat, tin, tout, status))
    k = klasse if klasse in core.KLASSEN else "reason"
    c.execute("INSERT INTO klasse(provider, model, klasse, ok_n, n, lat_sum, last_ts) VALUES(?,?,?,?,0.5,?,?) ON CONFLICT(provider, model, klasse) DO UPDATE SET "
              "ok_n=ok_n+?, n=n+0.5, lat_sum=lat_sum+?, last_ts=?", (p, m, k, 0.5 * int(ok), lat * 0.5, time.time(), 0.5 * int(ok), lat * 0.5, time.time()))
    c.commit()
    entitaet.beobachte(c, p, m, klasse, ok, lat, status)   # smallH: the outcome counts for the entity that served this call


def drift(c):
    """a model whose last 10 real requests (>= 6 of them within 24 h) failed more than half of the time is probed again at once (probed=0 puts it first in the plan);
    the same model is not flagged again within 6 hours"""
    rows = c.execute("SELECT provider, model, COUNT(*), SUM(1-ok) FROM (SELECT provider, model, ok, ROW_NUMBER() OVER (PARTITION BY provider, model ORDER BY ts DESC) rn "
                     "FROM anfrage WHERE ts>?) WHERE rn<=10 GROUP BY 1, 2 HAVING COUNT(*)>=6 AND SUM(1-ok)*2>COUNT(*)", (time.time() - 86400,)).fetchall()
    n = 0
    for p, m, cnt, f in rows:
        tag = "%s/%s:" % (p, m)
        if c.execute("SELECT 1 FROM ereignis WHERE art='drift' AND text LIKE ? AND ts>?", (tag + "%", time.time() - 6 * 3600)).fetchone():
            continue
        c.execute("UPDATE modell SET probed=0 WHERE provider=? AND model=? AND probed>0", (p, m))
        core.ereignis(c, "drift", '%s: %d of the last %d real requests failed -> probe again' % (tag, f, cnt))
        n += 1
    c.commit()
    return n


def bericht(c):
    now = time.time()
    one = lambda q, *a: c.execute(q, a).fetchone()[0]  # noqa: E731
    anf = c.execute("SELECT app, COUNT(*), SUM(ok), SUM(tin), SUM(tout), AVG(lat) FROM anfrage WHERE ts>? GROUP BY app", (now - 86400,)).fetchall()
    prov = c.execute("SELECT provider, COUNT(*), SUM(ok), SUM(tin+tout) FROM anfrage WHERE ts>? GROUP BY provider", (now - 86400,)).fetchall()
    return {
        "organe": [
            {"name": "Sensor", "info": '%d Keys checked' % one("SELECT COUNT(*) FROM key"), "ts": one("SELECT MAX(checked) FROM key")},
            {"name": 'Catalog', "info": '%d models, %d omitted' % (one("SELECT COUNT(*) FROM modell"), one("SELECT COUNT(*) FROM modell WHERE gone>=3")),
             "ts": one("SELECT MAX(ts) FROM ereignis WHERE art='neue_modelle'")},
            {"name": 'Probes', "info": '%d samples, %d models tested' % (one("SELECT COUNT(*) FROM sonde"), one("SELECT COUNT(*) FROM modell WHERE n_try>0")),
             "ts": one("SELECT MAX(ts) FROM sonde")},
            {"name": 'Judge', "info": '%s evaluates German (%d judgments)' % (core.JUDGE[1].split("/")[-1], one("SELECT COUNT(*) FROM sonde WHERE judge IS NOT NULL")),
             "ts": one("SELECT MAX(ts) FROM sonde WHERE judge IS NOT NULL")},
            {"name": 'Classifier', "info": 'Rules', "ts": None},
            {"name": 'Choice', "info": 'Thompson over probes + live operation, priority %s' % json.dumps(core.settings().get("vorrang", {"nvidia": 0.1})),
             "ts": one("SELECT MAX(ts) FROM anfrage")},
            {"name": "Immune system", "info": '%d models idle, %d keys idle' % (sum(1 for b in BREAKER.values() if b["bis"] > now), sum(1 for t in KEYCOOL.values() if t > now)), "ts": None},
            {"name": "Reflexion", "info": '%d real requests learned, %d drift findings' % (one("SELECT COUNT(*) FROM anfrage"), one("SELECT COUNT(*) FROM ereignis WHERE art='drift'")),
             "ts": one("SELECT MAX(ts) FROM ereignis WHERE art='drift'")},
        ],
        "anwendungen": [{"app": a, "n": n, "ok": int(o or 0), "tin": int(i or 0), "tout": int(u or 0), "lat": round(lt or 0, 1)} for a, n, o, i, u, lt in anf],
        "anbieter": [{"provider": p, "n": n, "ok": int(o or 0), "tokens": int(t or 0)} for p, n, o, t in prov],
        "ruhende": [{"modell": "%s/%s" % k, "grund": b["grund"], "noch_s": int(b["bis"] - now)} for k, b in BREAKER.items() if b["bis"] > now],
        "ereignisse": [{"ts": t, "art": a, "text": x} for t, a, x in c.execute("SELECT ts, art, text FROM ereignis ORDER BY ts DESC LIMIT 40")],
    }


_WCACHE = {}          # (class, allowed) -> (ts, result): last good ranking, served when the live computation fails (rescan, DB busy)


def waehle_fuer(c, klasse, erlaubt=None, explore=False, mit_fehlern=False):
    """FranKenstein link (Vorstufe / Machine God thinker): OMNI ranks the caller's allowed (provider, model) pairs for one class.
    Default = a STABLE best-first order (p desc, latency asc, model, provider): the same call returns the same first model until the data change.
    explore=True returns OMNI's exploratory Thompson order instead (different on every call). Models resting in the breaker are listed in "ruhend";
    models whose last probe failed are listed in "fehler" (with mit_fehlern=True they stay in "rang", last, like before); providers without a chat
    endpoint (test stub 't') are never ranked. Allowed models without any evidence here are named in "ohne_beleg".
    If the live computation fails (DB busy while a scan runs, fd shortage ...) the last good result for the same request is served with "cached": true.
    -> {"klasse", "rang": [{provider, model, p, n, lat, status}], "ruhend", "fehler", "ohne_beleg", "explore", "cached"}"""
    k = klasse if klasse in core.KLASSEN else "reason"
    ok_set = {(str(x[0]), str(x[1])) for x in (erlaubt or []) if isinstance(x, (list, tuple)) and len(x) == 2}
    key = (k, tuple(sorted(ok_set)), bool(explore), bool(mit_fehlern))
    try:
        out = _waehle(c, k, ok_set, bool(explore), bool(mit_fehlern))
    except Exception:  # noqa: BLE001
        with _L:
            hit = _WCACHE.get(key)
        if not hit:
            raise
        return {**hit[1], "cached": True, "cached_age_s": int(time.time() - hit[0])}
    with _L:
        _WCACHE[key] = (time.time(), out)
        if len(_WCACHE) > 64:
            _WCACHE.pop(min(_WCACHE, key=lambda x: _WCACHE[x][0]), None)
    return {**out, "cached": False}


def _waehle(c, k, ok_set, explore, mit_fehlern):
    st = {(r[0], r[1]): r[2] for r in c.execute("SELECT provider, model, status FROM modell")}
    rang = [r for r in core.rangfolge(c, k, None, 500, explore=explore) if not ok_set or (r[0], r[1]) in ok_set]
    ruhend = [{"provider": r[0], "model": r[1]} for r in rang if not frei(r[0], r[1])]
    rang = [r for r in rang if frei(r[0], r[1])]
    bad = [r for r in rang if st.get((r[0], r[1])) == "fehler"]
    if mit_fehlern:
        rang.sort(key=lambda r: st.get((r[0], r[1])) == "fehler")      # stable: failed-probe models last
    else:
        rang = [r for r in rang if st.get((r[0], r[1])) != "fehler"]
    seen = {(r[0], r[1]) for r in rang + bad} | {(x["provider"], x["model"]) for x in ruhend}
    row = lambda r: {"provider": r[0], "model": r[1], "p": r[2], "n": r[3], "lat": r[4], "status": st.get((r[0], r[1]))}  # noqa: E731
    return {"klasse": k, "rang": [row(r) for r in rang], "ruhend": ruhend, "fehler": [] if mit_fehlern else [row(r) for r in bad],
            "ohne_beleg": [list(x) for x in sorted(ok_set - seen)], "explore": explore}


def lerne_extern(c, d):
    """FranKenstein link: a real outcome from an outside caller (Vorstufe call, Machine God task) enters the class stats like proxy
    traffic (half weight, via lerne). Only known models, known classes, app names [a-z0-9_-]. -> (ok, error)"""
    k = d.get("klasse")
    p, m = str(d.get("provider") or ""), str(d.get("model") or "")
    app = re.sub(r"[^a-z0-9_-]", "", str(d.get("app") or "").lower())[:40]
    if k not in core.KLASSEN or not app or not c.execute("SELECT 1 FROM modell WHERE provider=? AND model=?", (p, m)).fetchone():
        return False, "klasse, app and a known provider/model required"
    try:
        lat = max(0.0, min(3600.0, float(d.get("lat_s") or 0)))
    except (TypeError, ValueError):
        lat = 0.0
    ok = d.get("ok") is True
    lerne(c, "ext-" + app, k, p, m, ok, lat, 0, 0, 200 if ok else 599)
    return True, ""


_bremse_laden()
