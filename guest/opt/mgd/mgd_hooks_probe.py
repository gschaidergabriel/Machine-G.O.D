#!/usr/bin/env python3
"""mgd_hooks_probe: run EVERY hook registered in a guest settings.json once per event with a dummy payload, the way Claude Code does (bash -c <command>, JSON on stdin,
the hook's own timeout), and report rc / duration / output size / first stderr line per hook. Verdicts: OK (rc 0), BLOCK (rc 2 = would stop the turn/tool), ERR (other rc), TIMEOUT.
Dummy rows are written by hooks that record things, so it only runs where throw-away state is guaranteed: inside the sandbox (MGD_SANDBOX=1, see sync/mgd-hooks-sandbox)
or with --live (the VM's real home; use on a copy of the data disk). Exit 0 only when no hook is ERR/BLOCK/TIMEOUT.
  mgd_hooks_probe.py [--settings ~/.claude/settings.json] [--live] [--json]
EINS-WERDEN (docs/72h/EINS-WERDEN.md): two read-only checks that run anywhere, no hook is executed, nothing is written:
  mgd_hooks_probe.py --parity HOST_SETTINGS.json [--settings GUEST_SETTINGS.json]   hook registrations host vs guest: (event, script) keys missing on either side;
                                                                                     known host->guest renames (pool-gate/pool_gate, stop-sound/stop_sound, titan hook.py/titan_mx.py) count as equal
  mgd_hooks_probe.py --kern [--home DIR]                                            guest identity files: CLAUDE.md carries the Kern rules (German, money, secrets, retina), the settings
                                                                                     outputStyle exists as a file, /opt/mgd/kern-regeln.md is present
Exit 0 only when nothing is missing.
The normal probe also reports STUMM (hooks with 0 byte output) and LOGFEHLER (new error lines in the hook logs during the run: rc 0 alone proves nothing because most hooks fail open); --strikt makes LOGFEHLER fatal."""
import json, os, re, subprocess, sys, tempfile, time

PROMPT = "schreib mir bitte einen kurzen text ueber das wetter"


def payload(ev, matcher, tdir):
    tp = os.path.join(tdir, "t.jsonl")
    if not os.path.exists(tp):
        open(tp, "w").write(json.dumps({"type": "user", "message": {"role": "user", "content": "hallo"}}) + "\n" + json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}) + "\n")
    tool = "Bash"
    if matcher and matcher != "*":
        alts = [a for a in matcher.split("|") if re.fullmatch(r"[A-Za-z_]+", a)]
        tool = alts[0] if alts else "Bash"
    d = {"hook_event_name": ev, "session_id": "probe-0001", "transcript_path": tp, "cwd": tdir, "prompt": PROMPT, "source": "startup", "model": "probe",
         "tool_name": tool, "tool_input": {"command": "ls", "description": "probe", "prompt": "probe", "subagent_type": "claude", "file_path": os.path.join(tdir, "x.txt"), "content": "x"},
         "tool_response": {"output": "ok", "agentId": "probe-agent", "status": "Async agent launched"}, "tool_use_id": "tu-probe", "reason": "other",
         "agent_id": "probe-agent", "agent_type": "claude", "last_assistant_message": "fertig"}
    return d


RENAMES = {"pool-gate.py": "pool_gate.py", "stop-sound.py": "stop_sound.py", "hook.py": "titan_mx.py"}
KERN_MARKERS = [("german", r"(?i)(always|immer)\W+(answer|antworte?\w*)?.{0,40}german|immer deutsch|auf deutsch"), ("geld", r"(?i)(money|geld).{0,60}(trad|binance|krypto)"),
                ("geheimnis", r"(?i)(secret|geheimnis)"), ("retina", r"(?i)retina.{0,200}(gebe ich nicht heraus|never|keinem anderen|not hand)"),
                ("freigabe", r"(?i)(explicit|freigabe|ausdruecklich).{0,80}(chat)"), ("freepool", r"(?i)free-pool|omnipool|gratis-mund|frank_mund")]


