import os, socket, struct, tempfile, threading, unittest, zlib
import mgd_shot as M


def feed(path, w, h, status):
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); srv.bind(path); srv.listen(1)
    def run():
        c, _ = srv.accept(); c.recv(9)
        c.sendall(M.HEADER.pack(b"RTF2", w, h, 1.0, status) + (bytes([10, 20, 30, 255]) * (w * h) if status == 0 else b""))
        c.close(); srv.close()
    threading.Thread(target=run, daemon=True).start()


class T(unittest.TestCase):
    def test_frame_to_png_rgb_order(self):
        p = tempfile.mktemp(suffix=".sock"); feed(p, 3, 2, 0)
        code, b = M.shot(p)
        self.assertEqual(code, 200)
        self.assertEqual(struct.unpack(">II", b[16:24]), (3, 2))
        i = b.index(b"IDAT"); n = struct.unpack(">I", b[i - 4:i])[0]
        raw = zlib.decompress(b[i + 4:i + 4 + n])
        self.assertEqual(raw[:4], bytes([0, 30, 20, 10]))      # filter byte, then R,G,B from B,G,R,A

    def test_privacy_state_blocks(self):
        p = tempfile.mktemp(suffix=".sock"); feed(p, 3, 2, 3)
        self.assertEqual(M.shot(p), (503, {"error": M.WHY[3]}))

    def test_no_feed(self):
        M.GRAB = "/nonexistent/grab.py"
        self.assertEqual(M.shot("/nonexistent/x.sock")[0], 503)

    def test_grab_fallback(self):
        ok = M.grab(["python3", "-c", "import sys;sys.stdout.buffer.write(b'2 1\\n'+bytes([10,20,30,255])*2)"])
        self.assertEqual(ok, ((2, 1, bytes([10, 20, 30, 255]) * 2), None))
        self.assertEqual(M.grab(["python3", "-c", "import sys;sys.exit(3)"]), (None, M.GRAB_WHY[3]))
        self.assertEqual(M.grab(["python3", "-c", "import sys;sys.stdout.buffer.write(b'2 1\\nxx')"])[1], "grab gave a short frame")
        self.assertEqual(M.grab(["/nonexistent/bin"])[1], "grab failed (FileNotFoundError)")


if __name__ == "__main__":
    unittest.main()
