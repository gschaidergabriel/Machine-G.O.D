# Studio pipeline: plan (free pool) -> approve -> build (TTS, live scene frames, captions, mix, encode, verify).
import json, os, re, subprocess, time, shutil, socket, asyncio, base64, urllib.request, threading
from styles import STYLES, VOICES, KINDS
ROOT = os.path.dirname(os.path.abspath(__file__))
TTS_PY = os.path.expanduser("~/mgd-video/sp2/vid/tts_venv/bin/python")
LEXICON = os.path.expanduser("~/mgd-video/sp2/vid/lex_custom.txt")
CLONE_VENV = os.path.join(ROOT, "venv-clone")
FPS = 24
BUILD_LOCK = threading.Lock()

# ---------------- planning ----------------
SFX_KINDS = ("none", "whoosh", "hit", "glitch", "riser", "impact", "boom", "braam", "swell", "stinger", "subdrop", "reverse_cymbal", "tick", "heartbeat", "glass")
AMBIENCE_KINDS = ("none", "rain", "wind", "city", "space", "forest", "ocean", "fire", "cave", "crowd", "desert", "tension")
BIG_HITS = ("impact", "boom", "braam", "stinger", "subdrop", "hit")

WPS = 3.3  # default pace, spoken words per second
STYLE_WPS = dict(interdimensional=3.6, explainer=2.9, trailer=2.7, noir=2.5)  # medians measured on 53 real beats (voice seconds only)

def wps(style): return STYLE_WPS.get(style, WPS)

def target_words(style, seconds): return int(seconds * wps(style) * 0.92)  # 8% of the film is pad between beats

class PlanError(RuntimeError):
    """the free pool gave no usable storyboard; raised instead of silently swapping in a junk fallback"""

import hashlib
STAT_RE = re.compile(r"[$€£]?\d[\d.,]*\s?(%|[KMBTkmb]|bn|x|×)?")

def intro_seed(title, prompt):
    """every film gets its own opening: seed % 8 picks the reveal, (seed // 8) % 360 the accent hue"""
    return int(hashlib.sha256((str(title) + "\0" + str(prompt)).encode()).hexdigest(), 16) % 2880

def pool_prompt(prompt, style, seconds, feedback=None, old=None, extra=""):
    st = STYLES[style]; words = target_words(style, seconds)
    p = (f"You plan short narrated videos. Style: {style} ({st['tone']}).\n"
         f"Target length about {seconds} seconds, so about {words} spoken words in total.\n"
         "Return ONLY one JSON object, no prose, no markdown fences, with this shape:\n"
         '{"title": str, "logline": str, "beats": [{"vo": str (narration, may be empty for a pure glitch beat), '
         '"kind": one of "title"|"bullets"|"stat"|"quote"|"glitch", "heading": str (max 6 words; the real on-screen text the viewer reads, never a label like hook, title card, intro, outro, CTA), '
         '"lines": [up to 4 short strings], "stat": str (only for kind stat, e.g. "42%"), '
         '"cut": "hard"|"glitch"|"fade", "sfx": "none"|"whoosh"|"hit"|"glitch"|"riser"|"impact"|"boom"|"braam"|"swell"|"stinger"|"subdrop"|"reverse_cymbal"|"tick"|"heartbeat"|"glass", "picture": str (what the viewer SEES behind this beat, 12 to 30 words: a concrete, photographic or illustrated scene with subject, place, light and mood; no text, no letters, no logos, no faces of real people; empty string only for a pure glitch beat), '
         '"ambience": "none"|"rain"|"wind"|"city"|"space"|"forest"|"ocean"|"fire"|"cave"|"crowd"|"desert"|"tension" (background sound bed for the scene, like a film: pick what fits the place and mood, keep it across related beats), "why": str (one line: what this beat does for the viewer)}]}\n'
         "The FIRST beat is a cold open that belongs only to THIS film: its heading is a striking 2 to 6 word hook taken from the topic itself (a surprising fact, a question or an image), never a greeting, never 'Welcome', never a channel name, never just the topic name; its picture is the single most striking image of the film. "
         "Rules: put a cinematic stinger (impact, boom, braam, stinger) only on the 1 to 3 biggest moments; "
         "4 to 12 beats; first beat is a hook; last beat a payoff or call to action; every factual claim must come from the user's prompt "
         "(do not invent numbers); write numbers and acronyms the way they should be spoken.\n"
         + (f"{extra}\n" if extra else "") +
         f"User prompt:\n{prompt}\n")
    if old is not None:
        p += f"\nPrevious plan:\n{json.dumps(old)[:6000]}\nChange it according to this feedback, keep what was not criticised:\n{feedback}\n"
    return p

