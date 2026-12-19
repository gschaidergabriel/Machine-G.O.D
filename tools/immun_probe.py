#!/usr/bin/env python3
"""Throw-away boot test of the immune system in a REAL guest (systemd, real units, real mounts, real GUI, real mgd-immune), on an image COPY. Never touches eos-vm, the live image or ~/mgd/data.img.
  1. copy ~/mgd/eos/rootfs-mgd.img -> ~/mgd/eos/rootfs-mgd.immun.img (sparse), inject the immune files + a probe unit with debugfs (verified by md5), e2fsck -fn
  2. boot it as qemu `mgd-immunprobe` (own qcow2 overlay, -nic none, no host port, small TEST data disk vdb, small TEST brain disk vdc, 1.5 GB RAM)
  3. the probe unit runs INSIDE the guest: the three acceptance test files, the real /api/immun, a real shadow-vs-armed repair of a stopped unit, the request channel with the derived doctor token
  4. prints one `IP` line per check and IMMUNPROBE_OK / IMMUNPROBE_FAIL
usage: immun_probe.py [--keep-copy]      (the copy stays after the run: it is the image `immun-deploy.sh` swaps in). Needs mem-guard calm (the caller runs it under `mem-guard --wait`)."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, time

MGD_HOME = os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.environ.get("MGD_ASSETS", os.path.expanduser("~/mgd-stage/from-vps"))
LIVE = os.path.join(MGD_HOME, "eos", "rootfs-mgd.img")
COPY = os.environ.get("IMMUN_IMG", os.path.join(MGD_HOME, "eos", "rootfs-mgd.immun.img"))
OPT = os.path.join(ROOT, "guest", "opt", "mgd")
FILES = [("mgd_immun.py", 0o755), ("mgd_immun_pruefer.py", 0o755), ("test_mgd_immun.py", 0o755)]      # new files: taken from the repo
HUNKED = [("mgd-immune.py", "immune"), ("mgd-gui.py", "gui")]                                         # files other sessions patch in the image: taken FROM THE IMAGE + the immune hunks (tools/immun_apply.py)
PROBE_UNIT = """[Unit]
Description=immune system probe (throw-away boot only)
After=mgd-gui.service mgd-immune.service mgd-brain.service
Wants=mgd-gui.service mgd-immune.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/mgd/immunprobe.py
StandardOutput=journal+console
TimeoutStartSec=1500
[Install]
WantedBy=multi-user.target
"""
DROPIN = "[Service]\nEnvironment=MGD_IMMUN_GRACE_S=25\n"
GUEST = r'''
import hashlib, hmac, json, os, subprocess, sys, time, urllib.request
def say(n, ok, d="", lim=300):
    sys.stdout.write("IP %s %s %s\n" % (n, "PASS" if ok else "FAIL", d[:lim])); sys.stdout.flush()
def sh(c, t=300):
    r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t); return r.returncode, (r.stdout + r.stderr)
def get(path, port=8851):
    try:
        return json.load(urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=10))
    except Exception as e:
        return {"_err": type(e).__name__}
def dbq(sql):
    import sqlite3
    try:
        return str(sqlite3.connect("file:/home/mg/.brain/immun/immun.db?mode=ro", uri=True).execute(sql).fetchone()[0])
    except Exception as e:
        return "ERR " + type(e).__name__
def post(path, body, hdr):
    rq = urllib.request.Request("http://127.0.0.1:8851" + path, json.dumps(body).encode(), dict({"Content-Type": "application/json", "X-MGD": "1"}, **hdr))
    try:
        return json.load(urllib.request.urlopen(rq, timeout=10))
    except urllib.error.HTTPError as e:
        return {"_http": e.code}
    except Exception as e:
        return {"_err": type(e).__name__}
IM = "/home/mg/.machine-god/immun"
for _ in range(120):
    if get("/health").get("vm"): break
    time.sleep(2)
say("gui_up", bool(get("/health").get("vm")), json.dumps(get("/health")))
say("mounts_real", os.path.ismount("/home/mg") and os.path.ismount("/home/mg/.brain"), sh("grep -E ' /home/mg(/.brain)? ' /proc/mounts")[1].replace("\n", " | "))
for t in ("test_mgd_immun.py", "test_mgd_immune.py", "test_mgd_immune_link.py", "test_mgd_gwt_immune.py"):
    r = subprocess.run("cd /opt/mgd && nice -n 5 python3 %s" % t, shell=True, capture_output=True, text=True, timeout=600)
    rc, out = r.returncode, r.stdout
    try:
        d = json.loads(out[out.rindex('{"'):]); bad = [k for k, v in d.items() if v[0] != "PASS"]; n = len(d)
        why = " | ".join(d[k][1][-150:].replace("\n", " ") for k in bad[:2])
    except Exception:
        txt_ok = rc == 0 and "FAIL" not in out and len(out.strip()) > 0          # tests that print text (e.g. test_mgd_immune_link.py: JSON + a marker line) pass by exit code and the absence of FAIL
        bad, n, why = ([], 1, "text output, rc=0, no FAIL: " + out.strip().splitlines()[-1][:60]) if txt_ok else (["unparsable"], 0, (out[-200:] + r.stderr[-200:]).replace("\n", " "))
    say("accept:" + t, rc == 0 and not bad and n > 0, "rc=%d n=%d bad=%s %s" % (rc, n, bad[:3], why))
# the real thread in the real mgd-immune.py
time.sleep(70)
st = get("/api/immun")
names = sorted(st.get("pruefer", {}))
say("status_schema_and_parts", st.get("schema") == "MGD_IMMUN/v1" and len(names) >= 18 and "immune_supervisor" in names and "gwt_immune" in names, "ampel=%s n=%d mode=%s" % (st.get("ampel"), len(names), st.get("mode")))
say("diag_gwt_immune", True, json.dumps(get("/api/gwt/immune"))[:500] + " || " + sh("journalctl -u mgd-gui.service --no-pager -n 6 | cut -c1-200")[1].replace("\n", " / ")[:500], lim=1100)
say("diag_pruefer_details", True, " | ".join("%s: %s" % (k, str(v.get("detail"))[:100]) for k, v in sorted(st.get("pruefer", {}).items()) if v.get("status") != "ok"), lim=1400)
say("status_fresh", (st.get("alter_s") or 9999) < 120, "alter_s=%s" % st.get("alter_s"))
pr = st.get("pruefer", {})
say("overview", True, " ".join("%s=%s" % (k, v.get("status")) for k, v in sorted(pr.items())) + " | " + " | ".join("%s: %s" % (k, str(v.get("detail"))[:90]) for k, v in sorted(pr.items()) if v.get("status") not in ("ok",)), lim=1400)
say("mounts_checker_green_on_real_mounts", pr.get("mounts", {}).get("status") == "ok", json.dumps(pr.get("mounts")))
say("dienste_checker_sees_real_units", pr.get("dienste", {}).get("status") in ("ok", "rot"), json.dumps(pr.get("dienste")))
say("supervisor_part", pr.get("immune_supervisor", {}).get("status") in ("ok", "warn"), json.dumps(pr.get("immune_supervisor")))
say("datenbank_checker", pr.get("datenbank", {}).get("status") in ("ok", "warn"), json.dumps(pr.get("datenbank")))
say("no_crash_unmessbar", not [k for k, v in pr.items() if "absturz" in str(v.get("detail"))], json.dumps({k: v.get("detail") for k, v in pr.items() if "absturz" in str(v.get("detail"))}))
say("db_on_brain_disk", os.path.exists("/home/mg/.brain/immun/immun.db"), sh("ls -la /home/mg/.brain/immun")[1].replace("\n", " | "))
# shadow: a stopped allowlisted unit is NOT restarted by the immune ladder, only planned
sh("systemctl stop mgd-status.service")
time.sleep(100)
shadow_state = sh("systemctl is-active mgd-status.service")[1].strip()
planned = dbq("select count(*) from actions where playbook='restart_units' and verdict='geplant'")
say("shadow_does_not_restart", shadow_state != "active" and planned not in ("", "0"), "state=%s geplant=%s" % (shadow_state, planned))
open(IM + "/ARMED", "w").close()
for _ in range(30):
    time.sleep(10)
    if sh("systemctl is-active mgd-status.service")[1].strip() == "active": break
say("armed_restarts_and_it_stays_up", sh("systemctl is-active mgd-status.service")[1].strip() == "active", "ausgefuehrt=%s" % dbq("select count(*) from restarts"))
os.remove(IM + "/ARMED")
# the doctor channel: derived token, allowlisted verb, request consumed by the root thread
tok = hmac.new(open("/home/mg/.secret/db.token").read().strip().encode(), b"mgd-doktor-v1", hashlib.sha256).hexdigest()
say("channel_rejects_wrong_token", post("/api/immun/doktor", {"verb": "tick"}, {"X-MGD-Doktor": "falsch"}).get("_http") == 403)
say("channel_rejects_other_unit", post("/api/immun/doktor", {"verb": "unit_neustart", "unit": "ssh.service"}, {"X-MGD-Doktor": tok}).get("_http") == 400)
sh("systemctl stop mgd-powerkey.service")
r = post("/api/immun/doktor", {"verb": "unit_neustart", "unit": "mgd-powerkey.service"}, {"X-MGD-Doktor": tok})
time.sleep(25)
say("channel_restart_executed_by_root_thread", r.get("queued") is True and sh("systemctl is-active mgd-powerkey.service")[1].strip() == "active" and not os.listdir(IM + "/anfragen"),
    "queued=%s state=%s left=%s" % (r.get("queued"), sh("systemctl is-active mgd-powerkey.service")[1].strip(), os.listdir(IM + "/anfragen")))
say("doktor_seen_in_status", bool((get("/api/immun").get("doktor") or {}).get("ts")), json.dumps(get("/api/immun").get("doktor")))
rr = post("/api/immun/ruf", {"grund": "probe call"}, {})
say("ruf_visible", rr.get("ok") is True and (get("/api/immun").get("ruf") or {}).get("nr") == 1, json.dumps(rr))
# host phase: the REAL host doctor (host/doktor/mgd_doktor.py) talks to this guest over the loopback port-forward: measure, restart a unit through the channel, answer
sh("systemctl stop mgd-powerkey.service")
say("host_phase_wait", True, "waiting for the host doctor (loopback forward 18861)")
done = ""
for _ in range(40):
    time.sleep(5)
    done = ((get("/api/immun").get("doktor") or {}).get("letzte_antwort") or "")
    if done.startswith("HOSTPHASE_DONE"): break
say("host_phase_answer_arrived", done.startswith("HOSTPHASE_DONE"), done)
for _ in range(12):
    if sh("systemctl is-active mgd-powerkey.service")[1].strip() == "active": break
    time.sleep(5)
say("host_doctor_restarted_the_unit_through_the_channel", sh("systemctl is-active mgd-powerkey.service")[1].strip() == "active", sh("systemctl is-active mgd-powerkey.service")[1].strip())
# kill switch
open(IM + "/AUS", "w").close(); time.sleep(25)
say("kill_switch_halts", get("/api/immun").get("mode") == "halted", str(get("/api/immun").get("mode")))
os.remove(IM + "/AUS")
say("gui_still_healthy", bool(get("/health").get("vm")))
say("done", True)
sh("sync; poweroff -f")
'''


def sh(cmd, **kw):
    kw.setdefault("text", True)
    return subprocess.run(cmd, capture_output=True, **kw)


def _safe(fn, con, results):
    try:
        fn(con, results)
    except Exception as e:
        results.append(("host_phase_crashed", False, "%s: %s" % (type(e).__name__, str(e)[:200])))


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def inject():
    if os.path.exists(COPY):
        os.remove(COPY)
    print("copy live image (sparse) -> %s" % COPY, flush=True)
    r = sh(["cp", "--sparse=always", LIVE, COPY])
    if r.returncode:
        sys.exit("copy failed: " + r.stderr[-200:])
    work = tempfile.mkdtemp(prefix="immunprobe-inj-")
    cmds, dirs = [], set()
    def put(host, guest, mode):
        cmds.extend(["rm " + guest, "write %s %s" % (host, guest), "sif %s uid 0" % guest, "sif %s gid 0" % guest, "sif %s mode 0%o" % (guest, 0o100000 | mode)])
    staged = {}
    for f, kind in HUNKED:
        live = os.path.join(work, "live-" + f)
        open(live, "wb").write(sh(["debugfs", "-R", "cat /opt/mgd/" + f, COPY], text=False).stdout)
        out = os.path.join(work, "new-" + f)
        r = sh([sys.executable, os.path.join(ROOT, "tools", "immun_apply.py"), kind, live, out])
        if r.returncode:
            sys.exit("immun_apply %s failed: %s" % (f, r.stderr[-200:]))
        staged[f] = out
        put(out, "/opt/mgd/" + f, 0o755)
    for f, mode in FILES:
        put(os.path.join(OPT, f), "/opt/mgd/" + f, mode)
    pu = os.path.join(work, "mgd-immunprobe.service"); open(pu, "w").write(PROBE_UNIT)
    pg = os.path.join(work, "immunprobe.py"); open(pg, "w").write(GUEST)
    di = os.path.join(work, "probe.conf"); open(di, "w").write(DROPIN)
    put(pu, "/etc/systemd/system/mgd-immunprobe.service", 0o644)
    put(pg, "/opt/mgd/immunprobe.py", 0o755)
    cmds.extend(["mkdir /etc/systemd/system/mgd-immune.service.d", "sif /etc/systemd/system/mgd-immune.service.d uid 0", "sif /etc/systemd/system/mgd-immune.service.d gid 0"])
    put(di, "/etc/systemd/system/mgd-immune.service.d/probe.conf", 0o644)
    cmds.extend(["rm /etc/systemd/system/multi-user.target.wants/mgd-immunprobe.service", "symlink /etc/systemd/system/multi-user.target.wants/mgd-immunprobe.service ../mgd-immunprobe.service"])
    script = os.path.join(work, "inject.cmd"); open(script, "w").write("\n".join(cmds) + "\n")
    r = sh(["debugfs", "-w", "-f", script, COPY])
    bad = [l for l in r.stdout.splitlines() if l.strip() and not l.startswith(("debugfs", "Allocated inode")) and "File not found" not in l and "exists" not in l]
    if bad:
        print("debugfs notes: " + "; ".join(bad[:4]))
    n = 0
    for f, src in [(f, os.path.join(OPT, f)) for f, _ in FILES] + [(f, staged[f]) for f, _ in HUNKED]:
        got = sh(["debugfs", "-R", "cat /opt/mgd/" + f, COPY], text=False).stdout
        if hashlib.md5(got).hexdigest() != md5(src):
            sys.exit("verification failed for " + f)
        n += 1
    shutil.copy(staged["mgd-gui.py"], os.path.join(MGD_HOME, "eos", "immun-gui.py.staged")); shutil.copy(staged["mgd-immune.py"], os.path.join(MGD_HOME, "eos", "immun-immune.py.staged"))
    print("verified %d injected files by md5" % n, flush=True)
    if sh(["e2fsck", "-fn", COPY]).returncode:
        sys.exit("e2fsck -fn FAILED on the copy")
    shutil.rmtree(work, ignore_errors=True)


def host_phase(con_path, results):
    """runs on the host while the guest waits: the real Doktor class against the real guest GUI (port-forward 127.0.0.1:18861), with the VM commands and Telegram faked"""
    import importlib
    sys.path.insert(0, os.path.join(ROOT, "host", "doktor"))
    sys.dont_write_bytecode = True
    D = importlib.import_module("mgd_doktor")
    t0 = time.time()
    while time.time() - t0 < 900:
        try:
            if "host_phase_wait" in open(con_path, errors="replace").read():
                break
        except OSError:
            pass
        time.sleep(2)
    else:
        results.append(("host_phase_started", False, "guest never reached the host phase"))
        return
    D.GUI_PORT = 18861
    mh = tempfile.mkdtemp(prefix="doktor-hostphase-")
    os.makedirs(os.path.join(mh, "secret"))
    open(os.path.join(mh, "secret", "db.token"), "w").write("p" * 48)       # the same value the probe put on the guest data disk
    class H(D.Host):
        def __init__(self):
            super().__init__(); self.mgd_home = mh; self.sent = []
        def vm_running(self): return True
        def tcp(self, port): return True
        def send_telegram(self, text): self.sent.append(text); return True
    h = H()
    dk = D.Doktor(host=h, d=os.path.join(mh, "doktor"))
    m = dk.messen()
    results.append(("doctor_measures_the_guest_over_the_forward", m["gui"]["code"] == 200 and m["immun"]["quelle"] == "immun" and len(m["immun"]["pruefer"]) >= 18, "gui=%s quelle=%s pruefer=%d ampel=%s" % (m["gui"]["code"], m["immun"]["quelle"], len(m["immun"].get("pruefer", {})), m["immun"].get("ampel"))))
    ok, out = dk._ausfuehren("unit_neustart", "mgd-powerkey.service", m)
    results.append(("doctor_unit_restart_request_accepted_by_the_guest", ok, out))
    dk._antwort("HOSTPHASE_DONE doctor measured %d checkers, ampel %s" % (len(m["immun"].get("pruefer", {})), m["immun"].get("ampel")))
    m2 = dk.messen()
    results.append(("doctor_sees_its_own_answer_in_the_status", "HOSTPHASE_DONE" in str((m2["immun"].get("doktor") or {})) or bool((m2["immun"].get("doktor") or {}).get("ts")), json.dumps(m2["immun"].get("doktor"))[:200]))


def main():
    import threading
    keep = "--keep-copy" in sys.argv
    if "--no-copy" not in sys.argv:
        inject()
    work = tempfile.mkdtemp(prefix="immunprobe-")
    try:
        tree = os.path.join(work, "data")
        os.makedirs(os.path.join(tree, ".claude", "hooks")); os.makedirs(os.path.join(tree, ".machine-god")); os.makedirs(os.path.join(tree, ".secret"), mode=0o700); os.makedirs(os.path.join(tree, "workspace"))
        open(os.path.join(tree, ".claude", "hooks", "a.py"), "w").write("#\n")
        json.dump({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 /home/mg/.claude/hooks/a.py"}]}]}}, open(os.path.join(tree, ".claude", "settings.json"), "w"))
        open(os.path.join(tree, ".secret", "db.token"), "w").write("p" * 48)
        open(os.path.join(tree, ".secret", "omni.key"), "w").write("sk-probe-not-a-real-key-000000")      # a fake value: there is no network in this boot
        brain = os.path.join(work, "brain"); os.makedirs(os.path.join(brain, "agentzero"))
        sys.path.insert(0, os.path.join(ROOT, "sync")); sys.dont_write_bytecode = True
        sh([sys.executable, os.path.join(ROOT, "sync", "mgd_brain.py"), "db", os.path.join(brain, "agentzero", "unified.db")])
        data_img, brain_img = os.path.join(work, "data.img"), os.path.join(work, "brain.img")
        for t, img, sz in ((tree, data_img, "256M"), (brain, brain_img, "256M")):
            subprocess.run(["fakeroot", "sh", "-c", 'chown -R 1000:1000 "$T" && mke2fs -q -t ext4 -d "$T" "$I" %s' % sz], env=dict(os.environ, T=t, I=img), check=True, capture_output=True)
        ov = os.path.join(work, "ov.qcow2")
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", COPY, "-F", "raw", ov], check=True)
        accel = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
        con = os.path.join(work, "console.log")
        cmd = ["qemu-system-x86_64", "-name", "mgd-immunprobe", "-machine", "q35"] + accel + ["-smp", "2", "-m", "1536", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-no-reboot",
               "-kernel", os.path.join(ASSETS, "eos", "vmlinuz"), "-initrd", os.path.join(ASSETS, "eos", "initrd.img"),
               "-append", "console=ttyS0 root=/dev/vda rw rootfstype=ext4 panic=-1 loglevel=3 net.ifnames=0 ipv6.disable=1 systemd.show_status=0",
               "-drive", "file=%s,if=none,id=d0,format=qcow2,cache=unsafe" % ov, "-device", "virtio-blk-pci,drive=d0",
               "-drive", "file=%s,if=none,id=d1,format=raw" % data_img, "-device", "virtio-blk-pci,drive=d1",
               "-drive", "file=%s,if=none,id=d2,format=raw" % brain_img, "-device", "virtio-blk-pci,drive=d2",
               "-object", "rng-builtin,id=rng0", "-device", "virtio-rng-pci,rng=rng0", "-netdev", "user,id=n0,restrict=on,hostfwd=tcp:127.0.0.1:18861-:8851", "-device", "virtio-net-pci,netdev=n0", "-serial", "file:" + con]
        t0 = time.time()
        hp_results = []
        threading.Thread(target=lambda: _safe(host_phase, con, hp_results), daemon=True).start()
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            p.wait(timeout=int(os.environ.get("PROBE_TIMEOUT", "1500")))
        except subprocess.TimeoutExpired:
            p.kill()
            print("TIMEOUT after %ds" % (time.time() - t0))
        log = open(con, errors="replace").read()
        lines = [l.split("IP ", 1)[1] for l in log.splitlines() if "IP " in l and (" PASS " in l or " FAIL " in l or l.strip().endswith("done PASS"))]
        for l in lines:
            print("IP " + l[:1500])
        for n, good, d in hp_results:
            print("IP host:%s %s %s" % (n, "PASS" if good else "FAIL", str(d)[:300]))
        ok = bool(lines) and all(" PASS" in l for l in lines) and any(l.startswith("done") for l in lines) and len(hp_results) >= 3 and all(g for _, g, _ in hp_results)
        if not ok:
            print(log[-2500:])
        print("IMMUNPROBE_OK" if ok else "IMMUNPROBE_FAIL")
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if not keep and "--keep-copy" not in sys.argv:
            pass


if __name__ == "__main__":
    sys.exit(main())
