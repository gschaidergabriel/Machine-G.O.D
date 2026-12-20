#!/usr/bin/env python3
"""koerper_zwilling/kopf_bruecke.py -- twin state -> existing head service pixy-kopf, in words only.
Pure functions + thin CLI bridge. Stdlib only.
"""
import json
import os
import shutil
import subprocess
import sys
import time


def strain(s: dict) -> list:
    """Return list of reason strings for strain conditions."""
    reasons = []
    t1 = s.get("T1")
    if t1 is not None and t1 >= 88.0:
        reasons.append("T1 >= 88")
    util = s.get("util")
    f_ratio = s.get("f_ratio")
    if util is not None and util >= 0.85 and f_ratio is not None and f_ratio < 0.5:
        reasons.append("util/clock")
    return reasons


def decide(state, last_sent, now, off=False):
    """Return (intent|None, reason)."""
    if off:
        return None, "off switch"
    if not state:
        return None, "no state"
    if last_sent is not None and now - last_sent < 1200:
        return None, "cooldown"
    reasons = strain(state)
    if reasons:
        return "ruh dich aus", "; ".join(reasons)
    return None, "no strain"


def find_cli():
    """Locate pixy-kopf CLI."""
    cli = shutil.which("pixy-kopf")
    if cli:
        return cli
    fallback = os.path.expanduser("~/entityos-mgd/host/pixy-kopf/bin/pixy-kopf")
    if os.path.isfile(fallback):
        return fallback
    return None


def send(cli, text, run=subprocess.run):
    """Send intent to head CLI. Returns (rc, parsed_json_or_fallback)."""
    cmd = [sys.executable, cli, "absicht", text]
    res = run(cmd, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    try:
        data = json.loads(res.stdout or "{}")
    except json.JSONDecodeError:
        data = {"ok": False}
    return res.returncode, data


def _state_dir():
    return os.environ.get("ZWILLING_STATE_DIR") or os.path.expanduser("~/.local/share/zwilling-embodiment")


def _log_path():
    return os.path.join(_state_dir(), "kopf_bruecke.jsonl")


def _off_path():
    return os.path.join(_state_dir(), "KOPF_BRUECKE_AUS")


def _read_last_sent(log_path):
    """Return ts of last log line with sent=true, or None."""
    if not os.path.isfile(log_path):
        return None
    last = None
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if obj.get("sent") is True:
                    last = obj.get("ts")
            except json.JSONDecodeError:
                continue
    return last


def _append_log(log_path, entry):
    """Append one JSON line, chmod 600, print it."""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    try:
        os.chmod(log_path, 0o600)
    except Exception:
        pass
    print(json.dumps(entry, ensure_ascii=False))


def main(argv):
    from koerper_zwilling import pipeline, zwilling

    log_path = _log_path()
    off_path = _off_path()

    off = os.path.isfile(off_path)
    state, _ = zwilling.last_state(pipeline.conn())
    if "--probe" in argv:
        state = dict(state or {}, T1=89.0)

    now = time.time()
    last_sent = _read_last_sent(log_path)

    intent, why = decide(state, last_sent, now, off)

    sent = False
    reply_cmd = None
    cli = find_cli()

    if intent and "--dry" not in argv:
        if cli is None:
            entry = {
                "ts": now,
                "decision": intent,
                "why": why,
                "sent": False,
                "probe": "--probe" in argv,
                "error": "cli not found",
            }
            _append_log(log_path, entry)
            return 1
        rc, reply = send(cli, intent)
        sent = rc == 0 and reply.get("ok") is True
        reply_cmd = (reply.get("absicht") or {}).get("cmd")

    entry = {
        "ts": now,
        "decision": intent,
        "why": why,
        "sent": sent,
        "probe": "--probe" in argv,
    }
    if reply_cmd is not None:
        entry["reply_cmd"] = reply_cmd
    _append_log(log_path, entry)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.exit(main(sys.argv[1:]))
