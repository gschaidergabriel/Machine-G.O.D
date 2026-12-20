#!/usr/bin/env python3
"""MGD Media side channel: inbox for images, charts, diagrams, HTML; stdlib only, Python 3.11+."""
import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

# Configuration
INBOX_DIR = os.path.join(os.path.expanduser("~"), ".mgd", "media")
INDEX_FILE = os.path.join(INBOX_DIR, "index.jsonl")
MAX_ENTRIES = 200
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB (everything but video)
MAX_VIDEO_SIZE = 48 * 1024 * 1024  # video/mp4 from the multimedia studio
ALLOWED_MIMES = {
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml",
    "text/html", "text/markdown", "text/csv", "application/json", "application/pdf",
    "text/plain", "video/mp4"
}
ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".html", ".htm", ".md", ".txt", ".csv", ".json", ".pdf", ".mp4"}
MAGIC_BYTES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
    b"RIFF": "image/webp",  # will verify WEBP at offset 8
    b"<svg": "image/svg+xml",
    b"<?xml": "image/svg+xml",  # may be SVG
    b"<html": "text/html",
    b"<!doctype html": "text/html",
    b"<!DOCTYPE html": "text/html",
    b"%PDF": "application/pdf",
}
WORKSPACE_DIR = os.path.join(os.path.expanduser("~"), "workspace")
_WATCHED_CACHE_FILE = os.path.join(INBOX_DIR, ".watched.json")
_LOCK = threading.Lock()


def _ensure_dirs():
    os.makedirs(INBOX_DIR, exist_ok=True)
    if not os.path.exists(INDEX_FILE):
        open(INDEX_FILE, "a").close()
    if not os.path.exists(_WATCHED_CACHE_FILE):
        with open(_WATCHED_CACHE_FILE, "w") as f:
            json.dump({}, f)


def _sanitize_name(name: str) -> str:
    """Sanitize filename: keep alnum, dash, underscore, dot; limit length."""
    name = os.path.basename(name)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    if len(name) > 128:
        base, ext = os.path.splitext(name)
        name = base[:128 - len(ext)] + ext
    return name


def _sniff_mime(data: bytes, fallback: str) -> str:
    """Sniff MIME type from magic bytes; reject if mismatch with fallback for raster types."""
    for magic, mime in MAGIC_BYTES.items():
        if data.startswith(magic):
            if mime == "image/webp":
                if len(data) >= 12 and data[8:12] == b"WEBP":
                    return "image/webp"
                return fallback
            if mime in ("image/svg+xml", "text/html", "application/pdf"):
                return mime
            # raster types: enforce match
            if fallback.split("/")[0] == "image":
                if (mime == "image/png" and fallback != "image/png") or \
                   (mime == "image/jpeg" and fallback not in ("image/jpeg", "image/jpg")) or \
                   (mime == "image/gif" and fallback != "image/gif"):
                    raise ValueError(f"Magic bytes indicate {mime} but extension suggests {fallback}")
            return mime
    # text types: basic detection
    if data[:1024].decode("utf-8", "replace").lstrip().startswith(("<svg", "<?xml")):
        return "image/svg+xml"
    if data[:1024].decode("utf-8", "replace").lstrip().startswith(("<html", "<!doctype", "<!DOCTYPE")):
        return "text/html"
    if fallback == "video/mp4" and data[4:8] != b"ftyp":
        raise ValueError("not an MP4 file")
    return fallback


def _guess_mime(name: str) -> str:
    mime, _ = mimetypes.guess_type(name)
    if mime in ALLOWED_MIMES:
        return mime
    ext = os.path.splitext(name)[1].lower()
    ext_map = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
        ".html": "text/html", ".htm": "text/html", ".md": "text/markdown",
        ".txt": "text/plain", ".csv": "text/csv", ".json": "application/json",
        ".pdf": "application/pdf", ".mp4": "video/mp4",
    }
    return ext_map.get(ext, "application/octet-stream")