def _hook_keys(path):
    """{(event, script-basename [+ first arg])} of every registered hook command (stdlib only)."""
    out = set()
    for ev, groups in (json.load(open(path)).get("hooks") or {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                m = re.findall(r"[\w./\-]+\.(?:py|sh)(?:\s+\w[\w\-]*)?", h.get("command", ""))
                t = (m[0] if m else h.get("command", "")[:60]).split()
                name = os.path.basename(t[0])
                name = RENAMES.get(name, name)
                out.add((ev, name + (" " + t[1] if len(t) > 1 else "")))
    return out


def parity(a):
    host = os.path.expanduser(a[a.index("--parity") + 1])
    guest = os.path.expanduser(a[a.index("--settings") + 1]) if "--settings" in a else os.path.expanduser("~/.claude/settings.json")
    h, g = _hook_keys(host), _hook_keys(guest)
    # guest-only additions that are by design (GWT hook, titan starter shows up as host hook.py)
    only_h, only_g = sorted(h - g), sorted(g - h)
    for k in only_h:
        print("FEHLT_IM_GAST  %-16s %s" % k)
    for k in only_g:
        print("NUR_IM_GAST    %-16s %s" % k)
    print("PARITY host=%d guest=%d fehlt_im_gast=%d nur_im_gast=%d" % (len(h), len(g), len(only_h), len(only_g)))
    return 0 if not only_h else 1


def kern(a):
    home = os.path.expanduser(a[a.index("--home") + 1]) if "--home" in a else os.path.expanduser("~")
    bad = 0
    cm = os.path.join(home, ".claude", "CLAUDE.md")
    txt = open(cm).read() if os.path.isfile(cm) else ""
    print("%-6s CLAUDE.md %s (%d Zeichen)" % ("OK" if txt else "FEHLT", cm, len(txt)))
    bad += 0 if txt else 1
    for name, rx in KERN_MARKERS:
        ok = bool(re.search(rx, txt, re.S))
        bad += 0 if ok else 1
        print("%-6s Kern-Marker %s" % ("OK" if ok else "FEHLT", name))
    try:
        st = json.load(open(os.path.join(home, ".claude", "settings.json")))
    except (OSError, ValueError):
        st = {}
    style = st.get("outputStyle")
    if style:
        d = os.path.join(home, ".claude", "output-styles")
        found = os.path.isdir(d) and any(("name: " + style) in open(os.path.join(d, f)).read() for f in os.listdir(d) if f.endswith(".md"))
        bad += 0 if found else 1
        print("%-6s outputStyle %s als Datei in %s" % ("OK" if found else "FEHLT", style, d))
    kr = "/opt/mgd/kern-regeln.md" if os.path.isdir("/opt/mgd") else os.path.join(os.path.dirname(os.path.abspath(__file__)), "kern-regeln.md")
    print("%-6s %s" % ("OK" if os.path.isfile(kr) else "FEHLT", kr))
    bad += 0 if os.path.isfile(kr) else 1
    print("KERN fehlt=%d" % bad)
    return 0 if bad == 0 else 1


LOG_GLOBS = ("~/.claude/**/*.log", "~/.mgd/**/*.log", "~/.frankenstein3/**/*.log")
LOG_ERR = re.compile(r"(fehler|error|traceback|no such table|readonly)", re.I)


def _log_sizes():
    import glob
    out = {}
    for g in LOG_GLOBS:
        for f in glob.glob(os.path.expanduser(g), recursive=True):
            try:
                out[f] = os.path.getsize(f)
            except OSError:
                pass
    return out


def _log_errors(before):
    """error lines appended to hook logs since `before` (grouped by message with sid/timestamps stripped)"""
    cnt = {}
    for f, size in _log_sizes().items():
        start = before.get(f, 0)
        if size <= start:
            continue
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                new = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        for line in new.splitlines():
            if LOG_ERR.search(line):
                m = re.sub(r"^\S+\s+", "", line)
                m = re.sub(r"sid=\S+", "sid=*", m)[:110]
                cnt[m] = cnt.get(m, 0) + 1
    return cnt


def main(a):
    if "--parity" in a:
        return parity(a)
    if "--kern" in a:
        return kern(a)
    settings = os.path.expanduser(a[a.index("--settings") + 1]) if "--settings" in a else os.path.expanduser("~/.claude/settings.json")
    if os.environ.get("MGD_SANDBOX") != "1" and "--live" not in a:
        print("refusing: hooks write dummy rows; run inside the sandbox (MGD_SANDBOX=1) or pass --live", file=sys.stderr)
        return 2
    s = json.load(open(settings))
    env = dict(os.environ)
    env.update((s.get("env") or {}))
    tdir = tempfile.mkdtemp(prefix="mgd-probe-")
    logs_before = _log_sizes()
    res = []
    for ev, groups in (s.get("hooks") or {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                cmd, to = h.get("command", ""), float(h.get("timeout") or 30)
                t0 = time.time()
                try:
                    p = subprocess.run(["bash", "-c", cmd], input=json.dumps(payload(ev, g.get("matcher"), tdir)), capture_output=True, text=True, timeout=min(to, 60), env=env, cwd=tdir)
                    rc, out, err = p.returncode, p.stdout, p.stderr
                    v = "OK" if rc == 0 else "BLOCK" if rc == 2 else "ERR"
                except subprocess.TimeoutExpired:
                    rc, out, err, v = 124, "", "timeout", "TIMEOUT"
                bad_json = False
                if out.strip().startswith("{"):
                    try:
                        json.loads(out)
                    except ValueError:
                        bad_json = True
                res.append({"event": ev, "matcher": g.get("matcher", ""), "cmd": re.sub(r"\s+", " ", cmd)[:100], "rc": rc, "verdict": v if not bad_json else "BADJSON",
                            "ms": round((time.time() - t0) * 1000), "out_bytes": len(out), "stderr": (err.strip().splitlines() or [""])[0][:110]})
    lf = _log_errors(logs_before)
    if "--json" in a:
        print(json.dumps({"hooks": res, "logfehler": lf}, indent=1, ensure_ascii=False))
    else:
        for r in res:
            print("%-8s %-17s %5dms %5dB rc=%-3s %s%s" % (r["verdict"], r["event"], r["ms"], r["out_bytes"], r["rc"], r["cmd"], ("  | " + r["stderr"]) if r["stderr"] else ""))
        print("PROBE %d hooks: %s" % (len(res), ", ".join("%s=%d" % (k, sum(1 for r in res if r["verdict"] == k)) for k in ("OK", "BLOCK", "ERR", "TIMEOUT", "BADJSON"))))
        print("STUMM  %d von %d Hooks lieferten 0 Byte Ausgabe (rc=0 heisst nur: kein Absturz; viele Hooks sind fail-open)" % (sum(1 for r in res if r["out_bytes"] == 0), len(res)))
        print("LOGFEHLER %d neue Fehlerzeilen in Hook-Logs waehrend des Laufs%s" % (sum(lf.values()), "".join("\n  %4dx %s" % (n, m) for m, n in sorted(lf.items(), key=lambda kv: -kv[1])[:8])))
    if "--strikt" in a and sum(lf.values()):
        return 1
    return 0 if all(r["verdict"] == "OK" for r in res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