def ask_pool(text, tier="-s", timeout=240):
    env = dict(os.environ, SMALLH="off")
    r = subprocess.run(["bash", os.environ.get("STUDIO_ASK") or os.path.expanduser("~/.config/frank_vault/ask.sh"), tier, text], capture_output=True, text=True, timeout=timeout, env=env)
    return r.stdout, r.stderr

def extract_json(s):
    s = re.sub(r"```(json)?", "", s); a, b = s.find("{"), s.rfind("}")
    return json.loads(s[a:b+1]) if a >= 0 and b > a else None

def clip(s, n): s = re.sub(r"\s+", " ", str(s or "")).strip(); return s[:n]

def normalize(d, style, voice, maxb=14):
    beats = []
    for b in (d.get("beats") or [])[:maxb]:
        if not isinstance(b, dict): continue
        kind = b.get("kind") if b.get("kind") in KINDS else "bullets"
        nb = dict(vo=clip(b.get("vo"), 400), kind=kind, heading=clip(b.get("heading"), 60),
                  lines=[clip(x, 70) for x in (b.get("lines") or []) if str(x).strip()][:4], stat=clip(b.get("stat"), 14), picture=clip(b.get("picture"), 240),
                  cut=b.get("cut") if b.get("cut") in ("hard", "glitch", "fade") else "hard",
                  sfx=b.get("sfx") if b.get("sfx") in SFX_KINDS else "none",
                  ambience=b.get("ambience") if b.get("ambience") in AMBIENCE_KINDS else "none",
                  why=clip(b.get("why"), 140))
        if nb["kind"] == "stat" and not STAT_RE.fullmatch(nb["stat"]):  # a stat slide holds ONE number; packed "157B|Anthropic" renders as garbage
            if nb["stat"]: nb["lines"] = [nb["stat"]] + nb["lines"][:3]
            nb["kind"], nb["stat"] = "bullets", ""
        if re.fullmatch(r"(the )?(hook|title card|intro|outro|cta|call to action|payoff|opening|closing)( beat)?", nb["heading"].lower()):
            nb["heading"] = clip(" ".join(nb["vo"].split()[:5]).rstrip(".,!?"), 60)  # planner wrote a beat label, not screen text
        if nb["vo"] or kind == "glitch": beats.append(nb)
    for i, b in enumerate(beats): b["id"] = f"b{i+1:02d}"
    big = 0
    for b in beats:  # film rule: cinematic stingers only on the few biggest moments
        if b["sfx"] in BIG_HITS + ("glass", "subdrop", "braam"):
            big += 1
            if big > 3: b["sfx"] = "none"
    return dict(title=clip(d.get("title") or "Untitled", 80), logline=clip(d.get("logline"), 200), style=style,
                voice=dict(name=voice if voice in VOICES else STYLES[style]["voice"], clone=False), beats=beats)

def fallback_plan(prompt, style, voice):
    sents = [s for s in re.split(r"(?<=[.?!])\s+", prompt.strip()) if s][:10] or [prompt]
    beats = [dict(vo=s, kind="title" if i == 0 else "bullets", heading=clip(" ".join(s.split()[:5]), 60), lines=[], cut="hard", sfx="none",
                  why="fallback: one prompt sentence per beat") for i, s in enumerate(sents)]
    return normalize(dict(title=clip(prompt, 60), logline="fallback plan (free pool unavailable)", beats=beats), style, voice)

