#!/usr/bin/env python3
"""Throw-away boot test of the ffmpeg image COPY (~/mgd/eos/rootfs-mgd.ffmpeg.img). Own qemu (name mgd-ffprobe), own qcow2 overlay on the copy, no network (-nic none),
no port, never touches eos-vm or the live image. Guest (PID 1 = python3) runs: ffmpeg -version, makes a testsrc video, reads 64x36 gray raw frames via a pipe
(same command line as guest/opt/mgd/mgd_kamera.py ffmpeg_cmd with a file instead of RTSP). Prints FFPROBE_OK on success."""
import os, shutil, subprocess, sys, tempfile
HOME = os.path.expanduser("~/mgd")
ASSETS = os.environ.get("MGD_ASSETS", os.path.expanduser("~/mgd-stage/from-vps"))
BASE = os.environ.get("FF_IMG", os.path.join(HOME, "eos", "rootfs-mgd.ffmpeg.img"))
GUEST = r'''
import os, subprocess, sys
def say(n, ok, d=""):
    sys.stdout.write("FFPROBE %s %s %s\n" % (n, "PASS" if ok else "FAIL", d)); sys.stdout.flush()
os.system("mount -t proc proc /proc; mount -t tmpfs tmpfs /tmp")
env = dict(os.environ, PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", HOME="/tmp")
r = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, env=env)
say("ffmpeg_version", r.returncode == 0 and r.stdout.startswith("ffmpeg version"), r.stdout.splitlines()[0][:60] if r.stdout else r.stderr[-200:])
r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=3", "-pix_fmt", "yuv420p", "/tmp/test.mp4"], capture_output=True, text=True, env=env)
say("make_testvideo", r.returncode == 0 and os.path.getsize("/tmp/test.mp4") > 1000, r.stderr[-200:])
c = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", "/tmp/test.mp4", "-an", "-vf", "fps=2,scale=64:36,format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
p = subprocess.run(c, capture_output=True, env=env)
n = 64 * 36
say("raw_gray_frames", p.returncode == 0 and len(p.stdout) >= 4 * n and len(p.stdout) % n == 0, "bytes=%d frames=%d rc=%d %s" % (len(p.stdout), len(p.stdout) // n, p.returncode, p.stderr[-150:]))
say("frames_not_flat", len(set(p.stdout[:n])) > 3, "distinct=%d" % len(set(p.stdout[:n])))
r = subprocess.run(["ffmpeg", "-hide_banner", "-formats"], capture_output=True, text=True, env=env)
say("rtsp_demuxer", any(l.split()[1:2] == ["rtsp"] and "D" in l.split()[0] for l in r.stdout.splitlines() if len(l.split()) > 1), "")
r = subprocess.run(["ffmpeg", "-hide_banner", "-protocols"], capture_output=True, text=True, env=env)
say("tcp_protocol", "\n  tcp\n" in r.stdout, "")
say("done", True)
os.system("sync; echo o > /proc/sysrq-trigger" if False else "poweroff -f || true")
'''
def main():
    work = tempfile.mkdtemp(prefix="ffprobe-")
    try:
        os.makedirs(os.path.join(work, "disk"))
        open(os.path.join(work, "disk", "probe.py"), "w").write(GUEST)
        img = os.path.join(work, "probe.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", os.path.join(work, "disk"), img, "8M"], check=True)
        ov = os.path.join(work, "ov.qcow2")
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", BASE, "-F", "raw", ov], check=True)
        accel = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
        con = os.path.join(work, "console.log")
        cmd = ["qemu-system-x86_64", "-name", "mgd-ffprobe", "-machine", "q35"] + accel + ["-smp", "1", "-m", "768", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-no-reboot",
               "-kernel", os.path.join(ASSETS, "eos", "vmlinuz"), "-initrd", os.path.join(ASSETS, "eos", "initrd.img"),
               "-append", "console=ttyS0 root=/dev/vda rw rootfstype=ext4 panic=-1 loglevel=3 net.ifnames=0 ipv6.disable=1 init=/usr/bin/python3 -- -I -c \"import os;os.system('mount -t proc proc /proc;mkdir -p /mnt;mount -t ext4 -o ro /dev/vdb /mnt');exec(open('/mnt/probe.py').read())\"",
               "-drive", "file=%s,if=none,id=d0,format=qcow2,cache=unsafe" % ov, "-device", "virtio-blk-pci,drive=d0",
               "-drive", "file=%s,if=none,id=d1,format=raw" % img, "-device", "virtio-blk-pci,drive=d1",
               "-nic", "none", "-serial", "file:" + con]
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            p.wait(timeout=int(os.environ.get("PROBE_TIMEOUT", "180")))
        except subprocess.TimeoutExpired:
            p.kill()
        log = open(con, errors="replace").read()
        lines = [l for l in log.splitlines() if l.startswith("FFPROBE ")]
        for l in lines:
            print(l[:200])
        ok = bool(lines) and all(" PASS" in l for l in lines) and lines[-1].startswith("FFPROBE done")
        if not ok:
            print(log[-1500:])
        print("FFPROBE_OK" if ok else "FFPROBE_FAIL")
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
sys.exit(main())
