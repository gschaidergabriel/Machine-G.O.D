# async short pipeline: one call starts it, MG only polls. lines: [{"text","image_prompt"|"image"}]; images via codex (/image), render via mgd_short.
# optional "upload":{title,description,visibility} -> host uploads when the render is done. Jobs persist in ~/mgd/outbox/youtube/jobs and resume after a bridge restart.
import json, re, threading, time, uuid
from pathlib import Path
import mgd_imageroute, mgd_short, mgd_ytupload
JOBS = {}
IMG, REN, UP = threading.Semaphore(1), threading.Semaphore(1), threading.Semaphore(1)  # queue: 1 image gen (bridge answers 429 otherwise), 1 render, 1 upload
SAFE = " Composition rule: keep every piece of text and every key subject inside the central 80% of the frame with a clear 10% margin on all four edges; leave the bottom 25% of the frame free of text and detail (subtitles go there)."
JD = Path("/home/andreas/mgd/outbox/youtube/jobs")
def _save(j, spec):
    JD.mkdir(parents=True, exist_ok=True); (JD / (j["id"] + ".json")).write_text(json.dumps({"job": j, "spec": spec}))
def _image(spec, i, l):
    r = {"ok": False, "reason": "no attempt"}
    for k in range(10):  # 429 = the image bridge has one ChatGPT slot: back off and retry instead of failing the whole video
        try: r = mgd_imageroute.call({"prompt": l.get("image_prompt", "") + SAFE, "preset": "short", "name": "s%d" % i})
        except Exception as e: r = {"ok": False, "reason": str(e)[:200]}
        if r.get("ok"): return r
        if not any(w in str(r.get("reason", "")).lower() for w in ("429", "busy", "too many", "timed out", "timeout")): return r
        time.sleep(40 * (k + 1))
    return r
def _qc(path, dur):  # post-render check: mean luma at 4 points; murky = below 55 (short12 was ~36)
    import re, subprocess
    ys = []
    for f in (.15, .4, .65, .85):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.1f" % (dur * f), "-i", path, "-frames:v", "1", "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-"], capture_output=True, text=True)
        m = re.search(r"YAVG=([\d.]+)", r.stdout)
        if m: ys.append(float(m.group(1)))
    return round(sum(ys) / len(ys), 1) if ys else None
def _asr(path, spec):  # speech QC: transcribe the finished video, compare with the spoken script
    import subprocess
    sys_path = str(Path(__file__).resolve().parent)
    txt = " ".join(mgd_short._norm(l["text"]) for l in spec["lines"])
    r = subprocess.run(["python3", sys_path + "/asr_check.py", path, txt], capture_output=True, text=True, timeout=2400)
    return json.loads(r.stdout.strip().splitlines()[-1])
def _upload(j, spec):  # serialized on UP (one Studio tab), 3 tries
    u, r = spec.get("upload"), j.get("result") or {}
    if not (r.get("ok") and isinstance(u, dict)): return
    if str(j.get("qc", "ok")) != "ok":  # a video that failed QC (MURKY / GARBLED_SPEECH) is never handed over or uploaded
        j["step"] = "qc failed: not delivered (%s)" % j.get("qc"); _save(j, spec); return
    j["step"] = "queued upload"; _save(j, spec)
    with UP:
        for k in range(3):
            j["step"] = "upload try %d" % (k + 1); j["upload"] = mgd_ytupload.call({"path": r["path"], "title": u.get("title", ""), "description": u.get("description", ""), "visibility": u.get("visibility", "public")})
            if (j["upload"] or {}).get("ok"): break
            time.sleep(20)
    j["step"] = ("saved to desktop" if "paused" in str((j["upload"] or {}).get("state")) else "uploaded") if (j["upload"] or {}).get("ok") else "upload failed"; _save(j, spec)
def _reup(j, spec):
    try: _upload(j, spec)
    except Exception as e: j.update(step="upload failed", error=str(e)[:200])
