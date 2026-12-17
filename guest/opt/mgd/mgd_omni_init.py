#!/usr/bin/env python3
"""ExecStartPre of mgd-omni.service: make the in-VM brain's home ready, idempotently, never printing a secret.
Keeps the client key the guest tools already hold (/home/mg/.secret/omni.key) by pinning it in settings.json (harness.<app>.key)."""
import json
import os
import pwd
import secrets
import sys

HOME_DIR = os.environ.get("OMNIPOOL_HOME", "/home/mg/.brain/omnipool")
KEYS_FILE = os.environ.get("KEYS_FILE", "/opt/mgd/secret/brain-keys.env")
CLIENT_KEY = os.environ.get("MGD_CLIENT_KEY", "/home/mg/.secret/omni.key")
APPS = ("openai", "claude_code")          # openai = every OpenAI-style tool; claude_code = the claude CLI (its approved key suffix is this key)
SLOT_AUS = ["GROQ_API_KEY", "GROQ2_API_KEY"]   # belong to the host's data agents, never to routing


def client_key():
    try:
        k = open(CLIENT_KEY).read().strip()
        if k:
            return k
    except OSError:
        pass
    k = "op-openai-" + secrets.token_hex(12)
    os.makedirs(os.path.dirname(CLIENT_KEY), mode=0o700, exist_ok=True)
    fd = os.open(CLIENT_KEY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(k + "\n")
    try:
        u = pwd.getpwnam("mg")
        os.chown(CLIENT_KEY, u.pw_uid, u.pw_gid)
        os.chown(os.path.dirname(CLIENT_KEY), u.pw_uid, u.pw_gid)
    except (KeyError, PermissionError):
        pass
    return k


def merge_settings(cur, key):
    s = dict(cur)
    if not s.get("app_key"):
        s["app_key"] = "op-" + secrets.token_hex(16)
    s["keys_file"] = KEYS_FILE
    s["melden"] = False
    s["slot_aus"] = sorted(set(s.get("slot_aus") or []) | set(SLOT_AUS))
    h = dict(s.get("harness") or {})
    for a in APPS:
        e = dict(h.get(a) or {})
        e.update({"an": True, "key": key})
        e.setdefault("klasse", "auto")
        h[a] = e
    s["harness"] = h
    return s


def main():
    os.makedirs(os.path.join(HOME_DIR, "state"), exist_ok=True)
    key = client_key()
    path = os.path.join(HOME_DIR, "settings.json")
    try:
        cur = json.load(open(path))
        if not isinstance(cur, dict):
            cur = {}
    except (OSError, ValueError):
        cur = {}
    new = merge_settings(cur, key)
    if new != cur:
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(new, f, indent=1)
        os.replace(tmp, path)
    if os.path.exists(KEYS_FILE):
        os.chmod(KEYS_FILE, 0o600)
        slots = sum(1 for ln in open(KEYS_FILE) if "=" in ln and not ln.lstrip().startswith("#"))
    else:
        slots = 0
    print("mgd-omni-init ok: settings=%s keys_file=%s slots=%d" % (path, "present" if slots else "MISSING", slots))
    return 0


if __name__ == "__main__":
    sys.exit(main())
