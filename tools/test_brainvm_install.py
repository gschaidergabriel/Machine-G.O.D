"""brainvm-install.py on a throw-away ext4 image: install, verify, roll back. Needs mke2fs/debugfs/e2fsck. Fake key values only."""
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL = os.path.join(HERE, "brainvm-install.py")
pytestmark = pytest.mark.skipif(not (shutil.which("mke2fs") and shutil.which("debugfs")), reason="e2fsprogs missing")
FAKE = {"NVIDIA2_API_KEY": "nvapi-FAKE-AAA", "GROQ3_API_KEY": "gsk_FAKE_BBB", "TAVILY_API_KEY": "tvly-FAKE-CCC", "GROQ_API_KEY": "gsk_FAKE_NEVER",
        "DEEPSEEK_API_KEY": "sk-FAKE-DS", "CLERK_SECRET_KEY": "sk_FAKE_CLERK", "OPENROUTER2_API_KEY": "sk-or-FAKE-DDD"}


def dfs(img, cmd):
    r = subprocess.run(["debugfs", "-R", cmd, img], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return r.stdout


@pytest.fixture
def env(tmp_path):
    img = tmp_path / "root.img"
    subprocess.run(["mke2fs", "-q", "-F", "-t", "ext4", str(img), "24M"], check=True)
    script = tmp_path / "seed.cmd"
    script.write_text("\n".join(["mkdir /etc", "mkdir /etc/systemd", "mkdir /etc/systemd/system", "mkdir /etc/systemd/system/multi-user.target.wants", "mkdir /opt", "mkdir /opt/mgd",
                                 "symlink /etc/systemd/system/multi-user.target.wants/mgd-relay.service ../mgd-relay.service"]) + "\n")
    subprocess.run(["debugfs", "-w", "-f", str(script), str(img)], capture_output=True, check=True)
    keys = tmp_path / "keys.env"
    keys.write_text("# c\n" + "".join("%s=%s\n" % kv for kv in FAKE.items()))
    home = tmp_path / "home"
    home.mkdir()
    e = dict(os.environ, MGD_HOME=str(home))
    return img, keys, home, e


def run(args, e):
    return subprocess.run([sys.executable, INSTALL] + args, capture_output=True, text=True, env=e)


def test_install_checks_content_mode_links_and_rolls_back(env):
    img, keys, home, e = env
    r = run(["--image", str(img), "--keys-src", str(keys)], e)
    assert r.returncode == 0 and "BRAINVM_INSTALLED" in r.stdout, r.stdout + r.stderr
    out = r.stdout + r.stderr
    for secret in ("FAKE-AAA", "FAKE_BBB", "FAKE-CCC", "FAKE-DDD", "FAKE_NEVER"):
        assert secret not in out
    assert "NVIDIA2_API_KEY" in out and "TAVILY_API_KEY" in out and "GROQ3_API_KEY" in out and "OPENROUTER2_API_KEY" in out
    assert "DEEPSEEK" not in out and "CLERK" not in out and "key GROQ_API_KEY " not in out
    keyfile = dfs(str(img), "cat /opt/mgd/secret/brain-keys.env")
    assert "nvapi-FAKE-AAA" in keyfile and "FAKE_NEVER" not in keyfile and "DS" not in keyfile and "CLERK" not in keyfile
    st = dfs(str(img), "stat /opt/mgd/secret/brain-keys.env")
    assert re.search(r"Mode:\s+0600", st)
    assert re.search(r"Mode:\s+0700", dfs(str(img), "stat /opt/mgd/secret"))
    wants = "/etc/systemd/system/multi-user.target.wants/"
    assert "not found" in dfs(str(img), "stat " + wants + "mgd-relay.service").lower()
    assert "symlink" in dfs(str(img), "stat " + wants + "mgd-omni.service").lower()
    assert re.search(r"Size: [1-9]\d{4,}", dfs(str(img), "stat /opt/mgd/omni/API-OMNI-BRAIN.pyz"))  # the pyz is in there
    assert subprocess.run(["e2fsck", "-fn", str(img)], capture_output=True).returncode == 0
    bak = re.search(r"rollback: (\S+)ROLLBACK\.sh", r.stdout).group(1)
    assert "<KEYFILE>" in open(bak + "patch.debugfs").read() and "FAKE" not in open(bak + "patch.debugfs").read()
    assert subprocess.run(["bash", bak + "ROLLBACK.sh"], capture_output=True, env=e).returncode == 0
    assert "not found" in dfs(str(img), "stat /opt/mgd/secret/brain-keys.env").lower()
    assert "not found" in dfs(str(img), "stat " + wants + "mgd-omni.service").lower()
    assert "symlink" in dfs(str(img), "stat " + wants + "mgd-relay.service").lower()


def test_dry_run_changes_nothing_and_keys_only_touches_only_the_key(env):
    img, keys, home, e = env
    before = open(img, "rb").read()
    assert run(["--image", str(img), "--keys-src", str(keys), "--dry-run"], e).returncode == 0 and open(img, "rb").read() == before
    r = run(["--image", str(img), "--keys-src", str(keys), "--keys-only"], e)
    assert r.returncode == 0 and "files=1" in r.stdout
    assert "not found" in dfs(str(img), "stat /opt/mgd/omni/API-OMNI-BRAIN.pyz").lower()


def test_no_usable_keys_and_missing_image_fail(env):
    img, keys, home, e = env
    empty = home / "empty.env"
    empty.write_text("DEEPSEEK_API_KEY=x\n")
    assert run(["--image", str(img), "--keys-src", str(empty)], e).returncode == 1
    assert run(["--image", str(home / "nope.img"), "--keys-src", str(keys)], e).returncode == 1


def test_temp_key_copy_does_not_survive(env, tmp_path):
    img, keys, home, e = env
    tdir = tmp_path / "tmpdir"
    tdir.mkdir()
    run(["--image", str(img), "--keys-src", str(keys), "--keys-only"], dict(e, TMPDIR=str(tdir)))
    assert os.listdir(tdir) == []
