"""smallh_router: model `omnipool-smallh`. A small fast model (through the smallH gate) decides the class and the role of a request;
the normal ranking (waehle_kandidaten) and the gate/caps path (beschaffe) then serve it. Fail-open: any problem falls back to gehirn.klassifiziere.
Roles follow Machine God's role table: head=code, vorstufe=json, okulus=reason (de/long/tool map to the nearest)."""
import json, os, re, threading
from . import core, gehirn

NAME = "omnipool-smallh"
ROLE = {"code": "head", "json": "vorstufe", "reason": "okulus", "de": "okulus", "long": "okulus", "tool": "head"}
WAIT = 6.0


def ist_modell(name):
    return str(name or "") == NAME


_ZWANG_AUS = os.path.expanduser("~/.local/share/omnipool/SMALLH_ZWANG_AUS")
_LLM_NAMEN = ("", NAME, "omnipool-auto")        # only these let the small model pick the class; explicit class/provider models keep theirs
ZWANG = {"requests": 0, "llm_decided": 0, "heuristic": 0}


def erzwungen(name):
    """smallH is the only exit: every chat request is served through it (role assigned, answer checked) unless the switch file exists."""
    n = str(name or "")
    if os.path.exists(_ZWANG_AUS) or n.startswith("chatgpt/") or n == "omnipool-simple" or n.startswith("switchyard"):
        return False
    return True


ROLLENTEXT = {
    "head": "Role: senior engineer. Give correct, minimal, runnable code; state assumptions; no filler.",
    "vorstufe": "Role: structured-output worker. Answer exactly in the requested format (valid JSON when JSON is asked); no prose around it.",
    "okulus": "Role: careful analyst. Reason from the given facts, say what is unknown instead of guessing, keep it short.",
}


def rolle_einpraegen(ob, role):
    """Add the role line to the first system message (or create one). Never touches tool definitions or user text; a caller's own system text stays first-class."""
    txt = ROLLENTEXT.get(role)
    msgs = list(ob.get("messages") or [])
    if not txt or not msgs:
        return ob
    if msgs[0].get("role") == "system" and isinstance(msgs[0].get("content"), str):
        if txt in msgs[0]["content"]:
            return ob
        msgs[0] = {**msgs[0], "content": msgs[0]["content"] + "\n\n" + txt}
    else:
        msgs.insert(0, {"role": "system", "content": txt})
    return {**ob, "messages": msgs}


def llm_entscheidet(name):
    return str(name or "") in _LLM_NAMEN


def _prompt(last):
    return ("Pick the class of this request. Classes: code (programming), json (structured output), de (German conversation), "
            "reason (analysis, planning, general), long (needs a huge context), tool (calls tools). "
            'Reply only {"klasse":"<class>","schwer":<0-3>,"why":"<5 words>"}.\n\nREQUEST:\n' + last[:1500])


def parse_antwort(txt):
    """Parse smallH answer -> (klasse, schwer|None). Validates klasse against core.KLASSEN and schwer in 0..3."""
    if not isinstance(txt, str):
        return "", None
    try:
        data = json.loads(txt)
    except (json.JSONDecodeError, ValueError):
        # Try to extract JSON from noise
        m = re.search(r'\{.*\}', txt, re.S)
        if not m:
            return "", None
        try:
            data = json.loads(m.group(0))
        except (json.JSONDecodeError, ValueError):
            return "", None
    k = str(data.get("klasse", "")).lower()
    if k not in core.KLASSEN:
        return "", None
    schwer = data.get("schwer")
    if schwer is not None:
        try:
            schwer = int(schwer)
            if schwer < 0 or schwer > 3:
                schwer = None
        except (TypeError, ValueError):
            schwer = None
    return k, schwer


def entscheide(c, ob, hole):
    """-> (klasse, why, role, schwer). hole(cands, body) = beschaffe result tuple (js, p, m, t0) or (None, errors). schwer = difficulty 0..3 or None."""
    base, why0 = gehirn.klassifiziere({**ob, "model": "omnipool-auto"}, "auto")
    if why0 in ("Tools in call", "very long context"):
        return base, "smallh: " + why0, ROLE.get(base, "okulus"), None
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
    k, schwer = parse_antwort(txt)
    if k not in core.KLASSEN:
        return base, "smallh fallback (%s): %s" % (out.get("err") or ("timeout" if t.is_alive() else "no class"), why0), ROLE.get(base, "okulus"), None
    w = re.search(r'"why"\s*:\s*"([^"]{1,60})"', txt)
    return k, "smallh: " + (w.group(1) if w else "decided"), ROLE.get(k, "okulus"), schwer


def tier_fuer(ob, klasse, schwer):
    """Return capability tier 0..3. Tools in ob or class tool/reason/code => at least 2; schwer given and larger wins."""
    # Base tier from class
    if klasse in ("tool", "reason", "code"):
        base = 2
    elif klasse in ("json", "de", "long"):
        base = 1
    else:
        base = 1
    # Tools in request -> at least tier 2
    if ob.get("tools"):
        base = max(base, 2)
    # smallH difficulty overrides if higher
    if schwer is not None:
        base = max(base, schwer)
    return min(max(base, 0), 3)


# ---------------------------------------------------------------- verified serving (non-stream): look at the answer, not only at the HTTP code
import time
STATUS = {"requests": 0, "ok_first": 0, "recovered": 0, "failed": 0, "bad": {}, "strikes": {}, "since": time.time()}
_L = threading.Lock()
_REFUSE = re.compile(r"^(i('m| am) (sorry|unable)|i can(no|')t (help|assist|comply)|sorry,? (but )?i|as an ai)", re.I)


def _fence(t):
    m = re.match(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", t, re.S)
    return m.group(1) if m else t


def _has_tool_evidence(ob):
    """Check if conversation has any role=tool message."""
    msgs = ob.get("messages") or []
    return any(m.get("role") == "tool" for m in msgs)


_ASKS = re.compile(r"\b(verif|check|prüf|pruef|link|url|source|quelle|confirm|validate)", re.I)


def _asks_verification(ob):
    """only requests that ask for checking can fail the grounding test; an ordinary chat that says 'confirmed' must not be penalised"""
    msgs = ob.get("messages") or []
    last = next((gehirn._text(m.get("content")) for m in reversed(msgs) if m.get("role") == "user"), "")
    return bool(_ASKS.search(last))


def _is_verification_claim(txt):
    """Check if text claims verification/confirmation/HTTP 200/checked against sources, but not a negation."""
    if not isinstance(txt, str):
        return False
    t = txt.lower()
    # Negation patterns - honest "could not verify" etc.
    if re.search(r"(could not|cannot|can't|unable to|failed to|did not|didn't)\s+(verify|confirm|check)", t):
        return False
    if re.search(r"\b(unverified|not verified|unconfirmed|not confirmed)\b", t):
        return False
    # Positive verification claims
    patterns = [
        r"\bverified\b",
        r"\bconfirmed\b",
        r"http\s*200",
        r"\bchecked against\b",
        r"\bvalidated\b",
        r"\bcorroborated\b",
    ]
    return any(re.search(p, t) for p in patterns)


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
    # Ungrounded verification claim: answer claims verified/confirmed/HTTP 200/checked but no tool evidence in conversation
    if _asks_verification(ob) and _is_verification_claim(txt) and not _has_tool_evidence(ob):
        return "ungrounded verification claim"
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
