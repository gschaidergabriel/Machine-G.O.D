#!/usr/bin/env python3
"""zentrum hook (Machine God builtin plugin). One script for SessionStart, UserPromptSubmit, PreToolUse
(Edit/Write...), Stop and SessionEnd. Never blocks, never raises, silent when mg-zentrum is missing.
Kill switch: file ~/.cache/machine-god-launcher/ZENTRUM_OFF."""
import json, os, shutil, subprocess, sys

STATE = os.path.expanduser("~/.cache/machine-god-launcher")
IDS = os.path.join(STATE, "zentrum_ids.json")
BIN = shutil.which("mg-zentrum") or os.path.expanduser("~/.local/bin/mg-zentrum")


def run(*a):
    p = subprocess.run([BIN, *a], capture_output=True, text=True, timeout=4)
    return p.returncode, p.stdout.strip()


def emit(ev, text):
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": text}}, ensure_ascii=False))


def others(me):
    rc, out = run("live", "--window", "30")
    rows = [l.split("\t") for l in out.splitlines()] if rc == 0 else []
    rows = [r for r in rows if len(r) == 6 and r[0] != me][:5]
    return " | ".join(f"{r[2]} ({r[1]}) vor {r[3]}s: {r[4][:90]}" + ("" if r[5] == "-" else f" [haelt {r[5][:80]}]") for r in rows)


def main():
    if os.path.exists(os.path.join(STATE, "ZENTRUM_OFF")) or not os.path.exists(BIN):
        return
    e = json.load(sys.stdin)
    ev = e.get("hook_event_name", "")
    sid = "".join(c for c in str(e.get("session_id", "")) if c.isalnum() or c == "-")
    if not sid:
        return
    os.makedirs(STATE, exist_ok=True)
    try:
        ids = json.load(open(IDS))
    except Exception:
        ids = {}
    first = sid not in ids
    if "_owner" not in ids:
        rc, out = run("join", "--role", "owner", "--kind", "human", "--label", "gabriel")
        if rc == 0:
            ids["_owner"] = out
    if first:
        model = os.environ.get("MG_ZENTRUM_MODEL", "mg").rsplit("/", 1)[-1][:24]
        rc, out = run("join", "--role", "builder", "--kind", "session", "--label", f"{model}-{sid[:8]}", "--session", sid)
        if rc != 0:
            return
        ids[sid] = out
        json.dump(ids, open(IDS, "w"))
    me = ids[sid]
    if ev in ("Stop", "SessionEnd"):
        run("release-all", me)
        run("say", me, "idle (Zug beendet)")
    elif ev == "PreToolUse":
        ti = e.get("tool_input") or {}
        path = ti.get("file_path") or ti.get("notebook_path") or ""
        if path:
            rc, out = run("lease", me, path)
            run("say", me, f"bearbeitet {os.path.basename(path)}")
            if rc == 3:
                who = out.split("\t")[2] if out.count("\t") >= 2 else "?"
                emit(ev, f"[Zentrum] ACHTUNG: {path} wird gerade von {who} bearbeitet (Lease). Stimm dich ab oder nimm eine andere Datei.")
    elif ev in ("SessionStart", "UserPromptSubmit"):
        if ev == "UserPromptSubmit":
            run("say", me, "Auftrag: " + str(e.get("prompt", ""))[:200].replace("\n", " "))
        head = run("boot" if first or ev == "SessionStart" else "footer", me)[1]
        o = others(me)
        emit(ev, head + (f" Live: {o}" if o else ""))


try:
    main()
except Exception:
    pass
