#!/usr/bin/env python3
"""mgd_chatgpt: the guest side of the ChatGPT route. ChatGPT (Plus plan, no extra money) is one more FREE provider of the omnipool: model id `chatplus/chat` (omnipool custom provider `chatplus` -> host adapter), CHAT mode only.
The guest never talks to ChatGPT and has no new door: everything goes through the injected `llm(model, system, prompt)` (the omnipool link, see mgd-gui `omni_llm`); on the host the adapter
`bin/mgd-chatgpt-provider` sits behind the omnipool. This module adds what the guest owes the route:
 - `wants(klasse, tools, origin)`: only plain thinking goes there (reason / long / de / code); tool work, effect tools and private origins never.
 - `Route.ask(question)`: second opinion (advisory text, never applied by itself): private material is refused, secrets are redacted, only `chatplus/chat` is used (never work, codex, agent, never a chatgpt/* id),
   an own budget (second lock next to the adapter's), a rest period after a failure (fail open: nothing raised, the caller just does without), counters without any text.
 - `Route.tick(router)`: the router signal (existing kind connector.changed, key chatgpt-route, value on/off) only when availability flips.
 - `ROLE`: the role entry for the GUI roles view (the shared mgd_roles.ROLES stays untouched).
Spec: docs/umzug/chatgpt-bruecke.md. Tests: test_mgd_chatgpt.py. Rule of the house: Retina/camera/mail/chat raw text never leaves this machine, so it is refused here as well as in the adapter."""
import re, time

MODEL = "chatplus/chat"       # NOT chatgpt/*: the omnipool serves every chatgpt/* model through its Codex bridge (shared Work quota)
KLASSEN = {"reason", "long", "de", "code"}
EFFECT_TOOLS = {"Bash", "Write", "Edit"}
PRIVATE_ORIGINS = {"retina", "camera", "kamera", "mail", "email", "whatsapp", "okulus", "phone", "telefon", "telegram", "sms", "audio", "ton", "screen"}
ROLE = ("chatgpt", "ChatGPT second opinion (free, Plus, chat only)", "reason", "one more free provider behind the omnipool; advisory text only; never work mode")
_SECRET = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[redacted-private-key]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[redacted-jwt]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}"), "Bearer [redacted]"),
    (re.compile(r"\b(?:sk|pk|rk|gsk|nvapi|xai|hf|ghp|gho|ghs|github_pat|xox[abprs])[-_][A-Za-z0-9_-]{16,}"), "[redacted-key]"),
    (re.compile(r"(?i)\b(password|passwort|passwd|pwd|secret|token|api[_-]?key|apikey|authorization)(\s*[=:]\s*)(?!\[redacted)\S+"), r"\1\2[redacted]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[redacted-email]"),
)
_PRIVATE = re.compile(r"\[retina|retina[:_-](?:screen|frame|lesung|kamera|ton|sicht)|\bf2_(?:retina|sicht)|\bokulus[ _-]?(?:frame|clip|lesung|bild)|\bcam_id\b|\bkamera[ _-]?clip|\bcamera[ _-]?clip"
                      r"|whatsapp.{0,12}(?:chat|verlauf|export|nachricht)|\[\d{1,2}\.\d{1,2}\.(?:\d{2,4})?,? \d{1,2}:\d{2}(?::\d{2})?\]", re.I)
_MAIL_HDR = re.compile(r"^(?:From|To|Cc|Bcc|Subject|Received|Message-ID|Date|Return-Path):", re.I | re.M)


def redact(text):
    out = str(text or "")
    for rx, rep in _SECRET:
        out = rx.sub(rep, out)
    return out


def private(text, origin=None):
    if origin and str(origin).strip().lower() in PRIVATE_ORIGINS:
        return True
    t = str(text or "")
    return bool(_PRIVATE.search(t)) or len(_MAIL_HDR.findall(t)) >= 2


def wants(klasse, tools=None, origin=None):
    """may this task go to ChatGPT at all: plain thinking only"""
    if klasse not in KLASSEN or (set(tools or []) & EFFECT_TOOLS):
        return False
    return not (origin and str(origin).strip().lower() in PRIVATE_ORIGINS)


class Route:
    def __init__(self, models, llm, clock=time.time, per_hour=6, per_day=30, min_interval_s=20, rest_s=300):
        self.models, self.llm, self.clock = models, llm, clock
        self.per_hour, self.per_day, self.gap, self.rest_s = per_hour, per_day, min_interval_s, rest_s
        self.ts, self.rest_until, self.last_why, self.last_state = [], 0.0, "", None
        self.counts = {"ok": 0, "failed": 0, "blocked": 0, "skipped": 0}

    def _offered(self):
        try:
            return MODEL in [str(m) for m in (self.models() or [])]
        except Exception:                                   # noqa: BLE001
            return False

    def available(self):
        return self._offered()

    def _left(self):
        now = self.clock()
        ts = [t for t in self.ts if now - t < 86400]
        return {"hour": max(0, self.per_hour - sum(1 for t in ts if now - t < 3600)), "day": max(0, self.per_day - len(ts))}

    def _no(self, why, kind="skipped"):
        self.counts[kind] += 1
        self.last_why = why
        return {"ok": False, "text": None, "why": why, "advisory": True, "model": MODEL}

    def ask(self, question, purpose="zweitmeinung", origin=None, system="You are a careful second opinion for another AI system. Be concise and say what you are unsure about."):
        if private(question, origin) or private(system):
            return self._no("blocked_private", "blocked")
        if not self._offered():
            return self._no("not_offered")
        now = self.clock()
        if now < self.rest_until:
            return self._no("resting")
        self.ts = [t for t in self.ts if now - t < 86400]
        if self.ts and now - max(self.ts) < self.gap:
            return self._no("budget_interval")
        if sum(1 for t in self.ts if now - t < 3600) >= self.per_hour:
            return self._no("budget_hour")
        if len(self.ts) >= self.per_day:
            return self._no("budget_day")
        self.ts.append(now)
        try:
            text = str(self.llm(MODEL, redact(system), redact(question)) or "").strip()
        except Exception:                                   # noqa: BLE001  fail open
            text = ""
        if not text:
            self.rest_until = now + self.rest_s
            return self._no("failed", "failed")
        self.counts["ok"] += 1
        self.last_why = ""
        return {"ok": True, "text": text[:3000], "why": "", "advisory": True, "model": MODEL}

    def status(self):
        now = self.clock()
        return {"offered": self._offered(), "model": MODEL, "mode": "chat-only", "counts": dict(self.counts), "budget_left": self._left(),
                "resting_s": max(0, int(self.rest_until - now)), "last_why": self.last_why}

    def tick(self, router):
        """post the route state to the GWT router when it flips (existing kind connector.changed); never text of an answer"""
        cur = "on" if self._offered() else "off"
        if cur == self.last_state:
            return None
        self.last_state = cur
        try:
            return router.post(system="connectors", kind="connector.changed", key="chatgpt-route", value=cur, severity=0.2,
                               text="chatgpt route (chat only, via omnipool) switched %s" % cur)
        except Exception:                                   # noqa: BLE001
            return None
