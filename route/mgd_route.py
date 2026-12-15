#!/usr/bin/env python3
"""mgd_route: local routing proxy in front of the omnipool (API-OMNI-BRAIN). 'Cheapest suitable model first'. Stdlib only.

Speaks Anthropic /v1/messages on 127.0.0.1:$MGD_ROUTE_PORT (default 8798). Per request it decides:
  FREE   -> the omnipool (explicit class omnipool-<code|json|de|reason|long|tool>, never the model name Claude Code sent),
            answer is quality-gated; on failure it ESCALATES to the upstream (real Claude) when the level allows it.
  CLAUDE -> forwarded unchanged (headers + body, streaming) to $MGD_ROUTE_UPSTREAM (default http://127.0.0.1:8317 = the existing glm-fallback proxy -> Anthropic).
Levels ($MGD_ROUTE_LEVEL or file <state>/level): 0 passthrough only | 1 side calls (haiku, no tools) | 2 smart (default; + short simple prompts without tools) | 3 max (+ tool loops, gated).
Anything that is not POST /v1/messages is passed through. The client's own credential (OAuth / Anthropic key) is NEVER sent to the omnipool; the omnipool gets only its own app key from a file.
No upstream (MGD_ROUTE_UPSTREAM=none, the VM case): everything goes free; a gate failure retries once with another class, then returns the best answer.
Also: cache of identical tool-less requests (memory, TTL), history/tool-result trimming for FREE calls only, ledger (jsonl) + /route/stats with estimated savings.
THREE-STAGE CHAIN (2026-12-10, Andreas): omnipool (free models) -> codex (ChatGPT Plus via the local adapter bin/mgd-chatgpt-provider on 127.0.0.1:18871, CHAT questions only)
-> claude (upstream) -> smallh (LAST fallback: omnipool model omnipool-smallh = a small 4B-class model chosen by the omnipool's smallh router; never local; always answers, only
"not empty" is checked; runs when the stages before it failed/are throttled/unreachable, incl. Claude 429/5xx/offline). Order in <state>/chain.json (default ["omnipool","codex","claude","smallh"]). Requests with tools/tool blocks/images/thinking never go to codex. Spec: docs/umzug/route-kette.md.
Spec: docs/umzug/omnipool-routing.md. Tests: tests/test_mgd_route.py. Never prints or logs a key or a header."""
import collections, hashlib, types, importlib.machinery, importlib.util, http.client, http.server, json, os, re, socket, ssl, sys, threading, time, urllib.parse

HOME = os.path.expanduser("~")
STATE = os.environ.get("MGD_ROUTE_STATE", os.path.join(HOME, "mgd", "route"))
CLASSES = ("code", "json", "de", "reason", "long", "tool")
HARD = re.compile(r"architekt|refactor|migrat|security|sicherheit|debug|root cause|ursache|design|\bplan|review|analy[sz]|optimi|implement|\bbau|schreibe .{0,40}(modul|skript|script|test)|warum .{0,40}(fehl|geht nicht)|why .{0,40}fail", re.I)
CODE = re.compile(r"```|\bdef \w+\(|\bfunction\b|\bclass \w+|traceback|stack ?trace|compile|refactor|\bbug\b|funktion|programmier|skript|code\b", re.I)
DE_W = {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "mit", "für", "auf", "wie", "was", "ich", "du", "bitte", "kannst", "warum", "wird", "zu"}
# estimated list prices USD per million tokens (in, out), matched by family word; configurable via <state>/prices.json. ESTIMATE, not a bill.
PRICES = {"haiku": (1.0, 5.0), "sonnet": (3.0, 15.0), "opus": (5.0, 25.0)}


def now():
    return time.time()


# ------------------------------------------------------------------ pure helpers
def text_of(c):
    if isinstance(c, str):
        return c
    return " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")


def size_of(body):
    return len(json.dumps(body.get("system", ""), ensure_ascii=False)) + len(json.dumps(body.get("messages", []), ensure_ascii=False))


def last_user_text(body):
    """the last human text (tool_result-only turns do not count)"""
    for m in reversed(body.get("messages") or []):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c
        t = text_of(c)
        if t.strip():
            return t
    return ""


def has_image(body):
    return any(isinstance(b, dict) and b.get("type") in ("image", "document") for m in body.get("messages") or [] for b in (m.get("content") if isinstance(m.get("content"), list) else []))


def tool_turns(body):
    return sum(1 for m in body.get("messages") or [] if isinstance(m.get("content"), list) and any(isinstance(b, dict) and b.get("type") == "tool_use" for b in m["content"]))


def klass_of(body):
    """class in the omnipool's terms, mechanical and free of cost (rules only)"""
    if body.get("tools"):
        return "tool"
    if size_of(body) > 24000:
        return "long"
    last = last_user_text(body)
    if CODE.search(last):
        return "code"
    if re.search(r"\bjson\b|schema|als tabelle|strukturiert", last, re.I):
        return "json"
    words = re.findall(r"[a-zäöüß]+", last.lower())
    if words and (sum(w in DE_W for w in words) / len(words) > 0.12 or re.search(r"[äöüß]", last)):
        return "de"
    return "reason"


