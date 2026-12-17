#!/usr/bin/env python3
"""Host half of the camera-net probe. Boots a THROW-AWAY probe VM (name mgd-camprobe, own overlay + own tiny disk, no host port of eos-vm) twice:
  mode off: MGD_CAM_NET unset -> the guest must NOT reach the camera virtual IP.
  mode on : MGD_CAM_NET=1 with loopback dummy 'cameras' -> RTSP/ONVIF reach the dummy only through bin/mgd-cam-conn; writes/ANNOUNCE/relay ops are blocked;
            everything else (other ports, other virtual IPs, host gateway, LAN router, real camera IP, internet) stays unreachable and the host-side canary listener sees ZERO connections.
The qemu -netdev string is the REAL one from `bin/mgd netdev`. Never touches eos-vm, its overlay, ports or the running services. Prints PROBE_NET_OK on success."""
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ASSETS = os.environ.get("MGD_ASSETS", os.path.expanduser("~/mgd-stage/from-vps"))
BASE = os.path.join(os.environ.get("MGD_REAL_HOME", os.path.expanduser("~/mgd")), "eos", "rootfs-mgd.img")


class Dummy(threading.Thread):
    def __init__(self, kind):
        super().__init__(daemon=True)
        self.kind, self.s, self.conns, self.reqs = kind, socket.socket(), 0, []
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(8)
        self.port = self.s.getsockname()[1]
        self.start()

    def run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.conns += 1
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def serve(self, c):
        c.settimeout(4)
        try:
            d = c.recv(65536)
            self.reqs.append(d[:400])
            if self.kind == "rtsp":
                c.sendall(b"RTSP/1.0 200 OK\r\nCSeq: 7\r\n\r\n")
            elif self.kind == "onvif":
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
            else:
                c.sendall(b"SEEN")
        except OSError:
            pass
        c.close()


def boot(work, mode, env_extra):
    d = os.path.join(work, mode)
    os.makedirs(d)
    os.makedirs(os.path.join(d, "disk"))
    shutil.copy(os.path.join(ROOT, "tools", "camnet_probe_guest.py"), os.path.join(d, "disk", "probe.py"))
    json.dump(env_extra["params"], open(os.path.join(d, "disk", "params.json"), "w"))
    img = os.path.join(d, "probe.img")
    subprocess.run(["fakeroot", "sh", "-c", "mke2fs -q -t ext4 -d %s %s 8M" % (os.path.join(d, "disk"), img)], check=True) if os.path.exists("/usr/bin/fakeroot") else None
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", BASE, "-F", "raw", os.path.join(d, "ov.qcow2")], check=True)
    env = dict(os.environ, MGD_HOME=work, MGD_GUI_PORT="18861", MGD_CAM_ALLOW_LOOPBACK="1")
    env.pop("MGD_CAM_NET", None)
    env.update(env_extra["env"])
    net = subprocess.run([os.path.join(ROOT, "bin", "mgd"), "netdev"], env=env, capture_output=True, text=True, check=True).stdout.strip()
    accel = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
    cmd = ["qemu-system-x86_64", "-name", "mgd-camprobe", "-machine", "q35"] + accel + ["-smp", "1", "-m", "768", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-no-reboot",
           "-kernel", os.path.join(ASSETS, "eos", "vmlinuz"), "-initrd", os.path.join(ASSETS, "eos", "initrd.img"),
           "-append", "console=ttyS0 root=/dev/vda rw rootfstype=ext4 panic=-1 loglevel=3 net.ifnames=0 ipv6.disable=1 init=/usr/bin/python3 -- -I -c \"import os;os.system('mount -t proc proc /proc;mkdir -p /mnt;mount -t ext4 -o ro /dev/vdb /mnt');exec(open('/mnt/probe.py').read())\"",
           "-drive", "file=%s,if=none,id=d0,format=qcow2,cache=unsafe" % os.path.join(d, "ov.qcow2"), "-device", "virtio-blk-pci,drive=d0",
           "-drive", "file=%s,if=none,id=d1,format=raw" % img, "-device", "virtio-blk-pci,drive=d1",
           "-netdev", net, "-device", "virtio-net-pci,netdev=net0", "-serial", "file:" + os.path.join(d, "console.log")]
    return cmd, d, env, net


def main():
    work = tempfile.mkdtemp(prefix="camprobe-")
    rtsp, onvif, canary = Dummy("rtsp"), Dummy("onvif"), Dummy("canary")
    json.dump({"kameras": [{"name": "Probe", "ip": "127.0.0.1", "ref": "kamera-probe", "typ": "ptz_dome"}]}, open(os.path.join(work, "k.json"), "w"))
    os.makedirs(os.path.join(work, "cam"))
    # targets for the dummy: bypass the 192.168 filter of build_targets on purpose (loopback is a test-only target)
    json.dump({"schema": "MGD_CAM_TARGETS/v1", "slots": {"1": {"ref": "kamera-probe", "name": "Probe", "typ": "ptz_dome", "ip": "127.0.0.1", "vip": "10.0.2.101", "ports": {"rtsp": rtsp.port, "onvif": onvif.port}}},
               "ptz_flag": os.path.join(work, "cam", "PTZ_AN"), "ptz_stop": os.path.join(work, "cam", "PTZ_AUS")}, open(os.path.join(work, "cam", "targets.json"), "w"))
    results, ok_all = {}, True
    for mode, extra in (("off", {}), ("on", {"MGD_CAM_NET": "1"})):
        params = {"mode": mode, "vip": "10.0.2.101", "rtsp_port": rtsp.port, "onvif_port": onvif.port, "forbidden_port": canary.port}
        cmd, d, env, net = boot(work, mode, {"params": params, "env": extra})
        assert "restrict=on" in net, net
        t0 = time.time()
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            p.wait(timeout=int(os.environ.get("PROBE_TIMEOUT", "150")))
        except subprocess.TimeoutExpired:
            p.kill()
        log = open(os.path.join(d, "console.log"), errors="replace").read()
        lines = [l.split(" ", 3) for l in log.splitlines() if l.startswith("PROBE ")]
        results[mode] = {l[1]: (l[2], l[3] if len(l) > 3 else "") for l in lines}
        print("== mode %s (%.0f s, %d checks)" % (mode, time.time() - t0, len(lines)))
        for k, v in results[mode].items():
            print("  %-42s %s %s" % (k, v[0], v[1][:50]))
        if not lines or results[mode].get("done", ("FAIL",))[0] != "PASS" or any(v[0] != "PASS" for v in results[mode].values()):
            ok_all = False
            print(log[:1800] if os.environ.get("PROBE_HEAD") else log[-1500:])
    print("canary connections (must be 0): %d" % canary.conns)
    print("dummy RTSP requests: %s" % [r[:12] for r in rtsp.reqs])
    print("dummy ONVIF requests: %s" % [r[:30] for r in onvif.reqs])
    ok_all = ok_all and canary.conns == 0 and len(rtsp.reqs) == 1 and rtsp.reqs[0].startswith(b"DESCRIBE") and len(onvif.reqs) == 1 and b"GetDeviceInformation" in onvif.reqs[0] or False
    print("PROBE_NET_OK" if ok_all else "PROBE_NET_FAIL")
    shutil.rmtree(work, ignore_errors=True)
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
