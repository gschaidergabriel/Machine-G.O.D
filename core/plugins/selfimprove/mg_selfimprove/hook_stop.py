#!/usr/bin/env python3
"""Claude Code Stop hook (stage 1, shadow only): queue a finished code task. Prints nothing, ALWAYS exits 0 (fail open)."""
import json
import os
import sys


def _run() -> None:
    if os.environ.get("MG_SELFIMPROVE", "").strip().lower() != "shadow":
        return
    # also works under `python3 -I`, which does not put the script's directory on sys.path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from mg_selfimprove import store
    from mg_selfimprove.trace import extract
    data = json.loads(sys.stdin.read() or "{}")
    t = extract(str(data.get("transcript_path") or ""))
    if not t.get("is_code_task"):
        return
    con = store.connect(os.environ.get("MG_SI_DB") or None)
    try:
        store.enqueue(con, str(data.get("session_id") or ""), str(data.get("cwd") or os.getcwd()),
                      t["files"], t["tools"], t["outcome"], t["error_text"])
    finally:
        con.close()


if __name__ == "__main__":
    try:
        _run()
    except BaseException:  # noqa: BLE001 - a hook must never break the session
        pass
    sys.exit(0)
