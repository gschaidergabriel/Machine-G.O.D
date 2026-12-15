"""Switchyard-style routing for agent sessions (model name `omnipool-switchyard`).

Idea taken from NVIDIA NeMo Switchyard (Apache-2.0, https://github.com/NVIDIA-NeMo/Switchyard): an agent run alternates between mechanical work that a fast model can
carry and exploration or error recovery that needs the strongest model. This module reimplements the *stage router* from its public documentation in stdlib Python;
no Switchyard code or binary is used.

Per request it reads the tool-result history of the conversation, scores signals in two directions and picks a tier:
  capable   error severity, a failed fix (fail -> edit -> fail), spinning (the same call again and again), exploring (long run of reads/plans without a write), repeated failures
  efficient production (share of writes/edits), clean production (writes without an error), passing tests
Each signal counts 0.5 toward tanh, so one maxed signal gives about 0.46 confidence; a decision needs `threshold` (default 0.5). Ambiguous turns follow the picker default
(efficient_first or capable_first). Holds keep a tier for N follow-up requests of the same session (-1 pins it).
The tiers are not fixed models but views on omnipool's ranking: capable = best evidence, efficient = fast models whose score is within `spread` of the best.
If every model of the chosen tier fails, the other tier is tried (the normal failover of the pool)."""
import hashlib
import json
import math
import os
import re
import threading
import time
from collections import deque

from . import core, gehirn

NAMES = {"omnipool-switchyard": None, "omnipool-switchyard-efficient": "efficient", "omnipool-switchyard-capable": "capable"}
DEFAULT = {"an": True, "picker": "efficient_first", "threshold": 0.5, "capable_hold": 2, "efficient_hold": 0, "window": 8, "spread": 0.75, "compaction_override": True, "judge": False, "judge_ttl": -1, "rotate": 3, "trace": True,
           "weights": {"severity": 1.0, "spinning": 1.0, "exploring": 1.0, "failed_fix": 2.0, "production": 1.5, "clean": 1.2, "tests_pass": 0.8}}
LIMITS = {"threshold": (0.1, 0.95), "capable_hold": (-1, 20), "efficient_hold": (-1, 20), "window": (3, 20), "spread": (0.3, 1.0), "judge_ttl": (-1, 50), "rotate": (1, 6)}
_L = threading.Lock()
SESS = {}                       # session id -> {"last": tier, "hold": [tier, remaining], "ts": float}
LOG = deque(maxlen=200)
COUNT = {"efficient": 0, "capable": 0}

WRITE = re.compile(r"write|edit|patch|apply|replace|create|insert|notebook|save|delete|remove|rename|move", re.I)
READ = re.compile(r"read|view|\bcat\b|open|glob|grep|search|find|\bls\b|list|fetch|get_|show|tree|lookup", re.I)
PLAN = re.compile(r"todo|plan|think|task", re.I)
SHELL = re.compile(r"bash|shell|exec|run|terminal|command|powershell", re.I)
SHELL_WRITES = re.compile(r"\bsed\s+-i|\btee\b|>>?\s*\S|\bgit\s+(apply|commit|checkout|merge)\b|\bpatch\b|\bmv\b|\bcp\b|\bmkdir\b|\bpip\s+install|\bnpm\s+install", re.I)
TESTCMD = re.compile(r"pytest|unittest|\bnpm\s+(run\s+)?test|\bcargo\s+test|\bgo\s+test|\bmake\s+test|\btox\b|\bjest\b|\bmocha\b|\bctest\b", re.I)
CRIT = re.compile(r"Traceback \(most recent call last\)|panicked at|Segmentation fault|SyntaxError|command not found|Permission denied|fatal:|IndentationError|Cannot find module", re.I)
ERR = re.compile(r"\berror\b|\bFAILED\b|\bfailed\b|exit (code|status)[: ]+[1-9]|AssertionError|\bException\b|not found|No such file", re.I)
PASS = re.compile(r"\b\d+ passed\b|\ball tests passed\b|\bTests? passed\b|\bOK\b\s*$|\b0 failed\b", re.I | re.M)


def _file():
    return os.path.join(core.DATA, "switchyard.json")


def config():
    try:
        d = json.load(open(_file()))
    except (OSError, ValueError):
        d = {}
    out = dict(DEFAULT)
    for k, v in d.items():
        if k in DEFAULT:
            out[k] = v
    return _clean(out)


