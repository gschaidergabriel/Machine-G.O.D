import json
import os
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple

from . import core

KEYS: Dict[str, Dict[str, Any]] = {}
MODELREST: Dict[Tuple[str, str], float] = {}
INFLIGHT: Dict[str, int] = {}
_geladen = [False]
_ai_log: List[Any] = []
AUS = "WART_AUS"

_lock = threading.RLock()
_last_save = 0.0
_save_interval = 5.0

_QUOTA_WORDS = ("daily", "per day", "quota", "billing", "credit", "insufficient")


def _h8(tok: str) -> str:
    return core.token_hash(tok)


def _now() -> float:
    return time.time()


def _ensure_key(h8: str, provider: str) -> Dict[str, Any]:
    if h8 not in KEYS:
        KEYS[h8] = {
            "calls": 0,
            "ok": 0,
            "r429": 0,
            "auth": 0,
            "e5xx": 0,
            "e0": 0,
            "consec": 0,
            "rest": 0.0,
            "why": "",
            "cap": 60.0,
            "win": [],
            "sondiert": 0.0,
            "models429": {},
            "p": provider,
            "status": "unknown",
            "last_text": "",
        }
    return KEYS[h8]


def _prune_win(h8: str) -> None:
    k = KEYS[h8]
    cutoff = _now() - 60.0
    k["win"] = [t for t in k["win"] if t > cutoff]


def _load_from_db(c: sqlite3.Connection) -> None:
    cur = c.execute("SELECT h8, data FROM keyledger")
    for h8, data in cur.fetchall():
        try:
            d = json.loads(data)
            KEYS[h8] = d
        except Exception:
            pass


def _save_to_db(c: sqlite3.Connection, force: bool = False) -> None:
    global _last_save
    _laden()  # ensure tables exist
    now = _now()
    if not force and now - _last_save < _save_interval:
        return
    _last_save = now
    rows = [(h8, json.dumps(d), now) for h8, d in KEYS.items()]
    c.executemany("INSERT OR REPLACE INTO keyledger(h8, data, ts) VALUES (?, ?, ?)", rows)
    c.commit()


def _laden() -> None:
    c = core.db()
    try:
        c.execute(
            "CREATE TABLE IF NOT EXISTS keyledger(h8 TEXT PRIMARY KEY, data TEXT, ts REAL)"
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS ereignis(ts REAL, art TEXT, payload TEXT)"
        )
        c.commit()
        if _geladen[0]:
            return
        _load_from_db(c)
        _geladen[0] = True
    finally:
        c.close()


def distinct(provider: str) -> List[str]:
    _laden()
    seen = set()
    out = []
    for tok in core.tokens_of(provider):
        h = _h8(tok)
        if h not in seen:
            seen.add(h)
            out.append(tok)
    return out


def select(provider: str, model: str) -> Optional[str]:
    _laden()
    toks = distinct(provider)
    if not toks:
        return None
    now = _now()
    candidates = []
    for tok in toks:
        h = _h8(tok)
        k = _ensure_key(h, provider)
        if k["rest"] > now:
            continue
        if os.path.exists(AUS):
            pass
        else:
            if MODELREST.get((h, model), 0) > now:
                continue
        load = len([t for t in k["win"] if t > now - 60])
        inflight = INFLIGHT.get(h, 0)
        penalty = 1000 if load >= k["cap"] else 0
        candidates.append((inflight + penalty, load, random.random(), tok))
    if not candidates:
        return None
    candidates.sort()
    tok = candidates[0][3]
    h = _h8(tok)
    k = _ensure_key(h, provider)
    k["win"].append(now)
    INFLIGHT[h] = INFLIGHT.get(h, 0) + 1
    return tok


@contextmanager
def benutzt(tok: str):
    h = _h8(tok)
    INFLIGHT[h] = INFLIGHT.get(h, 0) + 1
    try:
        yield
    finally:
        INFLIGHT[h] = max(0, INFLIGHT.get(h, 0) - 1)


