#!/usr/bin/env python3
"""mgd_hooks_settings: build / merge the guest hook registrations for the 22 hooks that mgd_sync.py listed in NOT_PORTED.md.
  mgd_hooks_settings.py overlay [--src ~/.claude/settings.json] [--out guest/opt/mgd/hooks/hooks_settings.json]
        read the HOST settings (read-only), map every hook command that points at a ported script to its /opt/mgd/hooks command (same event, matcher, timeout), write the overlay.
        A host hook whose script is not in the mapping is left out and printed as 'UNMAPPED' (rc 0).
  mgd_hooks_settings.py merge SETTINGS_IN [--overlay F] [--out F]
        add the overlay hooks to a guest settings.json (idempotent: a command that is already registered is not added twice); prints HOOKS_MERGED <added>.
        Without --out the result goes to stdout. The owner calls this from mgd_sync.filter_settings (one line) or after it; nothing here touches the host."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OVERLAY = os.path.join(os.path.dirname(HERE), "guest", "opt", "mgd", "hooks", "hooks_settings.json")
H = "/opt/mgd/hooks"
# host command regex -> guest command (first match wins; args after the script are kept via {1})
MAP = [
    (r"stop-sound\.py", "python3 %s/stop_sound.py" % H),
    (r"andreas-claude/bin/hooks\.py (\w+)", "python3 %s/andreas_claude/bin/hooks.py {1}" % H),
    (r"andreas-claude/bin/letzte-chats\.py", "python3 %s/andreas_claude/bin/letzte-chats.py" % H),
    (r"\.claude/udb/udb_hook\.py", "python3 %s/udb/udb_hook.py" % H),
    (r"freezwang/fz\.py hook", "python3 -I %s/freezwang/fz.py hook" % H),
    (r"orchestrator/hooks/reentry\.py", "python3 %s/orchestrator/hooks/reentry.py" % H),
    (r"orchestrator/hooks/agent_start\.py", "python3 %s/orchestrator/hooks/agent_start.py" % H),
    (r"orchestrator/hooks/session_end\.py", "python3 %s/orchestrator/hooks/session_end.py" % H),
    (r"orchestrator/hooks/subagent_stop\.py", "python3 %s/orchestrator/hooks/subagent_stop.py" % H),
    (r"orchestrator/hooks/stop_failure\.py", "python3 %s/orchestrator/hooks/stop_failure.py" % H),
    (r"zwischenstand", """bash -c 'f=$(ls -t "$HOME"/.claude/state/zwischenstand/*.md 2>/dev/null | head -1); [ -n "$f" ] && cat "$f"; exit 0'"""),
    (r"von-gabriel/hooks/merke_spur\.py hook", "python3 %s/von_gabriel/hooks/merke_spur.py hook" % H),
    (r"von-gabriel/hooks/raum_sicht_hook\.py", "python3 %s/von_gabriel/hooks/raum_sicht_hook.py" % H),
    (r"frankenstein3/plugin/scripts/reentry\.py (\w+)", "python3 %s/frank3/reentry.py {1}" % H),
    (r"hooks/free_tokens_anhang\.py", "python3 -I %s/free_tokens_anhang.py" % H),
    (r"bin/pool-gate\.py", "python3 %s/pool_gate.py" % H),
    (r"star/titan_claude/hook\.py", "python3 -I %s/titan/titan_mx.py" % H),
]


def map_command(cmd):
    for rx, new in MAP:
        m = re.search(rx, cmd)
        if m:
            return new.replace("{1}", m.group(1)) if m.groups() else new
    return None


def build_overlay(settings):
    out, unmapped = {}, []
    for ev, groups in (settings.get("hooks") or {}).items():
        for g in groups:
            hs = []
            for h in g.get("hooks", []):
                new = map_command(h.get("command", ""))
                if new:
                    hs.append(dict(h, command=new))
                else:
                    unmapped.append((ev, h.get("command", "")[:90]))
            if hs:
                grp = {"hooks": hs}
                if "matcher" in g:
                    grp["matcher"] = g["matcher"]
                out.setdefault(ev, []).append(grp)
    return {"hooks": out}, unmapped


def merge(settings, overlay):
    s = json.loads(json.dumps(settings))
    hooks = s.setdefault("hooks", {})
    have = {(ev, h.get("command")) for ev, gs in hooks.items() for g in gs for h in g.get("hooks", [])}
    added = 0
    for ev, groups in overlay.get("hooks", {}).items():
        for g in groups:
            new = [h for h in g["hooks"] if (ev, h["command"]) not in have]
            for h in new:
                have.add((ev, h["command"]))
            if not new:
                continue
            target = next((x for x in hooks.setdefault(ev, []) if x.get("matcher") == g.get("matcher") and "gwt_hook" not in json.dumps(x)), None)
            if target is None:
                hooks[ev].insert(0, dict({k: v for k, v in g.items() if k != "hooks"}, hooks=new))
            else:
                target["hooks"].extend(new)
            added += len(new)
    return s, added


def _arg(a, name, default=None):
    return a[a.index(name) + 1] if name in a else default


def main(a):
    if not a or a[0] not in ("overlay", "merge"):
        print(__doc__)
        return 2
    if a[0] == "overlay":
        src = os.path.expanduser(_arg(a, "--src", "~/.claude/settings.json"))
        ov, un = build_overlay(json.load(open(src)))
        text = json.dumps(ov, indent=1, ensure_ascii=False) + "\n"
        out = _arg(a, "--out", OVERLAY)
        open(out, "w").write(text)
        n = sum(len(g["hooks"]) for gs in ov["hooks"].values() for g in gs)
        for ev, c in un:
            print("UNMAPPED", ev, c)
        print("OVERLAY_OK %d hooks" % n)
        return 0
    s = json.load(open(a[1]))
    ov = json.load(open(_arg(a, "--overlay", OVERLAY)))
    res, added = merge(s, ov)
    if "--out" in a:
        json.dump(res, open(_arg(a, "--out"), "w"), indent=2, ensure_ascii=False)
    else:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    print("HOOKS_MERGED %d" % added, file=sys.stderr if "--out" not in a else sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
