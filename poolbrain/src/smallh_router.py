"""smallh_router: model `omnipool-smallh`. A small fast model (through the smallH gate) decides the class and the role of a request;
the normal ranking (waehle_kandidaten) and the gate/caps path (beschaffe) then serve it. Fail-open: any problem falls back to gehirn.klassifiziere.
Roles follow Machine God's role table: head=code, vorstufe=json, okulus=reason (de/long/tool map to the nearest)."""
import json, re, threading
from . import core, gehirn

NAME = "omnipool-smallh"
ROLE = {"code": "head", "json": "vorstufe", "reason": "okulus", "de": "okulus", "long": "okulus", "tool": "head"}
WAIT = 6.0


def ist_modell(name):
    return str(name or "") == NAME


def _prompt(last):
    return ("Pick the class of this request. Classes: code (programming), json (structured output), de (German conversation), "
            "reason (analysis, planning, general), long (needs a huge context), tool (calls tools). "
            'Reply only {"klasse":"<class>","why":"<5 words>"}.\n\nREQUEST:\n' + last[:1500])


def entscheide(c, ob, hole):
    """-> (klasse, why, role). hole(cands, body) = beschaffe result tuple (js, p, m, t0) or (None, errors)."""
    base, why0 = gehirn.klassifiziere({**ob, "model": "omnipool-auto"}, "auto")
    if why0 in ("Tools in call", "very long context"):
        return base, "smallh: " + why0, ROLE.get(base, "okulus")
    msgs = ob.get("messages") or []
    last = next((gehirn._text(m.get("content")) for m in reversed(msgs) if m.get("role") == "user"), "")
    out = {}

    def run():
        try:
            cands = gehirn.kandidaten(c, "json", 3)
            r = hole(cands, {"messages": [{"role": "user", "content": _prompt(last)}], "max_tokens": 60, "temperature": 0})
            out["txt"] = (r[0]["choices"][0]["message"].get("content") or "") if r and r[0] else ""
        except Exception as e:  # noqa: BLE001
            out["err"] = str(e)[:80]
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(WAIT)
    txt = out.get("txt") or ""
    m = re.search(r'"klasse"\s*:\s*"(\w+)"', txt) or re.search(r"\b(code|json|de|reason|long|tool)\b", txt)
    k = m.group(1).lower() if m else ""
    if k not in core.KLASSEN:
        return base, "smallh fallback (%s): %s" % (out.get("err") or ("timeout" if t.is_alive() else "no class"), why0), ROLE.get(base, "okulus")
    w = re.search(r'"why"\s*:\s*"([^"]{1,60})"', txt)
    return k, "smallh: " + (w.group(1) if w else "decided"), ROLE.get(k, "okulus")


# ---------------------------------------------------------------- verified serving (non-stream): look at the answer, not only at the HTTP code
import time
STATUS = {"requests": 0, "ok_first": 0, "recovered": 0, "failed": 0, "bad": {}, "strikes": {}, "since": time.time()}
_L = threading.Lock()
_REFUSE = re.compile(r"^(i('m| am) (sorry|unable)|i can(no|')t (help|assist|comply)|sorry,? (but )?i|as an ai)", re.I)


def _fence(t):
    m = re.match(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", t, re.S)
    return m.group(1) if m else t


def pruefe(ob, js):
    """-> '' when the answer looks usable, else a short reason. Rules only, no model opinion."""
    try:
        msg = js["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return "malformed response"
    if msg.get("tool_calls"):
        for tc in msg["tool_calls"]:
            try:
                json.loads(tc["function"]["arguments"] or "{}")
            except (KeyError, TypeError, ValueError):
                return "tool call arguments are not JSON"
        return ""
    txt = msg.get("content") or ""
    if not isinstance(txt, str) or not txt.strip():
        return "empty"
    if len(txt) < 160 and _REFUSE.search(txt.strip()):
        return "refusal"
    if re.search(r"(.{12,60}?)\1{7,}", txt, re.S):
        return "degenerate repetition"
    rf = (ob.get("response_format") or {}).get("type") if isinstance(ob.get("response_format"), dict) else ""
    if rf in ("json_object", "json_schema"):
        try:
            json.loads(_fence(txt))
        except ValueError:
            return "not valid JSON"
    return ""


def bediene(c, cands, ob, klasse, fetch, bestraft, budget=100.0):
    """fetch([(p,m)]) -> beschaffe tuple; bestraft(p,m) tells the ranking that this answer was bad.
    Walks the ranked candidates one by one, checks every answer, then widens to the neighbouring classes. A bad-but-non-empty answer is kept as the last resort.
    -> (result tuple, info dict)"""
    t0 = time.time()
    tried, notes, fallback = set(), [], None
    with _L:
        STATUS["requests"] += 1
    wide = list(cands)
    for k in ("reason", "code", "json"):
        if k != klasse:
            wide += [x for x in gehirn.kandidaten(c, k, 4) if x not in wide]
    for n, cand in enumerate(wide):
        if time.time() - t0 > budget or cand in tried:
            continue
        tried.add(cand)
        r = fetch([cand])
        if not r or r[0] is None:
            notes.append("%s/%s: %s" % (cand[0], cand[1], (r[1][:1] or ["no answer"])[0][:60] if r else "no answer"))
            continue
        why = pruefe(ob, r[0])
        if not why:
            with _L:
                STATUS["ok_first" if n == 0 else "recovered"] += 1
            return r, {"tries": n + 1, "notes": notes}
        notes.append("%s/%s: %s" % (cand[0], cand[1], why))
        with _L:
            STATUS["bad"][why] = STATUS["bad"].get(why, 0) + 1
            k = "%s/%s" % cand
            STATUS["strikes"][k] = STATUS["strikes"].get(k, 0) + 1
        try:
            bestraft(*cand)
        except Exception:  # noqa: BLE001
            pass
        if why != "empty" and fallback is None:
            fallback = r
    with _L:
        STATUS["failed"] += 1
    if fallback is not None:
        return fallback, {"tries": len(tried), "notes": notes + ["served the best bad answer"]}
    return (None, notes or ["no candidate answered"]), {"tries": len(tried), "notes": notes}
