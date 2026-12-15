#!/usr/bin/env python3
"""bypass_check: list every ACTIVE caller that talks to an LLM provider directly instead of via the omnipool (smallH bridge).
Static (code lines naming provider hosts / chat endpoints, outside archive dirs) + runtime (established TCP to provider IPs by process).
Exempt a line or file with the marker  omnipool-ok: <reason>  (key probes, the omnipool itself, fail-open fallbacks that are gated).
Usage: bypass_check.py [--json] [--runtime] [--roots a,b]   exit 0 = no bypass, 1 = bypass found. Never prints key values."""
import json, os, re, socket, subprocess, sys
HOME = os.path.expanduser("~")
HOSTS = ["api.groq.com", "integrate.api.nvidia.com", "openrouter.ai", "api.mistral.ai", "api.z.ai", "open.bigmodel.cn",
         "generativelanguage.googleapis.com", "api.cerebras.ai", "api.together.xyz", "api.sambanova.ai", "api.deepseek.com",
         "api.openai.com", "api.fireworks.ai", "api.cohere", "api.x.ai", "api.anthropic.com", "inference.api.nvidia.com", "api.huggingface.co", "router.huggingface.co"]
ROOTS = ["~/.config/frank_vault", "~/.local/bin", "~/bin", "~/.claude/star", "~/.claude/hooks", "~/.claude/skills", "~/powercontext-pilot",
         "~/.config/crush", "~/.config/systemd/user", "~/.local/share/frank-agent/bin", "~/frankenstein-3.0", "~/.frankenstein3/plugin",
         "~/repos/github_all/entityos-mgd", "~/mgd"]
SKIP = re.compile(r"/(\.git|node_modules|__pycache__|backups?|archiv[^/]*|archive[^/]*|receipts|research_entity|the artefact|wt|work|vendor)/|\.omega_carrier|/backup-|\.bak|\.orig|~$|/tests?/|/test_[^/]*$|_test\.py$|\.md$|\.json$|\.jsonl$|\.log$|\.db$|\.pyc$|\.min\.js$")
EXT = {".py", ".sh", ".js", ".mjs", ".ts", ".toml", ".yaml", ".yml", ".conf", ".service", ".env", ""}
PAT = re.compile("|".join(re.escape(h) for h in HOSTS))
OK = "omnipool-ok"
OMNI = re.compile(r"127\.0\.0\.1:8799|localhost:8799|OMNIPOOL|omnipool", re.I)

EXEMPT = []

def scan(roots):
    out = {}
    for r in roots:
        r = os.path.expanduser(r)
        for dp, dn, fn in os.walk(r):
            if SKIP.search(dp + "/"):
                dn[:] = []
                continue
            for f in fn:
                p = os.path.join(dp, f)
                if SKIP.search(p) or os.path.splitext(f)[1] not in EXT:
                    continue
                try:
                    if os.path.getsize(p) > 600000 or os.path.islink(p) and not os.path.exists(p):
                        continue
                    txt = open(p, errors="replace").read()
                except OSError:
                    continue
                if OK + ":" in txt:
                    EXEMPT.append(p)
                    continue
                hits = []
                for i, ln in enumerate(txt.splitlines(), 1):
                    s = ln.strip()
                    if not PAT.search(ln) or s.startswith(("#", "//", "*", '"""')) or OK in ln:
                        continue
                    hits.append((i, PAT.search(ln).group(0)))
                if hits:
                    out[p] = {"n": len(hits), "hosts": sorted({h for _, h in hits}), "first": hits[0][0], "routes_omnipool": bool(OMNI.search(txt))}
    return out

def runtime():
    ips = {}
    for h in HOSTS:
        try:
            for a in socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP):
                ips[a[4][0]] = h
        except OSError:
            pass
    res = {}
    try:
        t = subprocess.run(["ss", "-tnpH", "state", "established"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return res
    for ln in t.splitlines():
        c = ln.split()
        if len(c) < 5:
            continue
        ip = c[3].rsplit(":", 1)[0].strip("[]")
        if ip in ips:
            m = re.search(r'\("([^"]+)",pid=(\d+)', ln)
            k = (m.group(1) + " pid=" + m.group(2)) if m else "?"
            res.setdefault(k, set()).add(ips[ip])
    return {k: sorted(v) for k, v in res.items()}

if __name__ == "__main__":
    a = sys.argv[1:]
    roots = ROOTS
    if "--roots" in a:
        roots = a[a.index("--roots") + 1].split(",")
    st = scan(roots)
    rt = runtime() if "--runtime" in a else {}
    def _cmd(k):
        try:
            return open("/proc/%s/cmdline" % k.rsplit("pid=", 1)[1], "rb").read().decode(errors="replace")
        except Exception:
            return ""
    rt = {k: v for k, v in rt.items() if "API-OMNI-BRAIN" not in _cmd(k) and not k.startswith(("claude", "chrome", "Chrome"))}
    if "--json" in a:
        print(json.dumps({"static": st, "runtime": rt, "n_static": len(st), "n_runtime": len(rt)}, indent=1))
    else:
        for p, d in sorted(st.items()):
            print("%s  hits=%d hosts=%s line=%d%s" % (p.replace(HOME, "~"), d["n"], ",".join(d["hosts"]), d["first"], "  (mentions omnipool)" if d["routes_omnipool"] else ""))
        for k, v in rt.items():
            print("RUNTIME", k, ",".join(v))
        print("EXEMPT (omnipool-ok marker, omnipool first, direct only if unreachable): %d" % len(EXEMPT))
        for p in sorted(EXEMPT): print("  ", p.replace(HOME, "~"))
        print("BYPASS static_files=%d runtime_procs=%d" % (len(st), len(rt)))
    sys.exit(1 if st or rt else 0)