def _loop_clip(src, fx, wide, name):  # still image or .gif -> 8 s looping mp4 (ChatGPT cannot emit GIFs: MG asks it for images/sprite frames, the host animates them)
    import subprocess
    if not Path(src).is_file(): raise RuntimeError("fx source image does not exist: %s (use a real path returned by /image, see ~/mgd/outbox/youtube/short/)" % src)
    w, h = (1920, 1080) if wide else (1080, 1920); out = Path("/home/andreas/mgd/outbox/youtube/anim") / (name + ".mp4"); out.parent.mkdir(parents=True, exist_ok=True)
    base = "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (w * 1.2, h * 1.2, w * 1.2, h * 1.2) if fx != "gif" else "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (w, h, w, h)
    F = {"shake": base + ",crop=%d:%d:'(iw-ow)/2+sin(t*23)*%d':'(ih-oh)/2+cos(t*31)*%d'" % (w, h, w * .02, h * .02),
         "pulse": base + ",zoompan=z='1.0+0.06*abs(sin(on/12))':d=1:s=%dx%d:fps=25" % (w, h),
         "pan": base + ",crop=%d:%d:'(iw-ow)*(0.5+0.5*sin(t*0.8))':'(ih-oh)/2'" % (w, h),
         "glitch": base + ",crop=%d:%d:'(iw-ow)/2+if(lt(mod(t,1.3),0.12),%d*sin(t*90),0)':'(ih-oh)/2',rgbashift=rh=-8:bh=8:enable='lt(mod(t,1.3),0.12)',noise=alls=18:allf=t:enable='lt(mod(t,1.3),0.12)'" % (w, h, w * .03),
         "gif": base}
    vf = F.get(fx, F["pulse"]) + ",format=yuv420p"
    cmd = ["ffmpeg", "-y", "-v", "error"] + (["-stream_loop", "-1"] if src.lower().endswith(".gif") else ["-loop", "1"]) + ["-i", src, "-t", "8", "-vf", vf, "-r", "25", "-c:v", "libx264", "-preset", "veryfast", "-an", str(out)]
    subprocess.run(cmd, check=True, timeout=600, capture_output=True); return str(out)
def _inline(spec, j):  # MG shorthand "video":"intro-headline:Title:Sub" / "stat:4600000:label:suffix" / "ticker:a|b|c" -> render the clip through /anim
    import mgd_anim
    wide = spec.get("format") == "wide"; cache = {}
    for i, l in enumerate(spec["lines"]):
        v = str(l.get("video") or "")
        if v.lower().endswith(".gif") and v.startswith("/home/andreas/mgd/outbox"): l["video"] = _loop_clip(v, "gif", wide, "%s-gif-%d" % (j["id"], i)); continue
        if v.startswith("fx:"):
            _, fx, src = v.split(":", 2); assert src.startswith("/home/andreas/mgd/outbox"), "fx source must be under the outbox"
            j["step"] = "fx clip %d" % (i + 1); l["video"] = _loop_clip(src, fx, wide, "%s-fx-%d" % (j["id"], i)); continue
        if v and not v.startswith("/") and ":" not in v:  # any bare template-like name (headline, stat, ticker, endcard, title ...) -> headline card from the line's own words
            v = ("headline:Subscribe: @SyntheticEquilibrium" if "end" in v.lower() else "headline:" + " ".join(str(l.get("text", "")).split()[:7]).rstrip(".,;:") + ":" + str(l.get("source") or ""))
        if not v or v.startswith("/") or ":" not in v: continue
        p = v.split(":"); tpl = p[0].split("-")[-1]
        tpl = tpl if tpl in ("headline", "stat", "ticker") else "headline"  # desk-intro:/intro:/scene: and unknown names -> headline card
        if v in cache: l["video"] = cache[v]; continue
        if tpl == "headline" and not v.startswith("intro"):
            import os, mgd_scene
            o = os.path.expanduser('~/mgd/outbox/youtube/anim/%s-scene-%d.mp4' % (j['id'], i))
            j['step'] = 'scene clip %d' % (i + 1)
            try: rc, _ = mgd_scene.scene(str(l.get('text', '')), i, o, wide)
            except Exception: rc = 1
            if rc == 0: cache[v] = l['video'] = o; continue
        if tpl == "headline": prm = {"text": p[1][:60], "sub": ":".join(p[2:]).replace("|", " / ")[:80]}
        elif tpl == "stat":
            try: val = float(p[1].replace(",", ""))
            except ValueError: val = 0
            prm = {"value": val, "label": p[2] if len(p) > 2 else "", "suffix": p[3] if len(p) > 3 else ""}
        else: prm = {"items": [x for x in ":".join(p[1:]).split("|") if x][:8]}
        j["step"] = "inline clip %d" % (i + 1)
        for _try in range(4):  # headless Chrome can hiccup under load ('data' KeyError): retry before failing the whole video
            try: r = mgd_anim.call({"template": tpl, "params": prm, "secs": 8, "w": 1920 if wide else 1080, "h": 1080 if wide else 1920, "name": "%s-%s-%d" % (j["id"], tpl, i)})
            except Exception as e: r = {"ok": False, "reason": str(e)[:100]}
            if r.get("ok"): break
            time.sleep(8)
        if not r.get("ok"): raise RuntimeError("inline clip failed: %s" % r.get("reason"))
        cache[v] = l["video"] = r["path"]
