#!/usr/bin/env python3
"""mgd_files: create and convert files for Machine God, with verified output. CLI + HTTP bridge.

  mgd_files.py create --type T --name N (--text S | --from-file F) [--dest desktop|DIR]
  mgd_files.py convert SRC --to EXT [-o OUT] [--dest desktop|DIR]
  mgd_files.py exists PATH
  mgd_files.py serve PORT          (bridge, see mgd_files_srv.py)

Every create/convert prints ONE final JSON line: ok, path, bytes, sha256, kind, verified, engine, reason.
ok=true only after the output was re-opened and checked; on failure rc != 0 and no output file is left.
Without --dest (and without MGD_DESKTOP) a folder dialog asks the owner where to put the file.
Engines (rootless, headless): LibreOffice, pandoc, ImageMagick in $MGD_ENGINES (default ~/mgd/engines); ffmpeg, PIL, pdftotext on the host.
"""
import argparse, hashlib, json, os, re, shutil, signal, subprocess, sys, tempfile, textwrap, zipfile
from pathlib import Path

HOME = Path.home()
AUDIO = {"mp3", "wav", "flac", "ogg", "m4a", "aac", "opus", "wma", "aiff"}
VIDEO = {"mp4", "webm", "mkv", "mov", "avi"}
IMG = {"jpg", "png", "webp", "gif", "bmp", "tiff", "ico"}
OFFICE = {"docx", "doc", "odt", "rtf", "xlsx", "xls", "ods", "csv", "pptx", "ppt", "odp", "html", "txt"}
ALIAS = {"jpeg": "jpg", "tif": "tiff", "htm": "html", "markdown": "md", "text": "txt"}


class Fail(Exception):
    pass


def norm(e):
    e = e.lower().lstrip(".")
    return ALIAS.get(e, e)


def desktop():
    return Path(os.environ.get("MGD_DESKTOP") or HOME / "Desktop")


def engines():
    return Path(os.environ.get("MGD_ENGINES") or HOME / "mgd" / "engines")


def roots():
    r = [desktop(), HOME / "Documents", HOME / "Downloads", HOME / "mgd" / "outbox"]
    return r + [Path(p) for p in EXTRA_ROOTS]


EXTRA_ROOTS = set()  # folders the owner picked in a dialog (bridge adds them at runtime)


def under(p, base):
    try:
        Path(p).resolve().relative_to(Path(base).resolve())
        return True
    except ValueError:
        return False


def allowed(p):
    return any(under(p, r) for r in roots())


def dest_ok(p):
    """a folder the owner may choose: any normal folder under home (no hidden ones) or the temp dir"""
    p = Path(p).resolve()
    if allowed(p):
        return True
    if under(p, tempfile.gettempdir()):
        return True
    if under(p, HOME):
        return not any(part.startswith(".") for part in p.relative_to(HOME.resolve()).parts)
    return False


def pick(start=None):
    cmd = os.environ.get("MGD_PICK_CMD")
    argv = [cmd] if cmd else ["zenity", "--file-selection", "--directory", "--title=Where should I save it?",
                              "--filename=%s/" % (start or desktop())]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail("destination not chosen (folder dialog failed: %s)" % e)
    d = r.stdout.strip()
    if r.returncode != 0 or not d:
        raise Fail("destination not chosen (folder dialog cancelled)")
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    EXTRA_ROOTS.add(str(d.resolve()))
    return d


def resolve_dest(arg, start=None):
    if not arg:
        return desktop() if os.environ.get("MGD_DESKTOP") else pick(start)
    if arg == "desktop":
        return desktop()
    p = Path(arg).expanduser().resolve()
    if not dest_ok(p):
        raise Fail("destination %s is outside the allowed folders" % p)
    return p


def clean_name(n):
    n = re.sub(r"[^\w.\- ]", "_", Path(str(n or "file")).name).strip(" .") or "file"
    return n


def uniq(d, stem, ext):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    p, i = d / f"{stem}.{ext}", 0
    while p.exists():
        i += 1
        p = d / f"{stem}-{i}.{ext}"
    return p


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(argv, timeout=180, env=None, cwd=None):
    """run a command in its own process group; kill the whole group on timeout"""
    try:
        pr = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=cwd,
                              start_new_session=True)
    except OSError as e:
        raise Fail("cannot run %s: %s" % (argv[0], e))
    try:
        out, err = pr.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(pr.pid, signal.SIGKILL)
        pr.communicate()
        raise Fail("%s timed out after %ss" % (Path(argv[0]).name, timeout))
    return pr.returncode, out, err


