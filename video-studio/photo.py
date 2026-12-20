# Photo mode: plan image prompts with the free pool -> user reviews/edits -> FLUX.2 klein (NVIDIA, free tier) renders them live.
# Keys are read from the vault inside this process and never logged; rotation over all NVIDIA keys on 429/5xx.
import json, os, re, time, base64, urllib.request, urllib.error, random
from pipeline import ask_pool, extract_json, clip
FLUX_URL = "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b"
PHOTO_STYLES = {
  "cinematic": dict(label="Cinematic photo (realistic, film lighting)", suffix="cinematic photograph, natural film lighting, shallow depth of field, 35mm, detailed, realistic"),
  "neon": dict(label="Neon cyberpunk (night, glow, rain)", suffix="neon cyberpunk night scene, glowing magenta and cyan lights, wet reflections, moody, high contrast"),
  "noir": dict(label="Film noir (black and white, hard shadows)", suffix="black and white film noir photograph, hard light, deep shadows, grain, 1940s mood"),
  "watercolor": dict(label="Watercolor painting", suffix="watercolor painting, soft washes, paper texture, gentle colours, loose brush strokes"),
  "flat": dict(label="Flat illustration (clean vector)", suffix="flat vector illustration, clean shapes, limited palette, no gradients, modern editorial style"),
  "render3d": dict(label="3D render (soft studio light)", suffix="3d render, soft studio lighting, smooth materials, octane style, clean background"),
  "anime": dict(label="Anime illustration", suffix="anime illustration, cel shading, expressive, detailed background"),
  "vintage": dict(label="Vintage film (70s, warm grain)", suffix="vintage 1970s film photo, warm faded colours, light leaks, grain"),
}
ASPECTS = {"16:9": (1344, 768), "1:1": (1024, 1024), "9:16": (768, 1344), "4:3": (1152, 896), "3:4": (896, 1152)}

def _keys():
    names = ["NVIDIA_NIM_API_KEY"] + [f"NVIDIA{i}_API_KEY" for i in range(2, 11)]; vals = {}
    for f in (os.path.expanduser("~/.config/frank_vault/keys.env"), os.path.expanduser("~/.last-resort/keys.env")):
        try:
            for line in open(f):
                m = re.match(r"\s*(?:export\s+)?([A-Z0-9_]+)\s*=\s*['\"]?([^'\"\s#]+)", line)
                if m and m.group(1) in names and m.group(1) not in vals: vals[m.group(1)] = m.group(2)
        except OSError: pass
    return [(n, vals[n]) for n in names if n in vals]

def flux(prompt, w, h, steps=4):  # flux.2-klein has no negative_prompt (HTTP 422, measured)
    """Returns (jpeg bytes, key name). Tries keys in shuffled order."""
    body = {"prompt": prompt[:1900], "width": w, "height": h, "steps": steps}
    keys = _keys(); random.shuffle(keys); last = "no NVIDIA key in the vault"
    for name, k in keys:
        req = urllib.request.Request(FLUX_URL, json.dumps(body).encode(), {"Authorization": "Bearer " + k, "Accept": "application/json", "Content-Type": "application/json"})
        try:
            d = json.load(urllib.request.urlopen(req, timeout=120)); a = (d.get("artifacts") or [{}])[0]
            if a.get("finishReason") not in (None, "SUCCESS"): last = f"filtered ({a.get('finishReason')})"; break  # content filter: other keys won't help
            return base64.b64decode(a["base64"]), name
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (400, 422): last += ": " + e.read()[:200].decode(errors="ignore"); break
        except Exception as e: last = type(e).__name__
    raise RuntimeError(f"image generation failed ({last})")

def pool_prompt(prompt, style_suffix, n, aspect, brief="", feedback=None, old=None):
    p = ("You plan a set of images for an image generator (FLUX). Return ONLY one JSON object, no prose:\n"
         '{"title": str, "images": [{"prompt": str (a full, concrete English image prompt: subject, setting, composition, light, camera; 25-70 words; no style words, the style is appended), '
         '"negative": str (things to avoid, may be empty), "caption": str (max 8 words, for the gallery), "why": str (one line: what this image is for)}]}\n'
         f"Make exactly {n} images, aspect {aspect}. Vary composition across images unless the user asks for variants of one shot. "
         "Image generators render text badly: avoid text in the picture unless the user asks for it, and then keep it to one or two words.\n"
         f"Style that will be appended to every prompt: {style_suffix}\n")
    if brief: p += f"\nReference material the user dropped in (measured by the local Retina, treat as noisy):\n{brief}\nUse the references to match what the user wants.\n"
    p += f"\nUser request:\n{prompt}\n"
    if old is not None: p += f"\nPrevious plan:\n{json.dumps(old)[:4000]}\nChange it according to this feedback, keep what was not criticised:\n{feedback}\n"
    return p

