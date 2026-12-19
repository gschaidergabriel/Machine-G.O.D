"""mgd_files_srv: HTTP bridge on 127.0.0.1 for Machine God files (create, convert, thumbnails, viewer, edit, save-as, reveal).

Auth: header X-MGD: 1 (the VM) or the per-start token (t= query / X-MGD-Token header, used by the viewer page).
Reads and writes are limited to the allowed folders (Desktop, Documents, Downloads, ~/mgd/outbox, MGD_DESKTOP, and
folders the owner picked in a dialog). Every write keeps the previous version in <dir>/.mgd-versions/.
"""
import base64, csv, io, json, mimetypes, os, secrets, shutil, subprocess, sys, tempfile, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import mgd_files as mf
from mgd_files import Fail
import mgd_videostudio
import mgd_short
import mgd_imageroute
import mgd_shortjob
import mgd_ytupload
import mgd_assets
import mgd_audio
import mgd_anim

TOKEN = secrets.token_urlsafe(16)
HERE = Path(__file__).resolve().parent
TEXT_EDIT = {"txt", "md", "html", "json", "svg", "css", "js", "py", "yml", "yaml", "xml", "log", "ini", "rst", "tex", "sh"}
GRID = {"csv", "tsv", "xlsx", "ods"}
DOC = {"docx", "odt"}
THUMBS = {}


class Forbidden(Fail):
    pass


def need_path(p, write=False):
    p = Path(p).expanduser()
    if not (mf.allowed(p) if write else mf.dest_ok(p)):
        raise Forbidden("path %s is outside the allowed folders" % p)
    if not p.is_file():
        raise Fail("file not found: %s" % p)
    return p.resolve()


def caps(p):
    p = need_path(p)
    e = mf.norm(p.suffix)
    mode = "text" if e in TEXT_EDIT else "grid" if e in GRID else "doc" if e in DOC else "view"
    return {"ok": True, "editable": mode != "view", "mode": mode, "ext": e, "name": p.name, "dir": str(p.parent),
            "bytes": p.stat().st_size, "mtime": p.stat().st_mtime,
            "preview": "pdf" if e == "pdf" else "image" if e in mf.IMG | {"svg"} else "audio" if e in mf.AUDIO else
            "video" if e in mf.VIDEO else mode}


def backup(p):
    d = p.parent / ".mgd-versions"
    d.mkdir(exist_ok=True)
    b = d / ("%s.%d" % (p.name, int(time.time() * 1000)))
    shutil.copy2(p, b)
    return str(b)


def finish_write(p, tmp, ext):
    kind = mf.verify(tmp, ext)
    bk = backup(p)
    shutil.move(str(tmp), str(p))
    r = mf.evidence(p, "viewer", kind)
    r["backup"] = bk
    return r


def icon(ext):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (160, 200), (236, 238, 244))
    d = ImageDraw.Draw(im)
    d.rectangle([8, 8, 151, 191], outline=(90, 100, 140), width=3)
    d.text((20, 90), (ext or "file").upper()[:8], fill=(40, 50, 90))
    return im


def make_thumb(p):
    from PIL import Image
    e = mf.norm(p.suffix)
    with tempfile.TemporaryDirectory(prefix="mgd-th-") as td:
        try:
            if e in mf.IMG:
                im = Image.open(p)
                im.load()
            elif e == "svg":
                out = Path(td) / "s.png"
                mf.magick(p, out, "png")
                im = Image.open(out)
                im.load()
            elif e == "pdf" or e in mf.OFFICE - {"txt", "csv", "html"} | {"pptx", "odp"}:
                pdf = p if e == "pdf" else mf.soffice(p, "pdf", td)
                rc, _, _ = mf.run(["pdftoppm", "-singlefile", "-png", "-scale-to", "300", str(pdf), str(Path(td) / "pg")], 60)
                im = Image.open(Path(td) / "pg.png")
                im.load()
            elif e in mf.VIDEO:
                out = Path(td) / "f.png"
                mf.ffmpeg(p, out, "png")
                im = Image.open(out)
                im.load()
            elif e in TEXT_EDIT | {"csv", "tsv"}:
                from PIL import ImageDraw
                im = Image.new("RGB", (256, 200), "white")
                ImageDraw.Draw(im).multiline_text((8, 8), "\n".join(l[:38] for l in p.read_text(errors="replace").splitlines()[:13]), fill="black")
            else:
                im = icon(e)
        except Exception:
            im = icon(e)
        im = im.convert("RGB")
        im.thumbnail((256, 256))
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()


