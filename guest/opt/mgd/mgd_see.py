#!/usr/bin/env python3
"""mgd_see: Retina for Machine God's OWN Chrome window (text only, no image ever stored).
Functions: redact, scope, ocr_png, view, Watcher. Stdlib only."""
import hashlib
import re
import subprocess


def redact(text: str) -> str:
    """Remove secrets but keep normal text and prices."""
    if not text:
        return ""
    # password: / passwort:
    text = re.sub(r"(?i)(password|passwort)\s*:\s*\S+", r"\1: [REDACTED]", text)
    # API keys like sk-...
    text = re.sub(r"\bsk-[a-zA-Z0-9]{32,}\b", "[REDACTED]", text)
    # Long hex strings (64+ chars)
    text = re.sub(r"\b[0-9a-fA-F]{64,}\b", "[REDACTED]", text)
    # Long base64 strings (44+ chars, typical for secrets)
    text = re.sub(r"\b[A-Za-z0-9+/]{44,}={0,2}\b", "[REDACTED]", text)
    # Card numbers: 13-19 digits in groups of 4
    text = re.sub(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "[REDACTED]", text)
    text = re.sub(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{3}\b", "[REDACTED]", text)
    text = re.sub(r"\b\d{4}[\s-]?\d{6}[\s-]?\d{5}\b", "[REDACTED]", text)  # Amex
    return text


def scope(tabs: list[dict], consent: dict[str, str]) -> list[dict]:
    """Keep url/title only for consented hosts; others get consent=False and no url/title."""
    out = []
    for t in tabs:
        url = t.get("url", "")
        host = ""
        try:
            from urllib.parse import urlparse
            host = urlparse(url).netloc.lower()
        except Exception:
            pass
        if host in consent:
            out.append({**t, "consent": True})
        else:
            nt = {"id": t.get("id"), "active": t.get("active", False), "consent": False}
            out.append(nt)
    return out


def ocr_png(png_bytes: bytes, runner) -> str:
    """Run runner(bytes)->text in memory; any exception returns ''."""
    try:
        return runner(png_bytes) or ""
    except Exception:
        return ""


def _tesseract_runner(png_bytes: bytes) -> str:
    """Default runner: pipe PNG to tesseract via stdin, no temp files."""
    try:
        proc = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "deu+eng"],
            input=png_bytes,
            capture_output=True,
            timeout=10,
        )
        return proc.stdout.decode("utf-8", errors="ignore").strip()
    except Exception:
        return ""


def view(tabs: list[dict], consent: dict[str, str], text_fn, ocr_fn, limit: int) -> dict:
    """Text-only digest: every tab listed (active marked), consented tabs show redacted page text + OCR."""
    scoped = scope(tabs, consent)
    parts = []
    for t in scoped:
        mark = " [ACTIVE]" if t.get("active") else ""
        parts.append(f"Tab {t.get('id')}: {t.get('title', '')} {t.get('url', '')}{mark}")
        if t.get("consent"):
            page_text = text_fn(t["id"]) if text_fn else ""
            if page_text:
                page_text = redact(page_text)
                if len(page_text) > limit:
                    page_text = page_text[:limit] + " …"
                parts.append(page_text)
            ocr_text = ocr_fn(t["id"]) if ocr_fn else ""
            if ocr_text:
                ocr_text = redact(ocr_text)
                parts.append(f"[OCR] {ocr_text}")
    text = "\n".join(parts)
    h = hashlib.sha256(text.encode()).hexdigest()
    return {"text": text, "hash": h, "tabs": len(tabs)}


class Watcher:
    """Poll a view_fn; report changed=True only when hash differs."""

    def __init__(self, view_fn):
        self._view_fn = view_fn
        self._last_hash = None

    def poll(self) -> dict:
        v = self._view_fn()
        changed = v["hash"] != self._last_hash
        self._last_hash = v["hash"]
        return {"changed": changed, "text": v["text"], "hash": v["hash"], "tabs": v["tabs"]}
