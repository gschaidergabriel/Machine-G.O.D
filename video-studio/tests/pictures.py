"""Acceptance checks: pictures behind beats, unique per-video intro, sane stat beats. usage: pictures.py NAME"""
import sys, os, subprocess, tempfile, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pipeline as P
g = sys.argv[1]
def sh(*a): return subprocess.run(a, capture_output=True, text=True)
if g == "schema":
    pl = P.normalize({"title": "T", "beats": [{"vo": "a b", "kind": "title", "heading": "H", "picture": "a red lighthouse in a storm, cinematic"},
                                              {"vo": "c d", "kind": "stat", "heading": "H2", "stat": "157B|Anthropic"},
                                              {"vo": "e f", "kind": "stat", "heading": "H3", "stat": "13B"}]}, "explainer", "af_heart")
    b = pl["beats"]
    assert b[0]["picture"].startswith("a red lighthouse"), b[0]
    assert b[1]["kind"] == "bullets" and b[1]["stat"] == "" and "157B|Anthropic" in b[1]["lines"], b[1]   # garbled stat demoted
    assert b[2]["kind"] == "stat" and b[2]["stat"] == "13B", b[2]
    p = P.pool_prompt("x", "explainer", 60)
    assert "picture" in p and "cold open" in p.lower() and "welcome" in p.lower(), "prompt lacks picture/cold-open rules"
    print("PICSCHEMA_OK")
elif g == "intro":
    seeds = {P.intro_seed(f"Film number {i}", "x") for i in range(40)}
    vs = {(s % 8) for s in seeds}; hs = {(s // 8) % 360 for s in seeds}
    assert P.intro_seed("A", "p") == P.intro_seed("A", "p") and len(vs) == 8 and len(hs) > 25, (len(vs), len(hs))
    print("INTRO_OK")
elif g == "imagegen":
    import imagegen as I
    d = tempfile.mkdtemp(); jpg = f"{d}/seed.jpg"
    sh("ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=512x512:d=1", "-frames:v", "1", jpg)
    data = open(jpg, "rb").read()
    I.chatgpt = lambda prompt, out: (_ for _ in ()).throw(RuntimeError("chatgpt off"))
    I.flux_image = lambda prompt, w, h: data
    o = f"{d}/o.jpg"; assert I.generate("a lighthouse", o) == "flux" and os.path.exists(o)
    r = sh("ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", o).stdout.strip(); assert r == "1280,720", r
    I.flux_image = lambda prompt, w, h: (_ for _ in ()).throw(RuntimeError("no key"))
    assert I.generate("a lighthouse", f"{d}/n.jpg") is None
    I.chatgpt = lambda prompt, out: open(out, "wb").write(data) and None
    assert I.generate("x", f"{d}/c.jpg") == "chatgpt" and os.path.exists(f"{d}/c.jpg")
    print("IMAGEGEN_OK")
elif g == "scene":
    # real headless render of scene.html with a picture and intro variant: frame differs from the no-picture frame and intro frames differ over time
    import render_probe
    print(render_probe.run())
