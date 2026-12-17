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


if __name__ == "__main__":
    unittest.main()
