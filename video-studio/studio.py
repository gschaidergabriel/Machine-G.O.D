#!/usr/bin/env python3
# FranKenstein multimedia studio: http://127.0.0.1:18797 . Photo or video. Plan (live) -> review/edit with the user -> build live.
# References (images, videos, YouTube links) are read by the local Retina; a style chat makes new styles when no preset fits.
# Auth like the image studio: key in run/studio_key (600); `video url` turns it into a one-time 90 s URL that sets a session cookie.
import json, os, sys, time, hmac, hashlib, secrets, threading, re, traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline, photo, refs, stylechat
from styles import STYLES, VOICES
ROOT = pipeline.ROOT; JOBS = os.path.join(ROOT, "jobs"); RUN = os.path.join(ROOT, "run")
PORT = int(os.environ.get("STUDIO_PORT", "18797"))
os.makedirs(JOBS, exist_ok=True); os.makedirs(RUN, mode=0o700, exist_ok=True)
KEYF = os.path.join(RUN, "studio_key")
if not os.path.exists(KEYF):
    fd = os.open(KEYF, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, secrets.token_hex(24).encode()); os.close(fd)
KEY = open(KEYF).read().strip(); SESSION = hmac.new(KEY.encode(), b"session", hashlib.sha256).hexdigest()
OTT = {}  # one-time token -> expiry
CONSENT = "I own this voice or have the speaker's permission to clone it"

class Job:
    def __init__(self, jid, meta=None):
        self.id, self.dir = jid, os.path.join(JOBS, jid); os.makedirs(self.dir, exist_ok=True)
        self.events, self.cv = [], threading.Condition(); self.meta = meta or {}; self.plan = None
        ef = os.path.join(self.dir, "events.jsonl")
        if os.path.exists(ef): self.events = [json.loads(l) for l in open(ef) if l.strip()]
        pf = os.path.join(self.dir, "plan.json")
        if os.path.exists(pf): self.plan = json.load(open(pf))
        mf = os.path.join(self.dir, "meta.json")
        if os.path.exists(mf) and not meta: self.meta = json.load(open(mf))
    def save(self):
        json.dump(self.meta, open(os.path.join(self.dir, "meta.json"), "w"), indent=1)
        if self.plan: json.dump(self.plan, open(os.path.join(self.dir, "plan.json"), "w"), indent=1)
    def emit(self, typ, **kw):
        ev = dict(i=len(self.events), t=round(time.time(), 2), type=typ, **kw)
        with self.cv:
            self.events.append(ev); open(os.path.join(self.dir, "events.jsonl"), "a").write(json.dumps(ev) + "\n"); self.cv.notify_all()
    def status(self, s, **kw): self.meta["status"] = s; self.meta.update(kw); self.save(); self.emit("status", status=s, **kw)

JOBS_MEM = {}
def get_job(jid):
    if not re.fullmatch(r"[a-z0-9-]{6,40}", jid or ""): return None
    if jid not in JOBS_MEM and os.path.isdir(os.path.join(JOBS, jid)): JOBS_MEM[jid] = Job(jid)
    return JOBS_MEM.get(jid)

def resolve_style(m):
    """-> (video preset, extra planner text) or (photo suffix, '') from a preset, a custom card or 'auto' (= the references)."""
    st, brief = m.get("style", ""), refs.brief(m.get("refs"))
    card = stylechat.load().get(st) if st.startswith("c-") else None
    if st == "auto":
        rd = next((refs.load(r).get("reading") for r in m.get("refs", []) if (refs.load(r) or {}).get("reading")), None) or {}
        card = dict(name="from references", look=rd.get("look", ""), tone="", prompt_suffix=rd.get("prompt_suffix", ""),
                    video_preset=rd.get("video_preset", "interdimensional"), photo_preset=rd.get("photo_preset", "cinematic"))
    extra = ""
    if card: extra = f"Custom style '{card['name']}': look = {card.get('look','')}; narration tone = {card.get('tone') or 'match the look'}. This overrides the preset tone.\n"
    if brief: extra += f"Reference material the user dropped in (measured by the local Retina, noisy; match what the user wants from it):\n{brief}\n"
    if m.get("mode") == "photo":
        suf = card.get("prompt_suffix") if card else photo.PHOTO_STYLES.get(st, photo.PHOTO_STYLES["cinematic"])["suffix"]
        return suf or photo.PHOTO_STYLES[card.get("photo_preset", "cinematic")]["suffix"], brief
    base = card["video_preset"] if card else (st if st in STYLES else "interdimensional")
    return base, extra

