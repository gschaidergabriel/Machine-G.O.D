#!/usr/bin/env python3
"""Acceptance tests for the Android workstation bridge: fake adb, file:// archives, real loopback servers."""
import hashlib, io, json, os, socket, stat, sys, tarfile, tempfile, threading, time, unittest, urllib.request, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_android as bridge  # noqa: E402
from mgd_android_core import Workstation  # noqa: E402

FAKE_ADB = r'''#!/usr/bin/env python3
import json, os, sys
st = json.load(open(os.environ["FAKE_ADB_STATE"]))
a = sys.argv[1:]
open(os.environ["FAKE_ADB_STATE"] + ".calls", "a").write(" ".join(a) + "\n")
ser = None
if a[:1] == ["-s"]:
    ser, a = a[1], a[2:]
if a[:1] == ["devices"]:
    print("List of devices attached"); print(st.get("devices", ""))
elif a[:3] == ["shell", "settings", "get"]:
    print(st.get("dev_mode", "1"))
elif a[:2] == ["shell", "getprop"]:
    print(st.get("props", {}).get(a[2], ""))
elif a[:3] == ["shell", "dumpsys", "location"]:
    print(st.get("location", ""))
elif a[:3] == ["emu", "avd", "name"]:
    print(st.get("avd", "mgd_phone")); print("OK")
elif a[:1] == ["install"]:
    print("Success")
elif a[:2] == ["exec-out", "screencap"]:
    sys.stdout.buffer.write(b"\x89PNG\r\n\x1a\n" + b"fakepixels")
'''
SDKM = """#!/usr/bin/env python3
import os, sys
sdk = os.environ["ANDROID_HOME"]
if "--install" in sys.argv:
    for p in sys.argv[sys.argv.index("--install") + 1:]:
        os.makedirs(os.path.join(sdk, p.replace(";", "/")), exist_ok=True)
        print("Installing", p)
else:
    sys.stdin.read()
"""
AVDM = """#!/usr/bin/env python3
import os, sys
a = sys.argv; n = a[a.index("-n") + 1]; h = os.environ["ANDROID_AVD_HOME"]
os.makedirs(os.path.join(h, n + ".avd"), exist_ok=True)
open(os.path.join(h, n + ".ini"), "w").write("path=" + n + ".avd\\n")
open(os.path.join(h, n + ".avd", "config.ini"), "w").write("hw.lcd.width=1080\\n")
sys.stdin.read()
"""


