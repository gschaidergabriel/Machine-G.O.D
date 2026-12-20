#!/usr/bin/env python3
"""Host devices bridge for the Desk page "Geräte / Devices" (loopback only, stdlib).

Lets the owner set up, with clicks in the Desk, what this computer's own Retina and live voice use:
  - approve / block every device in the Retina approval register (cameras, screens, sensors), plus the emergency stop
  - choose which cameras the Retina reads (comma-separated list in SICHT_KAMERA_BYID of the sichtd user unit, backup first, restarts sichtd)
  - choose which microphone the server-side live-voice mic uses (file $MGD_HOME/voice_mic, read by voice/servermic.py)
Text only: no image ever passes through here. Every change needs the X-MGD header from an allowed Desk origin and is logged
to $MGD_HOME/geraete/actions.jsonl. Never: sudo, deleting anything.

  python3 sync/mgd_geraete.py serve [PORT]    default 8884, 127.0.0.1 only
  python3 sync/mgd_geraete.py state           measured state as JSON
"""
import importlib.util, json, os, re, shutil, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

H = Path(os.environ.get("MGD_GERAETE_HOME_DIR", "~")).expanduser()
MGD = Path(os.environ.get("MGD_HOME", str(H / "mgd"))).expanduser()
VISION = Path(os.environ.get("MGD_GERAETE_VISION", str(H / "vision"))).expanduser()
UNIT = Path(os.environ.get("MGD_GERAETE_UNIT", str(H / ".config/systemd/user/sichtd.service"))).expanduser()
LOG = MGD / "geraete" / "actions.jsonl"
MICFILE = MGD / "voice_mic"
BYID = Path(os.environ.get("MGD_GERAETE_BYID", "/dev/v4l/by-id"))
PORT = int(os.environ.get("MGD_GERAETE_PORT", "8884"))
ORIGINS = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost")
           for p in (os.environ.get("MGD_GUI_PORT", "8861"), os.environ.get("MGD_DESK_PORT", "8874"), "8874", "8875", "8867")}
ENVKEY = "SICHT_KAMERA_BYID"
SAFE_ID = re.compile(r"^[a-z0-9_:.\-]{1,120}$")