def _clean(d):
    out = dict(DEFAULT)
    out["an"] = bool(d.get("an", True))
    out["compaction_override"] = bool(d.get("compaction_override", True))
    out["judge"] = bool(d.get("judge", DEFAULT["judge"]))
    out["trace"] = bool(d.get("trace", True))
    w = d.get("weights") if isinstance(d.get("weights"), dict) else {}
    out["weights"] = {}
    for k, dv in DEFAULT["weights"].items():
        try:
            out["weights"][k] = max(0.0, min(3.0, float(w.get(k, dv))))
        except (TypeError, ValueError):
            out["weights"][k] = dv
    out["picker"] = d.get("picker") if d.get("picker") in ("efficient_first", "capable_first") else "efficient_first"
    for k, (lo, hi) in LIMITS.items():
        try:
            v = float(d.get(k, DEFAULT[k]))
        except (TypeError, ValueError):
            v = DEFAULT[k]
        out[k] = max(lo, min(hi, v)) if k in ("threshold", "spread") else int(max(lo, min(hi, v)))
    return out


def save(d):
    cfg = _clean({**config(), **{k: v for k, v in d.items() if k in DEFAULT}})      # weights replace as a whole dict; missing keys keep their defaults
    os.makedirs(core.DATA, mode=0o700, exist_ok=True)
    fd = os.open(_file() + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=1)
    os.replace(_file() + ".tmp", _file())
    return cfg


def ist_modell(name):
    return str(name or "") in NAMES


# ------------------------------------------------------------------ signals from the tool-result history
def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(x.get("text", "") if isinstance(x, dict) else str(x) for x in c)
    return "" if c is None else str(c)


def operationen(msgs):
    """OpenAI-format messages -> [(kind, error, critical, tests_passed, call_key)] for every tool result, oldest first. kind: write|read|plan|shell|test|other"""
    calls = {}
    for m in msgs or []:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                f = tc.get("function") or {}
                calls[tc.get("id")] = (str(f.get("name", "")), str(f.get("arguments", "")))
    ops = []
    for m in msgs or []:
        if m.get("role") != "tool":
            continue
        name, args = calls.get(m.get("tool_call_id"), ("", ""))
        txt = _text(m.get("content"))[:6000]
        if PLAN.search(name):
            kind = "plan"
        elif WRITE.search(name):
            kind = "write"
        elif SHELL.search(name):
            kind = "test" if TESTCMD.search(args) else "write" if SHELL_WRITES.search(args) else "shell"
        elif READ.search(name):
            kind = "read"
        else:
            kind = "other"
        ran = kind in ("write", "shell", "test", "other")                    # read/search/plan output is content, never an error signal
        crit = ran and bool(CRIT.search(txt))
        err = ran and (crit or bool(ERR.search(txt)))
        ok_test = kind == "test" and not err and bool(PASS.search(txt))
        ops.append((kind, err, crit, ok_test, hashlib.sha1((name + "\0" + args).encode("utf-8", "replace")).hexdigest()[:12]))
    return ops


def signale(ops, window):
    """-> dict with the scored signals (all in 0..1 except production) and the hard override flag"""
    w = ops[-window:]
    if not w:
        return None
    crit = sum(1 for o in w if o[2])
    err = sum(1 for o in w if o[1] and not o[2])
    sev = min(1.0, (crit + 0.5 * err) / 2.0)
    keys = [o[4] for o in w if o[0] in ("shell", "test", "other", "read")]
    spin = 1.0 if any(keys.count(k) >= 3 for k in set(keys)) else 0.0
    n = 0
    for o in reversed(ops):
        if o[0] in ("read", "plan"):
            n += 1
        else:
            break
    expl = min(1.0, max(0, n - 3) / 6.0)
    kinds = [o for o in w if o[0] != "other"] or w
    prod = sum(1 for o in kinds if o[0] == "write") / len(kinds)
    clean = 1.0 if prod > 0 and not any(o[1] for o in w) else 0.0
    tpass = 1.0 if any(o[3] for o in w[-3:]) and not any(o[1] for o in w[-2:]) else 0.0
    ev, seen_err, fixed = 0, False, False
    for o in w:                                                    # fail -> edit -> fail again: the attempted fix did not work
        if o[1]:
            ev += 1 if fixed else 0
            seen_err, fixed = True, False
        elif o[0] == "write" and seen_err:
            fixed = True
    ff = min(1.0, float(ev))
    hard = (len(w) >= 3 and all(o[1] for o in w[-3:])) or any(o[2] for o in w[-2:])
    return {"severity": round(sev, 2), "spinning": spin, "failed_fix": ff, "exploring": round(expl, 2), "production": round(prod, 2), "clean": clean, "tests_pass": tpass, "hard": hard}


