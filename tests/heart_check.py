#!/usr/bin/env python3
"""mgd-heart: supervise a real mgd-desk, write beats, restart a killed desk server, adopt a running one. Prints HEART_CHECK_PASS."""
import json, os, signal, socket, subprocess, sys, tempfile, threading, time, http.client
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = os.path.join(ROOT, "rust", "target", "release")
DESK, HEART = os.path.join(REL, "mgd-desk"), os.path.join(REL, "mgd-heart")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Gui(BaseHTTPRequestHandler):
    def do_GET(self):
        b = b"ok"; self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


def beat(state):
    try: return json.load(open(os.path.join(state, "beat.json")))
    except Exception: return None


def wait(fn, secs):
    t = time.time() + secs
    while time.time() < t:
        v = fn()
        if v: return v
        time.sleep(0.2)
    return None


def pid_alive(pid):
    try: os.kill(pid, 0); return True
    except OSError: return False


def main():
    gui, desk = free_port(), free_port()
    g = HTTPServer(("127.0.0.1", gui), Gui); threading.Thread(target=g.serve_forever, daemon=True).start()
    state = tempfile.mkdtemp(); pages = tempfile.mkdtemp(); gates = tempfile.mkdtemp()
    open(os.path.join(pages, "index.html"), "w").write("x")
    open(os.path.join(gates, "GATES.md"), "w").write("- [x] G1: a\n- [ ] G2: b\n- [ ] G3: c\n")
    heart = subprocess.Popen([HEART, "run", "--state", state, "--desk-port", str(desk), "--gui-port", str(gui), "--desk-bin", DESK, "--page-dir", pages, "--gates", gates, "--interval-ms", "400"], stderr=subprocess.DEVNULL)
    fails = []; orphans = []
    def check(name, ok):
        print(("ok   " if ok else "FAIL ") + name)
        if not ok: fails.append(name)
    try:
        b = wait(lambda: (lambda x: x if x and x["desk"]["ok"] and x["gui"]["ok"] else None)(beat(state)), 12)
        check("first beat: desk and gui up", bool(b))
        check("heart started the desk server (pid known, restarts==1)", bool(b) and b["desk"]["pid"] > 0 and b["desk"]["restarts"] == 1)
        check("gates counted from GATES.md (1 met, 2 unmet)", bool(b) and b["gates"]["met"] == 1 and b["gates"]["unmet"] == 2)
        s1 = b["seq"] if b else 0; time.sleep(1.3); b2 = beat(state)
        check("beats advance", bool(b2) and b2["seq"] > s1 and abs(time.time() - b2["ts"]) < 3)
        out = subprocess.run([HEART, "check", "--state", state, "--max-age", "5", "--need-gui"], capture_output=True, text=True)
        check("check exits 0 with HEART_OK", out.returncode == 0 and "HEART_OK" in out.stdout and "unmet=2" in out.stdout)
        out = subprocess.run([HEART, "gates", "--gates", gates], capture_output=True, text=True)
        check("gates exits 1 while gates are unmet", out.returncode == 1 and "unmet=2" in out.stdout)
        open(os.path.join(gates, "GATES.md"), "w").write("- [x] G1: a\n- [x] G2: b\n")
        out = subprocess.run([HEART, "gates", "--gates", gates], capture_output=True, text=True)
        check("gates exits 0 when all met", out.returncode == 0)
        old = b2["desk"]["pid"]; os.kill(old, signal.SIGKILL)
        nb = wait(lambda: (lambda x: x if x and x["desk"]["ok"] and x["desk"]["pid"] not in (0, old) else None)(beat(state)), 15)
        check("killed desk server is restarted with a new pid", bool(nb) and nb["desk"]["restarts"] >= 2)
        c = http.client.HTTPConnection("127.0.0.1", desk, timeout=3); c.request("GET", "/healthz", headers={"Host": "127.0.0.1:%d" % desk})
        check("restarted server answers", c.getresponse().status == 200); c.close()
        # kill the heart: the desk server must keep running, a new heart adopts it without spawning
        kid = nb["desk"]["pid"]; heart.kill(); heart.wait(); time.sleep(0.5)
        check("desk server survives a dead heart", pid_alive(kid))
        heart = subprocess.Popen([HEART, "run", "--state", state, "--desk-port", str(desk), "--gui-port", str(gui), "--desk-bin", DESK, "--page-dir", pages, "--gates", gates, "--interval-ms", "400"], stderr=subprocess.DEVNULL)
        ab = wait(lambda: (lambda x: x if x and x["desk"]["ok"] and x["pid"] == heart.pid else None)(beat(state)), 10)
        check("new heart adopts the running desk server (no spawn)", bool(ab) and ab["desk"]["adopted"] and ab["desk"]["restarts"] == 0)
        orphans.append(kid)
        # stale beat is detected
        heart.kill(); heart.wait(); time.sleep(3.2)
        out = subprocess.run([HEART, "check", "--state", state, "--max-age", "2"], capture_output=True, text=True)
        check("stale beat fails check", out.returncode == 1 and "HEART_FAIL" in out.stdout)
    finally:
        heart.kill()
        for p in orphans + [(beat(state) or {}).get("desk", {}).get("pid", 0)]:
            if p:
                try: os.kill(p, signal.SIGKILL)
                except OSError: pass
        g.shutdown()
    if fails:
        print("HEART_CHECK_FAIL", fails); sys.exit(1)
    print("HEART_CHECK_PASS")


if __name__ == "__main__":
    main()
