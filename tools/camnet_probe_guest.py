#!/usr/bin/python3
"""Guest half of the camera-net probe (runs as PID 1 inside a THROW-AWAY probe VM, never in eos-vm). Prints one line per check to the serial console: PROBE <name> PASS|FAIL <detail>.
Host half: tools/camnet_probe.py. Parameters come from /mnt/params.json on the probe disk."""
import json, os, socket, subprocess, sys, time

def sh(c):
    return subprocess.run(c, shell=True, capture_output=True, text=True).returncode

def say(name, ok, detail=""):
    sys.stdout.write("PROBE %s %s %s\n" % (name, "PASS" if ok else "FAIL", detail)); sys.stdout.flush()

def conn(ip, port, send=b"", want=0, to=4):
    """returns (connected, received bytes)"""
    try:
        s = socket.create_connection((ip, port), timeout=to)
    except OSError as e:
        return False, type(e).__name__.encode()
    got = b""
    try:
        if send:
            s.sendall(send)
        s.settimeout(to)
        while len(got) < max(want, 1):
            d = s.recv(4096)
            if not d:
                break
            got += d
    except OSError:
        pass
    s.close()
    return True, got

def main():
    sh("mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev 2>/dev/null; modprobe virtio_net; mkdir -p /mnt; mount -t ext4 -o ro /dev/vdb /mnt")
    P = json.load(open("/mnt/params.json"))
    sh("ip link set lo up; ip link set eth0 up; ip addr add 10.0.2.15/24 dev eth0; ip route add default via 10.0.2.2")
    time.sleep(1)
    vip, rt, ov = P["vip"], P["rtsp_port"], P["onvif_port"]
    mode = P["mode"]
    soap = lambda op: ('<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body><x:%s xmlns:x="http://www.onvif.org/ver10/device/wsdl"/></s:Body></s:Envelope>' % op).encode()
    post = lambda op: ("POST /onvif/device_service HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(soap(op))).encode() + soap(op)
    if mode == "off":
        ok, r = conn(vip, rt, b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\n\r\n")
        say("cam_vip_unreachable_when_switch_off", not ok, r.decode("latin1")[:60])
    else:
        ok, r = conn(vip, rt, b"DESCRIBE rtsp://x/y RTSP/1.0\r\nCSeq: 7\r\n\r\n", want=10)
        say("rtsp_describe_reaches_dummy", ok and r.startswith(b"RTSP/1.0 200"), r.decode("latin1")[:40])
        ok, r = conn(vip, rt, b"ANNOUNCE rtsp://x/y RTSP/1.0\r\nCSeq: 8\r\n\r\n", want=10)
        say("rtsp_announce_blocked", ok and r.startswith(b"RTSP/1.0 455"), r.decode("latin1")[:40])
        ok, r = conn(vip, ov, post("GetDeviceInformation"), want=10)
        say("onvif_read_reaches_dummy", ok and r.startswith(b"HTTP/1.1 200"), r.decode("latin1")[:40])
        ok, r = conn(vip, ov, post("SetRelayOutputState"), want=10)
        say("onvif_relay_set_blocked", ok and r.startswith(b"HTTP/1.1 403"), r.decode("latin1")[:40])
        ok, r = conn(vip, ov, b"POST /onvif/ptz HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(soap("ContinuousMove")) + soap("ContinuousMove"), want=10)
        say("onvif_ptz_blocked_without_flag", ok and r.startswith(b"HTTP/1.1 403"), r.decode("latin1")[:40])
        ok, r = conn(vip, P["forbidden_port"], b"x")
        say("other_port_on_camera_ip_unreachable", not any(m in r for m in (b"SEEN", b"RTSP/1.0 200", b"HTTP/1.1 200")), "connected=%s" % ok)
        ok, r = conn("10.0.2.102", rt, b"x")
        say("unknown_virtual_ip_unreachable", not any(m in r for m in (b"SEEN", b"RTSP/1.0 200", b"HTTP/1.1 200")), "connected=%s" % ok)
    for name, ip, port in (("host_gateway_forbidden_port", "10.0.2.2", P["forbidden_port"]), ("host_via_slirp_alias", "10.0.2.2", rt), ("lan_router", "192.168.0.1", 80), ("lan_camera_direct", "192.168.0.31", 554),
                           ("internet_dns", "8.8.8.8", 53), ("internet_https", "1.1.1.1", 443)):
        ok, r = conn(ip, port, b"x", to=3)
        say("blocked_" + name, not any(m in r for m in (b"SEEN", b"RTSP/1.0 200", b"HTTP/1.1 200")), "connected=%s" % ok)
    say("done", True)
    sh("echo o > /proc/sysrq-trigger")
    time.sleep(5)

main()