# ------------------------------------------------------------------ codex stage helpers
STAGES = ("omnipool", "codex", "claude", "smallh")
DEFAULT_CHAIN = list(STAGES)
CODEX_MAX_CHARS = 12000          # adapter default max_prompt_chars; bigger prompts are not even sent
_PROV = {}


def provider_mod():
    """the adapter's own redact()/private_reason() (one source of truth). None = not loadable -> the codex stage stays OFF (fail closed)"""
    if "m" not in _PROV:
        path = os.environ.get("MGD_CHATGPT_PROVIDER") or os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "mgd-chatgpt-provider")
        try:
            ld = importlib.machinery.SourceFileLoader("mgd_chatgpt_provider_mod", path)
            m = importlib.util.module_from_spec(importlib.util.spec_from_loader("mgd_chatgpt_provider_mod", ld))
            ld.exec_module(m)
            _PROV["m"] = m if callable(getattr(m, "redact", None)) and callable(getattr(m, "private_reason", None)) else None
        except Exception:                                            # noqa: BLE001
            _PROV["m"] = None
    return _PROV["m"]


def chat_only(body):
    """-> (True, "") when the request is a plain text chat (the only thing the codex way can serve), else (False, short reason)"""
    if body.get("tools") or body.get("functions"):
        return False, "tools"
    if (body.get("thinking") or {}).get("type") in ("enabled", "adaptive"):
        return False, "thinking"
    for part in [body.get("system")] + [m.get("content") for m in body.get("messages") or [] if isinstance(m, dict)]:
        if isinstance(part, list):
            for b in part:
                t = b.get("type") if isinstance(b, dict) else None
                if t in ("tool_use", "tool_result", "server_tool_use"):
                    return False, "tool-blocks"
                if t in ("image", "document"):
                    return False, "image"
                if t != "text":
                    return False, "non-text"
    if not body.get("messages"):
        return False, "empty"
    return True, ""


def chat_messages(body):
    """Anthropic body -> OpenAI chat messages (system + history as plain text)"""
    out = []
    sysx = text_of(body.get("system")) if body.get("system") else ""
    if sysx.strip():
        out.append({"role": "system", "content": sysx})
    for m in body.get("messages") or []:
        t = text_of(m.get("content"))
        if t.strip():
            out.append({"role": "assistant" if m.get("role") == "assistant" else "user", "content": t})
    return out


class Breaker:
    """3 failures in a row -> pause 10 min; pause_for(seconds) for a known budget pause (does not count as failure)"""
    def __init__(self, threshold=3, pause=600, clock=now):
        self.threshold, self.pause, self.clock = threshold, pause, clock
        self.fails, self.until = 0, 0.0

    def allow(self):
        return self.clock() >= self.until

    def ok(self):
        self.fails = 0

    def fail(self):
        self.fails += 1
        if self.fails >= self.threshold:
            self.until, self.fails = self.clock() + self.pause, 0

    def pause_for(self, s):
        self.until = max(self.until, self.clock() + s)

    def info(self):
        return {"open": not self.allow(), "reopens_in_s": max(0, int(self.until - self.clock())), "fails_in_a_row": self.fails}


def decide(body, level, has_upstream=True):
    """-> {"tier": "free"|"claude", "klass": str|None, "why": str}. Cheapest suitable first; unclear = Claude (never silently weaker for hard work)."""
    if not has_upstream:
        return {"tier": "free", "klass": klass_of(body), "why": "no-upstream"}
    if level <= 0:
        return {"tier": "claude", "klass": None, "why": "level0"}
    model = str(body.get("model", "")).lower()
    if (body.get("thinking") or {}).get("type") in ("enabled", "adaptive"):
        return {"tier": "claude", "klass": None, "why": "thinking"}
    if has_image(body):
        return {"tier": "claude", "klass": None, "why": "image"}
    tools, last, size = body.get("tools"), last_user_text(body), size_of(body)
    haiku = "haiku" in model
    if not tools:
        if haiku:
            return {"tier": "free", "klass": klass_of(body), "why": "side-haiku"}
        if level >= 2 and size <= 12000 and len(last) <= 1500 and not HARD.search(last):
            return {"tier": "free", "klass": klass_of(body), "why": "simple"}
        return {"tier": "claude", "klass": None, "why": "not-simple"}
    if level >= 3 and not HARD.search(last) and tool_turns(body) <= 8 and not (body.get("max_tokens") or 0) > 16000:
        return {"tier": "free", "klass": "tool", "why": "tool-loop-max"}
    if haiku and level >= 2:
        return {"tier": "free", "klass": "tool", "why": "haiku-tools"}
    return {"tier": "claude", "klass": None, "why": "tools"}


