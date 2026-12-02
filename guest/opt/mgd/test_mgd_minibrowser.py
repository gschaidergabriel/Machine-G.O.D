"""Abnahme fuer mgd_minibrowser.py (stdlib unittest). Lokaler HTTP-Server nur mit allow_private=True."""
import http.server, json, os, tempfile, threading, time, unittest
import mgd_minibrowser as mb

HTML = (b"<html><head><title>Hallo Welt</title><style>p{x:y}</style><script>alert(1)</script></head><body>"
        b"<h1>Kopf</h1><p>Erster Absatz mit <a href='/zwei'>Link zwei</a>.</p>"
        b"<a href='javascript:alert(1)'>boese</a><a href='http://a.example/x#f'>extern</a><p>Zweiter</p></body></html>")
HITS = {"n": 0}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        HITS["n"] += 1
        p = self.path
        if p == "/r1":
            self.send_response(302); self.send_header("Location", "/ok"); self.end_headers(); return
        if p == "/loop":
            self.send_response(302); self.send_header("Location", "/loop"); self.end_headers(); return
        if p == "/img":
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.end_headers(); self.wfile.write(b"\x89PNG"); return
        if p == "/slow":
            time.sleep(3)
        body = HTML if p in ("/ok", "/slow") else (b"<html><body>" + b"x" * 5_000_000 + b"</body></html>" if p == "/big" else b"<p>zwei</p>")
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_extract(self):
        title, blocks, links = mb.extract(HTML.decode(), "http://h.example/dir/")
        self.assertEqual(title, "Hallo Welt")
        txt = "\n".join(blocks)
        self.assertIn("Kopf", txt); self.assertIn("Zweiter", txt)
        self.assertNotIn("alert", txt); self.assertNotIn("p{x:y}", txt)
        hrefs = [l["href"] for l in links]
        self.assertIn("http://h.example/zwei", hrefs); self.assertIn("http://a.example/x", hrefs)
        self.assertFalse([h for h in hrefs if h.startswith("javascript")])
        self.assertEqual(mb.extract("", "http://x/")[0], ""); self.assertEqual(mb.extract("<<<>>", "http://x/")[1], [])

    def test_check_url(self):
        for bad in ("file:///etc/passwd", "ftp://x.example/", "javascript:alert(1)", "http://u:p@example.com/", "https://example.com:22/",
                    "http://localhost/", "http://127.0.0.1/", "http://10.0.0.1/", "http://169.254.169.254/", "http://[::1]/", "http://192.168.1.1/", "", "x" * 3000):
            self.assertTrue(mb.check_url(bad, False), bad)
        self.assertIsNone(mb.check_url("https://93.184.216.34/a", False))
        self.assertIsNone(mb.check_url(self.base + "/ok", True))

    def test_fetch_ok_and_redirect(self):
        r = mb.fetch_page(self.base + "/r1", allow_private=True)
        self.assertTrue(r["ok"], r); self.assertEqual(r["title"], "Hallo Welt"); self.assertTrue(r["final_url"].endswith("/ok"))
        self.assertTrue(any(l["href"].endswith("/zwei") for l in r["links"])); self.assertIn("ms", r)

    def test_fetch_limits(self):
        r = mb.fetch_page(self.base + "/big", allow_private=True, max_bytes=1000)
        self.assertTrue(r["ok"]); self.assertTrue(r["truncated"]); self.assertLessEqual(r["bytes"], 1000)
        self.assertFalse(mb.fetch_page(self.base + "/loop", allow_private=True)["ok"])
        self.assertFalse(mb.fetch_page(self.base + "/img", allow_private=True)["ok"])
        t0 = time.time(); r = mb.fetch_page(self.base + "/slow", allow_private=True, timeout=0.5)
        self.assertFalse(r["ok"]); self.assertLess(time.time() - t0, 2.5)
        self.assertFalse(mb.fetch_page(self.base + "/ok", allow_private=False)["ok"])
        self.assertFalse(mb.fetch_page("nonsense")["ok"])

    def test_cache_and_history(self):
        d = tempfile.mkdtemp(); now = [1000.0]
        b = mb.MiniBrowser(d, now=lambda: now[0], allow_private=True)
        HITS["n"] = 0
        b.open(self.base + "/ok"); b.open(self.base + "/ok")
        self.assertEqual(HITS["n"], 1)
        now[0] += mb.CACHE_TTL + 1; b.open(self.base + "/ok")
        self.assertEqual(HITS["n"], 2)
        self.assertEqual(len(b.history()), 3)
        self.assertEqual(len(mb.MiniBrowser(d, allow_private=True).history()), 3)

    def test_parsers(self):
        ddg = ("<a rel='nofollow' href='//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2Fp%3Fx%3D1&rut=zz' class='result-link'>Titel A</a>"
               "<td class='result-snippet'>Schnipsel <b>A</b></td>"
               "<a rel='nofollow' href='https://b.example/' class='result-link'>Titel B</a><td class='result-snippet'>S B</td>")
        r = mb.parse_ddg(ddg)
        self.assertEqual(r[0]["url"], "https://a.example/p?x=1"); self.assertEqual(r[0]["title"], "Titel A"); self.assertEqual(r[0]["snippet"], "Schnipsel A")
        self.assertEqual(r[1]["url"], "https://b.example/")
        w = mb.parse_wiki(json.dumps({"query": {"search": [{"title": "Tor (Netz)", "snippet": "ein <span>Netz</span>"}]}}), "de")
        self.assertEqual(w[0]["url"], "https://de.wikipedia.org/wiki/Tor_%28Netz%29"); self.assertEqual(w[0]["snippet"], "ein Netz")
        self.assertEqual(mb.parse_ddg("kaputt"), []); self.assertEqual(mb.parse_wiki("{", "en"), [])

    def test_handle(self):
        d = tempfile.mkdtemp(); b = mb.MiniBrowser(d, allow_private=True)
        self.assertEqual(mb.handle(b, "POST", "/api/mb/open", None)[0], 400)
        self.assertEqual(mb.handle(b, "POST", "/api/mb/open", {"url": 5})[0], 400)
        c, j = mb.handle(b, "POST", "/api/mb/open", {"url": self.base + "/ok"})
        self.assertEqual(c, 200); self.assertTrue(j["ok"]); self.assertEqual(j["title"], "Hallo Welt")
        self.assertEqual(mb.handle(b, "GET", "/api/mb/history", None)[0], 200)
        self.assertEqual(mb.handle(b, "GET", "/api/mb/nix", None)[0], 404)
        self.assertEqual(mb.handle(b, "POST", "/api/mb/search", {"q": ""})[0], 400)
        os.environ["MGD_MB_OFF"] = "1"
        try:
            self.assertEqual(mb.handle(b, "POST", "/api/mb/open", {"url": self.base + "/ok"})[0], 503)
        finally:
            del os.environ["MGD_MB_OFF"]

    def test_inject(self):
        p = "<html><head></head><body>x</body></html>"
        out = mb.inject(p)
        self.assertIn('id="mbp"', out); self.assertIn("/api/mb/open", out); self.assertTrue(out.rfind("</body>") > out.find('id="mbp"'))
        self.assertEqual(mb.inject("kein html"), "kein html"); self.assertEqual(mb.inject(None), None)
        self.assertNotIn("innerHTML", mb.UI_JS); self.assertNotIn("eval(", mb.UI_JS)


if __name__ == "__main__":
    unittest.main()
