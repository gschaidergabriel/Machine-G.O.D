#!/usr/bin/env python3
"""Guest-local relay 127.0.0.1:8799 -> 10.0.2.100:8799 (the guestfwd to the omnipool). The omnipool only answers requests whose Host
header is local, so the harness talks to 127.0.0.1 and this relay carries the bytes. One fixed destination, nothing else."""
import socket, threading
DST = ("10.0.2.100", 8799)
def pump(a, b):
    try:
        while (d := a.recv(65536)):
            b.sendall(d)
    except OSError:
        pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def handle(c):
    try: u = socket.create_connection(DST, timeout=10)
    except OSError: return c.close()
    u.settimeout(None)
    threading.Thread(target=pump, args=(u, c), daemon=True).start()
    pump(c, u)
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", 8799)); srv.listen(32)
while True:
    threading.Thread(target=handle, args=(srv.accept()[0],), daemon=True).start()
