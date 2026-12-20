#!/usr/bin/env python3
"""mgd_omni: the ONE way guest code calls a language model (organ 'Modell ueber Omnipool'). Stdlib only, never prints or logs the key.
No local model runtime anywhere, no local model port. Only the omnipool (API-OMNI-BRAIN on the host).
URL: $OMNIPOOL_URL, else the guest relay http://127.0.0.1:8799 when it answers, else the guestfwd http://10.0.2.100:8799 (that one only answers requests whose
Host header is local, so the Host header is pinned to 127.0.0.1:8799). Key: $MGD_OMNI_KEY_FILE, else ~/.secret/omni.key (read from the file, passed in a header only).
CLI:  mgd_omni.py ask "<frage>" [--model M] [--max N]   mgd_omni.py models   mgd_omni.py ping"""
import json, os, sys, urllib.request

RELAY = "http://127.0.0.1:8799"
FWD = "http://10.0.2.100:8799"
HOST_HDR = "127.0.0.1:8799"
DEFAULT_MODEL = os.environ.get("MGD_OMNI_MODEL", "omnipool-auto")


def key():
    p = os.environ.get("MGD_OMNI_KEY_FILE") or os.path.join(os.path.expanduser("~"), ".secret", "omni.key")
    try:
        return open(p).read().strip()
    except OSError:
        return ""


def _open(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)


def base():
    if os.environ.get("OMNIPOOL_URL"):
        return os.environ["OMNIPOOL_URL"].rstrip("/")
    try:
        _open(urllib.request.Request(RELAY + "/api/ping", headers={"Host": HOST_HDR}), 0.6).close()
        return RELAY
    except Exception:
        return FWD


def _req(path, body=None, timeout=30):
    b = base()
    h = {"Host": HOST_HDR, "Content-Type": "application/json"}
    k = key()
    if k:
        h["Authorization"] = "Bearer " + k
    data = json.dumps(body).encode() if body is not None else None
    with _open(urllib.request.Request(b + path, data=data, headers=h), timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def chat(prompt, model=None, max_tokens=600, system=None, timeout=45):
    """-> answer text, '' on any failure (callers fail open)."""
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    try:
        d = _req("/v1/chat/completions", {"model": model or DEFAULT_MODEL, "max_tokens": max_tokens, "messages": msgs}, timeout)
        return (d["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ""


def models(timeout=5):
    """-> list of model ids ([] on failure)."""
    try:
        d = _req("/v1/models", None, timeout)
        return [m.get("id") for m in d.get("data", []) if isinstance(m, dict) and m.get("id")]
    except Exception:
        return []


def ping(timeout=3):
    try:
        _req("/api/ping", None, timeout)
        return True
    except Exception:
        return False


def main(argv):
    if not argv or argv[0] not in ("ask", "models", "ping"):
        print(__doc__)
        return 2
    if argv[0] == "ping":
        print("OK" if ping() else "DOWN")
        return 0
    if argv[0] == "models":
        print("\n".join(models()))
        return 0
    a, model, mx, words = argv[1:], None, 600, []
    while a:
        t = a.pop(0)
        if t == "--model" and a:
            model = a.pop(0)
        elif t == "--max" and a:
            mx = int(a.pop(0))
        else:
            words.append(t)
    out = chat(" ".join(words) or sys.stdin.read(), model, mx)
    print(out)
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
