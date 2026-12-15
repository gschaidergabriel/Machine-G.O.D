"""Face vector listener. Receives 128-d SFace embeddings via abstract AF_UNIX datagram socket."""
import os, socket, struct, threading, time
from . import common, persons, passive

SOCKET_NAME = "\0" + os.environ.get("RETINA_SELF_FACE_SOCK", "retina-self-face")
EXPECTED_BYTES = 512  # 128 * 4 bytes (float32)
RECV_TIMEOUT = 1.0

def listener(stop_event):
    """Bind abstract AF_UNIX SOCK_DGRAM socket and process face vectors.
    A datagram of exactly 512 bytes is treated as float32[128]; everything else is ignored.
    Skips when common.active()[0] is False. Calls persons.assign_face inside try/except (never crashes)."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        sock.bind(SOCKET_NAME)
        sock.settimeout(RECV_TIMEOUT)
        while not stop_event.is_set():
            try:
                data = sock.recv(1024)
            except socket.timeout:
                continue
            except OSError:
                break

            if len(data) != EXPECTED_BYTES:
                continue

            ok, _ = common.active()
            if not ok:
                continue

            try:
                vec = struct.unpack("f" * 128, data)
                pid, name, score, action = persons.assign_face(vec, source="camera", backend="sface-2021dec")
                if name == common.OWNER and action == "matched":
                    passive.note_owner_face(time.time())
            except Exception:
                pass
    finally:
        try:
            sock.close()
        except Exception:
            pass


if __name__ == "__main__":
    import signal
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    listener(stop)