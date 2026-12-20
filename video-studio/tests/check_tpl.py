# mechanical check for scene.html (the per-beat scene template)
import re, subprocess, sys, pathlib, tempfile
p = pathlib.Path(__file__).resolve().parent.parent / "scene.html"
s = p.read_text()
need = ["window.seek", "window.SCENE", "interdimensional", "explainer", "noir", "trailer"]
miss = [n for n in need if n not in s]
if miss: sys.exit(f"missing: {miss}")
if re.search(r"(src|href)=[\"']https?://", s) or "@import url(http" in s: sys.exit("external URL found")
js = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", s, re.S))
f = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False); f.write(js); f.close()
r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
if r.returncode: sys.exit("js syntax: " + r.stderr[:400])
for kind in ["title", "bullets", "stat", "quote", "glitch"]:
    if kind not in s: sys.exit(f"kind {kind} missing")
print("TPL_OK")