def _cut(s, head=1500, tail=1000):
    return s if len(s) <= head + tail + 80 else s[:head] + "\n[... %d Zeichen gekuerzt ...]\n" % (len(s) - head - tail) + s[-tail:]


def trim(body, max_msgs=24, result_cap=3000):
    """shrink a body for a FREE call only (never for Claude: it would break the prompt cache): drop cache_control/thinking, cut big tool results,
    keep only the last max_msgs messages starting at a human user turn. -> (new body, chars saved)"""
    before = size_of(body)
    b = json.loads(json.dumps(body))
    for m in b.get("messages") or []:
        c = m.get("content")
        if not isinstance(c, list):
            continue
        keep = []
        for x in c:
            if not isinstance(x, dict) or x.get("type") in ("thinking", "redacted_thinking"):
                continue
            x.pop("cache_control", None)
            if x.get("type") == "tool_result":
                cc = x.get("content")
                if isinstance(cc, str) and len(cc) > result_cap:
                    x["content"] = _cut(cc, result_cap // 2 + 500, result_cap // 3)
                elif isinstance(cc, list):
                    for y in cc:
                        if isinstance(y, dict) and isinstance(y.get("text"), str) and len(y["text"]) > result_cap:
                            y["text"] = _cut(y["text"], result_cap // 2 + 500, result_cap // 3)
            keep.append(x)
        m["content"] = keep or [{"type": "text", "text": "."}]
    if isinstance(b.get("system"), list):
        for x in b["system"]:
            if isinstance(x, dict):
                x.pop("cache_control", None)
    msgs = b.get("messages") or []
    if len(msgs) > max_msgs:
        i = len(msgs) - max_msgs
        while i < len(msgs) and not (msgs[i].get("role") == "user" and (isinstance(msgs[i].get("content"), str) or not any(isinstance(x, dict) and x.get("type") == "tool_result" for x in msgs[i]["content"]))):
            i += 1
        if i < len(msgs):
            b["messages"] = msgs[i:]
    return b, max(0, before - size_of(b))


def free_body(body, klass, trimmed):
    out = {"model": "omnipool-" + klass, "max_tokens": min(int(body.get("max_tokens") or 1024), 8192), "messages": trimmed.get("messages", []), "stream": False}
    for k in ("system", "tools", "tool_choice", "temperature", "top_p", "stop_sequences"):
        if body.get(k) is not None:
            out[k] = trimmed.get(k, body[k])
    return out


def gate(resp, body):
    """quality gate for a free answer -> (ok, reason). Mechanical checks only; a weak but well-formed answer passes (that is the price of free)."""
    if not isinstance(resp, dict) or resp.get("type") != "message":
        return False, "not-a-message"
    blocks = resp.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
    uses = [b for b in blocks if b.get("type") == "tool_use"]
    if not text and not uses:
        return False, "empty"
    if "<channel|>" in text or "<|channel>" in text:
        return False, "thought-leak"
    names = {t.get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
    for u in uses:
        if u.get("name") not in names or not isinstance(u.get("input"), dict):
            return False, "bad-tool-call"
    if resp.get("stop_reason") == "max_tokens" and (resp.get("usage") or {}).get("output_tokens", 0) >= min(int(body.get("max_tokens") or 1024), 8192) - 2 and len(text) < 40:
        return False, "truncated"
    if re.search(r"\bjson\b", last_user_text(body), re.I) and not uses and not re.search(r"[{\[]", text):
        return False, "json-missing"
    return True, ""


def smallh_ok(resp):
    """the only check for the last-resort stage: a message that is not empty (text or a tool call)"""
    if not isinstance(resp, dict) or resp.get("type") != "message":
        return False
    return any((b.get("type") == "text" and b.get("text", "").strip()) or b.get("type") == "tool_use" for b in resp.get("content") or [] if isinstance(b, dict))


def sse(msg):
    ev = [("message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None, "usage": {"input_tokens": msg["usage"].get("input_tokens", 0), "output_tokens": 0}}})]
    for i, b in enumerate(msg["content"]):
        if b["type"] == "text":
            ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}),
                   ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}})]
        else:
            ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}),
                   ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})]
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    ev += [("message_delta", {"type": "message_delta", "delta": {"stop_reason": msg.get("stop_reason"), "stop_sequence": None}, "usage": {"output_tokens": msg["usage"].get("output_tokens", 0)}}),
           ("message_stop", {"type": "message_stop"})]
    return "".join("event: %s\ndata: %s\n\n" % (n, json.dumps(d)) for n, d in ev).encode()


def price_for(model, prices=None):
    m = str(model).lower()
    for fam, p in (prices or PRICES).items():
        if fam in m:
            return p
    return (3.0, 15.0)


