"""local2b: the on-machine 2B model (llama-server) as last-resort fallback and for simple requests. Fail-open: any problem returns None."""
import json, os, time, urllib.request
URL = os.environ.get("OMNIPOOL_LOCAL2B", "http://127.0.0.1:8881")
OFF = os.path.expanduser("~/.local/share/omnipool/OFF-local2b")
_st = {"t": 0.0, "up": False}


def up():
    if os.path.exists(OFF):
        return False
    if time.time() - _st["t"] > 15:
        try:
            urllib.request.urlopen(URL + "/health", timeout=1.5).read()
            _st["up"] = True
        except Exception:  # noqa: BLE001
            _st["up"] = False
        _st["t"] = time.time()
    return _st["up"]


def einfach(ob):
    """Conservative: short, tool-free, code-free chat is simple."""
    if ob.get("tools") or ob.get("functions") or ob.get("stream"):
        return False
    msgs = ob.get("messages") or []
    txt = "".join(m.get("content") if isinstance(m.get("content"), str) else "" for m in msgs)
    return len(txt) < 400 and "```" not in txt and len(msgs) <= 3


def chat(ob):
    """-> OpenAI chat.completion dict or None."""
    if not up() or ob.get("tools") or ob.get("stream"):
        return None
    msgs = [{"role": m.get("role", "user"), "content": (m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content")))[:6000]} for m in (ob.get("messages") or [])][-8:]
    req = urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps({"messages": msgs, "max_tokens": min(int(ob.get("max_tokens") or 400), 600), "temperature": ob.get("temperature", 0.7), "chat_template_kwargs": {"enable_thinking": False}}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode())
        d["model"] = "local-2b"
        return d
    except Exception:  # noqa: BLE001
        return None