def engine(rel, name):
    p = engines() / rel
    if not p.exists():
        raise Fail("engine %s is not installed (%s)" % (name, p))
    return str(p)


def soffice(src, to, outdir):
    so = engine("lo/root/opt/libreoffice26.8/program/soffice", "LibreOffice")
    prof = tempfile.mkdtemp(prefix="mgd-lo-")
    try:
        env = dict(os.environ, HOME=prof)
        filt = {"txt": "txt:Text", "html": "html"}.get(to, to)
        rc, out, err = run([so, "-env:UserInstallation=file://" + prof, "--headless", "--convert-to", filt,
                            "--outdir", str(outdir), str(src)], 180, env)
        res = Path(outdir) / (Path(src).stem + "." + to)
        if not res.exists() or res.stat().st_size == 0:
            raise Fail("LibreOffice could not convert the file (%s)" % ((err or out).strip().splitlines() or ["no output"])[-1][:200])
        return res
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def pandoc(src, to, outdir, text=None):
    pd = engine("pandoc/bin/pandoc", "pandoc")
    fmt = {"md": "markdown", "txt": "plain", "html": "html", "docx": "docx", "odt": "odt", "epub": "epub",
           "rst": "rst", "pptx": "pptx"}
    out = Path(outdir) / ("p_out." + to)
    argv = [pd, "-t", fmt[to], "-o", str(out)]
    if to == "html":
        argv.insert(1, "-s")
    if text is not None:
        argv += ["-f", "markdown"]
        pr = subprocess.run(argv, input=text, capture_output=True, text=True, timeout=120)
        rc, err = pr.returncode, pr.stderr
    else:
        sf = fmt.get(norm(Path(src).suffix), None)
        if sf:
            argv += ["-f", sf]
        rc, _, err = run(argv + [str(src)], 120)
    if rc != 0 or not out.exists():
        raise Fail("pandoc failed: %s" % ((err or "").strip().splitlines() or ["no output"])[-1][:200])
    return out


def magick(src, dest, to):
    mg = engine("magick/bin/magick", "ImageMagick")
    srcarg = ("svg:" + str(src)) if norm(Path(src).suffix) == "svg" else str(src)
    rc, _, err = run([mg, srcarg + ("[0]" if norm(Path(src).suffix) != "svg" else ""), str(dest)], 120,
                     dict(os.environ, MAGICK_HOME=str(engines() / "magick")))
    if rc != 0 or not Path(dest).exists():
        raise Fail("ImageMagick failed: %s" % ((err or "").strip().splitlines() or ["no output"])[-1][:200])


def ffmpeg(src, dest, to):
    extra = ["-frames:v", "1"] if to in IMG else (["-c:a", "aac"] if to == "m4a" else [])
    rc, _, err = run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src)] + extra + [str(dest)], 600)
    if rc != 0 or not Path(dest).exists():
        raise Fail("ffmpeg failed: %s" % ((err or "").strip().splitlines() or ["no output"])[-1][:200])


def make_pdf(text):
    """minimal text PDF (Helvetica, WinAnsi): wraps long lines, paginates"""
    lines = []
    for raw in str(text).replace("\r", "").replace("\t", "    ").split("\n"):
        lines += textwrap.wrap(raw, 92, drop_whitespace=False) or [""]
    pages = [lines[i:i + 56] for i in range(0, len(lines), 56)] or [[]]
    n = len(pages)
    kids = " ".join("%d 0 R" % (4 + 2 * i) for i in range(n))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", ("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, n)).encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for i, pg in enumerate(pages):
        body = b"BT /F1 11 Tf 14 TL 50 810 Td\n"
        for ln in pg:
            e = ln.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            body += b"(" + e + b") '\n"
        body += b"ET"
        objs.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                     "/Contents %d 0 R >>" % (5 + 2 * i)).encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream")
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