def est_seconds(plan):
    return round(sum(max(1.8, len(b["vo"].split()) / wps(plan.get("style")) + 0.55) if b["vo"] else 0.7 for b in plan["beats"]), 1)

def make_plan(job, prompt, style, seconds, voice, feedback=None, old=None, extra=""):
    E = job.emit
    E("stage", stage="plan", state="run", msg="reading the prompt")
    E("plan_log", msg=f"style {style}: {STYLES[style]['tone']}")
    E("plan_log", msg=f"target {seconds} s, about {target_words(style, seconds)} spoken words")
    plan, src = None, None
    for tier in ("-s", "-c", "-s"):  # three attempts, strong tier gets a second chance
        E("plan_log", msg=f"asking the free pool ({'strong' if tier=='-s' else 'code'} tier) for a storyboard ...")
        t0 = time.time()
        try:
            out, err = ask_pool(pool_prompt(prompt, style, seconds, feedback, old, extra), tier)
            m = re.search(r"\[(?:ask|mund)[^\]]*\]", err or ""); model = m.group(0) if m else "free pool"
            d = extract_json(out)
            if d:
                plan = normalize(d, style, voice); src = f"{model} ({time.time()-t0:.0f} s)"
                if plan["beats"]: break
            E("plan_log", msg=f"no usable JSON from {model}, retrying")
        except Exception as e:
            E("plan_log", msg=f"pool call failed: {type(e).__name__}")
    if not plan or not plan["beats"]:
        if os.environ.get("STUDIO_ALLOW_FALLBACK") != "1":
            raise PlanError("the free pool gave no usable storyboard after 3 attempts; try again in a minute (set STUDIO_ALLOW_FALLBACK=1 for the sentence-per-beat fallback)")
        plan = fallback_plan(prompt, style, voice); src = "fallback (pool gave no usable plan)"
    if old is not None: plan["voice"] = old.get("voice", plan["voice"])
    plan["source"] = src; plan["prompt"] = prompt; plan["seconds"] = seconds; plan["intro_seed"] = intro_seed(plan["title"], prompt)
    for b in plan["beats"]:  # let the storyboard appear beat by beat
        E("plan_beat", beat=b); time.sleep(0.25)
    plan["est"] = est_seconds(plan)
    E("plan_log", msg=f"plan ready: {len(plan['beats'])} beats, about {plan['est']} s, source {src}")
    E("stage", stage="plan", state="ok", msg="waiting for your review")
    return plan

LONG_AT = 240  # seconds; above this the film is planned chapter by chapter
CHAPTER_S = 75  # one planner call reliably yields ~75 s of beats (150 s chapters came back at 66 s)

def make_long_plan(job, prompt, style, seconds, voice, feedback=None, old=None, extra=""):
    """documentary mode: one planner call per chapter (each sees the earlier chapter titles), beats merged into one plan"""
    import longform
    chs = longform.split_chapters(seconds, CHAPTER_S); beats, titles, srcs = [], [], []
    job.emit("plan_log", msg=f"long-form: {len(chs)} chapters of {chs[0]} s")
    for i, ln in enumerate(chs):
        ex = (f"{extra}\nThis is chapter {i+1} of {len(chs)} of one long film about the user prompt. "
              + ("Earlier chapters covered: " + "; ".join(titles) + ". Do not repeat them. " if titles else "")
              + ("This is the final chapter: end with the payoff. " if i == len(chs) - 1 else "Do not wrap up the film yet. ")
              + (f"Viewer feedback on the whole film: {feedback}" if feedback else ""))
        job.emit("plan_log", msg=f"chapter {i+1}/{len(chs)}")
        for attempt in range(3):  # a flaky pool must not throw away finished chapters
            try:
                cp = make_plan(job, prompt, style, ln, voice, extra=ex)
                if est_seconds(cp) < 0.6 * ln: raise PlanError(f"chapter {i+1} too short: {est_seconds(cp):.0f} s planned for {ln} s")
                break
            except PlanError:
                if attempt == 2: raise
                job.emit("plan_log", msg=f"chapter {i+1} failed, retrying ({attempt+2}/3)"); time.sleep(20)
        titles.append(cp["title"]); srcs.append(cp["source"]); beats += cp["beats"]
    for i, b in enumerate(beats): b["id"] = f"b{i+1:02d}"
    plan = dict(cp, title=titles[0], beats=beats, seconds=seconds, intro_seed=intro_seed(titles[0], prompt), source="long-form: " + ", ".join(dict.fromkeys(srcs)), chapters=chs, chapter_titles=titles)
    plan["est"] = est_seconds(plan); return plan

