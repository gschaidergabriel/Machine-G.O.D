#!/usr/bin/env python3
"""Tests for the Android kit: templates render and land in the project folder; "Setup everything" checks, repairs, reports per step."""
import sys, tempfile, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_android as bridge  # noqa: E402
import mgd_android_kit as kit  # noqa: E402


class FakeWelt:
    def __init__(self):
        self.ev = []

    def emit(self, kind, **d):
        self.ev.append((kind, d))


class FakeWS:
    """Just enough of Workstation for the kit: a part is 'installed' when its marker is in self.have."""
    def __init__(self, root, have):
        self.root, self.have, self.says, self.welt, self.fixed = Path(root), set(have), [], FakeWelt(), []
        self.installing, self.on_progress = False, None

    def project_dir(self, sid=None):
        p = self.root / "projects" / "main"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def say(self, kind, text, **kw):
        self.says.append((kind, text))


class TemplateTests(unittest.TestCase):
    def test_every_template_renders_and_is_created(self):
        with tempfile.TemporaryDirectory() as d:
            ws = FakeWS(d, [])
            for t in kit.TEMPLATES:
                r = kit.create_project(ws, t["id"], "Demo App")
                self.assertTrue(r["ok"])
                for f in r["files"]:
                    self.assertTrue((ws.project_dir() / r["project"] / f).is_file(), f)
            names = sorted(p.name for p in ws.project_dir().iterdir())
            self.assertEqual(len(names), len(kit.TEMPLATES))   # same name twice -> demoapp, demoapp2, ...
            self.assertIn("demoapp2", names)

    def test_kinds_cover_native_web_game_cross(self):
        self.assertEqual({t["kind"] for t in kit.TEMPLATES}, {"native", "web", "game", "cross"})
        ids = {t["id"] for t in kit.templates("/nonexistent")}
        self.assertTrue({"compose", "web", "game", "flutter", "reactnative"} <= ids)

    def test_gradle_templates_have_a_launcher_activity(self):
        for tid in ("compose", "web", "game"):
            slug, files = kit.render(tid, "x")
            self.assertIn("android.intent.category.LAUNCHER", files["app/src/main/AndroidManifest.xml"])
            self.assertIn("compileSdk 36", files["app/build.gradle"])

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            kit.render("nope", "x")
        slug, _ = kit.render("web", "../../etc 9")
        self.assertRegex(slug, r"^[a-z][a-z0-9]*$")


class SetupTests(unittest.TestCase):
    def _setup(self, ws, plan):
        s = kit.Setup(ws)
        s.plan = lambda: plan
        return s

    def _wait(self, s):
        for _ in range(200):
            if not s.state()["running"]:
                return s.state()
            time.sleep(0.02)
        self.fail("setup did not finish")

    def test_checks_repairs_and_reports_each_step(self):
        with tempfile.TemporaryDirectory() as d:
            ws = FakeWS(d, {"jdk"})
            chk = lambda k: (lambda: (k in ws.have, [k]))

            def fix(k):
                def go():
                    ws.say("progress", "downloading " + k)
                    if ws.on_progress:
                        ws.on_progress("downloading " + k)
                    ws.fixed.append(k)
                    ws.have.add(k)
                return go
            plan = [("jdk", "JDK", chk("jdk"), fix("jdk")), ("avd", "AVD", chk("avd"), fix("avd")),
                    ("kvm", "KVM", chk("kvm"), None), ("gradle", "Gradle", chk("gradle"), fix("gradle"))]
            s = self._setup(ws, plan)
            self.assertEqual(s.run()["note"], "started")
            st = self._wait(s)
            self.assertEqual([x["status"] for x in st["steps"]], ["ok", "fixed", "warn", "fixed"])
            self.assertEqual(ws.fixed, ["avd", "gradle"])     # nothing that was already there is touched
            self.assertEqual(st["result"], "ok")
            self.assertFalse(ws.installing)
            self.assertEqual(ws.says[-1][0], "done")

    def test_failed_fix_is_reported_not_hidden(self):
        with tempfile.TemporaryDirectory() as d:
            ws = FakeWS(d, set())

            def boom():
                raise RuntimeError("network down")
            s = self._setup(ws, [("jdk", "JDK", lambda: (False, []), boom), ("disk", "Disk", lambda: (True, ["ok"]), None)])
            s.run()
            st = self._wait(s)
            self.assertEqual(st["steps"][0]["status"], "fail")
            self.assertIn("network down", st["steps"][0]["detail"])
            self.assertEqual(st["result"], "failed")
            self.assertEqual(ws.says[-1][0], "error")

    def test_no_disk_skips_downloads(self):
        with tempfile.TemporaryDirectory() as d:
            ws = FakeWS(d, set())
            s = self._setup(ws, [("disk", "Disk", lambda: (False, ["1 GB free"]), None),
                                 ("jdk", "JDK", lambda: (False, []), lambda: ws.fixed.append("jdk"))])
            s.run()
            st = self._wait(s)
            self.assertEqual([x["status"] for x in st["steps"]], ["fail", "fail"])
            self.assertEqual(ws.fixed, [])

    def test_setup_run_is_owner_only(self):
        self.assertIn("/android/setup/run", bridge.USER_ONLY)


if __name__ == "__main__":
    unittest.main()