def verify(p, ext):
    """re-open the output; return a kind string or raise Fail"""
    p = Path(p)
    if not p.exists() or p.stat().st_size == 0:
        raise Fail("output is missing or empty")
    if ext == "pdf":
        if p.read_bytes()[:5] != b"%PDF-":
            raise Fail("output is not a PDF")
        rc, _, err = run(["pdftotext", str(p), "-"], 60)
        if rc != 0:
            raise Fail("PDF cannot be read back: %s" % err.strip()[:120])
        return "pdf"
    if ext in IMG:
        from PIL import Image
        try:
            with Image.open(p) as im:
                im.load()
        except Exception as e:
            raise Fail("image cannot be read back: %s" % e)
        return "image"
    if ext in AUDIO | VIDEO:
        rc, out, _ = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], 60)
        try:
            ok = rc == 0 and float(out.strip()) > 0
        except ValueError:
            ok = False
        if not ok:
            raise Fail("media has no readable duration")
        return "audio" if ext in AUDIO else "video"
    parts = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml",
             "odt": "content.xml", "ods": "content.xml", "odp": "content.xml", "epub": "mimetype"}
    if ext in parts:
        try:
            with zipfile.ZipFile(p) as z:
                if z.testzip() is not None or parts[ext] not in z.namelist():
                    raise Fail("%s is damaged (missing %s)" % (ext, parts[ext]))
        except zipfile.BadZipFile:
            raise Fail("%s is not a valid archive" % ext)
        return "office" if ext != "epub" else "ebook"
    return "text"


def evidence(final, engine_name, kind):
    return {"ok": True, "path": str(final), "bytes": final.stat().st_size, "sha256": sha(final), "kind": kind,
            "verified": True, "engine": engine_name, "reason": ""}


def publish(tmp, ext, dest, stem, explicit, engine_name):
    kind = verify(tmp, ext)
    final = uniq(Path(explicit).parent, Path(explicit).stem, ext) if explicit else uniq(dest, stem, ext)
    final.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp), str(final))
    return evidence(final, engine_name, kind)


def create(typ, name, text, dest_arg=None, from_file=None):
    ext = norm(typ)
    if from_file:
        text = Path(from_file).read_text(errors="replace")
    text = text or ""
    dest = resolve_dest(dest_arg)
    stem = Path(clean_name(name)).stem or "file"
    with tempfile.TemporaryDirectory(prefix="mgd-new-") as td:
        out, eng = Path(td) / ("new." + ext), "builtin"
        if ext == "pdf":
            out.write_bytes(make_pdf(text))
        elif ext in ("txt", "md", "csv", "rst"):
            out.write_text(text)
        elif ext == "json":
            try:
                json.loads(text)
                out.write_text(text)
            except ValueError:
                out.write_text(json.dumps(text))
        elif ext == "html":
            out.write_text(text if "<html" in text.lower() else
                           "<!doctype html><meta charset=utf-8><body><pre>%s</pre>" % text.replace("&", "&amp;").replace("<", "&lt;"))
        elif ext == "svg":
            out.write_text(text if "<svg" in text else
                           '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="120"><text x="10" y="60">%s</text></svg>'
                           % text.replace("&", "&amp;").replace("<", "&lt;"))
        elif ext in ("png", "jpg", "webp", "gif", "bmp"):
            from PIL import Image, ImageDraw
            ls = text.split("\n") if text else [""]
            im = Image.new("RGB", (max(400, 8 * max(len(x) for x in ls) + 20), max(300, 14 * len(ls) + 20)), "white")
            ImageDraw.Draw(im).multiline_text((10, 10), text, fill="black")
            im.save(out, "JPEG" if ext == "jpg" else None)
        elif ext in ("docx", "odt", "pptx", "epub"):
            out, eng = pandoc(None, ext, td, text=text), "pandoc"
        elif ext in ("xlsx", "ods"):
            src = Path(td) / "new_src.csv"
            src.write_text(text)
            out, eng = soffice(src, ext, td), "libreoffice"
        else:
            raise Fail("cannot create type '%s' (supported: pdf txt md csv json html svg png jpg webp gif bmp docx odt pptx epub xlsx ods)" % typ)
        return publish(out, ext, dest, stem, None, eng)


