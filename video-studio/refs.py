# References for the multimedia studio: dropped images/videos or a YouTube link -> keyframes -> Retina facts -> pool reading.
# Retina = local layers only (describe + CLIP style match + colours), no VLM, no image leaves the machine.
import json, os, re, subprocess, threading, time, secrets, glob
from pipeline import ROOT, ask_pool, extract_json, clip
REFS = os.path.join(ROOT, "refs"); os.makedirs(REFS, exist_ok=True)
RETINA_DIR = os.path.expanduser("~/.local/share/retina/digital-retina")
RETINA_PY = os.path.expanduser("~/.local/share/retina-venv/bin/python")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
VID_EXT = (".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v")
YT_RE = re.compile(r"^https?://(www\.|m\.)?(youtube\.com/(watch\?v=|shorts/)|youtu\.be/)[\w-]{6,}[^\s]*$")
LOCK = threading.Lock()  # one analysis at a time (machine is loaded)
VIDEO_PRESETS = ("interdimensional", "explainer", "noir", "trailer")

def _path(rid, *a): return os.path.join(REFS, rid, *a)
def load(rid):
    if not re.fullmatch(r"r[0-9a-f]{10}", rid or ""): return None
    f = _path(rid, "meta.json"); return json.load(open(f)) if os.path.exists(f) else None
def save(m): json.dump(m, open(_path(m["id"], "meta.json"), "w"), indent=1)
def new(kind, source):
    rid = "r" + secrets.token_hex(5); os.makedirs(_path(rid))
    m = dict(id=rid, kind=kind, source=source, status="new", created=time.strftime("%Y-%m-%d %H:%M"), log=[]); save(m); return m
def log(m, msg): m["log"].append(msg); save(m)

def add_file(name, raw):
    ext = os.path.splitext(name.lower())[1]
    if ext not in IMG_EXT + VID_EXT: raise ValueError(f"unsupported file type {ext or '?'} (images or videos only)")
    m = new("image" if ext in IMG_EXT else "video", clip(os.path.basename(name), 120))
    open(_path(m["id"], "src" + ext), "wb").write(raw); m["file"] = "src" + ext; save(m)
    threading.Thread(target=analyse, args=(m["id"],), daemon=True).start(); return m

def add_youtube(url):
    if not YT_RE.match(url or ""): raise ValueError("not a YouTube link")
    m = new("youtube", url); threading.Thread(target=analyse, args=(m["id"],), daemon=True).start(); return m

def fetch_youtube(m):
    d = _path(m["id"]); log(m, "fetching the YouTube video (max 480p, max 20 min, max 150 MB) ...")
    r = subprocess.run(["nice", "-n", "10", "yt-dlp", "--no-playlist", "--no-progress", "-f", "bv*[height<=480]+ba/b[height<=480]/b",
                        "--max-filesize", "150M", "--match-filter", "duration<=1200", "--write-info-json", "-o", os.path.join(d, "yt.%(ext)s"), m["source"]],
                       capture_output=True, text=True, timeout=600)
    # subtitles separately and best effort: one rate-limited track (HTTP 429) must not cost the video (measured 2026-12-16)
    subprocess.run(["yt-dlp", "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "en,en-orig,de",
                    "--sub-format", "vtt", "--ignore-errors", "-o", os.path.join(d, "yt.%(ext)s"), m["source"]], capture_output=True, text=True, timeout=120)
    vids = [f for f in glob.glob(os.path.join(d, "yt.*")) if f.endswith(VID_EXT)]
    if not vids: raise RuntimeError("yt-dlp got no video: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    m["file"] = os.path.basename(vids[0])
    try:
        info = json.load(open(os.path.join(d, "yt.info.json")))
        m.update(title=clip(info.get("title"), 160), channel=clip(info.get("channel"), 80), duration=info.get("duration"),
                 description=clip(info.get("description"), 600))
        os.remove(os.path.join(d, "yt.info.json"))  # big; the fields above are enough
    except Exception: pass
    subs = sorted(glob.glob(os.path.join(d, "yt*.vtt")), key=lambda p: (".en" not in p, p))  # English first, then the rest
    if subs:
        txt = []
        for line in open(subs[0], errors="ignore"):
            line = re.sub(r"<[^>]+>", "", line).strip()
            if line and "-->" not in line and not line.startswith(("WEBVTT", "Kind:", "Language:")) and (not txt or txt[-1] != line): txt.append(line)
        m["transcript"] = clip(" ".join(txt), 4000)
    log(m, f"got {m.get('title','video')} ({m.get('duration','?')} s){', with transcript' if m.get('transcript') else ', no transcript'}")

def keyframes(m, n=6):
    src = _path(m["id"], m["file"]); out = _path(m["id"], "kf")
    os.makedirs(out, exist_ok=True)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True)
    dur = float(r.stdout.strip() or 0); m["duration"] = m.get("duration") or round(dur, 1)
    if dur <= 0: raise RuntimeError("could not read the video")
    for i in range(n):
        t = dur * (i + 0.5) / n
        subprocess.run(["nice", "ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=640:-2", os.path.join(out, f"{i}.jpg")])
    fr = sorted(glob.glob(os.path.join(out, "*.jpg")), key=lambda p: int(os.path.basename(p)[:-4]))
    if not fr: raise RuntimeError("no keyframes")
    return fr

