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
        c.execute("INSERT INTO cookies VALUES('.a.example','sid','',?, '/', 13900000000000000,1,1,1)", (enc_v10("SECRET-A", b"h" * 32),))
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


    def _second_chrome(self, rows):
        db = self.d / "Cookies2"
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE meta(key TEXT, value TEXT)")
        c.execute("INSERT INTO meta VALUES('version','24')")
        c.execute("CREATE TABLE cookies(host_key TEXT,name TEXT,value TEXT,encrypted_value BLOB,path TEXT,expires_utc INT,is_secure INT,is_httponly INT,samesite INT)")
        c.executemany("INSERT INTO cookies VALUES(?,?,?,'','/',?,1,1,1)", rows)
        c.commit()
        c.close()
        self.profs.append({"id": "p3", "browser": "Fake Chrome", "profile": "Profile 2", "family": "chromium", "db": db, "app": "chrome"})

    def test_two_profiles_never_mix_one_site(self):
        # both profiles are logged in to a.example with different accounts: mixing their cookies breaks both logins, one profile must win per site
        self._second_chrome([(".a.example", "sid", "OTHER-A", 13900000000000000), (".a.example", "extra", "OTHER-X", 13900000000000000),
                             ("c.example", "z", "C", 13900000000000000)])
        r = self.s.do_import(self.s.browsers()["nonce"], [{"id": "p1"}, {"id": "p3"}])
        got = {(c["domain"], c["name"]): c["value"] for c in self.got}
        self.assertEqual(got[(".a.example", "sid")], "SECRET-A")
        self.assertNotIn((".a.example", "extra"), got)                 # nothing of the second account on that site
        self.assertEqual(got[("c.example", "z")], "C")                 # sites only the second profile has still come over
        self.assertEqual(r["conflicts"], 1)
        self.assertNotIn("OTHER", json.dumps(r))

    def test_expired_cookies_are_not_sent(self):
        self._second_chrome([("old.example", "o", "OLD", 13000000000000000), ("new.example", "n", "NEW", 13900000000000000)])
        self.s.do_import(self.s.browsers()["nonce"], [{"id": "p3"}])
        self.assertEqual([c["name"] for c in self.got], ["n"])

    def test_imported_counts_what_the_browser_kept(self):
        # the old result reported cookies SENT; Chrome silently drops some, so the count must come from the browser
        s = C.Setup(sink=lambda ck: len(ck) - 1, state=self.d / "state.json", profiles=lambda: self.profs)
        r = s.do_import(s.browsers()["nonce"], [{"id": "p1"}])
        self.assertEqual((r["imported"], r["sent"]), (1, 2))
        self.assertEqual(s.state()["imported"], 1)

    def test_listing_suggests_only_the_last_used_chrome_profile(self):
        self._second_chrome([("c.example", "z", "C", 13900000000000000)])
        (self.d / "Local State").write_text(json.dumps({"profile": {"last_used": "Profile 2"}}))
        for p in self.profs:
            p["root"] = self.d
        b = {x["id"]: x["suggested"] for x in self.s.browsers()["browsers"]}
        self.assertEqual(b, {"p1": False, "p2": False, "p3": True})

    def test_launcher_lands_on_the_desktop_the_user_sees(self):
        with tempfile.TemporaryDirectory() as h:
            home = Path(h)
            (home / ".config").mkdir()
            (home / "Schreibtisch").mkdir()
            (home / "Desktop").mkdir()
            (home / ".config/user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Schreibtisch"\n')
            self.assertEqual(C.desktop_dir(home), home / "Schreibtisch")
            out = C.install_launcher(root=Path("/x"), home=home)
            self.assertIn(str(home / "Schreibtisch" / C.DESKTOP_ID), out)
            self.assertFalse((home / "Desktop" / C.DESKTOP_ID).exists())
            self.assertIn("Icon=machine-god-chrome", (home / "Schreibtisch" / C.DESKTOP_ID).read_text())


if __name__ == "__main__":
    unittest.main()
