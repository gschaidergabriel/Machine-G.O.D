#!/usr/bin/env python3
"""Mechanical acceptance for the chat popup (soft plop sound, animated speech bubbles, live chat). Prints POPUP-PASS only if all hold."""
import os, re, sys
G = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guest/opt/mgd")
sys.path.insert(0, G); bad = []
try:
    import mgd_popup, mgd_browser as B
    a = {"id": "a1", "token": "tok", "question": "Which camera?", "options": ["Yes", "No"], "kind": "question", "why": "", "answer": None}
    h = mgd_popup.render(a)
    for n in ("AudioContext", "gain", "prefers-reduced-motion", 'id="chat"', "bubble", "/popup/", "/chat", "Which camera?"):
        if n not in h: bad.append(f"popup html lacks {n}")
    if re.search(r'(src|href)\s*=\s*["\']https?://', h): bad.append("external src/href in popup")
    if len(h) > 60000: bad.append("popup html >60KB")
    seen = []
    def fwd(text): seen.append(text); return {"reply": "hello human"}
    B.asks["a1"] = a
    if B.popup_chat("a1", "WRONG", "hi", fwd)[0] != 403: bad.append("wrong token must give 403")
    if B.popup_chat("a9", "tok", "hi", fwd)[0] not in (403, 404): bad.append("unknown ask must be refused")
    s, r = B.popup_chat("a1", "tok", "hi there", fwd)
    if s != 200 or r.get("reply") != "hello human" or seen != ["hi there"]: bad.append(f"valid chat not forwarded: {s} {r} {seen}")
    if B.popup_chat("a1", "tok", "x" * 5000, fwd)[0] != 400 and len(seen[-1]) > 2000: bad.append("overlong text must be cut or refused")
except Exception as e: bad.append(f"popup api: {e!r}")
print("\n".join(bad) if bad else "POPUP-PASS"); sys.exit(1 if bad else 0)