# ---------------- build helpers ----------------
FF_TIMEOUT = int(os.environ.get("STUDIO_FF_TIMEOUT", "900"))  # an ffmpeg that runs 15 min is hung (one sat 26 min at 95% cpu and blocked the build queue)

def ff(*a):
    # -nostdin + DEVNULL: a service-run ffmpeg must never wait on an inherited stdin; one retry after a hang (a mix hung 26 min once, not reproducible standalone)
    for attempt in (1, 2):
        try: subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *a], check=True, timeout=FF_TIMEOUT if attempt == 1 else FF_TIMEOUT // 3, stdin=subprocess.DEVNULL); return
        except subprocess.TimeoutExpired:
            if attempt == 2: raise RuntimeError("ffmpeg hung twice (>%d s): %s" % (FF_TIMEOUT, " ".join(map(str, a))[:200]))
def dur(p): return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip() or 0)

def ensure_clone_venv(E):
    py = os.path.join(CLONE_VENV, "bin", "python")
    if os.path.exists(py) and subprocess.run([py, "-c", "import chatterbox, perth; assert perth.PerthImplicitWatermarker"], capture_output=True).returncode == 0: return py
    E("log", msg="voice cloning requested: installing Chatterbox (MIT) into venv-clone, first time only, several GB ...")
    subprocess.run(["python3", "-m", "venv", CLONE_VENV], check=True)
    extra = [] if shutil.which("nvidia-smi") else ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]  # no GPU: CPU torch, GBs smaller
    p = subprocess.Popen(["nice", "-n", "10", py, "-m", "pip", "install", "chatterbox-tts", "setuptools<81", *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in p.stdout:
        if line.startswith(("Collecting", "Successfully", "ERROR")): E("log", msg="pip: " + line.strip()[:160])
    if p.wait(): raise RuntimeError("chatterbox install failed")
    return py

def run_voice(job, plan, jd):
    E = job.emit; st = STYLES[plan["style"]]; vd = os.path.join(jd, "voice"); os.makedirs(vd, exist_ok=True)
    items = [dict(id=b["id"], text=b["vo"]) for b in plan["beats"] if b["vo"]]
    spec = dict(voice=plan["voice"]["name"], speed=st["speed"], fx=st["fx"], lexicon=LEXICON, outdir=vd, items=items)
    clone = plan["voice"].get("clone")
    if clone:
        ref = os.path.join(jd, "ref.wav")
        if not (os.path.exists(ref) and plan["voice"].get("consent")): raise RuntimeError("cloning needs a reference clip and the consent box")
        py, worker = ensure_clone_venv(E), "clone_worker.py"; spec["ref"] = ref
        spec["fx"] = "aresample=44100,highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=9"
    else:
        py, worker = TTS_PY, "tts_worker.py"
    json.dump(spec, open(os.path.join(jd, "tts_job.json"), "w"))
    E("stage", stage="voice", state="run", msg=f"{'cloned voice (Chatterbox)' if clone else 'Kokoro ' + spec['voice']}, {len(items)} lines")
    p = subprocess.Popen(["nice", "-n", "5", py, "-u", os.path.join(ROOT, worker), os.path.join(jd, "tts_job.json")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=jd)
    n = 0
    for line in p.stdout:
        try: r = json.loads(line)
        except ValueError: continue
        n += 1; E("voice_line", id=r["id"], sec=r["sec"], done=n, total=len(items))
    err = p.stderr.read()
    if p.wait(): raise RuntimeError("TTS failed: " + err[-300:])
    E("stage", stage="voice", state="ok", msg=f"{n} lines voiced")

def beat_lengths(plan, jd):
    pad = 0.3 if plan["style"] == "trailer" else 0.55
    for b in plan["beats"]:
        w = os.path.join(jd, "voice", b["id"] + ".wav")
        b["voice_sec"] = round(dur(w), 3) if b["vo"] and os.path.exists(w) else 0
        b["len"] = round(max(1.8, b["voice_sec"] + pad) if b["vo"] else 0.7, 3)

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

async def capture(job, plan, jd):
    import websockets
    E = job.emit; port = free_port(); prof = os.path.join(jd, "chrome")
    ch = subprocess.Popen(["google-chrome", "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={prof}", "--no-first-run",
                           "--hide-scrollbars", "--mute-audio", "--allow-file-access-from-files", "--window-size=1280,720", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try: tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")); break
            except OSError: await asyncio.sleep(0.25)
        page = [t for t in tabs if t.get("type") == "page"][0]
        ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=2**28); n = [0]
        async def call(m, **p):
            n[0] += 1; i = n[0]; await ws.send(json.dumps({"id": i, "method": m, "params": p}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i:
                    if "error" in r: raise RuntimeError(str(r["error"])[:200])
                    return r.get("result", {})
        async def js(x): return (await call("Runtime.evaluate", expression=x, returnByValue=True, awaitPromise=True)).get("result", {}).get("value")
        await call("Page.enable")
        await call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        total_frames = sum(int(round(b["len"] * FPS)) for b in plan["beats"]); done = 0; ident = None
        for i, b in enumerate(plan["beats"]):
            scene = dict(style=plan["style"], kind=b["kind"], heading=b["heading"], lines=b["lines"], stat=b.get("stat", ""),
                         len=b["len"], phrases=json.load(open(os.path.join(jd, "voice", b["id"] + ".json"))) if b["voice_sec"] else [],
                         index=i, total=len(plan["beats"]), channel=i + 1, title=plan["title"], cut=b["cut"],
                         image=("file://" + b["image"]) if b.get("image") else "", intro=plan.get("intro_seed", 0) % 8, hue=(plan.get("intro_seed", 0) // 8) % 360)
            if ident: await call("Page.removeScriptToEvaluateOnNewDocument", identifier=ident)
            ident = (await call("Page.addScriptToEvaluateOnNewDocument", source="window.SCENE=" + json.dumps(scene) + ";"))["identifier"]
            await call("Page.navigate", url="file://" + os.path.join(ROOT, "scene.html")); await asyncio.sleep(0.8)
            await js("document.fonts.ready.then(()=>1)")
            fd = os.path.join(jd, "frames", b["id"]); os.makedirs(fd, exist_ok=True); nf = int(round(b["len"] * FPS))
            E("stage", stage="scenes", state="run", msg=f"beat {i+1}/{len(plan['beats'])}: {b['kind']} · {b['heading'] or b['vo'][:40]}")
            for k in range(nf):
                await js(f"window.seek({k / FPS})")
                s = await call("Page.captureScreenshot", format="jpeg", quality=86)
                data = base64.b64decode(s["data"]); open(os.path.join(fd, f"f{k:05d}.jpg"), "wb").write(data)
                done += 1
                if k % 6 == 0 or k == nf - 1:
                    open(os.path.join(jd, "latest.jpg.tmp"), "wb").write(data); os.replace(os.path.join(jd, "latest.jpg.tmp"), os.path.join(jd, "latest.jpg"))
                    E("frame", beat=b["id"], k=k, n=nf, done=done, total=total_frames)
            ff("-framerate", str(FPS), "-i", os.path.join(fd, "f%05d.jpg"), "-vf", f"tpad=stop_mode=clone:stop_duration=1,trim=duration={b['len']}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", os.path.join(jd, "beats", b["id"] + ".mp4"))
            shutil.rmtree(fd)  # frames are scratch; the beat clip is kept
        await ws.close()
    finally:
        ch.terminate()
        try: ch.wait(10)
        except subprocess.TimeoutExpired: ch.kill()
        shutil.rmtree(prof, ignore_errors=True)

def ass_time(t):
    h, r = divmod(max(0, t), 3600); m, s = divmod(r, 60); return f"{int(h)}:{int(m):02d}:{s:05.2f}"

def write_captions(plan, jd):
    font, col, acc, size = STYLES[plan["style"]]["cap"]
    out = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1280", "PlayResY: 720", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           f"Style: C,{font},{max(40, size)},&H00FFFFFF,&H00A0A0A0,&H00161616,&H00161616,0,0,0,0,100,100,0,0,3,12,0,2,80,80,30,1", "", "[Events]",
           "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    t0 = 0.0
    for b in plan["beats"]:
        if b["voice_sec"]:
            for a, e, txt in json.load(open(os.path.join(jd, "voice", b["id"] + ".json"))):
                words = txt.split(); per = max(1, int((e - a) * 100 / max(1, len(words))))
                kar = " ".join(f"{{\\kf{per}}}{w}" for w in words)
                out.append(f"Dialogue: 0,{ass_time(t0 + a)},{ass_time(t0 + e + 0.05)},C,,0,0,0,,{kar}")
        t0 += b["len"]
    open(os.path.join(jd, "captions.ass"), "w").write("\n".join(out) + "\n")

def normalize_loudness(src, out, lufs=-16.0):
    """two-pass EBU R128 so quiet voices (-24 dB seen) reach the target without pumping"""
    r = subprocess.run(["ffmpeg", "-i", src, "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = json.loads(r[r.rindex("{"):r.rindex("}") + 1])
    ff("-i", src, "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true", "-ar", "44100", out)

def sfx_cin():
    import soundscape as SS
    return SS.CINEMA_SFX

def make_ambience(plan, jd, total):
    """per-scene background beds (consecutive beats with the same ambience share one bed), crossfaded, dipping briefly before big hits"""
    import soundscape as SS
    segs, t0 = [], 0.0
    for b in plan["beats"]:
        a = b.get("ambience", "none")
        if segs and segs[-1][0] == a: segs[-1][2] += b["len"]
        else: segs.append([a, t0, b["len"]])
        t0 += b["len"]
    out = os.path.join(jd, "ambience.wav"); args, fl, n = [], [], 0
    for a, st, ln in segs:
        if a == "none": continue
        wv = os.path.join(jd, f"amb_{n}.wav"); SS.render_ambience(a, ln + 1.2, wv); fade = min(1.0, ln / 2)
        args += ["-i", wv]; fl.append(f"[{n}:a]afade=t=in:d={fade:.2f},afade=t=out:st={max(0, ln + 1.2 - fade):.2f}:d={fade:.2f},adelay={int(max(0, st - 0.6) * 1000)}:all=1[m{n}]"); n += 1
    dips, t0 = [], 0.0
    for b in plan["beats"]:
        if b["sfx"] in BIG_HITS and t0 > 0.5: dips.append(f"between(t,{t0-0.4:.2f},{t0:.2f})")
        t0 += b["len"]
    if not n:
        ff("-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=44100:cl=mono", out); return
    tail = f"amix=inputs={n}:normalize=0,apad,atrim=0:{total:.3f}" + (f",volume=enable='{'+'.join(dips)}':volume=0.1" if dips else "")
    ff(*args, "-filter_complex", ";".join(fl) + ";" + "".join(f"[m{i}]" for i in range(n)) + tail + "[o]", "-map", "[o]", "-t", f"{total:.3f}", out)

def make_audio(plan, jd):
    st = STYLES[plan["style"]]; total = sum(b["len"] for b in plan["beats"]); args, fl, labels = [], [], []
    for i, b in enumerate(plan["beats"]):
        w = os.path.join(jd, "voice", b["id"] + ".wav")
        if b["voice_sec"]: args += ["-i", w]; fl.append(f"[{len(labels)}:a]aformat=sample_rates=44100:channel_layouts=mono,apad,atrim=0:{b['len']}[v{i}]")
        else: args += ["-f", "lavfi", "-t", str(b["len"]), "-i", "anullsrc=r=44100:cl=mono"]; fl.append(f"[{len(labels)}:a]atrim=0:{b['len']}[v{i}]")
        labels.append(f"[v{i}]")
    fl.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1[out]")
    ff(*args, "-filter_complex", ";".join(fl), "-map", "[out]", os.path.join(jd, "voice.wav"))
    # music bed: a slow chord with a style-specific wobble (generated, licence-free)
    sines = "+".join(f"0.18*sin(2*PI*{f}*t)*(0.6+0.4*sin(2*PI*{0.07*(k+1)}*t))" for k, f in enumerate(st["chord"]))
    ff("-f", "lavfi", "-t", f"{total:.3f}", "-i", f"aevalsrc='({sines})*(1+{st['wobble']}*sin(2*PI*0.5*t))':s=44100",
       "-af", f"lowpass=f=1800,afade=t=in:d=1.5,afade=t=out:st={max(0, total-2):.3f}:d=2,volume={st['music_db']}dB", "-ac", "1", os.path.join(jd, "music.wav"))
    # sfx per beat start (generated noise/sweeps, no third-party samples)
    sfx = {"glitch": "anoisesrc=c=white:a=0.5:d=0.25,highpass=f=1200", "hit": "aevalsrc='0.9*sin(2*PI*55*t)*exp(-6*t)':d=0.6",
           "whoosh": "anoisesrc=c=pink:a=0.4:d=0.5,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.15,bandpass=f=900",
           "riser": "aevalsrc='0.3*sin(2*PI*(200+600*t)*t)':d=1.2,afade=t=in:d=1.0"}
    args, fl, t0, k = [], [], 0.0, 0
    for b in plan["beats"]:
        kind = b["sfx"] if b["sfx"] != "none" else ("glitch" if b["cut"] == "glitch" else None)
        if kind and kind in sfx_cin():
            import soundscape as SS
            wv = os.path.join(jd, f"sfx_{kind}.wav"); SS.render_sfx(kind, wv)
            if kind in BIG_HITS and t0 >= 2.6:  # reverse cymbal rises into the hit
                rv = os.path.join(jd, "sfx_reverse_cymbal.wav"); SS.render_sfx("reverse_cymbal", rv)
                args += ["-i", rv]; fl.append(f"[{k}:a]aformat=sample_rates=44100:channel_layouts=mono,volume=-10dB,adelay={int((t0-2.5)*1000)}:all=1[s{k}]"); k += 1
            args += ["-i", wv]; fl.append(f"[{k}:a]aformat=sample_rates=44100:channel_layouts=mono,volume=-6dB,adelay={int(t0*1000)}:all=1[s{k}]"); k += 1
        elif kind:
            args += ["-f", "lavfi", "-i", sfx[kind]]; fl.append(f"[{k}:a]aformat=sample_rates=44100:channel_layouts=mono,volume=-12dB,adelay={int(t0*1000)}:all=1[s{k}]"); k += 1
        t0 += b["len"]
    if k:
        fl.append("".join(f"[s{i}]" for i in range(k)) + f"amix=inputs={k}:normalize=0,apad,atrim=0:{total:.3f}[out]")
        ff(*args, "-filter_complex", ";".join(fl), "-map", "[out]", "-t", f"{total:.3f}", os.path.join(jd, "sfx.wav"))
    else:
        ff("-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=44100:cl=mono", os.path.join(jd, "sfx.wav"))
    make_ambience(plan, jd, total)
    return total

def encode(plan, jd, total):
    lst = os.path.join(jd, "beats.txt")
    open(lst, "w").write("".join(f"file 'beats/{b['id']}.mp4'\n" for b in plan["beats"]))
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", os.path.join(jd, "body.mp4"))
    fonts = os.path.join(ROOT, "fonts")
    fl = ("[1:a]asplit=3[vo][sc][sc2];[2:a][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[md];"
          "[4:a]volume=-4dB[am0];[am0][sc2]sidechaincompress=threshold=0.02:ratio=5:attack=30:release=500[am];"
          "[vo][md][3:a][am]amix=inputs=4:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[a];"
          f"[0:v]subtitles=captions.ass:fontsdir={fonts}[v]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "body.mp4", "-i", "voice.wav", "-i", "music.wav", "-i", "sfx.wav", "-i", "ambience.wav", "-filter_complex", fl,
                    "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "out.mp4"], check=True, cwd=jd)

def verify(jd):
    o = os.path.join(jd, "out.mp4")
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", o], capture_output=True, text=True)
    s = {x["codec_type"]: float(x.get("duration", 0)) for x in json.loads(r.stdout)["streams"]}
    return dict(video=round(s.get("video", 0), 2), audio=round(s.get("audio", 0), 2), mb=round(os.path.getsize(o) / 1e6, 2),
                sync_ok=abs(s.get("video", 0) - s.get("audio", 0)) < 0.15)

PIC_MAX = int(os.environ.get("STUDIO_PIC_MAX", "14")); PIC_PAR = int(os.environ.get("STUDIO_PIC_PAR", "3")); PIC_MIN = float(os.environ.get("STUDIO_PIC_MIN", "25"))

def start_pictures(job, plan, jd):
    """generate the beats' pictures (ChatGPT first, FLUX fallback) in the background while the voice is synthesized"""
    import imagegen
    os.makedirs(os.path.join(jd, "pics"), exist_ok=True)
    todo = [b for b in plan["beats"] if b.get("picture")][:PIC_MAX]; res = {}
    if not todo: return res, None
    job.emit("stage", stage="pictures", state="run", msg=f"{len(todo)} pictures (ChatGPT, FLUX fallback)")
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(PIC_PAR); t0 = time.time()
    def one(b):
        out = os.path.join(jd, "pics", b["id"] + ".jpg")
        src = imagegen.generate(b["picture"], out, ("chatgpt", "flux") if time.time() - t0 < PIC_MIN * 60 else ("flux",))
        res[b["id"]] = out if src else None; job.emit("plan_log", msg=f"picture {b['id']}: {src or 'failed'}")
    return res, [ex.submit(one, b) for b in todo] + [ex]

def finish_pictures(job, plan, pics):
    res, futs = pics
    if futs:
        ex = futs[-1]
        for f in futs[:-1]: f.result()
        ex.shutdown()
        job.emit("stage", stage="pictures", state="ok", msg=f"{sum(1 for v in res.values() if v)}/{len(futs)-1} pictures ready")
    last = None  # a beat without its own picture keeps the previous one, so the film never flips between picture and flat colour
    for b in plan["beats"]:
        if res.get(b["id"]): last = res[b["id"]]
        b["image"] = last if (last and b["kind"] != "glitch") else ""

def build(job, plan, jd):
    E = job.emit
    with BUILD_LOCK:
        os.makedirs(os.path.join(jd, "beats"), exist_ok=True)
        pics = start_pictures(job, plan, jd)
        run_voice(job, plan, jd)
        finish_pictures(job, plan, pics)
        beat_lengths(plan, jd); json.dump(plan, open(os.path.join(jd, "plan.json"), "w"), indent=1)
        E("timeline", beats=[dict(id=b["id"], len=b["len"], kind=b["kind"]) for b in plan["beats"]])
        E("stage", stage="scenes", state="run", msg="starting headless Chrome")
        asyncio.run(capture(job, plan, jd))
        E("stage", stage="scenes", state="ok", msg=f"{len(plan['beats'])} scenes rendered")
        E("stage", stage="captions", state="run", msg="karaoke captions"); write_captions(plan, jd); E("stage", stage="captions", state="ok", msg="captions.ass")
        E("stage", stage="mix", state="run", msg="voice + music bed + sfx, ducking"); total = make_audio(plan, jd); E("stage", stage="mix", state="ok", msg=f"{total:.1f} s of audio")
        E("stage", stage="encode", state="run", msg="burning captions, loudnorm -15 LUFS, H.264"); encode(plan, jd, total)
        v = verify(jd); E("stage", stage="encode", state="ok" if v["sync_ok"] else "warn", msg=f"video {v['video']} s, audio {v['audio']} s, {v['mb']} MB")
        return v
