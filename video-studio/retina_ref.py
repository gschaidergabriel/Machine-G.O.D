# Retina analysis of reference images (runs in retina-venv with the live Retina model paths; text/numbers out, no VLM).
# Usage: retina_ref.py img1.jpg [...] -> one JSON line per image; retina_ref.py --serve reads one path per stdin line (stays warm:
# the first describe call in a process costs minutes of one-time setup, later calls ~3 s, measured 2026-12-16).
import sys, json, cv2
sys.path.insert(0, ".")  # cwd = ~/.local/share/retina/digital-retina
from retina.vision import clip_classifier as C, pipeline as P, color_namer as CN
STYLES = ["photorealistic cinematic photo", "neon cyberpunk night scene", "dark tech interface with glowing graphics",
          "vhs glitch retro tv broadcast", "clean minimal corporate explainer slide", "flat vector illustration",
          "black and white film noir photograph", "vintage film photo with grain", "epic movie trailer with big bold typography",
          "watercolor painting", "oil painting", "pencil sketch", "anime illustration", "pixar style 3d render",
          "isometric 3d illustration", "documentary photo", "product photo on white background", "fashion editorial photo",
          "dreamy pastel aesthetic", "horror dark atmosphere", "comic book style", "pixel art", "infographic with charts",
          "vlog talking head video", "screen recording of software", "nature landscape photography", "studio portrait lighting",
          "glitch art with rgb shift", "minimalist typography poster", "surreal collage"]
clip_ok = C.is_available()
def one(p):
    img = cv2.imread(p); r = dict(path=p)
    if img is None: r["error"] = "unreadable"; return r
    try: r["describe"] = P.describe_sync(p, hint="visual style", deep=True)[:1500]
    except Exception as e: r["describe"] = f"describe failed: {type(e).__name__}"
    if clip_ok:
        s = sorted(C.text_similarity(img, STYLES), key=lambda x: -x["score"])[:5]
        r["styles"] = [[x["query"], round(float(x["score"]), 3)] for x in s]
    try: r["colors"] = [c.get("name") for c in CN.analyze(img)[:5]]
    except Exception: r["colors"] = []
    return r
if sys.argv[1:2] == ["--serve"]:
    print(json.dumps(dict(ready=True)), flush=True)
    for line in sys.stdin:
        p = line.strip()
        if p: print(json.dumps(one(p)), flush=True)
else:
    for p in sys.argv[1:]: print(json.dumps(one(p)), flush=True)
