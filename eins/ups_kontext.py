#!/usr/bin/env python3
"""eins/ups_kontext.py: fuehrt alle UserPromptSubmit-Hooks einer settings.json mit einem Test-Prompt aus und zeigt je Hook, wie viel Kontext er liefert und wie er beginnt.
Zweck: die Kontextbausteine, die eine Sitzung VOR der Antwort sieht (Host vs MGD-Stage in der Sandbox) nebeneinander stellen.
Host-Lauf nur mit --host-ok (Hooks schreiben dann Probe-Zeilen mit Sitzungs-ID eins-probe-ups ueber die DB-Bruecke); sonst nur in der Sandbox (MGD_SANDBOX=1).
  ups_kontext.py [--settings PFAD] [--prompt TEXT] [--host-ok] [--voll]"""
import json, os, re, subprocess, sys
a = sys.argv[1:]
st = os.path.expanduser(a[a.index("--settings") + 1]) if "--settings" in a else os.path.expanduser("~/.claude/settings.json")
pr = a[a.index("--prompt") + 1] if "--prompt" in a else "Wie geht es dir?"
if os.environ.get("MGD_SANDBOX") != "1" and "--host-ok" not in a:
    sys.exit("refusing: Host-Lauf nur mit --host-ok, sonst in der Sandbox (MGD_SANDBOX=1)")
s = json.load(open(st))
env = dict(os.environ)
env.update(s.get("env") or {})
if os.environ.get("PATH") and "PATH" in (s.get("env") or {}) and os.environ.get("MGD_SANDBOX") == "1":
    env["PATH"] = os.environ["PATH"]
pl = {"hook_event_name": "UserPromptSubmit", "prompt": pr, "session_id": "eins-probe-ups", "cwd": os.getcwd(), "transcript_path": "/tmp/none.jsonl"}
tot = 0
for g in s["hooks"].get("UserPromptSubmit", []):
    for h in g["hooks"]:
        c = h["command"]
        try:
            p = subprocess.run(["bash", "-c", c], input=json.dumps(pl), capture_output=True, text=True, timeout=45, env=env)
            o = p.stdout.strip()
            rc = p.returncode
            try:
                j = json.loads(o)
                ctx = (j.get("hookSpecificOutput") or {}).get("additionalContext", "") or j.get("systemMessage", "") or ""
            except ValueError:
                ctx = o
        except subprocess.TimeoutExpired:
            ctx, rc = "", 124
        tot += len(ctx)
        name = (re.findall(r"[\w\-]+\.py", c) or ["?"])[0]
        print("%-26s rc=%-3s %5d | %s" % (name, rc, len(ctx), (ctx if "--voll" in a else ctx[:90]).replace("\n", " ")))
print("SUMME_KONTEXT_ZEICHEN", tot)
