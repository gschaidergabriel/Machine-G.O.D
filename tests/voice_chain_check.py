#!/usr/bin/env python3
"""Acceptance check for guest/opt/mgd/voice/llmchain.py (fakes only, no network)."""
import importlib.util, json, os, subprocess, sys, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("llmchain", os.path.join(HERE, "..", "guest", "opt", "mgd", "voice", "llmchain.py"))
lc = importlib.util.module_from_spec(spec); spec.loader.exec_module(lc)
bad = []
def check(n, ok, d=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else " " + d)); (ok or bad.append(n))
def boom(e):
    def f(p, t): raise e
    return f
ok = lambda p, t: "Antwort"
noheal = lambda: ""
r = lc.run_chain("x", [("grok", 1, ok)], heal=noheal)
check("grok_first_wins", r["text"] == "Antwort" and r["model"] == "grok" and r["notes"] == [])
r = lc.run_chain("x", [("grok", 1, boom(urllib.error.URLError("refused"))), ("klein", 1, ok)], heal=lambda: "Grok-Dienst war aus, ich habe ihn gestartet.")
check("small_after_grok", r["model"] == "klein" and "Dienst nicht erreichbar" in r["notes"][-1] and r["notes"][0].startswith("Grok-Dienst war aus"), str(r))
r = lc.run_chain("x", [("grok", 1, boom(TimeoutError("timed out"))), ("klein", 1, boom(urllib.error.HTTPError("u", 429, "m", {}, None))), ("haiku", 1, ok)], load=36.0, heal=noheal)
check("haiku_last_with_reasons", r["model"] == "haiku" and "Haiku uebernimmt" in r["notes"][-1] and "Last 36" in r["notes"][-1] and "Limit erreicht" in r["notes"][-1], str(r))
r = lc.run_chain("x", [("grok", 1, boom(urllib.error.HTTPError("u", 404, "m", {}, None))), ("klein", 1, ok)], heal=noheal)
check("grok_no_account_reason", "kein Grok-Konto" in r["notes"][-1], str(r))
r = lc.run_chain("SECRET-PROMPT", [("grok", 1, boom(ValueError("SECRET-PROMPT boom"))), ("haiku", 1, boom(subprocess.TimeoutExpired("c", 1)))], heal=noheal)
check("all_fail_reports_reasons", r["text"] == "" and "Kein Modell" in r["notes"][0] and "zu langsam" in r["notes"][0], str(r))
check("prompt_not_leaked", "SECRET-PROMPT" not in json.dumps(r))
calls = []
def post(path, data=None):
    calls.append(path); return json.dumps({"installiert": True, "laeuft": False, "gesund": False})
lc._last_heal[0] = 0.0
check("heal_starts_service", "gestartet" in lc.heal_grok(post=post) and calls == ["/api/grok/status", "/api/grok/start"], str(calls))
check("heal_rate_limited", lc.heal_grok(post=post) == "" and len(calls) == 2)
print("VOICE-CHAIN-FAIL: " + ", ".join(bad) if bad else "VOICE-CHAIN-PASS")
sys.exit(1 if bad else 0)