def zip_bytes(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, (data, mode) in files.items():
            zi = zipfile.ZipInfo(name)
            zi.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(zi, data)
    return b.getvalue()


def tar_bytes(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(data), 0o755
            t.addfile(ti, io.BytesIO(data))
    return b.getvalue()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mgdand-"))
        self.root, self.state, self.avd = self.tmp / "Android", self.tmp / "state", self.tmp / "avd"
        self.avd.mkdir()
        self.fixt = self.tmp / "fixt"
        self.fixt.mkdir()
        self.adb = self.tmp / "adb"
        self.adb.write_text(FAKE_ADB)
        self.adb.chmod(0o755)
        self.st = self.tmp / "adb_state.json"
        os.environ["FAKE_ADB_STATE"] = str(self.st)
        self.set_adb()
        self.links = self.tmp / "links.json"
        self.apps = self.tmp / "apps.json"
        self.apk = self.tmp / "app.apk"
        self.apk.write_bytes(b"PK-fake")
        self.apps.write_text(json.dumps({"frankenstein": {"package": "dev.omega.home", "assumed": True, "apk_candidates": [str(self.apk)]}}))
        self.write_links()
        self.sunk = []
        self.ws = self.make()

    def make(self, sink=None):
        ws = Workstation(root=self.root, state=self.state, links=self.links, apps=self.apps, adb=str(self.adb), home=self.avd,
                         sink=sink or (lambda *a: self.sunk.append(a)))
        ws.lsusb_phones = lambda: self.usb
        return ws

    usb = []

    def set_adb(self, **kw):
        base = {"devices": "", "dev_mode": "1", "props": {"ro.build.version.release": "15"}, "location": "", "avd": "mgd_phone"}
        base.update(kw)
        self.st.write_text(json.dumps(base))

    def calls(self):
        p = Path(str(self.st) + ".calls")
        return p.read_text().splitlines() if p.exists() else []

    def archive(self, name, data):
        p = self.fixt / name
        p.write_bytes(data)
        return p.as_uri(), hashlib.sha256(data).hexdigest(), hashlib.sha1(data).hexdigest()

    def write_links(self, bad_sha=False, mb=1):
        ju, js, _ = self.archive("jdk.tar.gz", tar_bytes({"jdk-17/bin/java": b"#!/bin/sh\n"}))
        cu, _, cs = self.archive("cmd.zip", zip_bytes({"cmdline-tools/bin/sdkmanager": (SDKM, 0o755), "cmdline-tools/bin/avdmanager": (AVDM, 0o755)}))
        gu, gs, _ = self.archive("gradle.zip", zip_bytes({"gradle-9.9.4/bin/gradle": ("#!/bin/sh\n", 0o755)}))
        pkgs = ["platform-tools", "emulator", "platforms;android-36"]
        self.links.write_text(json.dumps({
            "updated": "t", "jdk": {"version": "17", "mb": mb, "url": ju, "sha256": "0" * 64 if bad_sha else js},
            "cmdline_tools": {"version": "1", "mb": mb, "url": cu, "sha1": cs}, "gradle": {"version": "9.9.4", "mb": mb, "url": gu, "sha256": gs},
            "sdk_packages": pkgs, "sdk_mb": {p: mb for p in pkgs}, "avd": {"name": "mgd_phone", "device": "pixel_8", "image": "x", "config": {"hw.lcd.width": "720"}}}))

    def wait_install(self, ws=None, t=30):
        ws = ws or self.ws
        end = time.time() + t
        while ws.installing and time.time() < end:
            time.sleep(0.05)
        self.assertFalse(ws.installing, "install did not finish")

    def tearDown(self):
        self.ws.stop.set()


class TestInstall(Base):
    def test_nothing_before_approve(self):
        st = self.ws.status()
        self.assertFalse(st["installed"])
        self.assertFalse(st["approved"])
        self.assertFalse((self.root / "dl").exists())
        self.assertEqual(self.ws.events, [])

    def test_approve_installs_all_and_is_idempotent(self):
        self.assertIn("approved", self.ws.approve()["note"])
        self.wait_install()
        st = self.ws.status()
        self.assertTrue(st["installed"], [c for c in st["components"] if not c["present"]])
        self.assertEqual(self.ws.events[-1]["kind"], "done")
        self.assertTrue(os.access(self.root / "jdk/bin/java", os.X_OK))
        self.assertIn("hw.lcd.width=720", (self.avd / "mgd_phone.avd/config.ini").read_text())
        n = len(self.ws.events)
        self.assertEqual(self.ws.approve()["note"], "already installed")
        self.assertEqual(len(self.ws.events), n)

    def test_checksum_mismatch_stops_and_resumes(self):
        self.write_links(bad_sha=True)
        self.ws.approve()
        self.wait_install()
        self.assertEqual(self.ws.events[-1]["kind"], "error")
        self.assertIn("checksum", self.ws.events[-1]["text"])
        self.assertFalse((self.root / "jdk").exists())
        self.write_links()
        self.ws.approve()
        self.wait_install()
        self.assertTrue(self.ws.status()["installed"])

    def test_existing_parts_are_skipped(self):
        (self.root / "jdk/bin").mkdir(parents=True)
        (self.root / "jdk/bin/java").write_text("x")
        self.ws.approve()
        self.wait_install()
        self.assertFalse(any("Downloading JDK" in e["text"] for e in self.ws.events))
        self.assertTrue(self.ws.status()["installed"])

    def test_disk_guard(self):
        self.write_links(mb=10**9)
        r = self.ws.approve()
        self.assertIn("disk", r["error"])
        self.assertFalse(self.ws.installing)


class TestSessions(Base):
    def test_existing_avd_on_same_image_is_reused(self):
        img = json.loads(self.links.read_text())["avd"]["image"]
        (self.avd / "pixel8.avd").mkdir()
        (self.avd / "pixel8.ini").write_text("path=x\n")
        (self.avd / "pixel8.avd/config.ini").write_text("image.sysdir.1=" + img.replace(";", "/") + "/\n")
        (self.avd / "other.avd").mkdir()
        (self.avd / "other.ini").write_text("path=y\n")
        (self.avd / "other.avd/config.ini").write_text("image.sysdir.1=system-images/android-35/x/\n")
        self.assertEqual(self.ws.avd_name(), "pixel8")
        self.assertEqual(self.ws.sessions()["sessions"]["main"]["avd"], "pixel8")

    def test_sessions_persist_and_phone_data_is_not_wiped(self):
        self.ws.session_new("Game prototype")
        again = self.make()
        d = again.sessions()
        self.assertEqual(d["current"], "game-prototype")
        self.assertIn("main", d["sessions"])
        self.assertTrue((self.root / "projects/game-prototype").is_dir())
        src = Path(bridge.__file__).read_text() + Path(bridge.__file__).with_name("mgd_android_core.py").read_text()
        self.assertNotIn("wipe-data", src.replace("no -wipe-data", ""))
        self.assertNotIn('"-no-snapshot-save"', src)

    def test_own_phone_clones_avd(self):
        (self.avd / "mgd_phone.avd").mkdir()
        (self.avd / "mgd_phone.avd/userdata.img").write_text("data")
        (self.avd / "mgd_phone.ini").write_text("path=mgd_phone.avd\n")
        self.ws.session_new("Second", own_phone=True)
        self.assertTrue((self.avd / "mgd_second.avd/userdata.img").exists())
        self.assertIn("mgd_second", (self.avd / "mgd_second.ini").read_text())

    def test_project_files_are_confined(self):
        self.ws.file_write("app/Main.java", "class A{}")
        self.assertEqual(self.ws.file_read("app/Main.java"), "class A{}")
        with self.assertRaises(ValueError):
            self.ws.file_read("../../etc/passwd")
        (self.ws.project_dir() / "link").symlink_to("/etc")
        with self.assertRaises(ValueError):
            self.ws.file_read("link/passwd")


class TestDevices(Base):
    XIAOMI = {"vidpid": "2717:ff48", "vendor": "Xiaomi", "desc": "Xiaomi Inc."}

    def test_phone_without_adb_asks_developer_mode(self):
        self.usb = [self.XIAOMI]
        p = self.ws.scan()["prompts"]
        self.assertEqual([x["type"] for x in p], ["devmode"])
        self.assertEqual(len(p[0]["steps"]), 4)

    def test_developer_mode_already_on_never_asks(self):
        self.usb = [self.XIAOMI]
        self.set_adb(devices="ABC123  device usb:1-2 product:p model:Redmi_Note_12 device:d transport_id:3")
        types = [x["type"] for x in self.ws.scan()["prompts"]]
        self.assertNotIn("devmode", types)
        self.assertEqual(types, ["connected"])
        self.assertTrue(self.ws.welt.devices["ABC123"]["dev_mode"])
        self.assertEqual([x["type"] for x in self.ws.scan()["prompts"]], [])

    def test_unauthorized_means_debugging_is_on(self):
        self.usb = [self.XIAOMI]
        self.set_adb(devices="ABC123  unauthorized usb:1-2 transport_id:3")
        self.assertEqual([x["type"] for x in self.ws.scan()["prompts"]], ["authorize"])

    def test_known_phone_gets_hint_not_developer_question(self):
        self.usb = [self.XIAOMI]
        self.set_adb(devices="ABC123  device usb:1-2 model:R transport_id:3")
        self.ws.scan()
        self.set_adb(devices="")
        ws2 = self.make()
        ws2.usb = None
        types = [x["type"] for x in ws2.scan()["prompts"]]
        self.assertEqual(types, ["usbmode"])

    def test_emulator_is_not_a_phone_and_unplug_is_recorded(self):
        self.set_adb(devices="emulator-5554 device product:sdk model:sdk transport_id:1")
        self.assertEqual(self.ws.scan()["prompts"], [])
        self.set_adb(devices="")
        self.ws.scan()
        kinds = [json.loads(x)["kind"] for x in self.ws.welt.ledger.read_text().splitlines()]
        self.assertEqual(kinds, ["device_connected", "device_disconnected"])

    def test_dismiss_hides_prompt(self):
        self.usb = [self.XIAOMI]
        self.ws.scan()
        self.ws.dismiss("devmode:2717:ff48")
        self.assertEqual(self.ws.scan()["prompts"], [])


class TestWelt(Base):
    LOC = "last location=Location[network 16.4,103.8 hAcc=900.0] other=Location[gps 13.3611,103.8590 hAcc=12.5 et=+1d]"

    def test_geo_prefers_gps_and_reaches_ledger_and_sink(self):
        self.set_adb(devices="ABC123  device usb:1-2 model:R transport_id:3", location=self.LOC)
        g = self.ws.geo("ABC123")
        self.assertEqual((g["lat"], g["lon"], g["provider"]), (13.3611, 103.859, "gps"))
        last = json.loads(self.ws.welt.ledger.read_text().splitlines()[-1])
        self.assertEqual(last["kind"], "geo")
        mid, kind, subject, value = self.sunk[-1]
        self.assertEqual(mid, "f1-android-welt")
        self.assertEqual(json.loads(value)["inhalt"]["geo"]["ABC123"]["lat"], 13.3611)

    def test_devices_actions_and_geo_in_summary(self):
        self.set_adb(devices="ABC123  device usb:1-2 model:R transport_id:3", location=self.LOC)
        self.ws.scan()
        r = self.ws.install_app("frankenstein")
        self.assertTrue(r["ok"] and r["assumed"])
        self.assertTrue(any(c.startswith("-s ABC123 install -r ") for c in self.calls()))
        s = self.ws.welt.summary()
        self.assertTrue(s["devices"]["ABC123"]["connected"])
        self.assertEqual(s["recent_actions"][-1]["kind"], "install_app")

    def test_sink_failure_never_breaks_the_workstation(self):
        def boom(*a):
            raise RuntimeError("vm down")
        ws = self.make(sink=boom)
        ws.welt.emit("install_done")
        self.assertIn("vm down", ws.welt.sink_error)

    def test_app_errors_are_clear(self):
        self.assertIn("unknown app", self.ws.install_app("nope")["error"])
        self.assertIn("no device", self.ws.install_app("frankenstein")["error"])
        self.apk.unlink()
        self.assertIn("no APK", self.ws.install_app("frankenstein")["error"])


class TestInput(Base):
    """The virtual phone's hardware keys, rotation and sensors: arguments are checked, nothing reaches the shell unchecked."""
    def test_keys_are_whitelisted_and_long_press_works(self):
        self.assertTrue(self.ws.tap("emulator-5554", "key", key="KEYCODE_VOLUME_UP")["ok"])
        self.assertTrue(self.ws.tap("emulator-5554", "key", key="KEYCODE_POWER", long=True)["ok"])
        bad = self.ws.tap("emulator-5554", "key", key="KEYCODE_HOME; rm -rf /")
        self.assertFalse(bad["ok"])
        c = self.calls()
        self.assertTrue(any(x.endswith("shell input keyevent KEYCODE_VOLUME_UP") for x in c))
        self.assertTrue(any(x.endswith("shell input keyevent --longpress KEYCODE_POWER") for x in c))
        self.assertFalse(any("rm -rf" in x for x in c))

    def test_rotate_locks_accelerometer_and_sets_rotation(self):
        self.assertEqual(self.ws.tap("emulator-5554", "rotate", rot=1)["rot"], 1)
        self.assertEqual(self.ws.tap("emulator-5554", "rotate", rot=5)["rot"], 1)   # wraps like a quarter turn count
        c = " | ".join(self.calls())
        self.assertIn("settings put system accelerometer_rotation 0", c)
        self.assertIn("settings put system user_rotation 1", c)

    def test_accel_is_clamped_and_shake_ends_at_rest(self):
        self.ws.tap("emulator-5554", "accel", x=500, y=-500, z=0)
        self.assertIn("emu sensor set acceleration 39.00:-39.00:0.00", self.calls()[-1])
        self.ws.tap("emulator-5554", "shake")
        c = [x for x in self.calls() if "sensor set acceleration" in x]
        self.assertGreaterEqual(len(c), 7)
        self.assertTrue(c[-1].endswith("0.00:9.81:0.00"))


class TestHTTP(Base):
    def setUp(self):
        super().setUp()
        self.up, self.ap = free_port(), free_port()
        self.servers = bridge.serve(self.ws, self.up, self.ap)
        threading.Thread(target=self.servers[0].serve_forever, daemon=True).start()

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
        super().tearDown()

    def req(self, port, path, body=None, headers=None, method=None):
        h = {"X-MGD": "1", **(headers or {})}
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(), headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status, x.read(), dict(x.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_approve_only_from_the_user_port_and_only_with_header(self):
        self.assertEqual(self.req(self.ap, "/android/approve", {})[0], 403)
        self.assertEqual(self.req(self.up, "/android/approve", {}, headers={"X-MGD": "0"})[0], 403)
        self.assertEqual(self.req(self.up, "/android/approve", {}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertFalse(self.ws.installing or (self.root / "dl").exists())
        code, body, hdr = self.req(self.up, "/android/approve", {}, headers={"Origin": "http://127.0.0.1:8861"})
        self.assertEqual(code, 200)
        self.assertEqual(hdr["Access-Control-Allow-Origin"], "http://127.0.0.1:8861")
        self.wait_install()
        self.assertTrue(self.ws.status()["installed"])

    def test_agent_port_cannot_dismiss_or_force_start(self):
        self.assertEqual(self.req(self.ap, "/android/prompt/dismiss", {"id": "x"})[0], 403)
        self.assertEqual(self.req(self.ap, "/android/phone/start", {"force": True})[0], 200)

    def test_rebinding_host_is_refused(self):
        self.assertEqual(self.req(self.up, "/android/status", headers={"Host": "evil.example"})[0], 403)

    def test_status_screen_and_files(self):
        self.set_adb(devices="emulator-5554 device product:sdk model:sdk transport_id:1")
        code, body, _ = self.req(self.up, "/android/status")
        self.assertEqual((code, json.loads(body)["phone"]["serial"]), (200, "emulator-5554"))
        code, png, hdr = self.req(self.up, "/android/screen.png")
        self.assertEqual((code, hdr["Content-Type"], png[:4]), (200, "image/png", b"\x89PNG"))
        self.assertEqual(self.req(self.ap, "/android/file", {"path": "a/B.java", "text": "x"})[0], 200)
        self.assertEqual(self.req(self.ap, "/android/file", {"path": "../../x", "text": "x"})[0], 400)
        self.assertEqual(json.loads(self.req(self.ap, "/android/file?path=a/B.java")[1])["text"], "x")


if __name__ == "__main__":
    unittest.main()
