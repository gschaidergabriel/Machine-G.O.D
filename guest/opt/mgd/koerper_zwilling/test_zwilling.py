import copy
import unittest

from koerper_zwilling import pipeline, sim, twin
from koerper_zwilling.zwilling import hardcode_hits


def fake_inv():
    return {"identity": {"device_class": "laptop", "kernel": "k", "product_name": "P"},
            "cpu": {"model": "M", "logical": 4, "cpus": [{"cpu": i, "core_id": i // 2, "package": 0, "fmax_khz": 4000000, "fmin_khz": 400000} for i in range(4)],
                    "hybrid": {}, "caches": {"L1d": {"size": "48K"}, "L2": {"size": "1280K"}, "L3": {"size": "12288K"}}},
            "storage": {"disks": [{"name": "d0", "sectors": 1000, "model": "m", "rotational": 0, "scheduler": "x", "partitions": [{"name": "d0p1", "sectors": 900}]}]},
            "power": {"supplies": [{"name": "BAT0", "type": "Battery"}]}, "gpu": [], "net": [], "usb": [], "pci": [],
            "sensor_layout": {"hwmon": [], "zones": []}, "memory_static": {}, "services_system_running": []}


class T(unittest.TestCase):
    def test_reflect_ok_and_bad(self):
        self.assertTrue(all(ok for _, ok, _ in pipeline.reflect(fake_inv())))
        b = fake_inv()
        b["storage"]["disks"][0]["partitions"][0]["sectors"] = 2000
        self.assertFalse(all(ok for _, ok, _ in pipeline.reflect(b)))

    def test_fingerprint_ignores_soft(self):
        a, b = fake_inv(), fake_inv()
        b["services_system_running"] = ["x.service"]
        self.assertEqual(pipeline.fingerprint(a), pipeline.fingerprint(b))
        b["cpu"]["logical"] = 8
        self.assertNotEqual(pipeline.fingerprint(a), pipeline.fingerprint(b))

    def test_ols_recovers_line(self):
        X = [[1, x] for x in range(10)]
        w = sim.ols(X, [3 + 2 * x for x in range(10)])
        self.assertAlmostEqual(w[0], 3, 6)
        self.assertAlmostEqual(w[1], 2, 6)

    def test_thermal_fit_recovers_known_system(self):
        # synthetic ground truth: dT1/dt = 0.5 - 0.02*T1 + 0.004*T2*0 + 0.3*x, T2 slow
        import random
        random.seed(1)
        T1, T2, t, sig = 40.0, 35.0, 0.0, []
        for k in range(400):
            u = 0.9 if (k // 40) % 2 == 0 else 0.1
            x = u
            sig.append({"ts": t, "T1": T1, "T2": T2, "util": u, "f": 1.0})
            T1, T2 = T1 + 5 * (0.2 - 0.05 * (T1 - T2) + 0.8 * x - 0.0), T2 + 5 * (0.02 * (T1 - T2) - 0.01 * (T2 - 25))
            t += 5
        p = sim.fit_thermal(sig)
        j, a, b = sim.thermal_rollout(sig, 100, 60, p)
        self.assertLess(abs(a - sig[j]["T1"]), 1.0)

    def test_classify_precedence(self):
        ps = [{"pid": 5, "ppid": 1, "uid": 1000, "unit": None, "kthread": False},
              {"pid": 6, "ppid": 5, "uid": 1000, "unit": None, "kthread": False},
              {"pid": 2, "ppid": 0, "uid": 0, "unit": None, "kthread": True}]
        c = twin.classify(ps, my_pid=5, my_uid=1000, units=set())
        self.assertEqual((c[5], c[6], c[2]), ("self_process_tree", "self_process_tree", "kernel"))

    def test_hardcode_scanner_positive_control(self):
        import os, tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write("X='Some Product 9000'")
        self.assertTrue(hardcode_hits([f.name], ["some product 9000"]))
        os.unlink(f.name)



class PickChannelsAmd(unittest.TestCase):
    def test_k10temp_tctl_is_package(self):
        pkg, slow = sim.pick_channels([{"temps": {"Tctl": 70.0, "Composite": 40.0, "zone/acpitz": 20.0}}])
        self.assertEqual((pkg, slow), ("Tctl", "Composite"))


class HeadModel(unittest.TestCase):
    def test_head_without_hardware_is_honest(self):
        inv = copy.deepcopy(_INV) if "_INV" in globals() else None
        from koerper_zwilling import sense
        inv = sense.static_inventory()
        inv["head"] = {"eyes": [], "ptz": {"status": "unbekannt", "reason": "x"}, "ip_camera_service": {"present": False},
                       "avatar": {"present": False, "reason": "none"}}
        c = twin.build(inv)["components"]
        self.assertEqual(c["head"]["props"]["gaze_control"], "none")
        self.assertEqual(c["head"]["props"]["eyes"], 0)
        self.assertFalse(c["head.avatar"]["props"]["present"])
        inv["head"]["avatar"] = {"present": True}
        self.assertEqual(twin.build(inv)["components"]["head"]["props"]["gaze_control"], "avatar_only")


class KopfBruecke(unittest.TestCase):
    def test_strain_true_cases(self):
        from koerper_zwilling.kopf_bruecke import strain
        self.assertIn("T1 >= 88", strain({"T1": 88.0, "util": 0.0, "f_ratio": 1.0}))
        self.assertIn("T1 >= 88", strain({"T1": 90.0}))
        self.assertIn("util/clock", strain({"T1": 50.0, "util": 0.85, "f_ratio": 0.49}))
        self.assertIn("util/clock", strain({"util": 0.9, "f_ratio": 0.4}))
        # both conditions
        r = strain({"T1": 89.0, "util": 0.9, "f_ratio": 0.3})
        self.assertEqual(set(r), {"T1 >= 88", "util/clock"})

    def test_strain_false_cases(self):
        from koerper_zwilling.kopf_bruecke import strain
        self.assertEqual(strain({"T1": 87.9, "util": 0.84, "f_ratio": 0.5}), [])
        # T1 None but util/clock triggers -> strain
        self.assertEqual(strain({"T1": None, "util": 0.9, "f_ratio": 0.3}), ["util/clock"])
        # f_ratio None blocks util/clock; T1 >= 88 triggers
        self.assertEqual(strain({"T1": 90.0, "util": 0.9, "f_ratio": None}), ["T1 >= 88"])
        # util too low for util/clock
        self.assertEqual(strain({"T1": 90.0, "util": 0.8, "f_ratio": 0.3}), ["T1 >= 88"])
        self.assertEqual(strain({}), [])

    def test_decide_off(self):
        from koerper_zwilling.kopf_bruecke import decide
        self.assertEqual(decide({}, None, 1000.0, off=True), (None, "off switch"))

    def test_decide_no_state(self):
        from koerper_zwilling.kopf_bruecke import decide
        self.assertEqual(decide(None, None, 1000.0), (None, "no state"))
        self.assertEqual(decide({}, None, 1000.0), (None, "no state"))

    def test_decide_cooldown(self):
        from koerper_zwilling.kopf_bruecke import decide
        now = 1000.0
        self.assertEqual(decide({"T1": 90.0}, 100.0, now), (None, "cooldown"))  # 900s ago < 1200

    def test_decide_strain(self):
        from koerper_zwilling.kopf_bruecke import decide
        now = 1000.0
        intent, why = decide({"T1": 89.0}, -3000.0, now)  # last_sent long ago
        self.assertEqual(intent, "ruh dich aus")
        self.assertIn("T1 >= 88", why)
        intent2, why2 = decide({"util": 0.9, "f_ratio": 0.4}, -3000.0, now)
        self.assertEqual(intent2, "ruh dich aus")
        self.assertIn("util/clock", why2)

    def test_decide_no_strain(self):
        from koerper_zwilling.kopf_bruecke import decide
        now = 1000.0
        self.assertEqual(decide({"T1": 50.0, "util": 0.5, "f_ratio": 0.8}, -3000.0, now), (None, "no strain"))

    def test_send_ok(self):
        from koerper_zwilling.kopf_bruecke import send
        def fake_run(cmd, **kw):
            class R:
                returncode = 0
                stdout = '{"ok": true, "absicht": {"cmd": "rest"}}'
            return R()
        rc, data = send("/fake/cli", "ruh dich aus", run=fake_run)
        self.assertEqual(rc, 0)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data.get("absicht", {}).get("cmd"), "rest")

    def test_send_garbage_stdout(self):
        from koerper_zwilling.kopf_bruecke import send
        def fake_run(cmd, **kw):
            class R:
                returncode = 0
                stdout = 'not json at all'
            return R()
        rc, data = send("/fake/cli", "ruh dich aus", run=fake_run)
        self.assertEqual(rc, 0)
        self.assertEqual(data, {"ok": False})


if __name__ == "__main__":
    unittest.main()