def freigabe():
    sp = importlib.util.spec_from_file_location("mgd_freigabe", str(VISION / "freigabe.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def log(**kw):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps(dict(ts=time.time(), **kw)) + "\n")
    except OSError:
        pass


def byid_for(nodes):
    """/dev/v4l/by-id/...-video-index0 whose target is one of the camera's nodes ('' if none)."""
    try:
        for p in sorted(BYID.iterdir()):
            if p.name.endswith("video-index0") and str(p.resolve()) in set(nodes or []):
                return str(p)
    except OSError:
        pass
    return ""


def current_cameras():
    """The camera paths the sichtd unit reads now (comma-separated list in the unit)."""
    try:
        m = re.search(r"^Environment=%s=(.*)$" % ENVKEY, UNIT.read_text(), re.M)
        return [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []
    except OSError:
        return []


def parse_arecord(txt):
    """[{card, dev, name, alsa}] from `arecord -l`."""
    out = []
    for m in re.finditer(r"^card (\d+): (\S+) \[([^\]]*)\], device (\d+): ([^\[]*)\[([^\]]*)\]", txt or "", re.M):
        out.append({"card": int(m.group(1)), "dev": int(m.group(4)), "name": "%s: %s" % (m.group(3).strip(), m.group(6).strip()), "alsa": "plughw:%s,%s" % (m.group(1), m.group(4))})
    return out


def mics():
    try:
        t = subprocess.run(["arecord", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        t = ""
    cur = MICFILE.read_text().strip() if MICFILE.exists() else ""
    return [dict(m, selected=(m["alsa"] == cur)) for m in parse_arecord(t)], cur


def state():
    fr = freigabe()
    doc = fr.lade(0.0) or {}
    cur = current_cameras()
    devs = []
    for d in fr.geraete():
        b = byid_for(d.get("nodes")) if d.get("kind") == "camera" else ""
        devs.append({"id": d["id"], "kind": d.get("kind"), "label": d.get("label"), "present": bool(d.get("present", True)), "note": d.get("note", ""),
                     "approved": bool(fr.erlaubt(d["id"])), "byid": b, "selected": bool(b and b in cur)})
    ml, mcur = mics()
    return {"devices": devs, "all_off": bool(doc.get("all_off")), "mics": ml, "mic_selected": mcur, "camera_selected": cur, "ts": time.time()}


def set_approved(gid, on):
    fr = freigabe()
    if gid not in {d["id"] for d in fr.geraete()}:
        return 404, {"error": "unknown device"}
    fr.setze(gid, bool(on), "desk-klick")
    log(act="approve", id=gid, on=bool(on))
    return 200, state()


def write_unit(paths):
    txt = UNIT.read_text()
    line = "Environment=%s=%s" % (ENVKEY, ",".join(paths))
    new = re.sub(r"^Environment=%s=.*$" % ENVKEY, line, txt, flags=re.M) if re.search(r"^Environment=%s=" % ENVKEY, txt, re.M) \
        else txt.replace("[Service]\n", "[Service]\n" + line + "\n", 1)
    if new == txt:
        return
    bak = MGD / "backups" / ("sichtd.service." + time.strftime("%Y%m%d-%H%M%S") + ".bak")
    bak.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(UNIT, bak)
    UNIT.write_text(new)
    for cmd in (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "restart", "sichtd.service"]):
        subprocess.run(cmd, capture_output=True, timeout=30)


def set_camera(gid, on):
    """Add (on) or remove (off) one approved camera from the list the Retina reads; the last camera is never removed."""
    fr = freigabe()
    dev = next((d for d in fr.geraete() if d["id"] == gid and d.get("kind") == "camera"), None)
    if not dev:
        return 404, {"error": "unknown camera"}
    b = byid_for(dev.get("nodes"))
    if not b:
        return 409, {"error": "no stable device path (unplugged?)"}
    cur = current_cameras()
    if on:
        if not fr.erlaubt(gid):
            return 409, {"error": "approve this camera first"}
        new = cur + [b] if b not in cur else cur
    else:
        new = [x for x in cur if x != b]
        if not new:
            return 409, {"error": "keep at least one camera"}
    write_unit(new)
    log(act="camera", id=gid, on=bool(on), cameras=new)
    return 200, state()


def set_mic(alsa):
    ml, _ = mics()
    if alsa and alsa not in {m["alsa"] for m in ml}:
        return 404, {"error": "unknown microphone"}
    if alsa:
        MICFILE.parent.mkdir(parents=True, exist_ok=True)
        MICFILE.write_text(alsa + "\n")
    elif MICFILE.exists():
        MICFILE.unlink()   # back to the system default
    log(act="mic", alsa=alsa)
    return 200, state()


def set_notaus(on):
    fr = freigabe()
    (fr.notaus if on else fr.notaus_aufheben)("desk-klick")
    log(act="notaus", on=bool(on))
    return 200, state()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _cors(self):
        o = self.headers.get("Origin")
        if o in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Vary", "Origin")

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _ok(self):
        o = self.headers.get("Origin")
        return self.headers.get("X-MGD") == "1" and (o is None or o in ORIGINS)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        if self.path.split("?")[0] != "/state":
            return self._send(404, {"error": "not found"})
        try:
            self._send(200, state())
        except Exception as e:
            self._send(500, {"error": type(e).__name__ + ": " + str(e)[:120]})

    def do_POST(self):
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
        except ValueError:
            body = {}
        p, gid = self.path.split("?")[0], str(body.get("id", ""))
        try:
            if p == "/approve" and SAFE_ID.match(gid):
                return self._send(*set_approved(gid, body.get("on")))
            if p == "/camera" and SAFE_ID.match(gid):
                return self._send(*set_camera(gid, body.get("on")))
            if p == "/mic":
                a = str(body.get("alsa", ""))
                return self._send(*set_mic(a if re.match(r"^plughw:\d+,\d+$", a) else ""))
            if p == "/notaus":
                return self._send(*set_notaus(body.get("on")))
        except Exception as e:
            return self._send(500, {"error": type(e).__name__ + ": " + str(e)[:120]})
        self._send(404, {"error": "not found"})


def serve(port=PORT):
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "state":
        print(json.dumps(state(), indent=1))
    else:
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else PORT)