def usage_from_sse(raw):
    tin = tout = 0
    for mt in re.finditer(r'"input_tokens"\s*:\s*(\d+)', raw):
        tin = max(tin, int(mt.group(1)))
    for mt in re.finditer(r'"output_tokens"\s*:\s*(\d+)', raw):
        tout = max(tout, int(mt.group(1)))
    return tin, tout


# ------------------------------------------------------------------ state: cache, ledger, stats
class Cache:
    def __init__(self, ttl=3600, cap=256, clock=now):
        self.ttl, self.cap, self.clock, self.d = ttl, cap, clock, collections.OrderedDict()
        self.lock = threading.Lock()

    @staticmethod
    def key(body):
        b = {k: v for k, v in body.items() if k not in ("stream", "metadata")}
        return hashlib.sha256(json.dumps(b, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def get(self, k):
        with self.lock:
            v = self.d.get(k)
            if v and self.clock() - v[0] <= self.ttl:
                self.d.move_to_end(k)
                return json.loads(v[1])
            self.d.pop(k, None)
        return None

    def put(self, k, msg):
        with self.lock:
            self.d[k] = (self.clock(), json.dumps(msg))
            while len(self.d) > self.cap:
                self.d.popitem(last=False)


class Ledger:
    """per request one jsonl line: no prompt text, no headers, no key"""
    def __init__(self, path, prices=None):
        self.path, self.prices, self.lock = path, prices, threading.Lock()
        self.t = collections.defaultdict(lambda: {"n": 0, "tin": 0, "tout": 0})
        self.stage = {k: {"served": 0, "fail": 0, "skipped": 0, "tin": 0, "tout": 0, "saved_usd_est": 0.0} for k in STAGES}
        self.tot = {"n": 0, "free": 0, "claude": 0, "cache": 0, "escalated": 0, "gate_fail": 0, "saved_usd_est": 0.0, "trimmed_chars": 0, "since": now()}

    def note(self, stage, kind, tin=0, tout=0, model_req=""):
        """kind: served | fail | skipped. Counters only (stage name, numbers); nothing from the request"""
        with self.lock:
            st = self.stage[stage]
            st[kind] += 1
            if kind == "served":
                st["tin"] += tin
                st["tout"] += tout
                if stage != "claude":
                    pin, pout = price_for(model_req, self.prices)
                    st["saved_usd_est"] = round(st["saved_usd_est"] + (tin * pin + tout * pout) / 1e6, 6)

    def add(self, rec):
        sav = 0.0
        if rec["tier"] == "free" or rec.get("cache"):
            pin, pout = price_for(rec.get("model_req", ""), self.prices)
            sav = (rec.get("tin", 0) * pin + rec.get("tout", 0) * pout) / 1e6
        rec = {"ts": round(now(), 1), **rec, "saved_usd_est": round(sav, 6)}
        with self.lock:
            k = rec.get("route", "?")
            self.t[k]["n"] += 1
            self.t[k]["tin"] += rec.get("tin", 0)
            self.t[k]["tout"] += rec.get("tout", 0)
            T = self.tot
            T["n"] += 1
            T["free" if rec["tier"] == "free" else "claude"] += 1
            T["cache"] += 1 if rec.get("cache") else 0
            T["escalated"] += 1 if rec.get("escalated") else 0
            T["gate_fail"] += 1 if rec.get("gate") else 0
            T["saved_usd_est"] = round(T["saved_usd_est"] + sav, 6)
            T["trimmed_chars"] += rec.get("trimmed", 0)
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass

    def stats(self):
        with self.lock:
            return {"totals": dict(self.tot), "by_stage": {k: dict(v) for k, v in self.stage.items()}, "by_route": {k: dict(v) for k, v in sorted(self.t.items())},
                    "note": "saved_usd_est = tokens served free/cached x estimated Anthropic list price of the requested model; an estimate, not a bill (subscription use has no per-token bill, it saves quota)"}


# ------------------------------------------------------------------ http plumbing
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding"}


def parse_url(u):
    p = urllib.parse.urlsplit(u)
    return p.scheme, p.hostname, p.port or (443 if p.scheme == "https" else 80), p.path.rstrip("/")


def conn_for(url, timeout):
    sch, host, port, _ = parse_url(url)
    return http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context()) if sch == "https" else http.client.HTTPConnection(host, port, timeout=timeout)


def read_key(path_list):
    for p in path_list:
        try:
            k = open(p).read().strip()
            if k:
                return k
        except OSError:
            continue
    return ""


class Router:
    def __init__(self, omni_url="http://127.0.0.1:8799", upstream="http://127.0.0.1:8317", level=2, key_files=None, state=STATE, prices=None, omni_timeout=90,
                 codex_url=None, codex_token_files=None, codex_timeout=150):
        self.omni_url, self.level, self.state, self.omni_timeout = omni_url, level, state, omni_timeout
        self.codex_url = None if str(codex_url or "").lower() in ("", "none") else codex_url      # None = codex stage not configured (always skipped)
        self.codex_timeout = codex_timeout
        self.codex_token_files = codex_token_files or [os.path.join(os.environ.get("MGD_CHATGPT_HOME") or os.path.join(HOME, ".local", "state", "mgd-chatgpt"), "token")]
        self.breakers = {"omnipool": Breaker(), "codex": Breaker()}
        self.upstream = None if str(upstream).lower() in ("", "none") else upstream
        self.key_files = key_files or [os.path.join(state, "omni.key"), os.path.join(HOME, "mgd", "secret", "omni.key")]
        self.cache, self.ledger = Cache(), Ledger(os.path.join(state, "ledger.jsonl"), prices)

    def cur_level(self):
        try:
            return int(open(os.path.join(self.state, "level")).read().strip())
        except (OSError, ValueError):
            return self.level

    def omni_call(self, fbody):
        k = read_key(self.key_files)
        h = {"content-type": "application/json", "anthropic-version": "2023-06-01", "x-api-key": k}
        c = conn_for(self.omni_url, self.omni_timeout)
        try:
            c.request("POST", "/v1/messages", json.dumps(fbody).encode(), h)
            r = c.getresponse()
            raw = r.read()
            route = r.getheader("X-Omnipool-Route") or "omnipool/?"
            return r.status, (json.loads(raw.decode("utf-8", "replace")) if raw else {}), route
        except (OSError, ValueError, http.client.HTTPException):
            return 599, {}, "omnipool/down"
        finally:
            c.close()

    def free(self, body, d):
        """-> (message dict | None, route, info). Tries the class; no upstream: one more try with class 'reason' (or 'long') before giving up"""
        trimmed, saved = trim(body)
        info = {"trimmed": saved, "gate": ""}
        klasses = [d["klass"]] + ([] if self.upstream else [x for x in ("reason", "long") if x != d["klass"]][:1])
        best = None
        for kl in klasses:
            st, js, route = self.omni_call(free_body(body, kl, trimmed))
            if st == 200:
                ok, why = gate(js, body)
                if ok:
                    info["klass"] = kl
                    return js, route, info
                info["gate"] = why
                best = best or (js, route)
            else:
                info["gate"] = "http%d" % st
        info["klass"] = klasses[-1]
        return None, (best[1] if best else "omnipool/fail"), {**info, "best": best[0] if best else None}

    def chain(self):
        """order of the stages from <state>/chain.json (list of omnipool|codex|claude|smallh); unknown names/duplicates dropped, garbage -> default.
        Stages before `claude` run first; stages after it are fallbacks that run only when Claude failed (429/5xx/offline). No claude in the list but an upstream exists: claude is appended."""
        try:
            raw = json.load(open(os.path.join(self.state, "chain.json")))
            c = [x for x in dict.fromkeys(raw) if x in STAGES] if isinstance(raw, list) else []
        except (OSError, ValueError, TypeError):
            c = []
        if not c:
            c = list(DEFAULT_CHAIN)
        if "claude" not in c and self.upstream:
            c.append("claude")
        return c

    def stats(self):
        s = self.ledger.stats()
        s["chain"] = self.chain()
        s["breakers"] = {k: b.info() for k, b in self.breakers.items()}
        s["codex_configured"] = bool(self.codex_url) and provider_mod() is not None
        return s

    def codex_call(self, body):
        """chat question to the adapter (/v1/chat/completions, model 'chat'). -> (message | None, reason, via). Secrets redacted and private material refused HERE as well (the adapter does it again).
        Reasons are short fixed words (never text from the request or the response)."""
        pm = provider_mod()
        if not self.codex_url or pm is None:
            return None, "not-configured", ""
        msgs = chat_messages(body)
        raw = "\n".join(m["content"] for m in msgs)
        if not raw.strip():
            return None, "empty-request", ""
        if pm.private_reason(raw, None):
            return None, "private", ""
        if len(raw) > CODEX_MAX_CHARS:
            return None, "too-large", ""
        for m in msgs:
            m["content"], _ = pm.redact(m["content"])
        tok = read_key(self.codex_token_files)
        h = {"content-type": "application/json"}
        if tok:
            h["x-api-key"] = tok
        c = conn_for(self.codex_url, self.codex_timeout)
        try:
            c.request("POST", "/v1/chat/completions", json.dumps({"model": "chat", "messages": msgs, "stream": False}).encode(), h)
            r = c.getresponse()
            data = r.read()
            if r.status == 429:
                try:
                    scope = json.loads(data.decode("utf-8", "replace"))["error"].get("scope", "")
                except (ValueError, KeyError, AttributeError, TypeError):
                    scope = ""
                return None, "budget-" + (scope if scope in ("hour", "day", "busy", "interval") else "x"), ""
            if r.status != 200:
                return None, "http%d" % r.status, ""
            js = json.loads(data.decode("utf-8", "replace"))
            text = str(js["choices"][0]["message"]["content"] or "").strip()
            u = js.get("usage") or {}
            via = re.sub(r"[^a-z0-9_-]", "", str(js.get("mgd_via") or "").lower())[:20]
            m = {"id": "msg_" + os.urandom(8).hex(), "type": "message", "role": "assistant", "model": body.get("model", "chatplus/chat"), "content": [{"type": "text", "text": text}],
                 "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": int(u.get("prompt_tokens") or 0), "output_tokens": int(u.get("completion_tokens") or 0)}}
            return m, "", via
        except socket.timeout:
            return None, "timeout", ""
        except (OSError, ValueError, KeyError, IndexError, TypeError, http.client.HTTPException):
            return None, "down", ""
        finally:
            c.close()

    # ---- the whole decision for one /v1/messages request. Returns ("json", dict, hdrs) | ("sse", bytes, hdrs) | ("forward", meta, hdrs)
    def handle(self, body):
        lvl = self.cur_level()
        d = decide(body, lvl, bool(self.upstream))
        co_ok, co_why = chat_only(body)
        x = types.SimpleNamespace(body=body, d=d, lvl=lvl, t0=now(), stream=bool(body.get("stream")), model_req=body.get("model", ""), trail=[], first_fail="", trimmed=0, best=None,
                                  co_why=co_why, codex_allowed=bool(self.codex_url) and co_ok and (lvl >= 1 or not self.upstream), ck=None)
        chain = self.chain()
        pre, post = (chain[:chain.index("claude")], chain[chain.index("claude") + 1:]) if "claude" in chain else (chain, [])
        x.post = post if self.upstream else []
        # cache of identical tool-less requests that a free stage may serve
        x.ck = Cache.key(body) if (not body.get("tools") and (d["tier"] == "free" or x.codex_allowed)) else None
        if x.ck:
            hit = self.cache.get(x.ck)
            if hit:
                hit["id"] = "msg_" + os.urandom(8).hex()
                u = hit.get("usage") or {}
                self.ledger.add({"tier": "free", "route": "cache", "stage": "cache", "model_req": x.model_req, "tin": u.get("input_tokens", 0), "tout": u.get("output_tokens", 0), "cache": True, "why": d["why"], "ms": 0})
                return ("sse", sse(hit), {"X-Mgd-Route": "cache"}) if x.stream else ("json", hit, {"X-Mgd-Route": "cache"})
        r = self.run_stages(pre, x)
        if r:
            return r
        if not self.upstream:                                        # VM case: nothing to escalate to; best weak answer or the error
            b = x.best[0] if x.best else None
            self.ledger.add({"tier": "free", "route": x.best[1] if x.best else "omnipool/fail", "stage": "none", "model_req": x.model_req, "gate": x.first_fail, "why": d["why"], "trail": x.trail, "ms": int((now() - x.t0) * 1000)})
            if b:
                b["model"] = x.model_req or b.get("model")
                hh = {"X-Mgd-Route": x.best[1], "X-Mgd-Gate": x.first_fail}
                return ("sse", sse(b), hh) if x.stream else ("json", b, hh)
            return ("json", {"type": "error", "error": {"type": "api_error", "message": "omnipool: " + (x.first_fail or "no stage")}}, {"X-Mgd-Status": "502"})
        extra = {"X-Mgd-Escalated": x.first_fail} if x.first_fail else {}
        return ("forward", {"escalated": bool(x.first_fail), "gate": x.first_fail, "why": d["why"], "trimmed": x.trimmed, "t0": x.t0, "trail": x.trail, "x": x, "fallback_ok": bool(x.post)}, extra)

    def claude_failed(self, meta, why):
        """Claude (the upstream) answered 429/5xx or was unreachable BEFORE any byte went to the client: run the stages after claude (default: smallh). -> reply tuple, always"""
        x = meta["x"]
        self.ledger.note("claude", "fail")
        x.trail.append("claude:" + why)
        x.first_fail = x.first_fail or ("claude-" + why)
        r = self.run_stages(x.post, x, fallback=True)
        if r:
            return r
        self.ledger.add({"tier": "free", "route": "none", "stage": "none", "model_req": x.model_req, "gate": x.first_fail, "why": x.d["why"], "trail": x.trail, "ms": int((now() - x.t0) * 1000)})
        return ("json", {"type": "error", "error": {"type": "overloaded_error", "message": "mgd-route: all stages failed (" + why + ")"}}, {"X-Mgd-Status": "503", "X-Mgd-Stage": "none"})

    def run_stages(self, stages, x, fallback=False):
        """try the stages in order; first that serves wins -> reply tuple; None = none served (x.trail/x.first_fail/x.best filled)"""
        d, body = x.d, x.body

        def fail(stage, why):
            x.first_fail = x.first_fail or why
            self.ledger.note(stage, "fail")
            x.trail.append("%s:%s" % (stage, why))

        def skip(stage, why):
            self.ledger.note(stage, "skipped")
            x.trail.append("%s:skip-%s" % (stage, why))

        def done(msg, stage, route, extra):
            msg["model"] = x.model_req or msg.get("model")
            u = msg.get("usage") or {}
            self.ledger.note(stage, "served", u.get("input_tokens", 0), u.get("output_tokens", 0), x.model_req)
            self.ledger.add({"tier": "free", "route": route, "stage": stage, "model_req": x.model_req, "tin": u.get("input_tokens", 0), "tout": u.get("output_tokens", 0),
                             "why": d["why"], "trail": x.trail, "ms": int((now() - x.t0) * 1000), **({"fallback": True} if fallback else {}), **extra})
            if x.ck and stage != "smallh" and msg.get("stop_reason") == "end_turn":
                self.cache.put(x.ck, msg)
            h = {"X-Mgd-Route": route, "X-Mgd-Stage": stage, "X-Mgd-Why": d["why"], **({"X-Mgd-Klasse": extra["klass"]} if extra.get("klass") else {})}
            return ("sse", sse(msg), h) if x.stream else ("json", msg, h)

        for st in stages:
            if st == "claude":
                continue
            if st == "omnipool":
                if d["tier"] != "free" and not fallback:
                    skip("omnipool", d["why"])
                    continue
                if self.upstream and not self.breakers["omnipool"].allow():
                    skip("omnipool", "breaker")
                    continue
                dd = d if d["tier"] == "free" else {"tier": "free", "klass": klass_of(body), "why": d["why"]}
                msg, route, info = self.free(body, dd)
                x.trimmed = max(x.trimmed, info["trimmed"])
                if msg is not None:
                    self.breakers["omnipool"].ok()
                    return done(msg, "omnipool", route, {"klass": info["klass"], "trimmed": info["trimmed"]})
                self.breakers["omnipool"].fail()
                fail("omnipool", info["gate"] or "fail")
                x.best = x.best or (info.get("best"), route, info["gate"])
            elif st == "codex":
                if not x.codex_allowed:
                    skip("codex", x.co_why or ("level0" if self.codex_url else "not-configured"))
                    continue
                if not self.breakers["codex"].allow():
                    skip("codex", "breaker")
                    continue
                msg, why, via = self.codex_call(body)
                if msg is None:
                    if why.startswith("budget-"):
                        if why in ("budget-hour", "budget-day", "budget-x"):
                            self.breakers["codex"].pause_for(300 if why != "budget-day" else 1800)
                        x.trail.append("codex:" + why)
                        self.ledger.note("codex", "fail")
                        x.first_fail = x.first_fail or why
                    elif why in ("private", "too-large", "empty-request", "not-configured"):
                        skip("codex", why)
                    else:
                        self.breakers["codex"].fail()
                        fail("codex", why)
                    continue
                ok, gwhy = gate(msg, body)
                if ok:
                    self.breakers["codex"].ok()
                    return done(msg, "codex", "codex/" + (via or "chatplus"), {"klass": ""})
                self.breakers["codex"].fail()
                fail("codex", "gate-" + gwhy)
            elif st == "smallh":
                if x.lvl <= 0 and self.upstream:                     # level 0 = pure passthrough to Claude, nothing weaker is ever substituted
                    skip("smallh", "level0")
                    continue
                trimmed, saved = trim(body)
                x.trimmed = max(x.trimmed, saved)
                stt, js, route = self.omni_call(free_body(body, "smallh", trimmed))
                if stt == 200 and smallh_ok(js):
                    return done(js, "smallh", route, {"klass": "smallh", "trimmed": saved})
                fail("smallh", ("http%d" % stt) if stt != 200 else "empty")
        return None