def thumb(path):
    p = need_path(path)
    k = (str(p), p.stat().st_mtime)
    if k not in THUMBS:
        if len(THUMBS) > 64:
            THUMBS.clear()
        THUMBS[k] = make_thumb(p)
    return THUMBS[k]


def doc_html(path):
    p = need_path(path)
    with tempfile.TemporaryDirectory(prefix="mgd-dh-") as td:
        out = mf.pandoc(p, "html", td)
        h = out.read_text(errors="replace")
    a, b = h.find("<body"), h.rfind("</body>")
    return h[h.find(">", a) + 1:b] if a >= 0 and b > 0 else h


def rows_of(path):
    p = need_path(path)
    e = mf.norm(p.suffix)
    with tempfile.TemporaryDirectory(prefix="mgd-gr-") as td:
        src = p if e in ("csv", "tsv") else mf.soffice(p, "csv", td)
        with open(src, newline="", errors="replace") as f:
            return [r for r in csv.reader(f, delimiter="\t" if e == "tsv" else ",")]


def save_grid(path, rows):
    p = need_path(path, True)
    e = mf.norm(p.suffix)
    with tempfile.TemporaryDirectory(prefix="mgd-sg-") as td:
        buf = io.StringIO()
        csv.writer(buf, delimiter="\t" if e == "tsv" else ",", lineterminator="\n").writerows(rows)
        if e in ("csv", "tsv"):
            out = Path(td) / ("o." + e)
            out.write_text(buf.getvalue())
        else:
            src = Path(td) / "g.csv"
            src.write_text(buf.getvalue())
            out = mf.soffice(src, e, td)
        return finish_write(p, out, e)


def save_doc(path, html):
    p = need_path(path, True)
    e = mf.norm(p.suffix)
    with tempfile.TemporaryDirectory(prefix="mgd-sd-") as td:
        src = Path(td) / "d.html"
        src.write_text("<!doctype html><meta charset=utf-8><body>%s</body>" % html)
        out = mf.pandoc(src, e, td)
        return finish_write(p, out, e)


def save_text(path, text=None, b64=None):
    p = need_path(path, True)
    e = mf.norm(p.suffix)
    with tempfile.TemporaryDirectory(prefix="mgd-st-") as td:
        out = Path(td) / ("o." + e)
        out.write_bytes(base64.b64decode(b64) if b64 is not None else str(text).encode())
        return finish_write(p, out, e)


def save_as(path, d, name):
    p = need_path(path)
    d = Path(d).expanduser().resolve()
    if not mf.dest_ok(d):
        raise Fail("destination %s is outside the allowed folders" % d)
    d.mkdir(parents=True, exist_ok=True)
    name = mf.clean_name(name or p.name)
    ne = mf.norm(Path(name).suffix) or mf.norm(p.suffix)
    stem = Path(name).stem
    mf.EXTRA_ROOTS.add(str(d))
    if ne == mf.norm(p.suffix):
        final = mf.uniq(d, stem, ne)
        shutil.copy2(p, final)
        return mf.evidence(final, "copy", mf.verify(final, ne))
    return mf.convert(p, ne, out_arg=str(d / (stem + "." + ne)))


def reveal(path):
    p = need_path(path)
    cmd = os.environ.get("MGD_REVEAL_CMD")
    argv = [cmd, str(p)] if cmd else (["nautilus", "--select", str(p)] if shutil.which("nautilus") else ["xdg-open", str(p.parent)])
    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"ok": True, "path": str(p), "dir": str(p.parent)}


