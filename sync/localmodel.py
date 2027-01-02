"""Static local-model detector shared by mgd-sync and mgd-audit-local.
APPROXIMATE: regex over script text plus a transitive scan of local imports (depth 3). It reports hits, it does not prove absence."""
import os
import re
from collections import deque

PATTERN = re.compile(
    r"(?i)(llama[-_. ]?cpp|llama-server|llama_cpp|ollama|gguf|vllm|faster[-_]whisper|whisper|vosk|sentence[-_]transformers|"
    r"SentenceTransformer|AutoModelFor\w+|from_pretrained|127\.0\.0\.1:(?:8199|8210|8000|8081|8990|11434)|0\.8B|"
    r"Titan[\w-]*.{0,60}(?:gguf|load_model|from_pretrained|llama))")
# Explicit exceptions ordered by Immortal: the speech layer (2026-11-29) and the RL2 e5 sentence encoder (2026-11-30 "yes").
ALLOW_PATHS = ("/home/mg/.claude/star/modules/rl2/",)
HOME_PREFIXES = ((os.environ.get("MGD_HOST_HOME") or os.path.expanduser("~")).rstrip("/"), "/home/mg")
TOKEN = re.compile(r"(?:~|\$HOME|/home/[A-Za-z0-9_.-]+)[^\s\"';|&)<>]*")
IMPORT = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)", re.M)


def scan_text(text):
    return [m.group(0)[:80] for m in PATTERN.finditer(text)]


def scan_file(path, max_bytes=2 << 20):
    if any(path.startswith(p) for p in ALLOW_PATHS):
        return []
    try:
        with open(path, "rb") as f:
            raw = f.read(max_bytes)
    except OSError:
        return []
    if b"\0" in raw[:8192]:
        return []
    return scan_text(raw.decode("utf-8", "replace"))


def local_imports(path, roots):
    """existing .py files imported by `path`, looked up next to it and under the given roots"""
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return []
    found = []
    for mod in set(IMPORT.findall(text)):
        rel = mod.replace(".", "/")
        for base in [os.path.dirname(path)] + list(roots):
            for cand in (os.path.join(base, rel + ".py"), os.path.join(base, rel, "__init__.py")):
                if os.path.isfile(cand):
                    found.append(cand)
                    break
    return found


def resolve_tokens(command, root):
    """home-relative path tokens of a hook command resolved against `root` -> (existing paths, missing tokens)"""
    exist, missing = [], []
    for tok in TOKEN.findall(command):
        t = tok.rstrip(",:")
        if t.startswith("$HOME"):
            t = root + t[5:]
        elif t.startswith("~"):
            t = root + t[1:]
        else:
            for p in HOME_PREFIXES:
                if t.startswith(p):
                    t = root + t[len(p):]
                    break
            else:
                continue
        (exist if os.path.exists(t) else missing).append(t)
    return exist, missing


def closure_hits(command, root, roots=(), depth=3):
    """[(file, snippet)] over the script files named in `command` and their transitive local imports"""
    exist, _ = resolve_tokens(command, root)
    seen, hits = set(), []
    q = deque((p, 0) for p in exist if os.path.isfile(p))
    while q and len(seen) < 200:
        p, d = q.popleft()
        if p in seen:
            continue
        seen.add(p)
        for s in scan_file(p):
            hits.append((p, s))
        if d < depth and p.endswith(".py"):
            q.extend((i, d + 1) for i in local_imports(p, roots))
    return hits
