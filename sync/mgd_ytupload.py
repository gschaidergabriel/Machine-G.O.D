# /ytupload: upload a host mp4 to YouTube Studio through the agent Chrome (bridge 8865). Public allowed since Gabriel's order 2026-12-19. German Studio UI.
import json, re, time, urllib.request
from pathlib import Path
BR = "http://127.0.0.1:8865/call"; CH = "UCVs_KmPfbacQVxEjJ6FYiIQ"; T = "1001"
def c(tool, **a):
    r = urllib.request.Request(BR, json.dumps({"tool": tool, "args": a}).encode(), {"Content-Type": "application/json", "X-MGD": "1"})
    d = json.load(urllib.request.urlopen(r, timeout=120)); return (d.get("result", {}).get("content", [{}])[0].get("text") or "") if "result" in d else "ERR " + str(d)
def ref(role_text, kind=None, skip=0):
    t = c("read_page", tabId=T, filter="interactive", max_chars=80000); m = [x for x in re.findall(r"\[(\S+) (ref_\d+)\] (.*)", t) if role_text in x[2] and (not kind or x[0] == kind)]
    return m[skip][1] if len(m) > skip else None
def refw(t, kind=None, secs=120):  # Studio is slow under load: poll until the element exists instead of clicking None
    for _ in range(secs // 3):
        r = ref(t, kind)
        if r: return r
        time.sleep(3)
    raise RuntimeError("element not found: " + t)
def fill(r, text): c("computer", tabId=T, action="left_click", ref=r); c("computer", tabId=T, action="key", text="ctrl+a"); c("computer", tabId=T, action="type", text=text)
def call(b):
    try: return _call(b)
    except Exception as e: return {"ok": False, "reason": str(e)[:200]}
FLAG = Path("/home/immortal369/mgd/outbox/youtube/UPLOAD_OFF"); DESK = Path("/home/immortal369/Desktop/frankenstein videos")
STAGE = Path("/home/immortal369/mgd/outbox/youtube/upload-batch"); GUI = "http://127.0.0.1:8861"
def stage(path):
    """A chat attachment (/home/mg/.mgd/uploads/X, lives in the VM) or a Desktop video -> host copy under the outbox; else the path unchanged."""
    import hashlib, shutil
    p = Path(path)
    if str(p).startswith("/home/mg/.mgd/uploads/"):   # pull it out of the VM through the media drawer, bytes checked by sha256
        g = lambda u: urllib.request.urlopen(urllib.request.Request(GUI + u, headers={"X-MGD": "1"}), timeout=120).read()
        e = next((m for m in json.loads(g("/api/media")) if m.get("name") == p.name), None)
        if not e: raise RuntimeError("attachment %s not found in the VM media drawer" % p.name)
        data = g("/api/media/" + e["id"])
        if hashlib.sha256(data).hexdigest() != e["sha256"]: raise RuntimeError("attachment bytes do not match their sha256")
        STAGE.mkdir(parents=True, exist_ok=True); (STAGE / p.name).write_bytes(data); return STAGE / p.name
    if p.parent == DESK and p.is_file():
        STAGE.mkdir(parents=True, exist_ok=True); shutil.copy2(p, STAGE / p.name); return STAGE / p.name
    return p
def _call(b):
    b = dict(b, path=str(stage(str(b.get("path", "")))))
    if FLAG.exists() and not b.get("owner_order"):  # Gabriel 2026-12-19: daily limit -> automatic uploads collect on the Desktop; an explicit owner order in the chat ("owner_order": true) still uploads
        import shutil
        src = Path(str(b.get("path", "")))
        if not str(src).startswith("/home/immortal369/mgd/outbox/") or not src.is_file(): return {"ok": False, "reason": "path must be an existing file under ~/mgd/outbox"}
        DESK.mkdir(parents=True, exist_ok=True); dst = DESK / src.name
        if not dst.exists(): shutil.copy2(src, dst)
        (DESK / (src.stem + ".txt")).write_text("TITLE: %s\n\n%s\n\nvisibility: %s\n" % (b.get("title", ""), b.get("description", ""), b.get("visibility", "public")))
        return {"ok": True, "state": "paused: saved to Desktop/frankenstein videos", "path": str(dst)}
    p, vis = Path(str(b.get("path", ""))), b.get("visibility", "private")
    if not str(p).startswith("/home/immortal369/mgd/outbox/") or p.suffix != ".mp4" or not p.is_file(): return {"ok": False, "reason": "path must be an existing mp4 under ~/mgd/outbox"}
    if vis not in ("private", "unlisted", "public"): return {"ok": False, "reason": "visibility must be private, unlisted or public (public released by Gabriel 2026-12-19)"}
    c("tabs_context_mcp", createIfEmpty=True); c("navigate", tabId=T, url="https://studio.youtube.com/channel/%s/videos/upload?d=ud" % CH); time.sleep(10)
    if "uploaded" not in c("file_upload", tabId=T, paths=[str(p)]): return {"ok": False, "reason": "file input not found"}
    time.sleep(10); fill(refw("Gib einen Titel ein", "textbox"), str(b.get("title", ""))[:100]); fill(refw("Erzähle Nutzern", "textbox"), str(b.get("description", ""))[:4900])
    c("computer", tabId=T, action="left_click", ref=refw("Nein, es ist nicht speziell", "radio"))
    vr = {"private": "Privat", "unlisted": "Nicht gelistet", "public": "Öffentlich"}[vis]
    for _ in range(12):  # step through the wizard until the visibility radios exist (slow under load)
        if ref(vr, "radio"): break
        r = ref("Weiter", "ytcp-button")
        if r: c("computer", tabId=T, action="left_click", ref=r)
        time.sleep(6)
    c("computer", tabId=T, action="left_click", ref=refw({"private": "Privat", "unlisted": "Nicht gelistet", "public": "Öffentlich"}[vis], "radio")); time.sleep(2)
    c("computer", tabId=T, action="left_click", ref=refw("Veröffentlichen" if vis == "public" else "Speichern", "ytcp-button")); time.sleep(8)
    pg = c("get_page_text", tabId=T)
    if vis == "public" and not any(w in pg for w in ("veröffentlicht", "Video wird", "Videolink", "Verarbeitung", "Prüfung")): return {"ok": False, "reason": "no publish confirmation on page", "page": pg[:300]}
    return {"ok": True, "state": "submitted as " + vis, "page": pg[:400]}