def convert(src, to, out_arg=None, dest_arg=None, strict_src=False):
    src, to = Path(src).expanduser(), norm(to)
    if not src.is_file():
        raise Fail("source file not found: %s" % src)
    if strict_src and not allowed(src):
        raise Fail("source %s is outside the allowed folders" % src)
    se = norm(src.suffix)
    head = src.read_bytes()[:8]
    if se in ("docx", "xlsx", "pptx", "odt", "ods", "odp", "epub"):
        verify(src, se)  # a broken archive must not be "converted" as text
    elif se in ("doc", "xls", "ppt") and head != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Fail("source is not a valid .%s file" % se)
    elif se == "rtf" and not head.startswith(b"{\\rtf"):
        raise Fail("source is not a valid .rtf file")
    explicit = Path(out_arg).expanduser() if out_arg else None
    dest = None if explicit else resolve_dest(dest_arg, src.parent)
    stem = src.stem
    with tempfile.TemporaryDirectory(prefix="mgd-cv-") as td:
        out, eng = Path(td) / ("out." + to), None
        if se in AUDIO | VIDEO and to in AUDIO | VIDEO | IMG or (se == "gif" and to in VIDEO):
            ffmpeg(src, out, to)
            eng = "ffmpeg"
        elif se == "pdf" and to == "txt":
            rc, _, err = run(["pdftotext", "-layout", str(src), str(out)], 120)
            if rc != 0:
                raise Fail("pdftotext failed: %s" % err.strip()[:160])
            eng = "pdftotext"
        elif se == "pdf" and to in ("png", "jpg"):
            rc, _, err = run(["pdftoppm", "-singlefile", "-r", "110", "-png" if to == "png" else "-jpeg", str(src),
                              str(Path(td) / "pg")], 120)
            out = Path(td) / ("pg." + to)
            if rc != 0 or not out.exists():
                raise Fail("pdftoppm failed: %s" % err.strip()[:160])
            eng = "pdftoppm"
        elif se in ("txt", "csv") and to == "pdf" and se == "txt":
            out.write_bytes(make_pdf(src.read_text(errors="replace")))
            eng = "builtin"
        elif se in IMG and (to in IMG or to == "pdf"):
            try:
                from PIL import Image
                with Image.open(src) as im:
                    if to in ("jpg", "pdf") and im.mode not in ("RGB", "L"):
                        bg = Image.new("RGB", im.size, "white")
                        bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
                        im = bg
                    if to == "ico":
                        w, h = im.size
                        im.save(out, "ICO", sizes=[(min(w, 256), min(h, 256))])
                    else:
                        im.save(out, {"jpg": "JPEG", "tiff": "TIFF", "pdf": "PDF"}.get(to, None))
                eng = "pillow"
            except Fail:
                raise
            except Exception:
                magick(src, out, to)
                eng = "imagemagick"
        elif (se == "svg" or se in IMG) and to in IMG:
            magick(src, out, to)
            eng = "imagemagick"
        elif to in ("md", "epub", "pptx", "rst") and se in ("md", "html", "docx", "odt", "epub", "rst", "txt") \
                or se in ("md", "rst", "epub") and to in ("docx", "odt", "html", "txt", "pdf"):
            if to == "pdf":
                mid = pandoc(src, "docx", td)
                out = soffice(mid, "pdf", td)
                eng = "pandoc+libreoffice"
            else:
                out, eng = pandoc(src, to, td), "pandoc"
        elif se == "html" and to == "pdf" or (se in OFFICE and to in OFFICE | {"pdf"}):
            out, eng = soffice(src, to, td), "libreoffice"
        else:
            raise Fail("unsupported conversion %s -> %s" % (se or "?", to))
        return publish(out, to, dest, stem, explicit, eng)


def exists(p):
    p = Path(p).expanduser()
    r = {"ok": True, "exists": p.is_file(), "path": str(p)}
    if r["exists"]:
        r.update(bytes=p.stat().st_size, sha256=sha(p))
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mgd_files")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--type", required=True)
    c.add_argument("--name", default="file")
    c.add_argument("--text", default=None)
    c.add_argument("--from-file", default=None)
    c.add_argument("--dest", default=None)
    v = sub.add_parser("convert")
    v.add_argument("src")
    v.add_argument("--to", required=True)
    v.add_argument("-o", dest="out", default=None)
    v.add_argument("--dest", default=None)
    e = sub.add_parser("exists")
    e.add_argument("path")
    s = sub.add_parser("serve")
    s.add_argument("port", type=int)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "serve":
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import mgd_files_srv
            return mgd_files_srv.serve(a.port)
        if a.cmd == "exists":
            print(json.dumps(exists(a.path)))
            return 0
        res = create(a.type, a.name, a.text, a.dest, a.from_file) if a.cmd == "create" else \
            convert(a.src, a.to, a.out, a.dest)
        print(json.dumps(res))
        return 0
    except Fail as e:
        print(json.dumps({"ok": False, "reason": str(e), "verified": False}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
