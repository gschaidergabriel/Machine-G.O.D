#!/usr/bin/env python3
"""Mechanical acceptance for the Machine God UI upgrade. Prints UI-CHECK-PASS only if every check holds."""
import os, re, sys, py_compile, xml.dom.minidom as X
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G = os.path.join(R, "guest/opt/mgd"); A = os.path.join(G, "assets")
src = open(os.path.join(G, "mgd-gui.py"), encoding="utf-8").read()
bad = []
try: py_compile.compile(os.path.join(G, "mgd-gui.py"), doraise=True)
except Exception as e: bad.append(f"compile: {e}")
for t in ("mg", "omni", "roles", "stream", "settings"):
    if f'data-t="{t}"' not in src: bad.append(f"tab {t} lost")
for need in ("prefers-reduced-motion", "/assets/", "FRAN", "Measure first"):
    if need not in src: bad.append(f"missing {need}")
if re.search(r'(src|href)\s*=\s*["\']https?://(?!127\.0\.0\.1|localhost)', src): bad.append("external url in page")
want = "skull-logo hero-banner circuit-bg status-orb status-orb-ok loader-ring corner-brackets".split()
for n in want:
    p = os.path.join(A, n + ".svg")
    if not os.path.isfile(p) or os.path.getsize(p) > 40000: bad.append(f"asset {n}.svg missing or >40KB"); continue
    try: X.parse(p)
    except Exception as e: bad.append(f"{n}.svg xml: {e}")
for n in ("machine-god-pulse.gif", "hero.gif"):
    p = os.path.join(A, n)
    if not os.path.isfile(p) or os.path.getsize(p) > 600000: bad.append(f"{n} missing or >600KB")
if sum(len(re.findall(n, src)) for n in want) < 4: bad.append("assets not referenced by the page")
# every inline <script> must parse (a stray quote once killed the whole page and nothing noticed)
import ast, shutil, subprocess, tempfile
try:
    page = next(n.value.value for n in ast.parse(src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PAGE")
    node = shutil.which("node")
    for i, js in enumerate(re.findall(r"<script>(.*?)</script>", page, re.S)):
        if not node: break
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f: f.write(js)
        r = subprocess.run([node, "--check", f.name], capture_output=True, text=True); os.unlink(f.name)
        if r.returncode: bad.append(f"inline script {i} syntax: " + next((l for l in r.stderr.splitlines() if "Error" in l), r.stderr[-160:])[:160])
except Exception as e: bad.append(f"page parse: {e}")
# studio chat box (input + Apply) must never be display:none (a hidden composer once shipped; JS-driven tests did not notice)
scss = os.path.join(A, "studio.css")
if os.path.isfile(scss):
    for sel, body in re.findall(r"([^{}]*\.mgs-chat-(?:bottom|input-wrap|input|apply)[^{}]*)\{([^}]*)\}", open(scss).read()):
        if re.search(r"display\s*:\s*none", body): bad.append("studio.css hides the chat composer: " + sel.strip()[:60])
print("\n".join(bad) if bad else "UI-CHECK-PASS"); sys.exit(1 if bad else 0)
