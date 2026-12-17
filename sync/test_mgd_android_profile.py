import tempfile, time, unittest
from pathlib import Path
import mgd_android_profile as P


class T(unittest.TestCase):
    def test_classes_ordered(self):
        a, b, c = (P.estimate(k, 0.5, 1500) for k in ("k1", "k2", "k3"))
        self.assertGreater(a["util_pct"], b["util_pct"])
        self.assertGreater(b["util_pct"], c["util_pct"])   # the same host load hits the weak phone hardest
        self.assertTrue(a["estimate"] and a["throttled"] is True)
        self.assertEqual(len(P.listing()), 3)

    def test_idle_runtime_and_ai(self):
        i2 = P.estimate("k2", 0.0, 800)
        self.assertEqual(i2["util_pct"], 0.0)
        self.assertGreater(i2["runtime_h"], 10)
        self.assertGreater(P.estimate("k3", 0.2, 800, 1.0)["power_mw"], P.estimate("k3", 0.2, 800, 0.0)["power_mw"])
        self.assertEqual(P.estimate("k2", 0.2, 800, 1.0)["power_mw"], P.estimate("k2", 0.2, 800, 0.0)["power_mw"])   # no NPU on class 2

    def test_config(self):
        t = P.apply_to_config("hw.ramSize=1024\nfoo=bar", "k3")
        self.assertIn("hw.ramSize=8192", t)
        self.assertNotIn("hw.ramSize=1024", t)
        self.assertIn("foo=bar", t)
        self.assertIn("hw.lcd.height=3120", t)
        self.assertEqual(P.apply_to_config(t, "k3"), t)

    def test_meter(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "42")
            p.mkdir()
            (p / "cmdline").write_bytes(b"qemu-system-x86_64\0-avd\0mgd_x\0")
            (p / "status").write_text("VmRSS:\t204800 kB\n")

            def stat(u):
                (p / "stat").write_text("42 (qemu) S " + " ".join(["0"] * 10) + " %d 0 " % u + " ".join(["0"] * 10))
            m = P.Meter()
            stat(100)
            self.assertEqual(m.read("mgd_x", d)[0], 0.0)
            stat(200)
            time.sleep(0.05)
            c, rss = m.read("mgd_x", d)
            self.assertGreater(c, 0)
            self.assertEqual(rss, 200.0)
            self.assertIsNone(m.read("other", d))


if __name__ == "__main__":
    unittest.main()