def score(sg, w=None):
    w = w or DEFAULT["weights"]
    cap = w["severity"] * sg["severity"] + w["spinning"] * sg["spinning"] + w["exploring"] * sg["exploring"] + w.get("failed_fix", 0.0) * sg.get("failed_fix", 0.0)
    eff = w["production"] * sg["production"] + w["clean"] * sg["clean"] + w["tests_pass"] * sg["tests_pass"]
    return math.tanh(0.5 * (cap - eff))


def entscheide(msgs, cfg, st, forced=None):
    """one routing decision for one request -> (tier, reason, confidence, signals). st is the session state and is updated (holds, last tier)."""
    if forced:
        st["last"] = forced
        return forced, "pinned by model name", 1.0, None
    h = st.get("hold")
    if h and (h[1] == -1 or h[1] > 0):
        if h[1] > 0:
            h[1] -= 1
        st["last"] = h[0]
        return h[0], "hold" if h[1] != -1 else "pinned", 1.0, None
    if cfg.get("compaction_override", True) and kompaktiert(msgs):
        if cfg["capable_hold"] != 0:
            st["hold"] = ["capable", cfg["capable_hold"]]
        st["last"] = "capable"
        return "capable", "context was compacted", 1.0, None
    sg = signale(operationen(msgs), cfg["window"])
    default = "efficient" if cfg["picker"] == "efficient_first" else "capable"
    if sg is None:
        tier, why, conf = default, "no tool history, picker default", 0.0
    elif sg["hard"]:
        tier, why, conf = "capable", "repeated failures or critical error", 1.0
    else:
        s = score(sg, cfg.get("weights"))
        conf = abs(s)
        if conf >= cfg["threshold"]:
            tier, why = ("capable", "recovery signals") if s > 0 else ("efficient", "progress signals")
        else:
            tier, why = default, "ambiguous, picker default"
    last = st.get("last")
    if tier == "capable" and why in ("recovery signals", "repeated failures or critical error") and cfg["capable_hold"] != 0:
        st["hold"] = [tier, cfg["capable_hold"]]
    elif tier == "efficient" and last is not None and last != tier and cfg["efficient_hold"] != 0:
        st["hold"] = [tier, cfg["efficient_hold"]]
    st["last"] = tier
    return tier, why, round(conf, 2), sg


COMPACT = re.compile(r"session is being continued|conversation (is|was|has been) (summari[sz]ed|compacted)|<summary>|summary of (the )?(previous|prior|earlier) (conversation|session)|context (was|has been) (compacted|truncated)", re.I)


def kompaktiert(msgs):
    """True when the newest context compaction (a summary message replacing the history) is at most two tool results old: the agent just lost its working memory"""
    idx = -1
    for i, m in enumerate(msgs or []):
        if m.get("role") in ("user", "system") and COMPACT.search(_text(m.get("content"))[:4000]):
            idx = i
    return idx >= 0 and sum(1 for m in msgs[idx + 1:] if m.get("role") == "tool") <= 2


def judge_prompt(msgs):
    task = next((_text(m.get("content")) for m in msgs or [] if m.get("role") == "user"), "")[:1500]
    last = next((_text(m.get("content")) for m in reversed(msgs or []) if m.get("role") in ("tool", "user")), "")[:600]
    return ("You route requests of a coding agent between a fast model and a strong model. Decide who should handle the agent's NEXT step.\n"
            "EASY = routine, mechanical work (small edit, running a known command, simple lookup).\nHARD = needs deep reasoning, debugging an unclear failure, design, or exploring unfamiliar code.\n\n"
            "Task of the session:\n" + task + "\n\nLatest message:\n" + last + "\n\nAnswer with exactly one word: EASY or HARD.")


def judge_urteil(txt):
    m = re.search(r"\b(EASY|HARD)\b", str(txt or "").upper())
    return None if not m else ("efficient" if m.group(1) == "EASY" else "capable")


def _mit_frist(fn, sek):
    out = []
    t = threading.Thread(target=lambda: out.append(fn()), daemon=True)
    t.start()
    t.join(sek)
    return out[0] if out else None


# ------------------------------------------------------------------ tiers over the omnipool ranking
def tiers(c, klasse, spread):
    """-> (efficient, capable): lists of (provider, model). capable = best evidence first; efficient = models within `spread` of the best score, fastest first"""
    pl = gehirn.pool(c, klasse, 12)
    if not pl:
        return [], []
    best = pl[0][0]
    cap = [(p, m) for _s, p, m, _l, _n in pl[:6]]
    ok = [x for x in pl if x[0] >= best * spread]
    ok.sort(key=lambda x: (x[3] if x[4] > 0 else 20.0))
    eff = [(p, m) for _s, p, m, _l, _n in ok[:6]]
    return eff, cap