def merke(tok: str, provider: str, model: str, status: int, text: str = "", retry_after: Optional[int] = None) -> None:
    _laden()
    h = _h8(tok)
    k = _ensure_key(h, provider)
    now = _now()
    k["calls"] += 1
    k["last_text"] = text
    k["status"] = str(status)
    _prune_win(h)

    if status == 200:
        k["ok"] += 1
        k["consec"] = 0
        if k["win"] and now - k["win"][0] > 600:
            k["cap"] = min(k["cap"] * 1.1, 10000)
    elif status == 429:
        k["r429"] += 1
        k["consec"] += 1
        k["models429"][model] = now
        recent_models = [m for m, t in k["models429"].items() if t > now - 60]
        ra = retry_after if retry_after is not None else 15 * (2 ** (k["consec"] - 1))
        ra = min(ra, 600)
        MODELREST[(h, model)] = now + ra
        k["cap"] = max(2, len([t for t in k["win"] if t > now - 60]))
        quota = any(w in text.lower() for w in _QUOTA_WORDS)
        if len(set(recent_models)) >= 2 or k["consec"] >= 3 or quota:
            k["rest"] = now + (3601 if quota else max(ra, 60))
            k["why"] = "quota" if quota else "multi_model_429"
    elif status in (401, 402, 403):
        k["auth"] += 1
        k["rest"] = now + 3600
        k["why"] = "auth"
    elif status >= 500 or status == 0:
        k["e5xx" if status >= 500 else "e0"] += 1
        k["consec"] += 1
        if k["consec"] >= 6:
            k["rest"] = now + 120
            k["why"] = "server_error"
    else:
        k["consec"] = 0

    c = core.db()
    try:
        _save_to_db(c)
    finally:
        c.close()


def ruhe(tok: str, sek: int, why: str) -> None:
    _laden()
    h = _h8(tok)
    k = _ensure_key(h, KEYS.get(h, {}).get("p", ""))
    k["rest"] = _now() + sek
    k["why"] = why
    c = core.db()
    try:
        _save_to_db(c, force=True)
    finally:
        c.close()


def sichern(force: bool = False) -> None:
    _laden()
    c = core.db()
    try:
        _save_to_db(c, force=force)
    finally:
        c.close()


def sondiere(provider: str, tok: str) -> int:
    url = core.chat_url(provider)
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")] + "/models"
    else:
        url = url.rstrip("/") + "/models"
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except Exception as e:
        return getattr(e, "code", 0)