def _run(j, spec):
    try:
        _inline(spec, j)
        seen = {x["image_prompt"]: x["image"] for x in spec["lines"] if x.get("image") and x.get("image_prompt")}
        for i, l in enumerate(spec["lines"]):
            if l.get("video"): continue
            if not l.get("image") and l.get("image_prompt") in seen: l["image"] = seen[l["image_prompt"]]  # identical prompt = reuse the image (saves a slow ChatGPT image)
            if not l.get("image"):
                j["step"] = "image %d/%d" % (i + 1, len(spec["lines"]))
                with IMG: r = _image(spec, i, l)
                if not r.get("ok"): j.update(status="failed", error=r.get("reason")); _save(j, spec); return
                l["image"] = r["path"]; seen[l.get("image_prompt")] = r["path"]; _save(j, spec)
        j["step"] = "queued render"
        if (j.get("result") or {}).get("ok"): r = j["result"]  # resumed after render: upload only
        else:
          with REN: j["step"] = "render"; r = mgd_short.build({"voice": spec.get("voice", "am_michael"), "out": spec.get("out", j["id"] + ".mp4"), "lines": spec["lines"], "music": spec.get("music"), "format": spec.get("format"), "opening": spec.get("opening")})
        j.update(status="done" if r.get("ok") else "failed", result=r, error=None if r.get("ok") else r.get("reason"))
        if r.get("ok"):
            try: j["luma"] = _qc(r["path"], float(r.get("duration") or 10)); j["qc"] = "ok" if (j["luma"] or 99) >= 55 else "MURKY"
            except Exception: pass
            try:
                a = _asr(r["path"], spec); j["asr"] = a
                if a["recall"] < 0.85 or a["eh"] or a["repeats"] > 1: j["qc"] = (j.get("qc", "ok") + " GARBLED_SPEECH").replace("ok ", "")
            except Exception as e: j["asr"] = "check failed: " + str(e)[:80]
        _upload(j, spec)
    except Exception as e: j.update(status="failed", error=str(e)[:300])
    _save(j, spec)
def _start(j, spec): threading.Thread(target=_run, args=(j, spec), daemon=True).start()
def _resume():  # after a restart: continue every job that was still running or failed on a rate limit
    for f in sorted(JD.glob("*.json")) if JD.exists() else []:
        try:
            d = json.loads(f.read_text()); j, spec = d["job"], d["spec"]
            JOBS[j["id"]] = j
            if j.get("status") == "running" or (j.get("status") == "failed" and "429" in str(j.get("error"))) or str(j.get("step")).startswith(("queued upload", "upload try")):
                j.update(status="running", error=None, step="resumed")
                _start(j, spec)
        except Exception: pass
