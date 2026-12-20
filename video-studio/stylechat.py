# Style chat: when no preset fits, FranKenstein and the user talk a style into a card that both modes can use.
import json, os, re, time, secrets, threading
from pipeline import ROOT, ask_pool, extract_json, clip
from photo import PHOTO_STYLES
F = os.path.join(ROOT, "styles_custom.json"); LOCK = threading.Lock()
VIDEO_PRESETS = ("interdimensional", "explainer", "noir", "trailer")

def load():
    try: return json.load(open(F))
    except Exception: return {}

def card_ok(c):
    if not isinstance(c, dict) or not str(c.get("name", "")).strip(): return None
    return dict(name=clip(c["name"], 40), look=clip(c.get("look"), 400), tone=clip(c.get("tone"), 300),
                prompt_suffix=clip(c.get("prompt_suffix") or c.get("look"), 400),
                video_preset=c.get("video_preset") if c.get("video_preset") in VIDEO_PRESETS else "interdimensional",
                photo_preset=c.get("photo_preset") if c.get("photo_preset") in PHOTO_STYLES else "cinematic")

def save(c):
    c = card_ok(c)
    if not c: raise ValueError("style needs a name")
    with LOCK:
        d = load(); sid = "c-" + (re.sub(r"[^a-z0-9]+", "-", c["name"].lower()).strip("-")[:24] or secrets.token_hex(3))
        c["created"] = time.strftime("%Y-%m-%d %H:%M"); d[sid] = c; json.dump(d, open(F, "w"), indent=1)
    return sid, c

def chat(messages, mode, brief=""):
    hist = "\n".join(f"{'User' if m.get('role') == 'user' else 'FranKenstein'}: {clip(m.get('text'), 800)}" for m in messages[-12:])
    q = ("You are FranKenstein in the multimedia studio, helping the user define a visual style for "
         f"{'images' if mode == 'photo' else 'narrated videos'} because none of the presets fits. "
         "Be brief and concrete. Ask at most one question per turn (about look, colours, mood, references, pacing or voice tone). "
         "As soon as you know enough, propose a style card; the user can still refine it.\n"
         f"Presets that exist: video {list(VIDEO_PRESETS)}, photo {list(PHOTO_STYLES)}.\n"
         + (f"\nReferences the user dropped in (measured by the local Retina, noisy):\n{brief}\n" if brief else "") +
         f"\nConversation so far:\n{hist}\n\n"
         'Return ONLY JSON: {"reply": str (what you say to the user, 1-3 sentences), "card": null or {"name": str (2-4 words), '
         '"look": str (visual description), "tone": str (narration tone for video), "prompt_suffix": str (comma-separated image style words), '
         f'"video_preset": one of {list(VIDEO_PRESETS)} (closest renderer), "photo_preset": one of {list(PHOTO_STYLES)}}}}}')
    out, err = ask_pool(q, "-s", timeout=120); d = extract_json(out) or {}
    m = re.search(r"\[(?:ask|mund)[^\]]*\]", err or "")
    reply = clip(d.get("reply") or (out.strip()[:600] if out.strip() and not d else "The pool gave no answer, try again."), 800)
    return dict(reply=reply, card=card_ok(d.get("card")), model=m.group(0) if m else "free pool")
