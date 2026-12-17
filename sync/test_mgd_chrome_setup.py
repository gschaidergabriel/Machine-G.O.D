import json, sqlite3, tempfile, unittest
from pathlib import Path

import mgd_chrome_setup as C


def enc_v10(plain, prefix=b""):
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    pad = padding.PKCS7(128).padder()
    data = pad.update(prefix + plain.encode()) + pad.finalize()
    e = Cipher(algorithms.AES(C._kdf(b"peanuts")), modes.CBC(b" " * 16)).encryptor()
    return b"v10" + e.update(data) + e.finalize()


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="mgdck-"))
        c = sqlite3.connect(self.d / "Cookies")
        c.execute("CREATE TABLE meta(key TEXT, value TEXT)")
        c.execute("INSERT INTO meta VALUES('version','24')")
        c.execute("CREATE TABLE cookies(host_key TEXT,name TEXT,value TEXT,encrypted_value BLOB,path TEXT,expires_utc INT,is_secure INT,is_httponly INT,samesite INT)")
        c.execute("INSERT INTO cookies VALUES('.a.example','sid','',?, '/', 13300000000000000,1,1,1)", (enc_v10("SECRET-A", b"h" * 32),))
        c.execute("INSERT INTO cookies VALUES('b.example','t','plain-b','', '/', 0,0,0,-1)")
        c.commit()
        c.close()
        f = sqlite3.connect(self.d / "cookies.sqlite")
        f.execute("CREATE TABLE moz_cookies(host TEXT,name TEXT,value TEXT,path TEXT,expiry INT,isSecure INT,isHttpOnly INT,sameSite INT)")
        f.execute("INSERT INTO moz_cookies VALUES('.f.example','k','FFVAL','/',1900000000,1,0,0)")
        f.commit()
        f.close()
        self.profs = [{"id": "p1", "browser": "Fake Chrome", "profile": "Default", "family": "chromium", "db": self.d / "Cookies", "app": "chrome"},
                      {"id": "p2", "browser": "Fake Firefox", "profile": "x.default", "family": "firefox", "db": self.d / "cookies.sqlite", "app": None}]
        self.got = []
        self.s = C.Setup(sink=lambda ck: self.got.extend(ck) or True, state=self.d / "state.json", profiles=lambda: self.profs)

    def test_listing_has_no_values(self):
        b = self.s.browsers()
        self.assertEqual([x["cookies"] for x in b["browsers"]], [2, 1])
        self.assertNotIn("SECRET-A", json.dumps(b))
        self.assertNotIn("FFVAL", json.dumps(b))

    def test_import_needs_nonce_once_and_honours_exclusions(self):
        self.assertIn("error", self.s.do_import("nope", [{"id": "p1"}]))
        n = self.s.browsers()["nonce"]
        r = self.s.do_import(n, [{"id": "p1", "exclude": ["b.example"]}, {"id": "p2"}])
        self.assertEqual((r["imported"], r["skipped"], r["profiles"]), (2, 0, 2))
        by = {c["name"]: c for c in self.got}
        self.assertEqual(by["sid"]["value"], "SECRET-A")             # v10 + 32-byte hash prefix (db version 24) decoded
        self.assertEqual(by["k"]["sameSite"], "None")
        self.assertNotIn("t", by)
        self.assertNotIn("SECRET-A", json.dumps(r))                  # the result carries counts only
        self.assertIn("error", self.s.do_import(n, [{"id": "p1"}]))   # a nonce works once

    def test_first_run_state(self):
        self.assertFalse(self.s.state()["first_run_done"])
        self.s.save(first_run_done=True, asked_default=True)
        self.assertTrue(C.Setup(state=self.d / "state.json").state()["first_run_done"])


if __name__ == "__main__":
    unittest.main()
