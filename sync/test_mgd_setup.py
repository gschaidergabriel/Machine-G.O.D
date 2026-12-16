import json, os, tempfile, threading, unittest, urllib.error, urllib.request
from pathlib import Path

T = tempfile.mkdtemp(prefix="mgdsetup-")
os.environ.update(MGD_HOME=T + "/mgd", MGD_TG_TOKEN_FILE=T + "/tg.env", MGD_DESK_PORT="8875")
import mgd_setup as S  # noqa: E402


class T_(unittest.TestCase):
    def test_token_rejected_before_any_network(self):
        f = Path(T + "/tg.env")
        before = f.read_text() if f.exists() else None
        for bad in ("", "abc", "123:short", "x" * 50):
            self.assertIn("error", S.tg_token(bad))
        self.assertEqual(f.read_text() if f.exists() else None, before)       # nothing written for a bad token

    def test_state_reads_vault_and_pairing(self):
        self.assertFalse(S.tg_state()["token"])
        Path(T + "/tg.env").write_text("TELEGRAM_BOT_TOKEN=1:" + "a" * 35 + "\n")
        (Path(T) / "mgd/telegram").mkdir(parents=True)
        (Path(T) / "mgd/telegram/pair_code").write_text("beef\n")
        s = S.tg_state()
        self.assertTrue(s["token"] and s["code"] == "beef" and not s["paired"])
        self.assertNotIn("1:" + "a" * 35, json.dumps(s))                    # the token itself is never returned
        (Path(T) / "mgd/telegram/owner.json").write_text("{}")
        self.assertEqual(S.tg_state()["code"], "")

    def test_http_guards(self):
        srv = S.ThreadingHTTPServer(("127.0.0.1", 0), S.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_port

        def call(path, headers=None, data=None):
            r = urllib.request.Request(base + path, data=data, headers=headers or {})
            try:
                with urllib.request.urlopen(r, timeout=5) as x:
                    return x.status, x.read()
            except urllib.error.HTTPError as e:
                return e.code, b""
        self.assertEqual(call("/setup/wa/state")[0], 403)                   # no X-MGD header
        self.assertEqual(call("/setup/wa/state", {"X-MGD": "1"})[0], 200)
        self.assertEqual(call("/setup/tg/token", {"X-MGD": "1"}, b"{}")[0], 403)   # POST without an allowed Origin
        self.assertEqual(call("/setup/tg/token", {"X-MGD": "1", "Origin": "http://evil.example"}, b"{}")[0], 403)
        self.assertEqual(call("/setup/wa/qr.png")[0], 404)                  # no QR unless a link run is active
        srv.shutdown()


if __name__ == "__main__":
    unittest.main()


def test_open_mg_chrome_starts_the_separate_app_only_for_http_urls():
    import mgd_setup
    got = []
    assert mgd_setup.open_mg_chrome(None, runner=lambda c, **k: got.append(c))[0] == 200
    assert got[-1][0].endswith("/bin/mgd-chrome") and len(got[-1]) == 1
    assert mgd_setup.open_mg_chrome("https://example.org/x", runner=lambda c, **k: got.append(c))[0] == 200 and got[-1][1] == "https://example.org/x"
    n = len(got)
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "--user-data-dir=/tmp", "https://a b"):
        assert mgd_setup.open_mg_chrome(bad, runner=lambda c, **k: got.append(c))[0] == 400
    assert len(got) == n
