#!/usr/bin/env python3
"""Throw-away boot test of the WELLE image COPY (~/mgd/eos/rootfs-mgd.welle.img, built by image/inject_welle.py + image/inject_ffmpeg.sh). Own qemu (name mgd-welleprobe), own qcow2
overlay on the copy, no network at all (-nic none; loopback only), no port, a small TEST data disk (never ~/mgd/data.img) mounted at /home/mg with the staged hook settings and the
Mund/Verlauf switch files. Never touches eos-vm or the live image. Guest (PID 1 = python3) runs every test_*.py of guest/MANIFEST, mgd_hooks_probe, ffmpeg -version, the imports, the
switch check. Prints one line per check and WELLEPROBE_OK / WELLEPROBE_FAIL."""
import json, os, shutil, subprocess, sys, tempfile
HOME = os.path.expanduser("~/mgd")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.environ.get("MGD_ASSETS", os.path.expanduser("~/mgd-stage/from-vps"))
BASE = os.environ.get("WELLE_IMG", os.path.join(HOME, "eos", "rootfs-mgd.welle.img"))
GUEST = r'''
import os, subprocess, sys, json, time
def say(n, ok, d=""):
    sys.stdout.write("WP %s %s %s\n" % (n, "PASS" if ok else "FAIL", d)); sys.stdout.flush()
os.system("mount -t proc proc /proc; mount -t tmpfs tmpfs /tmp; mkdir -p /home/mg; mount -t ext4 /dev/vdc /home/mg; ip link set lo up")
env = dict(os.environ, PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", HOME="/tmp/h", PYTHONDONTWRITEBYTECODE="1", MGD_HOME_DIR="/tmp/h", MGD_TEST_SCHEMA_DB="/home/mg/schema.db", MGD_IMPROVER_TOOL="/home/mg/.claude/star/tools/frank3_improver.py")
os.makedirs("/tmp/h", exist_ok=True)
say("mounted_home", os.path.ismount("/home/mg"), "")
r = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, env=env)
say("ffmpeg_version", r.returncode == 0 and r.stdout.startswith("ffmpeg version"), r.stdout.splitlines()[0][:50] if r.stdout else r.stderr[-150:])
r = subprocess.run(["python3", "-c", "import mgd_kanaele, mgd_inhalt, mgd_vorfilter, mgd_kamera, mgd_improver; print('imports ok')"], capture_output=True, text=True, env=env, cwd="/opt/mgd")
say("import_kanaele_inhalt_vorfilter", r.returncode == 0 and "imports ok" in r.stdout, (r.stdout + r.stderr)[-200:])
r = subprocess.run(["python3", "-c", "import py_compile;py_compile.compile('/opt/mgd/mgd-gui.py', cfile='/tmp/g.pyc', doraise=True);print('compiled')"], capture_output=True, text=True, env=env)
say("mgd_gui_compiles", "compiled" in r.stdout, r.stderr[-200:])
code = """
import sys; sys.path.insert(0, '/opt/mgd')
import mgd_vorfilter
kv = {}
vf = mgd_vorfilter.bauen('/home/mg/.machine-god/vorfilter', kv.get, kv.__setitem__)
st = vf.status()
print('SWITCH', st['mund'], st['verlauf'], st['aus'])
"""
r = subprocess.run(["python3", "-c", code], capture_output=True, text=True, env=env)
say("switches_mund_verlauf_on_aus_off", "SWITCH True True False" in r.stdout, (r.stdout + r.stderr)[-200:])
say("kamera_inert_not_enabled", os.path.isfile("/etc/systemd/system/mgd-kamera.service") and not os.path.lexists("/etc/systemd/system/multi-user.target.wants/mgd-kamera.service") and not os.path.exists("/home/mg/.mgd/kamera/AN"), "")
say("improver_timer_linked", os.path.islink("/etc/systemd/system/timers.target.wants/mgd-improver.timer") and os.path.isfile("/etc/systemd/system/mgd-improver.service"), "")
r = subprocess.run(["python3", "/opt/mgd/mgd_hooks_probe.py", "--live", "--settings", "/home/mg/.claude/settings.json"], capture_output=True, text=True, env=env, cwd="/opt/mgd", timeout=900)
last = (r.stdout.strip().splitlines() or [""])[-1]
say("hooks_probe", r.returncode == 0 and " BLOCK=0, ERR=0, TIMEOUT=0, BADJSON=0" in last, last[:140] + " rc=%d %s" % (r.returncode, r.stderr[-120:]))
tests = sorted(f for f in os.listdir("/opt/mgd") if f.startswith("test_") and f.endswith(".py"))
for t in tests:
    t0 = time.time()
    try:
        r = subprocess.run(["python3", "-I", "/opt/mgd/" + t] if False else ["python3", "/opt/mgd/" + t], capture_output=True, text=True, env=env, cwd="/opt/mgd", timeout=420)
        out = r.stdout
        fails = []
        if "{" in out:
            try:
                d = json.loads(out[out.index("{"):out.rindex("}") + 1])
                fails = [k for k, v in d.items() if isinstance(v, list) and v and v[0] != "PASS"]
                n = len(d)
            except ValueError:
                n = -1
        else:
            n = -1
        say("test:" + t, r.returncode == 0 and not fails, "rc=%d n=%d fails=%s %.0fs %s" % (r.returncode, n, fails[:3], time.time() - t0, " | ".join(((r.stderr or "") + out)[-600:].split("\\n"))[-420:] if (r.returncode or fails) else ""))
    except subprocess.TimeoutExpired:
        say("test:" + t, False, "TIMEOUT")
say("done", True)
os.system("poweroff -f || true")
'''
def main():
    work = tempfile.mkdtemp(prefix="welleprobe-")
    try:
        os.makedirs(os.path.join(work, "disk"))
        open(os.path.join(work, "disk", "probe.py"), "w").write(open(os.environ["WELLE_GUEST_FILE"]).read() if os.environ.get("WELLE_GUEST_FILE") else GUEST)   # WELLE_GUEST_FILE = ad-hoc diagnosis script
        img = os.path.join(work, "probe.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", os.path.join(work, "disk"), img, "8M"], check=True)
        # small TEST data disk: staged hook settings (as sync() will now build them) + the two switch files
        tree = os.path.join(work, "data")
        os.makedirs(os.path.join(tree, ".claude")); os.makedirs(os.path.join(tree, ".machine-god", "vorfilter"))
        sys.path.insert(0, os.path.join(ROOT, "sync"))
        sys.dont_write_bytecode = True
        import mgd_sync
        s, _, _, _ = mgd_sync.filter_settings()
        json.dump(s, open(os.path.join(tree, ".claude", "settings.json"), "w"))
        for sub in ("hooks", "star"):      # the kept (non-ported) hooks and the improver tool live in the staged home, as in the real data.img after sync
            src = os.path.join(HOME, "stage", "home-mg", ".claude", sub)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(tree, ".claude", sub), symlinks=True)
        subprocess.run([sys.executable, os.path.join(ROOT, "sync", "mgd_brain.py"), "db", os.path.join(tree, "schema.db")], check=True, capture_output=True)   # schema-only scratch DB for test_mgd_improver (never the host DB)
        for fl in ("MUND_AN", "VERLAUF_AN"):
            open(os.path.join(tree, ".machine-god", "vorfilter", fl), "w").close()
        data = os.path.join(work, "data.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", tree, data, "256M"], check=True)
        ov = os.path.join(work, "ov.qcow2")
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", BASE, "-F", "raw", ov], check=True)
        accel = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
        con = os.path.join(work, "console.log")
        cmd = ["qemu-system-x86_64", "-name", "mgd-welleprobe", "-machine", "q35"] + accel + ["-smp", "2", "-m", "1536", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-no-reboot",
               "-kernel", os.path.join(ASSETS, "eos", "vmlinuz"), "-initrd", os.path.join(ASSETS, "eos", "initrd.img"),
               "-append", "console=ttyS0 root=/dev/vda rw rootfstype=ext4 panic=-1 loglevel=3 net.ifnames=0 ipv6.disable=1 init=/usr/bin/python3 -- -I -c \"import os;os.system('mount -t proc proc /proc;mkdir -p /mnt;mount -t ext4 -o ro /dev/vdb /mnt');exec(open('/mnt/probe.py').read())\"",
               "-drive", "file=%s,if=none,id=d0,format=qcow2,cache=unsafe" % ov, "-device", "virtio-blk-pci,drive=d0",
               "-drive", "file=%s,if=none,id=d1,format=raw" % img, "-device", "virtio-blk-pci,drive=d1",
               "-drive", "file=%s,if=none,id=d2,format=raw" % data, "-device", "virtio-blk-pci,drive=d2",
               "-nic", "none", "-serial", "file:" + con]
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            p.wait(timeout=int(os.environ.get("PROBE_TIMEOUT", "2400")))
        except subprocess.TimeoutExpired:
            p.kill()
        log = open(con, errors="replace").read()
        lines = [l for l in log.splitlines() if l.startswith("WP ")]
        for l in lines:
            print(l[:260])
        ok = bool(lines) and all(" PASS" in l for l in lines) and lines[-1].startswith("WP done")
        if not ok:
            print(log[-1500:])
        print("WELLEPROBE_OK" if ok else "WELLEPROBE_FAIL")
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
sys.exit(main())
