import json, os, sys, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer

T = tempfile.mkdtemp()
os.environ.update(MGD_GERAETE_HOME_DIR=T, MGD_HOME=T + "/mgd")
sys.path.insert(0, str(Path(__file__).parent))
import mgd_geraete as G

ARECORD = "card 0: PCH [HDA Intel PCH], device 0: SN6140 Analog [SN6140 Analog]\ncard 2: Camera [Rapoo Camera], device 0: USB Audio [USB Audio]\n"


class T_(unittest.TestCase):
    def test_parse_arecord(self):
        m = G.parse_arecord(ARECORD)
        self.assertEqual([x["alsa"] for x in m], ["plughw:0,0", "plughw:2,0"])
        self.assertIn("Rapoo", m[1]["name"])

    def test_current_cameras_list(self):
        u = Path(T) / "u.service"
        u.write_text("[Service]\nEnvironment=SICHT_KAMERA_BYID=/a/x, /b/y\n")
        G.UNIT = u
        self.assertEqual(G.current_cameras(), ["/a/x", "/b/y"])

    def test_write_unit_backup_and_keeps_other_lines(self):
        u = Path(T) / "w.service"
        u.write_text("[Service]\nEnvironment=SICHT_KAMERA_BYID=/a\nExecStart=/x\n")
        G.UNIT = u
        G.MGD = Path(T) / "mgd"
        import subprocess
        real = subprocess.run
        subprocess.run = lambda *a, **k: None
        try:
            G.write_unit(["/a", "/b"])
        finally:
            subprocess.run = real
        self.assertIn("SICHT_KAMERA_BYID=/a,/b", u.read_text())
        self.assertIn("ExecStart=/x", u.read_text())
        self.assertTrue(list((G.MGD / "backups").glob("sichtd.service.*")))

    def test_mic_rejects_unknown_and_writes_known(self):
        G.MGD = Path(T) / "mgd2"
        G.MICFILE = G.MGD / "voice_mic"
        G.mics = lambda: ([{"alsa": "plughw:2,0"}], "")
        G.state = lambda: {"ok": 1}
        self.assertEqual(G.set_mic("plughw:9,9")[0], 404)
        self.assertEqual(G.set_mic("plughw:2,0")[0], 200)
        self.assertEqual(G.MICFILE.read_text().strip(), "plughw:2,0")
        G.set_mic("")
        self.assertFalse(G.MICFILE.exists())

    def test_http_needs_header_and_origin(self):
        G.state = lambda: {"ok": 1}
        s = ThreadingHTTPServer(("127.0.0.1", 0), G.Handler)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/state" % s.server_address[1]
        def get(h):
            try:
                return urllib.request.urlopen(urllib.request.Request(url, headers=h)).status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual(get({}), 403)
        self.assertEqual(get({"X-MGD": "1", "Origin": "http://evil.example"}), 403)
        self.assertEqual(get({"X-MGD": "1"}), 200)
        s.shutdown()


if __name__ == "__main__":
    unittest.main()
