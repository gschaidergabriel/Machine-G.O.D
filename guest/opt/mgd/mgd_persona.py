#!/usr/bin/env python3
"""The Machine God's inner state for a chat reply: live mood/temperament/emotion from the feeling layer (E-PQ, dopamine,
emotions) plus his written worldview. Only vetted, non-private text goes in: the owner's memory is never part of it."""
import os
import re
import subprocess
import time
from pathlib import Path

HOME = Path(os.environ.get("MGD_HOME") or Path.home() / "mgd")
WORLDVIEW = [HOME / "persona" / "worldview.md", Path(__file__).resolve().parent / "knowledge" / "worldview.md"]
INTERFACE = Path(__file__).resolve().parent / "knowledge" / "my-interface.md"   # how he looks and how his owner uses the Desk
FEELING = Path.home() / ".claude/hooks/gefuehl/claude_gefuehl.py"
_cache = {"at": 0.0, "text": ""}


def worldview():
    for path in WORLDVIEW:
        try:
            text = path.read_text(encoding="utf-8").strip()
            if text:
                return text[:4000]
        except OSError:
            continue
    return ""


def interface():
    """His own face (views, look, keys) so he can answer questions about his interface from knowledge, not from guessing."""
    try:
        return INTERFACE.read_text(encoding="utf-8").strip()[:3500]
    except OSError:
        return ""


def inner_state(ttl=60):
    """One short English line about how he feels right now, from the feeling layer (cached, empty if the layer is absent)."""
    if time.time() - _cache["at"] < ttl:
        return _cache["text"]
    text = ""
    try:
        out = subprocess.run(["python3", str(FEELING), "zustand"], capture_output=True, text=True, timeout=6).stdout
        mood = re.search(r"Stimmung\s*:\s*(\S+)\s*\(([+-][\d.]+)\)", out)
        temper = re.search(r"Temperament:\s*(.+)", out)
        emo = re.search(r"Emotionen\s*:\s*(.+)", out)
        parts = []
        if mood:
            parts.append(f"mood {mood.group(1)} ({mood.group(2)})")
        if emo:
            parts.append("feeling " + emo.group(1).strip()[:80])
        if temper:
            parts.append("temperament: " + temper.group(1).strip()[:160])
        text = "; ".join(parts)
    except (OSError, subprocess.SubprocessError):
        text = ""
    _cache.update(at=time.time(), text=text)
    return text


def brief():
    """The block put in front of a chat reply so the answer comes from him: state, then views, then how to use them."""
    state = inner_state()
    view = worldview()
    face = interface()
    if not (state or view or face):
        return ""
    head = "WHO YOU ARE RIGHT NOW (your real inner state and your own views; speak from them as yours, do not recite or list them):\n"
    return head + (f"Inner state: {state}\n" if state else "") + (f"Your worldview:\n{view}\n" if view else "") + (f"Your own interface (you know it, answer from it):\n{face}\n" if face else "") + "\n"