def _session(app, msgs, hint):
    if hint:
        return hashlib.sha1(("h|" + app + "|" + hint).encode()).hexdigest()[:16]
    first = next((_text(m.get("content"))[:300] for m in msgs or [] if m.get("role") == "user"), "")
    return hashlib.sha1(("a|" + app + "|" + first).encode("utf-8", "replace")).hexdigest()[:16]


def plane(c, body, app, klasse, hint="", judge=None):
    """the request goes to `omnipool-switchyard[...]` -> {"cands": [...], "info": {...}}. Never raises: without a catalogue the lists are empty and the caller answers 503.
    judge(prompt, cands) -> text is an optional model call; it settles ambiguous turns once per session (never while the lock is held)."""
    cfg = config()
    forced = NAMES.get(str(body.get("model", "")))
    msgs = body.get("messages")
    sid = _session(app, msgs, hint)
    now = time.time()
    eff, cap = tiers(c, klasse, cfg["spread"])
    with _L:
        for k in [k for k, v in SESS.items() if now - v["ts"] > 3600]:
            SESS.pop(k, None)
        if len(SESS) > 1000:
            SESS.pop(min(SESS, key=lambda k: SESS[k]["ts"]), None)
        st = SESS.setdefault(sid, {"ts": now})
        st["ts"] = now
        if not cfg["an"]:
            forced = forced or ("capable" if cfg["picker"] == "capable_first" else "efficient")
        tier, why, conf, sg = entscheide(msgs, cfg, st, forced)
        if sg is None:
            sg = signale(operationen(msgs), cfg["window"])                  # held/pinned/compacted turns skip scoring but the trace still needs the signals to replay other settings
        e = st.get("verdict")
        ask = (why == "ambiguous, picker default" and cfg["judge"] and judge is not None
               and (e is None or (cfg["judge_ttl"] >= 0 and e["uses"] >= cfg["judge_ttl"])))
    fresh = None
    if ask:
        fresh = judge_urteil(_mit_frist(lambda: judge(judge_prompt(msgs), (eff[:3] or cap[:3])), 8))
        with _L:
            st["verdict"] = {"v": fresh, "uses": 0}                        # a None verdict is kept too: a dead judge must not be asked on every request
    with _L:
        if why not in ("ambiguous, picker default", "no tool history, picker default", "pinned by model name"):
            st.pop("verdict", None)                                        # the signals decided: an older verdict is stale, the next unsure turn is judged on fresh context
        e = st.get("verdict")
        if why == "ambiguous, picker default" and cfg["judge"] and e and e["v"]:
            tier, why, conf = e["v"], "judge verdict (session)", 0.5
            e["uses"] += 1
            st["last"] = tier
        first, second = (eff, cap) if tier == "efficient" else (cap, eff)
        if tier == "efficient" and cfg["rotate"] > 1 and len(first) > 1:          # sessions must not all pile onto the one fastest model: each session keeps its own stable start among the top few
            k = min(int(cfg["rotate"]), len(first))
            r = int(sid[:8], 16) % k
            first = first[r:k] + first[:r] + first[k:]
        cands, seen = [], set()
        for x in first + second:
            if x not in seen:
                seen.add(x)
                cands.append(x)
        info = {"ts": round(now), "app": app, "sid": sid[:8], "tier": tier, "reason": why, "confidence": conf, "klasse": klasse, "signals": sg, "route": "", "judged": bool(ask), "judge": fresh}
        LOG.append(info)
        COUNT[tier] += 1
    return {"cands": cands, "info": info}


def fertig(info):
    """append the finished decision to the trace (signals and verdicts only, never message text); the file is rotated at 4 MB"""
    if not config()["trace"]:
        return
    try:
        f = os.path.join(core.DATA, "switchyard-trace.jsonl")
        if os.path.exists(f) and os.path.getsize(f) > 4 << 20:
            os.replace(f, f + ".1")
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as fh:
            fh.write(json.dumps({k: v for k, v in info.items()}, separators=(",", ":")) + "\n")
    except OSError:
        pass


def headers(info):
    return {"X-Switchyard-Tier": info["tier"], "X-Switchyard-Reason": info["reason"], "X-Switchyard-Confidence": str(info["confidence"])}


def status(c):
    cfg = config()
    eff, cap = tiers(c, "tool", cfg["spread"])
    return {"config": cfg, "defaults": DEFAULT, "limits": LIMITS, "models": sorted(NAMES), "counts": dict(COUNT), "sessions": len(SESS),
            "tiers": {"efficient": ["%s/%s" % x for x in eff], "capable": ["%s/%s" % x for x in cap]}, "recent": list(LOG)[-30:][::-1]}
