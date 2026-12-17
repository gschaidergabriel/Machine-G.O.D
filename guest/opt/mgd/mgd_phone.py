#!/usr/bin/env python3
"""Smartphone bridge helper for Machine God (Android via adb, runs on the HOST: the VM has no USB).
Spec: docs/PHONE_BRIDGE_SPEC.md. Tests: test_mgd_phone.py. Default: nothing is allowed; low-risk capabilities need the user's consent once, high-risk ones also need
approval for every single call. Commands are a fixed whitelist (argv lists, no host shell); the only phone-shell string is built with shlex.quote."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

CAP_OUT = 8192
SERIAL = re.compile(r"^[A-Za-z0-9._:-]{3,64}$")
NUMBER = re.compile(r"^\+?[0-9]{3,20}$")

KAPAZITAETEN = {
    "info": {"risiko": "niedrig", "text": "Read the phone model and Android version."},
    "battery": {"risiko": "niedrig", "text": "Read the battery level and charging state."},
    "apps": {"risiko": "niedrig", "text": "List the apps you installed yourself."},
    "open_url": {"risiko": "niedrig", "text": "Open a web link (http/https) on the phone."},
    "tap": {"risiko": "hoch", "text": "Tap the screen. You approve every single tap."},
    "text": {"risiko": "hoch", "text": "Type text into the focused field. You approve every time."},
    "send_message": {"risiko": "hoch", "text": "Open a pre-filled text message. You approve every time."},
    "call": {"risiko": "hoch", "text": "Open the dialer with a number. You approve every time."},
    "screen": {"risiko": "hoch", "text": "Read the screen contents. Not implemented in this version."},
}

FRAGEN = [
    {"id": "zweck", "text": "What should Machine God do with your phone?", "optionen": [
        {"id": "battery", "text": "Read phone info and battery level"},
        {"id": "link", "text": "Open links and apps from Machine God on the phone"},
        {"id": "notification", "text": "A daily digest of what the phone reports (notification summary)"},
        {"id": "tap", "text": "Automate taps and typing (asks you every single time)"},
        {"id": "photo", "text": "Photos and screen contents (off by default)"}]},
    {"id": "verbindung", "text": "How will you connect the phone?", "optionen": [{"id": "usb", "text": "USB cable"}, {"id": "wifi", "text": "Wi-Fi (Wireless debugging)"}]},
]

INSTALL = {"debian": "sudo apt install adb", "fedora": "sudo dnf install android-tools", "arch": "sudo pacman -S android-tools",
           "suse": "sudo zypper install android-tools"}


def _state(state):
    d = state or os.environ.get("MGD_PHONE_STATE") or os.path.expanduser("~/mgd/phone")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def _write(path, obj):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f)
    os.chmod(path, 0o600)


def _read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _run(argv):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def status(run=None, which=None):
    run = run or _run
    which = which or shutil.which
    if not which("adb"):
        return {"adb": False, "geraete": [], "schritt": "adb_fehlt"}
    rc, out = run(["adb", "devices", "-l"])
    devs = []
    for line in (out or "").splitlines()[1:]:
        p = line.split()
        if len(p) >= 2 and p[1] in ("device", "unauthorized", "offline"):
            m = re.search(r"model:(\S+)", line)
            devs.append({"serial": p[0], "zustand": p[1], "modell": m.group(1).replace("_", " ") if m else ""})
    states = {d["zustand"] for d in devs}
    schritt = "verbunden" if "device" in states else "nicht_autorisiert" if "unauthorized" in states else "offline" if "offline" in states else "kein_geraet"
    return {"adb": True, "geraete": devs, "schritt": schritt}


def anleitung(schritt, distro="debian", modus="usb"):
    if schritt == "adb_fehlt":
        cmd = INSTALL.get(distro)
        return ["The Android tool adb is not installed on this computer.",
                "Install it with: " + cmd if cmd else "Install the package that provides adb (Android platform tools) with your package manager.",
                "I never run sudo for you: please run that command yourself, then press Check again."]
    if schritt == "nicht_autorisiert":
        return ["The phone is connected but has not allowed this computer yet.",
                "Look at the phone screen: a dialog \"Allow USB debugging?\" is waiting.",
                "Tick \"Always allow from this computer\" and tap Allow, then press Check again."]
    if schritt == "offline":
        return ["The phone shows up but is offline.", "Unplug the cable, plug it in again (or toggle USB debugging off and on), then press Check again."]
    if schritt == "verbunden":
        return ["The phone is connected and allowed. Choose what Machine God may do with it below."]
    steps = ["On the phone open Settings > About phone and tap \"Build number\" 7 times until it says you are a developer.",
             "Open Settings > System > Developer options and switch on \"USB debugging\"."]
    if modus == "wifi":
        steps += ["Phone and computer must be on the same Wi-Fi.",
                  "In Developer options switch on \"Wireless debugging\", then tap \"Pair device with pairing code\".",
                  "On the computer run: adb pair HOST:PORT (use the pairing address and enter the pairing code shown on the phone).",
                  "Then run: adb connect HOST:PORT (use the address shown on the main Wireless debugging screen)."]
    else:
        steps += ["Connect the phone with a USB cable. If the phone asks, choose \"File transfer\" as the USB mode."]
    return steps + ["Press Check again."]


def fragen():
    return json.loads(json.dumps(FRAGEN))


def usecase_speichern(antworten, state=None):
    _write(os.path.join(_state(state), "usecase.json"), antworten if isinstance(antworten, dict) else {})


def usecase_laden(state=None):
    return _read(os.path.join(_state(state), "usecase.json"))


def zustimmen(cap, ja, state=None):
    if cap not in KAPAZITAETEN:
        return False
    p = os.path.join(_state(state), "zustimmung.json")
    d = _read(p)
    d[cap] = bool(ja)
    _write(p, d)
    return True


def zugestimmt(cap, state=None):
    return _read(os.path.join(_state(state), "zustimmung.json")).get(cap) is True


def _argv(cap, a, serial):
    sh = lambda s: ["adb", "-s", serial, "shell", s]  # noqa: E731
    if cap == "info":
        return sh("getprop ro.product.model")
    if cap == "battery":
        return sh("dumpsys battery")
    if cap == "apps":
        return sh("pm list packages -3")
    if cap == "open_url":
        u = str(a.get("url", ""))
        pu = urlparse(u)
        if pu.scheme not in ("http", "https") or not pu.netloc or re.search(r"[\x00-\x1f]", u):
            return None
        return sh("am start -a android.intent.action.VIEW -d " + shlex.quote(u))
    if cap == "tap":
        try:
            x, y = int(a["x"]), int(a["y"])
        except (KeyError, TypeError, ValueError):
            return None
        return sh("input tap %d %d" % (x, y)) if 0 <= x <= 10000 and 0 <= y <= 10000 else None
    if cap == "text":
        t = str(a.get("text", ""))
        return sh("input text " + shlex.quote(t.replace(" ", "%s"))) if t and len(t) <= 500 and not re.search(r"[\x00-\x1f]", t) else None
    if cap == "send_message":
        n = str(a.get("number", ""))
        return sh("am start -a android.intent.action.SENDTO -d sms:%s --es sms_body %s" % (n, shlex.quote(str(a.get("body", ""))[:500]))) if NUMBER.match(n) else None
    if cap == "call":
        n = str(a.get("number", ""))
        return sh("am start -a android.intent.action.DIAL -d tel:" + n) if NUMBER.match(n) else None
    return None


def aktion(cap, args, genehmigt=False, run=None, state=None, serial=None):
    def no(why):
        return {"ok": False, "grund": why, "ausgabe": ""}
    if cap not in KAPAZITAETEN:
        return no("unknown capability")
    if not zugestimmt(cap, state):
        return no("Zustimmung fehlt: you have not allowed '%s' yet" % cap)
    if KAPAZITAETEN[cap]["risiko"] == "hoch" and not genehmigt:
        return no("Genehmigung fehlt: '%s' needs your approval for this single call" % cap)
    if cap == "screen":
        return no("not implemented: the screen is never stored or posted in this version")
    run = run or _run
    if serial is None:
        devs = [d for d in status(run=run)["geraete"] if d["zustand"] == "device"]
        serial = devs[0]["serial"] if devs else ""
    if not SERIAL.match(serial or ""):
        return no("no valid device serial")
    argv = _argv(cap, args if isinstance(args, dict) else {}, serial)
    if argv is None:
        return no("invalid arguments for '%s'" % cap)
    rc, out = run(argv)
    return {"ok": rc == 0, "grund": "" if rc == 0 else "adb failed (rc %s)" % rc, "ausgabe": (out or "")[:CAP_OUT]}


def serve(port, gui_port, state=None, run=None):
    allowed = {"http://127.0.0.1:%d" % gui_port, "http://localhost:%d" % gui_port}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj, origin=None):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(b)

        def _origin(self):
            o = self.headers.get("Origin")
            return o, (o is None or o in allowed)

        def do_OPTIONS(self):
            o, ok = self._origin()
            if not ok or o is None:
                return self._send(403, {"error": "forbidden"})
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Access-Control-Allow-Headers", "X-MGD, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.end_headers()

        def do_GET(self):
            o, ok = self._origin()
            if not ok:
                return self._send(403, {"error": "forbidden"})
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == "/health":
                return self._send(200, {"ok": True}, o)
            if u.path == "/status":
                return self._send(200, status(run=run), o)
            if u.path == "/anleitung":
                return self._send(200, {"zeilen": anleitung(q.get("schritt", "kein_geraet"), q.get("distro", "debian"), q.get("modus", "usb"))}, o)
            if u.path == "/fragen":
                return self._send(200, fragen(), o)
            if u.path == "/kapazitaeten":
                return self._send(200, {k: dict(v, erlaubt=zugestimmt(k, state)) for k, v in KAPAZITAETEN.items()}, o)
            self._send(404, {"error": "not found"}, o)

        def do_POST(self):
            o, ok = self._origin()
            if not ok or o is None or self.headers.get("X-MGD") != "1":
                return self._send(403, {"error": "forbidden"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad json"}, o)
            p = urlparse(self.path).path
            if p == "/zustimmung":
                good = zustimmen(body.get("cap"), body.get("ja") is True, state)
                return self._send(200 if good else 400, {"ok": good}, o)
            if p == "/aktion":
                return self._send(200, aktion(body.get("cap"), body.get("args") or {}, body.get("genehmigt") is True, run, state, body.get("serial")), o)
            if p == "/usecase":
                usecase_speichern(body.get("antworten") or {}, state)
                return self._send(200, {"ok": True}, o)
            self._send(404, {"error": "not found"}, o)

    return ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    prt = int(sys.argv[1]) if len(sys.argv) > 1 else 8864
    gui = int(sys.argv[2]) if len(sys.argv) > 2 else 8861
    serve(prt, gui).serve_forever()
