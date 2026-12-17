"""Safety filter of the maintenance bridge: forbidden paths can never be selected, by any action, in any spelling.
Runs on a fake home in a temp dir (no real file is touched).  python3 -m unittest sync/test_mgd_wartung.py"""
import importlib, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="wartung-test-")
os.environ["MGD_WARTUNG_HOME_DIR"] = TMP
os.environ["MGD_HOME"] = os.path.join(TMP, "mgd")
os.environ["MGD_WARTUNG_LOG"] = os.path.join(TMP, "log")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
W = importlib.import_module("mgd_wartung")
H = Path(TMP)


def mk(rel, data=b"x" * 5000):
    p = H / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


FORBIDDEN = [
    ".local/share/agentzero/unified.db", ".local/share/agentzero", ".config/frank_vault/telegram.env", ".last-resort/keys.env",
    ".ssh/id_ed25519", ".claude/star/merke.py", "repos/github_all/entityos-mgd/README.md", "mgd/brain.img", "mgd/data.img",
    "mgd/secret/token", "models/qwen.gguf", "models/x.safetensors", "data/notes.sqlite", "somewhere/app.db",
    "backups/unified.db", "backups/vm.img", "mgd/backups/brain.qcow2",
]


class Filter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(shutil.rmtree, TMP, True)
        for f in FORBIDDEN:
            if not f.endswith(("agentzero",)):
                mk(f)
        mk("backups/old-run/readme.txt"); mk("backups/with-db/state.db"); mk("mgd/backups/gui-20261201.py")
        mk("mgd/brain.img.before-x", b"y" * 9000); mk(".cache/pip/http/a", b"z" * 8192); mk(".cache/pip/keep.db", b"k")
        mk(".cache/thumbnails/normal/t.png", b"t" * 4096)
        os.symlink(H / ".local/share/agentzero", H / "backups/link-to-brain")
        os.symlink(H / ".config/frank_vault", H / ".cache/pip/vault-link")
        mk("outside-target/file")

    def test_forbidden_paths_are_protected(self):
        for f in FORBIDDEN:
            bad, why = W.protected(H / f)
            self.assertTrue(bad, f)

    def test_forbidden_paths_never_trashable(self):
        for f in FORBIDDEN:
            ok, why = W.trashable(str(H / f))
            self.assertFalse(ok, f)

    def test_tricky_spellings(self):
        for p in [str(H / "backups/../.ssh/id_ed25519"), str(H / "backups/link-to-brain"), "/etc/passwd", str(H), str(H / "backups"),
                  "", str(H / ".local/share/agentzero/../agentzero/unified.db"), "/" + "x\x00y"]:
            self.assertFalse(W.trashable(p)[0], p)
        self.assertTrue(W.protected(str(H / "backups/link-to-brain"))[0])

    def test_only_whitelisted_cache_ids(self):
        for cid in ["../.ssh", "/home", "unified", "", ".config/frank_vault", "pip/../../.ssh"]:
            self.assertIsNone(W.cache_target(cid))
            self.assertIn("error", W.preview("clean", {"id": cid}))
        for c in W.CACHES:
            self.assertFalse(W.protected(W.cache_target(c[0]))[0], c[0])

    def test_trash_preview_refuses_forbidden_and_keeps_allowed(self):
        paths = [str(H / f) for f in FORBIDDEN] + [str(H / "backups/old-run"), str(H / "mgd/brain.img.before-x"), str(H / "backups/with-db")]
        r = W.preview("trash", {"paths": paths})
        got = sorted(i["path"] for i in r["items"])
        self.assertEqual(got, sorted([str(H / "backups/old-run"), str(H / "mgd/brain.img.before-x")]))
        self.assertTrue(any("state.db" in x["why"] for x in r["refused"]))
        self.assertTrue(r["dry_run"]); self.assertTrue(r["nonce"])

    def test_clean_keeps_protected_names_and_symlink_targets(self):
        r = W.preview("clean", {"id": "pip"})
        self.assertEqual(r["skipped_protected"], 1)
        out = W.execute(r["nonce"])
        self.assertFalse(out["dry_run"])
        self.assertFalse((H / ".cache/pip/http/a").exists())
        self.assertTrue((H / ".cache/pip/keep.db").exists())
        self.assertTrue((H / ".config/frank_vault/telegram.env").exists())     # the link was removed, never followed
        self.assertTrue((H / ".cache/pip").is_dir())
        log = (Path(os.environ["MGD_WARTUNG_LOG"]) / "actions.jsonl").read_text().splitlines()
        self.assertIn("freed_bytes", json.loads(log[-1]))

    def test_nonce_is_single_use_and_required(self):
        self.assertIn("error", W.execute("nope"))
        r = W.preview("clean", {"id": "thumbs"})
        W.execute(r["nonce"])
        self.assertIn("error", W.execute(r["nonce"]))

    def test_trash_moves_never_deletes(self):
        r = W.preview("trash", {"paths": [str(H / "mgd/backups/gui-20261201.py")]})
        out = W.execute(r["nonce"])
        self.assertEqual(len(out["moved"]), 1)
        self.assertTrue(Path(out["moved"][0]["to"]).exists())
        self.assertTrue((H / ".local/share/Trash/info/gui-20261201.py.trashinfo").exists())

    def test_units_and_kill_only_from_lists(self):
        self.assertIn("error", W.preview("unit", {"unit": "mgd-not-failed.service"}))
        self.assertIn("error", W.preview("kill", {"pid": 1}))
        self.assertIn("error", W.preview("kill", {"pid": os.getppid()}))   # not in the top list or protected
        self.assertIn("error", W.preview("rm", {"path": "/"}))


if __name__ == "__main__":
    unittest.main()