def chat_forward(method, route, body, path=None):
    import urllib.request
    base = os.environ.get("MGD_CHAT_UPSTREAM", "http://127.0.0.1:8861")
    if body and path:
        body = dict(body, text="[The owner has this file open in the viewer: %s] %s" % (path, body.get("text", "")))
    req = urllib.request.Request(base + "/api/chat" + route, data=json.dumps(body).encode() if body is not None else None,
                                 method=method, headers={"X-MGD": "1", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


class H(BaseHTTPRequestHandler):
    server_version = "mgd-files"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(b)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def authed(self, q):
        return self.headers.get("X-MGD") == "1" or secrets.compare_digest(
            self.headers.get("X-MGD-Token") or (q.get("t") or [""])[0], TOKEN)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/health":
            return self.send(200, {"ok": True})
        if u.path == "/video/open":   # desk rail icon: one-time login URL of the local video studio, loopback Host only (no DNS rebinding)
            r = mgd_videostudio.call({"cmd": "url"}) if (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost") else {"ok": False}
            if not r.get("ok"):
                return self.send(503, "Video studio not reachable: %s" % r.get("reason", "forbidden host"), "text/plain; charset=utf-8")
            self.send_response(302)
            self.send_header("location", r["url"])
            self.send_header("cache-control", "no-store")
            self.end_headers()
            return
        if not self.authed(q):
            return self.send(403, {"ok": False, "reason": "forbidden"})
        try:
            p = (q.get("path") or [""])[0]
            if u.path == "/file/thumb":
                return self.send(200, thumb(p), "image/png")
            if u.path == "/file/raw":
                f = need_path(p)
                return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            if u.path == "/file/caps":
                return self.send(200, caps(p))
            if u.path == "/file/doc_html":
                return self.send(200, doc_html(p), "text/html; charset=utf-8")
            if u.path == "/file/grid":
                return self.send(200, {"ok": True, "rows": rows_of(p)})
            if u.path == "/viewer":
                c = caps(p)
                page = (HERE / "mgd_viewer.html").read_text()
                page = page.replace("__PATH__", json.dumps(p)).replace("__TOKEN__", json.dumps(TOKEN)).replace(
                    "__NAME__", c["name"].replace("<", "&lt;"))
                return self.send(200, page, "text/html; charset=utf-8")
            if u.path.startswith("/chat/"):
                return self.send(200, chat_forward("GET", u.path[5:] + ("?" + u.query if u.query else ""), None))
        except Forbidden as e:
            return self.send(403, {"ok": False, "reason": str(e)})
        except Fail as e:
            return self.send(404, {"ok": False, "reason": str(e)})
        except Exception as e:
            return self.send(500, {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)})
        self.send(404, {"ok": False, "reason": "no such route"})

    def do_POST(self):
        u = urlparse(self.path)
        if not self.authed(parse_qs(u.query)):
            return self.send(403, {"ok": False, "reason": "forbidden"})
        try:
            b = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            r = self.route(u.path, b)
            return self.send(200, r)
        except Fail as e:
            return self.send(200, {"ok": False, "reason": str(e), "verified": False})
        except Exception as e:
            return self.send(500, {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)})

    def route(self, r, b):
        if r == "/file/create":
            return mf.create(b.get("type", ""), b.get("name"), b.get("text"), b.get("dest"))
        if r == "/file/convert":
            to, dest = b.get("to", ""), b.get("dest")
            if b.get("src_b64") is not None:
                with tempfile.TemporaryDirectory(prefix="mgd-up-") as td:
                    src = Path(td) / mf.clean_name(b.get("src_name") or "upload")
                    src.write_bytes(base64.b64decode(b["src_b64"]))
                    return mf.convert(src, to, dest_arg=dest)
            return mf.convert(b.get("path", ""), to, dest_arg=dest, strict_src=True)
        if r == "/file/exists":
            p = Path(str(b.get("path", ""))).expanduser()
            return mf.exists(p) if mf.dest_ok(p.parent) else {"ok": True, "exists": False, "path": str(p)}
        if r == "/file/save":
            return save_text(b["path"], b.get("text"), b.get("b64"))
        if r == "/file/save_as":
            return save_as(b["path"], b.get("dir", ""), b.get("name"))
        if r == "/file/save_doc":
            return save_doc(b["path"], b.get("html", ""))
        if r == "/file/save_grid":
            return save_grid(b["path"], b.get("rows", []))
        if r == "/file/pick_dest":
            return {"ok": True, "dir": str(mf.pick(b.get("start")))}
        if r == "/file/reveal":
            return reveal(b["path"])
        if r == "/file/open":
            need_path(b["path"])
            return {"ok": True, "url": "http://127.0.0.1:%d/viewer?path=%s&t=%s" % (
                self.server.server_port, __import__("urllib.parse").parse.quote(b["path"]), TOKEN)}
        if r == "/zeitraffer/tts":
            return zr_tts(b.get("text", ""), b.get("tempo"))
        if r == "/zeitraffer/ablage":
            return zr_ablage(b.get("name", ""), b.get("b64", ""))
        if r == "/chat/send":
            return chat_forward("POST", "/send", {"text": b.get("text", "")}, b.get("path"))
        if r == "/chat/cancel":
            return chat_forward("POST", "/cancel", {"job": b.get("job")})
        if r == "/video":
            return mgd_videostudio.call(b)
        if r == "/image":
            return mgd_imageroute.call(b)
        if r == "/shortjob":
            return mgd_shortjob.call(b)
        if r == "/asset":
            return mgd_assets.call(b)
        if r == "/audio":
            return mgd_audio.call(b)
        if r == "/anim":
            return mgd_anim.call(b)
        if r == "/ytupload":
            return mgd_ytupload.call(b)
        if r == "/short":
            return mgd_short.build(b)
        raise Fail("no such route %s" % r)


# --- Zeitraffer-Hilfen fuer Machine God (nur Text hinein, nur Audio/fertige Datei heraus; nie Kamerabilder) ---
ZR_VOICE = Path(os.environ.get("MGD_ZR_VOICE") or Path.home() / "entityos-stage/voice/models/piper-de_DE-thorsten-high/de_DE-thorsten-high.onnx")
ZR_PIPER = os.environ.get("MGD_ZR_PIPER") or str(Path.home() / ".local/bin/piper")
ZR_OUT = Path(os.environ.get("MGD_ZR_OUT") or Path.home() / "Videos" / "PV-Montage-MachineGod")


def zr_tts(text, tempo=None):
    """Sprecher (piper, lokal, deutsche Stimme): Text -> WAV (base64). Kurze Saetze, hoechstens 400 Zeichen."""
    text = " ".join(str(text).split())
    if not text or len(text) > 400:
        raise Fail("text must be 1..400 characters")
    if not ZR_VOICE.is_file():
        raise Fail("voice model missing")
    ls = float(tempo) if tempo else 1.0
    ls = min(1.6, max(0.7, ls))
    with tempfile.TemporaryDirectory(prefix="mgd-tts-") as td:
        out = Path(td) / "t.wav"
        r = subprocess.run([ZR_PIPER, "-m", str(ZR_VOICE), "--length-scale", "%.2f" % ls, "-f", str(out)],
                           input=text.encode(), capture_output=True, timeout=120)
        if r.returncode or not out.is_file():
            raise Fail("piper failed")
        return {"ok": True, "b64": base64.b64encode(out.read_bytes()).decode(), "bytes": out.stat().st_size}


def zr_ablage(name, b64):
    """Fertige Datei in ~/Videos/PV-Montage-MachineGod ablegen: nur neue Datei, nie ueberschreiben (hochzaehlen), nur mp4/jpg/txt/md."""
    name = Path(str(name)).name
    stem, ext = os.path.splitext(name)
    if ext.lower() not in (".mp4", ".jpg", ".txt", ".md") or not stem or stem.startswith("."):
        raise Fail("name/extension not allowed")
    data = base64.b64decode(b64 or "")
    if not data or len(data) > 300 * 1024 * 1024:
        raise Fail("empty or too large")
    if ext.lower() == ".mp4" and data[4:8] != b"ftyp":
        raise Fail("not an mp4")
    ZR_OUT.mkdir(parents=True, exist_ok=True)
    dest, n = ZR_OUT / name, 1
    while dest.exists():
        n += 1
        dest = ZR_OUT / ("%s_%d%s" % (stem, n, ext))
    dest.write_bytes(data)
    return {"ok": True, "path": str(dest), "bytes": len(data), "sha256": __import__("hashlib").sha256(data).hexdigest()}


def serve(port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print("mgd files bridge on 127.0.0.1:%d" % port, flush=True)
    srv.serve_forever()
    return 0
