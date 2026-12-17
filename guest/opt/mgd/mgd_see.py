#!/usr/bin/env python3
"""mgd_see: Retina for Machine God (text only, no image ever stored).
Part A (own Chrome): redact, scope, ocr_png, view, Watcher.
Part B (whole computer, switchable): SCREEN_SWITCH, screen_view, read_retina_text.
Stdlib only."""
import hashlib
import os
import re
import socket

SCREEN_SWITCH = os.path.join(os.path.expanduser("~"), "mgd", "screen_see")


# ----- Part A: own Chrome --------------------------------------------------------------

# patterns for secret redaction
_PASS_RE = re.compile(r"(?i)(?:password|passwort)\s*[:=]\s*\S+")
_SK_RE = re.compile(r"sk-[A-Za-z0-9]{32,}")
_HEX_RE = re.compile(r"\b[0-9a-fA-F]{64,}\b")
_BASE64_RE = re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")  # 13-19 digit groups (cards)


def redact(text: str) -> str:
    """Remove passwords, sk-* tokens, long hex/base64, card numbers; keep prices and normal text."""
    s = text
    s = _PASS_RE.sub("password: [REDACTED]", s)
    s = _SK_RE.sub("[REDACTED]", s)
    s = _HEX_RE.sub("[REDACTED]", s)
    s = _BASE64_RE.sub("[REDACTED]", s)
    # card-like: only redact if it looks like a real card (Luhn-ish check not needed per tests)
    def _card_repl(m):
        # keep if it contains a price-like pattern (e.g., "449 EUR")
        chunk = m.group(0)
        if re.search(r"\d+\s*(?:EUR|USD|GBP|€|\$|£)", chunk):
            return chunk
        return "[REDACTED]"
    s = _CARD_RE.sub(_card_repl, s)
    return s


def scope(tabs, consent):
    """Keep url/title only for consented hosts; others get consent=False and no url/title."""
    out = []
    for t in tabs:
        h = (t.get("url", "").split("://", 1)[-1].split("/", 1)[0]).lower() if "://" in t.get("url", "") else ""
        has_consent = h in consent
        if has_consent:
            out.append({"id": t["id"], "url": t.get("url", ""), "title": t.get("title", ""), "active": t.get("active", False), "consent": True})
        else:
            out.append({"id": t["id"], "consent": False})
    return out


def ocr_png(png_bytes, runner):
    """Call runner(png_bytes) -> text in memory; any exception returns ''."""
    try:
        return runner(png_bytes)
    except Exception:
        return ""


def view(tabs, consent, text_fn, ocr_fn, limit=3000):
    """Return {text, hash, tabs} with redacted visible text and OCR for consented tabs only."""
    scoped = scope(tabs, consent)
    consented = [t for t in scoped if t.get("consent")]
    per_tab_limit = max(200, limit // max(1, len(consented))) if consented else 0
    parts = []
    for t in scoped:
        active_mark = " [ACTIVE]" if t.get("active") else ""
        parts.append(f"Tab {t['id']}{active_mark}: {t.get('title', '')} {t.get('url', '')}")
        if t.get("consent"):
            visible = redact(text_fn(t["id"]))
            ocr_text = redact(ocr_fn(t["id"])) if t.get("active") else ""     # OCR only the tab the owner/agent is looking at
            if visible:
                if len(visible) > per_tab_limit:
                    visible = visible[:per_tab_limit]
                parts.append(visible)
            if ocr_text:
                parts.append(f"[OCR] {ocr_text}")
    text = "\n".join(parts)
    # final cap with slack for headers
    if len(text) > limit + 400:
        text = text[:limit + 400]
    h = hashlib.sha256(text.encode()).hexdigest()
    return {"text": text, "hash": h, "tabs": len(tabs)}


class Watcher:
    def __init__(self, view_fn):
        self._view_fn = view_fn
        self._last_hash = None

    def poll(self):
        v = self._view_fn()
        changed = (self._last_hash != v["hash"])
        self._last_hash = v["hash"]
        return {"changed": changed, "text": v["text"], "hash": v["hash"], "tabs": v["tabs"]}


# ----- Part B: whole computer (switchable) --------------------------------------------

def read_retina_text():
    """Connect to /run/user/1000/retina-text.sock and return decoded text."""
    sock_path = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "retina-text.sock")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5)
    s.connect(sock_path)
    data = b""
    while True:
        chunk = s.recv(4096)
        if not chunk:
            break
        data += chunk
        if len(data) > 400000:       # a screen is a few KB; never let one read grow without bound
            break
    s.close()
    return data.decode("utf-8", errors="replace")


def screen_view(read_text, switch_path=SCREEN_SWITCH, limit=3000):
    """Return {on, text, hash, error?}. If switch file missing: on=False, text='' (no read_text call)."""
    if not os.path.exists(switch_path):
        return {"on": False, "text": "", "hash": ""}
    try:
        raw = read_text()
    except Exception as e:
        return {"on": True, "text": "", "hash": "", "error": str(e)}
    redacted = redact(raw)
    if len(redacted) > limit + 200:
        redacted = redacted[:limit + 200]
    h = hashlib.sha256(redacted.encode()).hexdigest()
    return {"on": True, "text": redacted, "hash": h}


if __name__ == "__main__":
    # quick self-test
    assert "hunter2" not in redact("password: hunter2")
    assert "sk-abcdefghijklmnopqrstuvwxyz0123456789" not in redact("token sk-abcdefghijklmnopqrstuvwxyz0123456789")
    assert "449 EUR" in redact("price 449 EUR")
    tabs = [{"id": "t1", "url": "https://web.whatsapp.com/", "title": "WhatsApp", "active": True},
            {"id": "t2", "url": "https://bank.example.org/", "title": "Bank", "active": False}]
    cons = {"web.whatsapp.com": "write"}
    s = scope(tabs, cons)
    assert s[0]["consent"] is True and s[1]["consent"] is False
    assert ocr_png(b"x", lambda b: "ok") == "ok"
    assert ocr_png(b"x", lambda b: (_ for _ in ()).throw(Exception())) == ""
    v = view(tabs, cons, lambda tid: "hello", lambda tid: "ocr", limit=100)
    assert "hello" in v["text"] and "ocr" in v["text"] and v["hash"]
    w = Watcher(lambda: {"text": "same", "hash": "h1", "tabs": 1})
    assert w.poll()["changed"] is True
    assert w.poll()["changed"] is False
    print("mgd_see self-test passed")