"""Pictures for beats: ChatGPT (bild shim, Codex bridge) first, FLUX.2 klein (NVIDIA free tier) as fallback. Always a 1280x720 jpg."""
import json, os, shutil, subprocess, tempfile, threading

CHATGPT_OK = threading.Event(); CHATGPT_OK.set()  # cleared after a hard failure (bridge off/cap) so the rest of the film goes straight to FLUX

def chatgpt(prompt, out):
    r = subprocess.run(["bild", "generate", prompt, "--json"], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        if r.returncode == 4: CHATGPT_OK.clear()
        raise RuntimeError("bild rc %s: %s" % (r.returncode, (r.stderr or r.stdout)[-160:]))
    shutil.copyfile(json.loads(r.stdout.strip().splitlines()[-1])["path"], out)

def flux_image(prompt, w, h):
    import photo
    return photo.flux(prompt, w, h)[0]

def _fit(src, dst):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", "-frames:v", "1", "-q:v", "3", dst],
                   check=True, timeout=120)

def generate(prompt, out, sources=("chatgpt", "flux")):
    """returns "chatgpt" | "flux" | None (never raises); out is a 1280x720 jpg when not None"""
    tmp = tempfile.mkdtemp(prefix="pic-"); raw = os.path.join(tmp, "raw")
    try:
        for s in sources:
            try:
                if s == "chatgpt":
                    if not CHATGPT_OK.is_set(): continue
                    chatgpt(prompt, raw)
                else:
                    open(raw, "wb").write(flux_image(prompt, 1344, 768))
                _fit(raw, out); return s
            except Exception:
                continue
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
