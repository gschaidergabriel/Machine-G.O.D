#!/usr/bin/env python3
"""Mechanical acceptance for OmniSearch (meta search). Prints OMNISEARCH-PASS only if every check holds."""
import os, re, sys, time
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); G = os.path.join(R, "guest/opt/mgd")
sys.path.insert(0, G); bad = []
try:
    import mgd_omnisearch as M
    def slow(q): time.sleep(3); return [{"title": "slow", "url": "https://slow.example/", "snippet": "x"}]
    def boom(q): raise RuntimeError("engine down")
    F = {"ddg": lambda q: [{"title": "A", "url": "https://a.example/x?utm_source=z", "snippet": "sa"}, {"title": "B", "url": "https://b.example/", "snippet": "sb"}],
         "yahoo": lambda q: [{"title": "A2", "url": "https://a.example/x", "snippet": "sa2 longer snippet"}, {"title": "C", "url": "https://c.example/", "snippet": "sc"}],
         "ahmia": lambda q: [{"title": "Hidden", "url": "http://abcdefghij234567.onion/", "snippet": "onion page"}],
         "brave": boom, "slow": slow, "google": None}
    t = time.time(); r = M.search("test query", fetchers=F, timeout=1.0); dt = time.time() - t
    U = [x["url"] for x in r["results"]]
    if dt > 2.5: bad.append(f"slow engine not cut off ({dt:.1f}s)")
    if sum(1 for u in U if u.rstrip("/").endswith("a.example/x")) != 1: bad.append("duplicate url not merged (utm_ must be stripped)")
    a = [x for x in r["results"] if "a.example" in x["url"]][0]
    if not {"ddg", "yahoo"} <= set(a["engines"]): bad.append("merged result must list both engines")
    if U[0] != a["url"]: bad.append("result found by 2 engines must rank first")
    o = [x for x in r["results"] if x["url"].endswith(".onion/")]
    if not o or o[0].get("onion") is not True: bad.append("onion result not flagged onion=true")
    if r["engines"]["brave"]["ok"] or not r["engines"]["brave"].get("error"): bad.append("failed engine not reported")
    if r["engines"]["google"]["ok"] or "key" not in str(r["engines"]["google"].get("error", "")).lower(): bad.append("google without key must say key missing")
    if any("slow.example" in u for u in U): bad.append("timed-out engine results must be dropped")
except Exception as e: bad.append(f"search api: {e!r}")
h = os.path.join(G, "assets/omnisearch.html")
s = open(h, encoding="utf-8").read() if os.path.isfile(h) else ""
if not s or len(s) > 90000: bad.append("assets/omnisearch.html missing or >90KB")
for n in ('id="q"', 'id="results"', "/api/search", "prefers-reduced-motion", "OMNISEARCH", "onion"):
    if n not in s: bad.append(f"omnisearch.html lacks {n}")
if re.search(r'(src|href)\s*=\s*["\']https?://', s): bad.append("external src/href in omnisearch.html")
print("\n".join(bad) if bad else "OMNISEARCH-PASS"); sys.exit(1 if bad else 0)