class H(http.server.BaseHTTPRequestHandler):
    router = None
    protocol_version = "HTTP/1.0"
    timeout = 300

    def log_message(self, *a):
        pass

    def _local(self):
        h = (self.headers.get("Host") or "").split(":")[0].lower()
        return h in ("127.0.0.1", "localhost", "[::1]", "")

    def _send(self, code, obj, typ="application/json", extra=None):
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, re.sub(r"[^\x20-\x7e]", "?", str(v))[:200])
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")

    def do_PUT(self):
        self._go("PUT")

    def do_DELETE(self):
        self._go("DELETE")

    def do_HEAD(self):
        self._go("HEAD")

    def do_OPTIONS(self):
        self._go("OPTIONS")

    def _go(self, meth):
        try:
            if not self._local():
                return self._send(403, {"error": "local only"})
            R = self.router
            path = self.path.split("?")[0]
            if meth == "GET" and path == "/route/health":
                return self._send(200, {"ok": True, "level": R.cur_level(), "upstream": bool(R.upstream)})
            if meth == "GET" and path == "/route/stats":
                return self._send(200, R.stats())
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            if meth == "POST" and path == "/v1/messages":
                try:
                    body = json.loads(raw.decode("utf-8"))
                    assert isinstance(body, dict)
                except (ValueError, AssertionError):
                    return self._forward(meth, raw, None)
                kind, val, hdrs = R.handle(body)
                if kind == "forward":
                    return self._forward(meth, raw, body, val, hdrs)
                return self._reply(kind, val, hdrs)
            return self._forward(meth, raw, None)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:                                       # noqa: BLE001
            try:
                self._send(500, {"type": "error", "error": {"type": "api_error", "message": "mgd-route: " + type(e).__name__}})
            except OSError:
                pass

    def _reply(self, kind, val, hdrs):
        if kind == "sse":
            return self._send(200, val, "text/event-stream", hdrs)
        return self._send(int(hdrs.pop("X-Mgd-Status", 200)), val, extra=hdrs)

    def _forward(self, meth, raw, body, meta=None, extra=None):
        R = self.router
        if not R.upstream:
            return self._send(502, {"type": "error", "error": {"type": "api_error", "message": "mgd-route: no upstream"}})
        meta, t0 = meta or {}, meta.get("t0", now()) if meta else now()
        hdr = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        c = conn_for(R.upstream, 600)
        buf, status = b"", 0
        try:
            c.request(meth, (parse_url(R.upstream)[3] or "") + self.path, raw or None, hdr)
            r = c.getresponse()
            status = r.status
            if meta.get("fallback_ok") and (status == 429 or status >= 500):      # limit/outage: nothing sent to the client yet -> the stages after claude (smallh)
                try:
                    r.read(65536)
                except (OSError, http.client.HTTPException):
                    pass
                c.close()
                return self._reply(*R.claude_failed(meta, "http%d" % status))
            self.send_response(r.status)
            ctype = r.getheader("Content-Type") or ""
            for k, v in r.getheaders():
                if k.lower() not in HOP and k.lower() not in ("content-encoding",):
                    self.send_header(k, v)
            for k, v in (extra or {}).items():
                self.send_header(k, re.sub(r"[^\x20-\x7e]", "?", str(v))[:200])
            self.end_headers()
            while True:
                chunk = r.read(8192) if "event-stream" in ctype else r.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
                if len(buf) < 4_000_000:
                    buf += chunk
        except (OSError, http.client.HTTPException) as e:
            if not status and meta.get("fallback_ok"):
                return self._reply(*R.claude_failed(meta, "timeout" if isinstance(e, socket.timeout) else "down"))
            if not status:
                return self._send(502, {"type": "error", "error": {"type": "api_error", "message": "mgd-route upstream: " + type(e).__name__}})
        finally:
            c.close()
        if body is not None and status:
            txt = buf.decode("utf-8", "replace")
            tin, tout = usage_from_sse(txt)
            R.ledger.add({"tier": "claude", "route": "claude/" + str(body.get("model", "?")), "model_req": body.get("model", ""), "tin": tin, "tout": tout, "status": status,
                          "why": meta.get("why", ""), "escalated": bool(meta.get("escalated")), "gate": meta.get("gate", ""), "trimmed": meta.get("trimmed", 0), "stage": "claude",
                          "trail": meta.get("trail", []), "ms": int((now() - t0) * 1000)})
            if 200 <= status < 300:
                R.ledger.note("claude", "served", tin, tout)
            else:
                R.ledger.note("claude", "fail")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(router, port=0, host="127.0.0.1"):
    H.router = router
    return Server((host, port), H)


