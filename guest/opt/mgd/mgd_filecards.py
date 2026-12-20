#!/usr/bin/env python3
"""mgd_filecards: find files named in an assistant message and return one card per file that really exists.

  mgd_filecards.py --text "Saved /home/x/Desktop/a.pdf"   -> {"cards": [{"path","name","kind","bytes","ext"}]}

Existence is checked on the owner's computer through the files bridge (or locally with MGD_FILES_BACKEND=local), so a
path Machine God only talks about never becomes a card. The GUI draws each card with the bridge thumbnail; a click opens the viewer.
"""
import argparse, json, os, re, sys
import urllib.request
from pathlib import Path

PATH_RE = re.compile(r"(~?/[^\s'\"`<>()\[\],;]+\.[A-Za-z0-9]{1,6})")
KINDS = {"pdf": "pdf", "docx": "doc", "doc": "doc", "odt": "doc", "rtf": "doc", "xlsx": "sheet", "xls": "sheet",
         "ods": "sheet", "csv": "sheet", "pptx": "slides", "ppt": "slides", "odp": "slides", "png": "image",
         "jpg": "image", "jpeg": "image", "webp": "image", "gif": "image", "svg": "image", "bmp": "image",
         "tiff": "image", "ico": "image", "mp3": "audio", "wav": "audio", "flac": "audio", "ogg": "audio",
         "m4a": "audio", "mp4": "video", "webm": "video", "mkv": "video", "mov": "video"}
HOSTISH = ("~/", "/home/", "/tmp/", "/mnt/", "/media/")


def exists(p):
    p = os.path.expanduser(p)
    if os.environ.get("MGD_FILES_BACKEND") == "local":
        f = Path(p)
        return {"exists": f.is_file(), "bytes": f.stat().st_size if f.is_file() else 0}
    req = urllib.request.Request(os.environ.get("MGD_FILES_URL", "http://10.0.2.100:8868") + "/file/exists",
                                 data=json.dumps({"path": p}).encode(),
                                 headers={"X-MGD": "1", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except Exception:
        return {"exists": False}


def cards(text):
    out = []
    for p in dict.fromkeys(PATH_RE.findall(text or "")):
        if not p.startswith(HOSTISH) or any(part.startswith(".") for part in Path(p).parts[2:]):
            continue
        r = exists(p)
        if r.get("exists"):
            e = Path(p).suffix.lower().lstrip(".")
            out.append({"path": os.path.expanduser(p), "name": Path(p).name, "ext": e, "kind": KINDS.get(e, "file"),
                        "bytes": r.get("bytes", 0)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    print(json.dumps({"cards": cards(ap.parse_args().text)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