def zyklus(c: sqlite3.Connection, ask) -> List[str]:
    _laden()
    notes = []
    now = _now()
    for p0 in list(core.TC.FREE):                         # every configured key gets a ledger row, so never-called keys are probed too
        for t0 in distinct(p0):
            _ensure_key(_h8(t0), p0)
    providers = set(k["p"] for k in KEYS.values())
    for provider in providers:
        provider_keys = [h for h, k in KEYS.items() if k["p"] == provider]
        for h in provider_keys:
            k = KEYS[h]
            if k["sondiert"] == 0 or (k["why"] == "auth" and now - k["sondiert"] > 600):
                tok = next((t for t in core.tokens_of(provider) if _h8(t) == h), None)
                if tok:
                    status = sondiere(provider, tok)
                    k["sondiert"] = now
                    if status == 200:
                        if k["why"] in ("", "auth", "server_error"):      # a probe proves the key is valid, not that a 429/quota rest is over
                            k["rest"] = 0.0
                            k["why"] = ""
                        k["status"] = "ok"
                        notes.append(f"{h[:8]} revived")
                    elif status in (401, 403):
                        k["rest"] = now + 3600
                        k["why"] = "auth"
                        k["status"] = "dead"
                    c.execute(
                        "UPDATE key SET status=?, checked=? WHERE hash8=? AND provider=?",
                        ("ok" if k["status"] == "ok" else "invalid" if k["status"] == "dead" else "unknown", now, h, provider),
                    )
        c.commit()

        resting = [h for h in provider_keys if KEYS[h]["rest"] > now]
        limited_recent = [
            h
            for h in provider_keys
            if any(t > now - 600 for t in KEYS[h]["models429"].values())
        ]
        if (len(resting) == len(provider_keys) or len(limited_recent) >= 3) and ask:
            known_h8 = set(provider_keys)
            day = [t for t in _ai_log if now - t < 86400]
            if len(day) >= 12 or (day and now - day[-1] < 300):
                continue
            _ai_log.append(now)
            ev = [{"h8": h, "calls": KEYS[h]["calls"], "r429": KEYS[h]["r429"], "auth": KEYS[h]["auth"], "rest_s": max(0, int(KEYS[h]["rest"] - now)), "why": KEYS[h]["why"], "last": KEYS[h]["last_text"][:120]} for h in known_h8]
            body = {"messages": [{"role": "system", "content": "You are the key warden of a free-API pool. JSON only."}, {"role": "user", "content": "Provider %s keys: %s. Reply with a JSON array of {\"h8\":id,\"action\":\"rest\"|\"revive\"|\"keep\",\"rest_s\":0-1800}." % (provider, json.dumps(ev))}], "max_tokens": 500, "temperature": 0.1}
            try:
                text, model = ask(body, "json")
                a, b = text.find("["), text.rfind("]")
                verdicts = json.loads(text[a:b + 1])
                for v in verdicts:
                    h8 = v.get("h8")
                    action = v.get("action")
                    rest_s = min(int(v.get("rest_s", 0)), 1800)
                    if h8 not in known_h8:
                        continue
                    if action == "rest":
                        KEYS[h8]["rest"] = now + rest_s
                        KEYS[h8]["why"] = "ai"
                    elif action == "revive" and KEYS[h8]["why"] != "auth":
                        KEYS[h8]["rest"] = 0.0
                        KEYS[h8]["why"] = ""
                    c.execute("INSERT INTO ereignis(ts, art, text) VALUES (?, ?, ?)", (now, "schluessel", "AI %s: %s" % (provider, json.dumps(v)[:200])))
            except Exception:
                pass
            c.commit()
    return notes


def schleife(dbfn, askfn) -> None:
    while True:
        time.sleep(60)
        try:
            c = dbfn()
            zyklus(c, askfn(c))
        except Exception:
            pass


def status() -> Dict[str, Any]:
    _laden()
    now = _now()
    out = {}
    for h, k in KEYS.items():
        load60 = len([t for t in k["win"] if t > now - 60])
        resting_s = max(0.0, k["rest"] - now) if k["rest"] > now else 0.0
        out[h] = {
            "provider": k["p"],
            "slots": sum(1 for t in core.tokens_of(k["p"]) if _h8(t) == h),
            "calls": k["calls"],
            "ok": k["ok"],
            "r429": k["r429"],
            "auth": k["auth"],
            "e5xx": k["e5xx"],
            "e0": k["e0"],
            "consec": k["consec"],
            "resting_s": resting_s,
            "cap_rpm": k["cap"],
            "load_60s": load60,
            "in_flight": INFLIGHT.get(h, 0),
        }
    dup = {}
    for provider in set(k["p"] for k in KEYS.values()):
        h8s = [_h8(t) for t in core.tokens_of(provider)]
        for h in set(h8s):
            cnt = h8s.count(h)
            if cnt > 1:
                dup.setdefault(provider, {})[h] = cnt
    return {"keys": [{"h8": h, **v} for h, v in sorted(out.items(), key=lambda x: (x[1]["provider"], x[0]))], "duplicate_slots": dup, "ai_calls_24h": len([t for t in _ai_log if isinstance(t, float) and now - t < 86400])}