def main(argv=None):
    prices = None
    try:
        prices = {k: tuple(v) for k, v in json.load(open(os.path.join(STATE, "prices.json"))).items()}
    except (OSError, ValueError, TypeError):
        pass
    try:
        up_file = open(os.path.join(STATE, "upstream")).read().strip()      # written by mgd-route-host an: the ANTHROPIC_BASE_URL that was set before (chain stays intact)
    except OSError:
        up_file = ""
    R = Router(omni_url=os.environ.get("MGD_ROUTE_OMNI", "http://127.0.0.1:8799"), upstream=os.environ.get("MGD_ROUTE_UPSTREAM", up_file or "http://127.0.0.1:8317"),
               level=int(os.environ.get("MGD_ROUTE_LEVEL", "2")), key_files=([os.environ["MGD_ROUTE_KEY_FILE"]] if os.environ.get("MGD_ROUTE_KEY_FILE") else None), prices=prices,
               codex_url=os.environ.get("MGD_ROUTE_CODEX", "http://127.0.0.1:18871"), codex_token_files=([os.environ["MGD_ROUTE_CODEX_TOKEN_FILE"]] if os.environ.get("MGD_ROUTE_CODEX_TOKEN_FILE") else None),
               codex_timeout=int(os.environ.get("MGD_ROUTE_CODEX_TIMEOUT", "150")))
    port = int(os.environ.get("MGD_ROUTE_PORT", "8798"))
    srv = make_server(R, port)
    print("mgd-route on 127.0.0.1:%d level %d chain %s upstream %s" % (port, R.cur_level(), ">".join(R.chain()), "none" if not R.upstream else R.upstream), file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