def _lint(spec):
    problems = []
    lines = spec.get("lines", [])
    
    # Check each line for various issues
    for i, line in enumerate(lines):
        text = str(line.get("text", "")).strip()
        
        # Check for act patterns
        if re.match(r"^\s*act\d+[.:]", text):
            problems.append(f"line {i+1} starts with act pattern")
        
        # Check for forbidden words/phrases
        forbidden_patterns = [r'\.md', r'\bentry\b', r'\bdirectory\b', r' ls ', r'verification process']
        for pattern in forbidden_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                problems.append(f"line {i+1} contains forbidden content")
                break
        
        # Check for 7+ digit runs (phone numbers/IDs)
        if re.search(r'\b\d{7,}\b', text):
            problems.append(f"line {i+1} contains 7+ digit run")
        
        # Check for 'Machine God'
        if 'Machine God' in text:
            problems.append(f"line {i+1} contains 'Machine God'")
        
        # Check word count
        word_count = len(text.split())
        if word_count < 22 or word_count > 45:
            problems.append(f"line {i+1} has {word_count} words (must be 22-45)")
    
    # Check for near duplicates (same first 6 words)
    first_six_words = []
    for i, line in enumerate(lines):
        text = str(line.get("text", "")).strip()
        words = text.split()[:6]
        if len(words) == 6:
            first_six = ' '.join(words)
            for j, earlier in enumerate(first_six_words):
                if first_six == earlier:
                    problems.append(f"line {i+1} is near duplicate of line {j+1}")
                    break
            first_six_words.append(first_six)
    
    # Check if fewer than 30 lines AND output starts with 'act'
    if len(lines) < 30 and spec.get('out', '').startswith('act'):
        problems.append("spec has <30 lines and output starts with 'act'")
    
    return problems

def call(b):
    # Lint the spec first
    spec = b
    problems = _lint(spec) if (str(b.get("out", "")).startswith("act") or len(b.get("lines") or []) >= 30) else []  # documentary acts only: shorts keep their short lines
    if problems:
        return {'ok': False, 'reason': 'spec rejected: ' + '; '.join(problems[:5])}
    
    if b.get("id") and b.get("reupload"):
        j = JOBS.get(str(b["id"]));  d = JD / (str(b["id"]) + ".json")
        if not j or not d.exists() or not (j.get("result") or {}).get("ok"): return {"ok": False, "reason": "job has no finished render"}
        threading.Thread(target=_reup, args=(j, json.loads(d.read_text())["spec"]), daemon=True).start(); return {"ok": True, "note": "reupload queued"}
    if b.get("id"): return JOBS.get(str(b["id"])) or {"ok": False, "reason": "unknown job"}
    if b.get("list"): return {"ok": True, "jobs": [{"id": k, "status": v.get("status"), "step": v.get("step")} for k, v in JOBS.items()]}
    ls = b.get("lines")
    if not isinstance(ls, list) or not 1 <= len(ls) <= 110 or any(not (isinstance(l, dict) and l.get("text") and (l.get("image") or l.get("image_prompt") or l.get("video"))) for l in ls): return {"ok": False, "reason": "lines: 1-110 of {text, image_prompt}"}
    ps = [l.get("image_prompt") for l in ls if l.get("image_prompt") and not l.get("image") and not l.get("video")]  # quality gate: no slideshow of 2-3 images over many lines (short12 had 5 images for 9 lines)
    if len(ps) > 4 and len(set(ps)) < len(ps) / 1.6: return {"ok": False, "reason": "quality gate: %d lines but only %d distinct image_prompts; use at least %d distinct prompts or animated 'video' lines so the visuals change every 4-6 seconds" % (len(ps), len(set(ps)), int(len(ps) / 1.6 + .99))}
    j = {"id": uuid.uuid4().hex[:10], "status": "running", "step": "start", "t0": int(time.time())}; JOBS[j["id"]] = j; _save(j, b); _start(j, b)
    return {"ok": True, "job": j["id"], "note": "poll POST /shortjob {\"id\":job}; takes ~10 min, no waiting loop needed"}
_resume()