_W = {"p": None}; _WL = threading.Lock()
def _worker():
    p = _W["p"]
    if p is None or p.poll() is not None:
        env = dict(os.environ, RETINA_VISION_MODELS=os.path.expanduser("~/.local/share/retina/models"), HF_HUB_OFFLINE="1", OMP_NUM_THREADS="2")
        p = subprocess.Popen(["nice", "-n", "5", RETINA_PY, os.path.join(ROOT, "retina_ref.py"), "--serve"], cwd=RETINA_DIR, env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        while True:  # wait for the ready line
            l = p.stdout.readline()
            if not l: raise RuntimeError("retina worker died on start")
            if l.startswith('{"ready"'): break
        _W["p"] = p
    return p

def retina(paths):
    """Warm worker: one-time setup only on the first image after a studio start."""
    out = []
    with _WL:
        p = _worker()
        for x in paths:
            p.stdin.write(x + "\n"); p.stdin.flush()
            while True:
                l = p.stdout.readline()
                if not l: _W["p"] = None; raise RuntimeError("retina worker died")
                if l.startswith("{"): out.append(json.loads(l)); break
    if not out: raise RuntimeError("retina gave no result")
    return out

def warm():  # called once at studio start, in the background, so the first user drop is fast
    try:
        with _WL: p = _worker()
        retina([os.path.join(ROOT, "warm.jpg")])
    except Exception: pass

def facts_text(m, limit=2400):
    """Compact text of what the Retina measured; this is what planners read."""
    parts = [f"Reference {m['id']} ({m['kind']}: {m.get('title') or m['source']})"]
    if m.get("styles"): parts.append("closest style matches (CLIP): " + "; ".join(f"{s} {v:.2f}" for s, v in m["styles"][:5]))
    if m.get("colors"): parts.append("dominant colours: " + ", ".join(m["colors"][:6]))
    for i, f in enumerate(m.get("frames", [])[:6]):
        d = re.sub(r"\[VISION-FACTS\].*", "", f.get("describe", ""), flags=re.S).strip()
        parts.append(f"frame {i+1}: {clip(d, 260)}")
    if m.get("transcript"): parts.append("transcript excerpt: " + clip(m["transcript"], 700))
    return "\n".join(parts)[:limit]

def analyse(rid):
    m = load(rid)
    try:
        with LOCK:
            m["status"] = "analysing"; save(m)
            if m["kind"] == "youtube": fetch_youtube(m)
            frames = [_path(rid, m["file"])] if m["kind"] == "image" else keyframes(m)
            log(m, f"Retina looks at {len(frames)} frame(s) (local layers: scene, composition, colours, OCR, CLIP style match)")
            res = retina(frames)
            # thumbnail for the UI
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", frames[len(frames)//2], "-vf", "scale=320:-2", "-frames:v", "1", _path(rid, "thumb.jpg")])
            agg, cols = {}, {}
            for f in res:
                for s, v in f.get("styles", []): agg[s] = agg.get(s, 0) + v
                for c in f.get("colors", []): cols[c] = cols.get(c, 0) + 1
            m["styles"] = [[s, round(v / len(res), 3)] for s, v in sorted(agg.items(), key=lambda x: -x[1])[:6]]
            m["colors"] = [c for c, _ in sorted(cols.items(), key=lambda x: -x[1])[:6]]
            m["frames"] = [dict(describe=f.get("describe", "")[:900]) for f in res]
            log(m, "Retina: " + ", ".join(s for s, _ in m["styles"][:3]))
            read_ref(m)
            m["status"] = "ready"; save(m)
    except Exception as e:
        m["status"] = "failed"; m["error"] = clip(str(e), 300); save(m)

def read_ref(m):
    """FranKenstein's reading of the reference: style in words + what the user probably wants + nearest presets."""
    from photo import PHOTO_STYLES
    q = ("You are FranKenstein. The user dropped a reference into the multimedia studio so you understand what they want. "
         "You cannot see pixels; below is what your local Retina measured (scene guesses, colours, CLIP style similarity, OCR, transcript). "
         "Treat these as noisy measurements, not certain truth.\n\n" + facts_text(m) +
         "\n\nReturn ONLY JSON: {\"look\": str (one or two sentences: visual style, colours, mood, framing; for video also pacing/format), "
         "\"wants\": str (one sentence: what the user probably wants to reuse from it), "
         "\"prompt_suffix\": str (comma-separated image-prompt style words that reproduce this look), "
         f"\"video_preset\": one of {list(VIDEO_PRESETS)}, \"photo_preset\": one of {list(PHOTO_STYLES)}}}")
    d = {}
    for tier in ("-s", "-c"):
        try: out, err = ask_pool(q, tier, timeout=120); d = extract_json(out) or {}
        except Exception: d = {}
        if d.get("look"): break
    top = " ".join(s for s, _ in m.get("styles", [])[:2])
    vp = d.get("video_preset") if d.get("video_preset") in VIDEO_PRESETS else (
        "noir" if "noir" in top or "black and white" in top else "trailer" if "trailer" in top else
        "explainer" if any(k in top for k in ("explainer", "minimal", "infographic", "corporate")) else "interdimensional")
    pp = d.get("photo_preset") if d.get("photo_preset") in PHOTO_STYLES else "cinematic"
    m["reading"] = dict(look=clip(d.get("look") or ("Retina style match: " + top), 400), wants=clip(d.get("wants"), 300),
                        prompt_suffix=clip(d.get("prompt_suffix") or ", ".join(s for s, _ in m.get("styles", [])[:3]), 300),
                        video_preset=vp, photo_preset=pp, by="free pool" if d else "Retina only (pool gave no reading)")
    log(m, "reading: " + m["reading"]["look"])

def brief(ids):
    """Text block for planners from several ready references."""
    out = []
    for rid in ids or []:
        m = load(rid)
        if not m or m.get("status") != "ready": continue
        r = m.get("reading", {})
        out.append(facts_text(m, 1200) + f"\nFranKenstein's reading: {r.get('look','')} The user probably wants: {r.get('wants','')}"
                   f"\nStyle words: {r.get('prompt_suffix','')}")
    return "\n\n".join(out)[:6000]
