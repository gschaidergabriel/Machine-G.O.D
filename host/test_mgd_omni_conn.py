#!/usr/bin/env python3
"""Acceptance: bin/mgd-omni-conn A+B tries port A, then B (guest model traffic goes to the claudecode relay, and straight to the
omnipool when the relay is down). A single port keeps working as before. Written before the code; never edited to pass."""
import json, os, socket, subprocess, sys, threading, traceback

CONN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin", "mgd-omni-conn")


def echo_server(tag):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(4)

    def run():
        while True:
            c, _ = s.accept(); c.sendall(tag + c.recv(100)); c.close()
    threading.Thread(target=run, daemon=True).start()
    return s.getsockname()[1]


def dead_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def run(arg):
    # stdin stays open like qemu's guestfwd pipe; mgd-omni-conn ends when the host side closes
    p = subprocess.Popen([sys.executable, CONN, arg], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    p.stdin.write(b"hi"); p.stdin.flush()
    out = p.stdout.read()
    p.stdin.close(); p.wait(timeout=20)
    return out


def test_single_port_unchanged():
    assert run(str(echo_server(b"A:"))) == b"A:hi"


def test_first_port_wins_when_up():
    assert run("%d+%d" % (echo_server(b"R:"), echo_server(b"O:"))) == b"R:hi"


def test_falls_back_when_first_is_down():
    assert run("%d+%d" % (dead_port(), echo_server(b"O:"))) == b"O:hi"


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("OMNI_CONN_OK" if rc == 0 else "OMNI_CONN_FAIL"); sys.exit(rc)