def plan_thread(job, feedback=None):
    try:
        m = job.meta; job.status("planning"); old = job.plan if feedback else None
        if m.get("refs"):
            pend = [r for r in m["refs"] if (refs.load(r) or {}).get("status") in ("new", "analysing")]
            if pend: job.emit("plan_log", msg=f"waiting for the Retina to finish {len(pend)} reference(s) ...")
            for _ in range(240):
                if not any((refs.load(r) or {}).get("status") in ("new", "analysing") for r in m["refs"]): break
                time.sleep(2)
            for r in m["refs"]:
                rm = refs.load(r) or {}; rd = rm.get("reading") or {}
                job.emit("plan_log", msg=f"reference {r}: {rm.get('status')} · {rd.get('look') or rm.get('error') or ''}"[:300])
        a, b = resolve_style(m)
        if m.get("mode") == "photo":
            job.plan = photo.make_plan(job, m["prompt"], a, m.get("n", 4), m.get("aspect", "16:9"), b, feedback, old)
        else:
            if a != m["style"]: job.emit("plan_log", msg=f"rendering with the {a} scene preset")
            mk = pipeline.make_long_plan if m["seconds"] > pipeline.LONG_AT else pipeline.make_plan
            job.plan = mk(job, m["prompt"], a, m["seconds"], m.get("voice"), feedback, old, b)
        job.save(); job.emit("plan", plan=job.plan); job.status("planned")
    except Exception as e:
        job.emit("error", msg=f"planning failed: {e}"); job.status("failed", error=str(e)[:300])

BUILD_LOCK = threading.Lock()   # one video build at a time, however many Machine Gods ask; the others queue

def build_thread(job):
    try:
        job.status("queued")
        with BUILD_LOCK:
            _build(job)
    except Exception as e:
        traceback.print_exc(); job.emit("error", msg=f"build failed: {str(e)[:400]}"); job.status("failed", error=str(e)[:300])

