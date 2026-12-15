#!/usr/bin/env python3
"""PreToolUse hook: pool-router gate (guest port of ~/.claude/bin/pool-gate.py). Blocks Claude's direct way for routine classes with erzwingung=sperre,
counts all others. FAIL-OPEN: any error = allow. Rules/switches: /opt/mgd/mgd_pool_router.py + star_konfig (pool_router.aktiv / pool_router.sperre)."""
import json, os, sys
try:
    sys.path.insert(0, os.environ.get("MGD_HOOKS_DIR", "/opt/mgd/hooks"))
    import mgd_hookenv  # noqa: F401  (DB env of the VM)
    d = json.load(sys.stdin)
    sys.path.insert(0, os.path.dirname(os.environ.get("MGD_HOOKS_DIR", "/opt/mgd/hooks")))
    import mgd_pool_router as pool_router
    aktion, grund = pool_router.gate_entscheidung(d.get("tool_name", ""), d.get("tool_input") or {}, d.get("session_id"))
    if aktion == "sperren":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": grund}}, ensure_ascii=False))
except Exception:
    pass
