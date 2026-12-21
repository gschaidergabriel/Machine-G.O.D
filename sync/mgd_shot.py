"""One screen frame as PNG for the Desk's Ctrl+Z screenshot (host side, stdlib).
Source: the Retina feed socket (portal + PipeWire stream held in RAM). No portal dialog, no temp file.
The feed's privacy states win: while it is paused or a sensitive window is on screen there is no frame.
"""
import os, socket, struct, zlib
from pathlib import Path

SOCK = os.environ.get("RETINA_FEED_SOCK") or str(Path(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())) / "retina-feed.sock")
HEADER = struct.Struct("<4sIIdB3x")  # magic, width, height, ts, status (same as ~/vision/retina_feed.py)
WHY = {1: "no screen frame yet", 2: "screen capture is paused", 3: "a sensitive window is on screen, capture blocked", 4: "no new frame"}


def _recv(s, n):
    buf = bytearray()
    while len(buf) < n:
        part = s.recv(min(n - len(buf), 1 << 20))
        if not part:
            raise OSError("feed closed")
        buf.extend(part)
    return bytes(buf)


def frame(path=SOCK, timeout=6):
    """-> ((w, h, bgra), None) or (None, reason)"""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall(b"F" + struct.pack("<d", 0.0))
        magic, w, h, _ts, st = HEADER.unpack(_recv(s, HEADER.size))
        if magic != b"RTF2":
            return None, "unknown feed protocol"
        if st:
            return None, WHY.get(st, "feed status %d" % st)
        return (w, h, _recv(s, w * h * 4)), None


def png(w, h, bgra):
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    row = w * 3
    raw = b"".join(b"\0" + rgb[y * row:(y + 1) * row] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b"")


def shot(path=SOCK):
    """-> (http code, png bytes | {"error": ...})"""
    try:
        f, why = frame(path)
    except OSError as e:
        return 503, {"error": "Retina feed not reachable (%s)" % e.__class__.__name__}
    if not f:
        return 503, {"error": why}
    return 200, png(*f)