def _read_index() -> list:
    """Read index.jsonl, return list of entries (newest first)."""
    entries = []
    try:
        with open(INDEX_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except OSError:
        pass
    entries.sort(key=lambda e: e.get("ts", 0), reverse=True)
    return entries


def _write_index(entries: list):
    """Write index.jsonl atomically (newest first)."""
    entries.sort(key=lambda e: e.get("ts", 0), reverse=True)
    tmp = INDEX_FILE + ".tmp"
    with open(tmp, "w") as f:
        for e in entries:
            f.write(json.dumps(e, separators=(",", ":")) + "\n")
    os.replace(tmp, INDEX_FILE)


def _prune_entries(entries: list) -> list:
    """Keep only newest MAX_ENTRIES entries, delete older files."""
    entries.sort(key=lambda e: e.get("ts", 0), reverse=True)
    to_delete = entries[MAX_ENTRIES:]
    for e in to_delete:
        try:
            os.unlink(os.path.join(INBOX_DIR, e["id"]))
        except OSError:
            pass
    return entries[:MAX_ENTRIES]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _gen_id() -> str:
    return hashlib.sha256(os.urandom(32)).hexdigest()[:16]


def add(path_or_bytes, name: str = None, title: str = None) -> dict:
    """Add a file or bytes to the media inbox. Returns the entry dict."""
    _ensure_dirs()

    if isinstance(path_or_bytes, (str, os.PathLike)):
        src_path = Path(path_or_bytes).expanduser().resolve()
        if not src_path.is_file():
            raise FileNotFoundError(f"Not a file: {src_path}")
        if src_path.stat().st_size > MAX_VIDEO_SIZE:
            raise ValueError(f"File too large (max {MAX_FILE_SIZE} bytes)")
        data = src_path.read_bytes()
        if name is None:
            name = src_path.name
    else:
        data = path_or_bytes if isinstance(path_or_bytes, bytes) else bytes(path_or_bytes)
        if len(data) > MAX_VIDEO_SIZE:
            raise ValueError(f"Data too large (max {MAX_VIDEO_SIZE} bytes)")
        if name is None:
            name = "upload"

    name = _sanitize_name(name)
    mime = _guess_mime(name)
    try:
        mime = _sniff_mime(data, mime)
    except ValueError as e:
        raise ValueError(f"MIME mismatch: {e}")

    if mime not in ALLOWED_MIMES:
        raise ValueError(f"Disallowed MIME type: {mime}")
    if mime != "video/mp4" and len(data) > MAX_FILE_SIZE:
        raise ValueError(f"Data too large (max {MAX_FILE_SIZE} bytes)")

    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_EXTS:
        raise ValueError(f"Disallowed extension: {ext}")

    sha = _sha256(data)
    entry_id = _gen_id()
    ts = time.time()

    # Save file
    dest_path = os.path.join(INBOX_DIR, entry_id)
    with open(dest_path, "wb") as f:
        f.write(data)

    entry = {
        "id": entry_id,
        "ts": ts,
        "name": name,
        "title": title or name,
        "mime": mime,
        "bytes": len(data),
        "sha256": sha,
    }

    with _LOCK:
        entries = _read_index()
        entries.append(entry)
        entries = _prune_entries(entries)
        _write_index(entries)

    return entry


def list_media(after_ts: float = None) -> list:
    """List media entries, newest first. Optional filter: only entries with ts > after_ts."""
    entries = _read_index()
    if after_ts is not None:
        entries = [e for e in entries if e.get("ts", 0) > after_ts]
    return entries


def get_media(entry_id: str) -> dict | None:
    """Get a single media entry by ID."""
    entries = _read_index()
    for e in entries:
        if e["id"] == entry_id:
            return e
    return None


def delete_media(entry_id: str) -> bool:
    """Delete a media entry by ID. Returns True if deleted."""
    with _LOCK:
        entries = _read_index()
        new_entries = [e for e in entries if e["id"] != entry_id]
        if len(new_entries) == len(entries):
            return False
        # Delete file
        try:
            os.unlink(os.path.join(INBOX_DIR, entry_id))
        except OSError:
            pass
        _write_index(new_entries)
    return True


def clear_media() -> int:
    """Clear all media entries (inbox only). Returns count deleted."""
    with _LOCK:
        entries = _read_index()
        count = len(entries)
        for e in entries:
            try:
                os.unlink(os.path.join(INBOX_DIR, e["id"]))
            except OSError:
                pass
        _write_index([])
    return count


def _read_watched_cache() -> dict:
    try:
        with open(_WATCHED_CACHE_FILE, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _write_watched_cache(cache: dict):
    tmp = _WATCHED_CACHE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cache, f)
    os.replace(tmp, _WATCHED_CACHE_FILE)


def watch_workspace():
    """Scan $HOME/workspace for new image files (max depth 3, ignore node_modules/.git/dotdirs), add as inbox entries once."""
    _ensure_dirs()
    cache = _read_watched_cache()
    image_exts = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
    workspace = Path(WORKSPACE_DIR)
    if not workspace.exists():
        return 0

    added = 0
    for ext in image_exts:
        for file_path in workspace.rglob(f"*{ext}"):
            try:
                rel = file_path.relative_to(workspace)
            except ValueError:
                continue
            # Check depth
            if len(rel.parts) > 3:
                continue
            # Ignore dot dirs, node_modules, .git
            if any(p.startswith(".") for p in rel.parts):
                continue
            if "node_modules" in rel.parts:
                continue
            # Real path to detect symlinks
            try:
                real_path = file_path.resolve()
                if not str(real_path).startswith(str(workspace.resolve())):
                    continue  # symlink escape
            except OSError:
                continue
            # Cache key: realpath + mtime + size
            try:
                st = file_path.stat()
                key = f"{real_path}|{st.st_mtime_ns}|{st.st_size}"
            except OSError:
                continue
            if key in cache:
                continue
            try:
                add(file_path, name=file_path.name, title=f"workspace/{rel}")
                cache[key] = True
                added += 1
            except (ValueError, OSError):
                pass
    _write_watched_cache(cache)
    return added


def serve_file(path_param: str) -> tuple | None:
    """Serve a file by absolute path if inside $HOME/workspace or inbox. Returns (status, headers, bytes) or None if denied."""
    # Resolve allowed roots
    workspace_root = Path(WORKSPACE_DIR).resolve()
    inbox_root = Path(INBOX_DIR).resolve()

    # Parse path
    try:
        requested = Path(urllib.parse.unquote(path_param)).expanduser().resolve()
    except Exception:
        return None

    # Must be under workspace or inbox
    try:
        requested.relative_to(workspace_root)
        allowed_root = workspace_root
    except ValueError:
        try:
            requested.relative_to(inbox_root)
            allowed_root = inbox_root
        except ValueError:
            return None

    # No symlink escapes
    if not str(requested).startswith(str(allowed_root)):
        return None

    # Must be a file
    if not requested.is_file():
        return None

    # Check extension
    ext = requested.suffix.lower()
    if ext not in ALLOWED_EXTS:
        return None

    # Read file
    try:
        data = requested.read_bytes()
    except OSError:
        return None

    if len(data) > MAX_FILE_SIZE:
        return None

    mime = _guess_mime(requested.name)
    try:
        mime = _sniff_mime(data, mime)
    except ValueError:
        return None

    if mime not in ALLOWED_MIMES:
        return None

    headers = {
        "Content-Type": mime,
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    # CSP for html/svg/md
    if mime in ("text/html", "image/svg+xml", "text/markdown"):
        headers["Content-Security-Policy"] = (
            "sandbox allow-scripts; default-src 'none'; "
            "img-src 'self' data: blob:; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline' 'self'; font-src 'self' data:"
        )

    return (200, headers, data)


def handle(method: str, path: str, query: dict, body_reader) -> tuple:
    """HTTP handler for media API.
    Returns (status, headers, body_bytes).
    """
    _ensure_dirs()

    # Parse path
    u = urllib.parse.urlparse(path)
    path_only = u.path
    qs = urllib.parse.parse_qs(u.query)

    # GET /api/media
    if method == "GET" and path_only == "/api/media":
        after = None
        if "after" in qs:
            try:
                after = float(qs["after"][0])
            except ValueError:
                pass
        entries = list_media(after)
        body = json.dumps(entries, separators=(",", ":")).encode()
        return (200, {"Content-Type": "application/json", "Cache-Control": "no-store"}, body)

    # GET /api/media/<id>
    if method == "GET" and path_only.startswith("/api/media/"):
        entry_id = path_only[len("/api/media/"):]
        if not entry_id or "/" in entry_id:
            return (400, {"Content-Type": "application/json"}, b'{"error":"bad id"}')
        entry = get_media(entry_id)
        if not entry:
            return (404, {"Content-Type": "application/json"}, b'{"error":"not found"}')
        file_path = os.path.join(INBOX_DIR, entry_id)
        try:
            with open(file_path, "rb") as f:
                data = f.read()
        except OSError:
            return (404, {"Content-Type": "application/json"}, b'{"error":"file missing"}')

        headers = {
            "Content-Type": entry["mime"],
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        if entry["mime"] in ("text/html", "image/svg+xml", "text/markdown"):
            headers["Content-Security-Policy"] = (
                "sandbox allow-scripts; default-src 'none'; "
                "img-src 'self' data: blob:; style-src 'unsafe-inline'; "
                "script-src 'unsafe-inline' 'self'; font-src 'self' data:"
            )
        return (200, headers, data)

    # GET /api/media/file?path=
    if method == "GET" and path_only == "/api/media/file":
        if "path" not in qs:
            return (400, {"Content-Type": "application/json"}, b'{"error":"path required"}')
        result = serve_file(qs["path"][0])
        if result is None:
            return (403, {"Content-Type": "application/json"}, b'{"error":"access denied"}')
        return result

    # POST /api/media/delete {id}
    if method == "POST" and path_only == "/api/media/delete":
        body = body_reader()
        try:
            data = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return (400, {"Content-Type": "application/json"}, b'{"error":"invalid JSON"}')
        entry_id = data.get("id")
        if not entry_id:
            return (400, {"Content-Type": "application/json"}, b'{"error":"id required"}')
        if delete_media(entry_id):
            return (200, {"Content-Type": "application/json"}, b'{"ok":true}')
        return (404, {"Content-Type": "application/json"}, b'{"error":"not found"}')

    # POST /api/media/clear
    if method == "POST" and path_only == "/api/media/clear":
        count = clear_media()
        return (200, {"Content-Type": "application/json"}, json.dumps({"cleared": count}).encode())

    return (404, {"Content-Type": "application/json"}, b'{"error":"not found"}')


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: mgd_media.py <add|list|delete|clear|watch> [args...]")
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "add":
        if len(sys.argv) < 3:
            print("Usage: mgd_media.py add <file> [name] [title]")
            sys.exit(1)
        name = sys.argv[3] if len(sys.argv) > 3 else None
        title = sys.argv[4] if len(sys.argv) > 4 else None
        entry = add(sys.argv[2], name, title)
        print(json.dumps(entry))
    elif cmd == "list":
        entries = list_media()
        print(json.dumps(entries))
    elif cmd == "delete":
        if len(sys.argv) < 3:
            print("Usage: mgd_media.py delete <id>")
            sys.exit(1)
        ok = delete_media(sys.argv[2])
        print("deleted" if ok else "not found")
    elif cmd == "clear":
        count = clear_media()
        print(f"cleared {count}")
    elif cmd == "watch":
        added = watch_workspace()
        print(f"added {added}")
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