def normalize(d, n=None):
    imgs = []
    for x in (d.get("images") or [])[:8]:
        if not isinstance(x, dict) or not str(x.get("prompt", "")).strip(): continue
        imgs.append(dict(prompt=clip(x.get("prompt"), 900), negative=clip(x.get("negative"), 300), caption=clip(x.get("caption"), 60), why=clip(x.get("why"), 140)))
    if n: imgs = imgs[:n]
    for i, x in enumerate(imgs): x["id"] = f"i{i+1:02d}"
    return dict(title=clip(d.get("title") or "Untitled", 80), images=imgs)

def make_plan(job, prompt, style_suffix, n, aspect, brief="", feedback=None, old=None):
    E = job.emit; E("stage", stage="plan", state="run", msg="reading the prompt")
    E("plan_log", msg=f"{n} image(s), aspect {aspect}, style: {style_suffix[:120]}")
    if brief: E("plan_log", msg=f"using {brief.count('Reference r')} reference(s) the Retina analysed")
    plan, src = None, None
    for tier in ("-s", "-c"):
        E("plan_log", msg=f"asking the free pool ({'strong' if tier=='-s' else 'code'} tier) for image prompts ...")
        t0 = time.time()
        try:
            out, err = ask_pool(pool_prompt(prompt, style_suffix, n, aspect, brief, feedback, old), tier)
            m = re.search(r"\[(?:ask|mund)[^\]]*\]", err or ""); model = m.group(0) if m else "free pool"
            d = extract_json(out)
            if d:
                plan = normalize(d, n); src = f"{model} ({time.time()-t0:.0f} s)"
                if plan["images"]: break
            E("plan_log", msg=f"no usable JSON from {model}, retrying")
        except Exception as e: E("plan_log", msg=f"pool call failed: {type(e).__name__}")
    if not plan or not plan["images"]:
        plan = dict(title=clip(prompt, 60), images=[dict(id=f"i{i+1:02d}", prompt=clip(prompt, 900), negative="", caption=f"variant {i+1}", why="fallback: your prompt as is") for i in range(n)])
        src = "fallback (pool gave no usable plan)"
    plan.update(source=src, prompt=prompt, aspect=aspect, style_suffix=style_suffix, n=n, mode="photo")
    for x in plan["images"]: E("plan_image", image=x); time.sleep(0.2)
    E("stage", stage="plan", state="ok", msg=f"{len(plan['images'])} image prompts by {src}")
    return plan

def build(job, plan, jd):
    E = job.emit; w, h = ASPECTS.get(plan.get("aspect"), ASPECTS["16:9"]); done = []
    E("stage", stage="render", state="run", msg=f"FLUX.2 klein, {w}x{h}")
    for i, x in enumerate(plan["images"]):
        full = x["prompt"].rstrip(". ") + ", " + plan.get("style_suffix", "") + (f". Without {x['negative']}" if x.get("negative") else "")
        E("log", msg=f"{x['id']}: rendering ({i+1}/{len(plan['images'])})"); t0 = time.time()
        try:
            data, key = flux(full, w, h)
            fn = f"{x['id']}.jpg"; open(os.path.join(jd, fn), "wb").write(data)
            done.append(dict(id=x["id"], file=fn, caption=x.get("caption"), prompt=full, sec=round(time.time() - t0, 1), kb=len(data) // 1024))
            E("image", id=x["id"], url=f"/api/jobs/{job.id}/img/{fn}", caption=x.get("caption"), sec=done[-1]["sec"], done=i + 1, total=len(plan["images"]))
        except Exception as e:
            E("error", msg=f"{x['id']}: {e}")
    E("stage", stage="render", state="ok" if len(done) == len(plan["images"]) else "warn", msg=f"{len(done)}/{len(plan['images'])} images")
    if not done: raise RuntimeError("no image was generated")
    json.dump(done, open(os.path.join(jd, "images.json"), "w"), indent=1)
    return dict(images=len(done), wanted=len(plan["images"]), size=f"{w}x{h}")