def _build(job):
    try:
        job.status("building"); t0 = time.time()
        photo_ = job.meta.get("mode") == "photo"
        v = (photo.build if photo_ else pipeline.build)(job, job.plan, job.dir); job.save()
        job.status("done", result=v, build_sec=round(time.time() - t0))
        job.emit("done", result=v, mode="photo" if photo_ else "video", url=f"/api/jobs/{job.id}/out.mp4")
    except Exception as e:
        traceback.print_exc(); job.emit("error", msg=f"build failed: {str(e)[:400]}"); job.status("failed", error=str(e)[:300])

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def authed(self):
        if hmac.compare_digest(self.headers.get("X-Key", ""), KEY): return True
        c = self.headers.get("Cookie", ""); m = re.search(r"vs=([0-9a-f]{64})", c)
        return bool(m and hmac.compare_digest(m.group(1), SESSION))
    def send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def body(self, limit=200_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit: raise ValueError("body too large")
        return self.rfile.read(n)
    def jbody(self): return json.loads(self.body() or b"{}")
    def file(self, path, ctype):
        if not os.path.exists(path): return self.send(404, {"error": "not found"})
        size = os.path.getsize(path); rng = self.headers.get("Range"); a, b = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m:
            a = int(m.group(1) or 0); b = int(m.group(2) or size - 1); b = min(b, size - 1)
        with open(path, "rb") as f:
            f.seek(a); data = f.read(b - a + 1)
        self.send_response(206 if m else 200); self.send_header("Content-Type", ctype); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store")
        if m: self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); p = unquote(u.path)
        if p == "/open":
            t = (q.get("t") or [""])[0]; exp = OTT.pop(t, 0)
            if exp < time.time(): return self.send(403, "link expired or used; run: multimedia url", "text/plain")
            return self.send(302, "", "text/plain", {"Location": "/", "Set-Cookie": f"vs={SESSION}; HttpOnly; SameSite=Strict; Path=/"})
        if not self.authed(): return self.send(401, "locked: open the studio with `multimedia url`", "text/plain")
        if p == "/": return self.file(os.path.join(ROOT, "ui.html"), "text/html; charset=utf-8")
        if p.startswith("/fonts/") and re.fullmatch(r"/fonts/[\w\[\],.-]+\.ttf", p): return self.file(os.path.join(ROOT, p[1:]), "font/ttf")
        if p == "/api/meta":
            return self.send(200, dict(styles={k: v["label"] for k, v in STYLES.items()}, default_voice={k: v["voice"] for k, v in STYLES.items()},
                                       photo_styles={k: v["label"] for k, v in photo.PHOTO_STYLES.items()}, aspects=list(photo.ASPECTS),
                                       custom={k: dict(name=v["name"], look=v["look"]) for k, v in stylechat.load().items()},
                                       voices=VOICES, consent=CONSENT, clone_installed=os.path.exists(os.path.join(pipeline.CLONE_VENV, "bin", "python"))))
        if p == "/api/jobs":
            out = []
            for jid in sorted(os.listdir(JOBS), reverse=True)[:30]:
                j = get_job(jid)
                if j: out.append(dict(id=jid, **{k: j.meta.get(k) for k in ("prompt", "style", "status", "created", "mode")}))
            return self.send(200, out)
        m = re.fullmatch(r"/api/refs/(r[0-9a-f]{10})(/thumb\.jpg)?", p)
        if m:
            rm = refs.load(m.group(1))
            if not rm: return self.send(404, {"error": "no reference"})
            if m.group(2): return self.file(os.path.join(refs.REFS, rm["id"], "thumb.jpg"), "image/jpeg")
            return self.send(200, {k: rm.get(k) for k in ("id", "kind", "source", "status", "title", "duration", "log", "styles", "colors", "reading", "error")})
        m = re.fullmatch(r"/api/jobs/([a-z0-9-]+)(/[a-z.0-9]+|/img/i\d\d\.jpg)?", p)
        if not m: return self.send(404, {"error": "no route"})
        job = get_job(m.group(1)); sub = m.group(2) or ""
        if not job: return self.send(404, {"error": "no job"})
        if sub == "": return self.send(200, dict(id=job.id, meta=job.meta, plan=job.plan, events=len(job.events)))
        if sub == "/latest.jpg": return self.file(os.path.join(job.dir, "latest.jpg"), "image/jpeg")
        if sub == "/out.mp4": return self.file(os.path.join(job.dir, "out.mp4"), "video/mp4")
        if sub.startswith("/img/"): return self.file(os.path.join(job.dir, sub[5:]), "image/jpeg")
        if sub == "/events":
            i = int((q.get("from") or ["0"])[0]); self.send_response(200)
            self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store"); self.end_headers()
            try:
                while True:
                    with job.cv:
                        if i >= len(job.events): job.cv.wait(15)
                        new = job.events[i:]
                    if not new: self.wfile.write(b": ping\n\n"); self.wfile.flush(); continue
                    for ev in new: self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
                    self.wfile.flush(); i += len(new)
            except (BrokenPipeError, ConnectionResetError): return
        return self.send(404, {"error": "no route"})

    def do_POST(self):
        p = urlparse(self.path).path
        if p == "/api/ott":
            if not hmac.compare_digest(self.headers.get("X-Key", ""), KEY): return self.send(403, {"error": "key"})
            t = secrets.token_urlsafe(18); OTT[t] = time.time() + 90
            return self.send(200, {"url": f"http://127.0.0.1:{PORT}/open?t={t}"})
        if not self.authed(): return self.send(401, {"error": "locked"})
        if p == "/api/refs":  # raw file body, name in X-Filename
            try: rm = refs.add_file(unquote(self.headers.get("X-Filename", "")), self.body(limit=150_000_000))
            except ValueError as e: return self.send(400, {"error": str(e)})
            return self.send(200, {"id": rm["id"], "kind": rm["kind"]})
        if p == "/api/refs/youtube":
            try: rm = refs.add_youtube(str(self.jbody().get("url", "")).strip())
            except ValueError as e: return self.send(400, {"error": str(e)})
            return self.send(200, {"id": rm["id"], "kind": rm["kind"]})
        if p == "/api/stylechat":
            d = self.jbody(); msgs = [x for x in d.get("messages", []) if isinstance(x, dict)][-12:]
            if not msgs: return self.send(400, {"error": "say something"})
            try: return self.send(200, stylechat.chat(msgs, "photo" if d.get("mode") == "photo" else "video", refs.brief(d.get("refs"))))
            except Exception as e: return self.send(502, {"error": f"pool: {type(e).__name__}"})
        if p == "/api/styles":
            try: sid, c = stylechat.save(self.jbody().get("card"))
            except ValueError as e: return self.send(400, {"error": str(e)})
            return self.send(200, {"id": sid, "card": c})
        if p == "/api/jobs":
            d = self.jbody(); prompt = str(d.get("prompt", "")).strip()[:4000]; mode = "photo" if d.get("mode") == "photo" else "video"
            rids = [r for r in (d.get("refs") or [])[:6] if refs.load(r)]
            ok = set(photo.PHOTO_STYLES if mode == "photo" else STYLES) | set(stylechat.load()) | ({"auto"} if rids else set())
            style = d.get("style") if d.get("style") in ok else ("cinematic" if mode == "photo" else "interdimensional")
            if not prompt: return self.send(400, {"error": "empty prompt"})
            jid = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
            job = Job(jid, dict(prompt=prompt, mode=mode, style=style, refs=rids, seconds=max(10, min(3600, int(d.get("seconds") or 60))),
                                n=max(1, min(6, int(d.get("n") or 4))), aspect=d.get("aspect") if d.get("aspect") in photo.ASPECTS else "16:9",
                                voice=d.get("voice") if d.get("voice") in VOICES else None, created=time.strftime("%Y-%m-%d %H:%M")))
            JOBS_MEM[jid] = job; job.save(); threading.Thread(target=plan_thread, args=(job,), daemon=True).start()
            return self.send(200, {"id": jid})
        m = re.fullmatch(r"/api/jobs/([a-z0-9-]+)/(plan|replan|approve|clone)", p)
        if not m: return self.send(404, {"error": "no route"})
        job = get_job(m.group(1)); act = m.group(2)
        if not job: return self.send(404, {"error": "no job"})
        st = job.meta.get("status")
        if act == "plan":  # user edits from the review screen
            if st not in ("planned", "failed"): return self.send(409, {"error": f"plan is locked while {st}"})
            d = self.jbody(); v = d.get("voice") or {}
            if job.meta.get("mode") == "photo":
                new = photo.normalize(d)
                for k in ("source", "prompt", "aspect", "style_suffix", "mode"): new[k] = job.plan.get(k)
                new["n"] = len(new["images"]); job.plan = new; job.save(); job.emit("plan", plan=new, edited=True)
                return self.send(200, {"ok": True})
            new = pipeline.normalize(d, job.plan["style"], job.plan["voice"]["name"], maxb=max(14, min(150, len(d.get("beats") or []))))
            new["voice"] = dict(job.plan["voice"], name=v.get("name") if v.get("name") in VOICES else job.plan["voice"]["name"])
            for k in ("source", "prompt", "seconds"): new[k] = job.plan.get(k)
            new["est"] = pipeline.est_seconds(new); job.plan = new; job.save(); job.emit("plan", plan=new, edited=True)
            return self.send(200, {"ok": True, "est": new["est"]})
        if act == "replan":
            if st not in ("planned", "failed"): return self.send(409, {"error": f"busy: {st}"})
            fb = str(self.jbody().get("feedback", "")).strip()[:2000]
            if not fb: return self.send(400, {"error": "feedback empty"})
            threading.Thread(target=plan_thread, args=(job, fb), daemon=True).start(); return self.send(200, {"ok": True})
        if act == "clone":  # raw wav/mp3 body; consent text must be sent verbatim
            if self.headers.get("X-Consent", "") != CONSENT: return self.send(400, {"error": "consent missing", "consent": CONSENT})
            if st not in ("planned", "failed"): return self.send(409, {"error": f"busy: {st}"})
            raw = self.body(limit=20_000_000); src = os.path.join(job.dir, "ref_upload")
            open(src, "wb").write(raw)
            r = pipeline.subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-t", "30", "-ac", "1", "-ar", "24000", os.path.join(job.dir, "ref.wav")])
            os.remove(src)
            if r.returncode: return self.send(400, {"error": "could not read the audio file"})
            sec = pipeline.dur(os.path.join(job.dir, "ref.wav"))
            if sec < 5: return self.send(400, {"error": f"reference too short ({sec:.1f} s, need 5-30 s)"})
            job.plan["voice"].update(clone=True, consent=True, consent_text=CONSENT, consent_at=time.strftime("%Y-%m-%d %H:%M:%S"), ref_sec=round(sec, 1))
            job.save(); job.emit("plan_log", msg=f"voice clone reference accepted ({sec:.1f} s, consent recorded)"); job.emit("plan", plan=job.plan)
            return self.send(200, {"ok": True, "sec": sec})
        if act == "approve":
            if st not in ("planned", "failed"): return self.send(409, {"error": f"cannot build while {st}"})  # failed = retry
            if not job.plan or not (job.plan.get("beats") or job.plan.get("images")): return self.send(400, {"error": "empty plan"})
            job.meta["approved_at"] = time.strftime("%Y-%m-%d %H:%M:%S"); job.emit("approved")
            threading.Thread(target=build_thread, args=(job,), daemon=True).start(); return self.send(200, {"ok": True})

if __name__ == "__main__":
    for jid in os.listdir(JOBS):  # jobs cut off by a restart are marked, never silently resumed
        j = get_job(jid)
        if j and j.meta.get("status") in ("planning", "building"): j.status("failed", error="studio restarted during " + j.meta["status"])
    threading.Thread(target=refs.warm, daemon=True).start()
    print(f"multimedia studio on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
