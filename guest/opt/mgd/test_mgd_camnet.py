#!/usr/bin/env python3
"""Acceptance checks for bin/mgd-cam-conn: the host-side camera relay behind QEMU guestfwd (unit KAMERAS, Umzug 2026-12-09).
The VM may reach ONLY the listed camera IPs and ports; RTSP and ONVIF are filtered read-only (no audio push, no relay/aux, PTZ only with a flag file and a short timeout).
Written BEFORE the relay. Standalone: prints {check: [PASS|FAIL, detail]} JSON; pytest also works. No camera, no VM, no network beyond 127.0.0.1 dummies."""
import importlib.machinery, importlib.util, json, os, shutil, socket, subprocess, sys, tempfile, threading, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.path.abspath(os.path.join(HERE, "..", "..", "..", "bin", "mgd-cam-conn"))
KEEP = []


def load():
    ld = importlib.machinery.SourceFileLoader("mgd_cam_conn", RELAY)
    sp = importlib.util.spec_from_loader("mgd_cam_conn", ld)
    m = importlib.util.module_from_spec(sp)
    ld.exec_module(m)
    return m


C = load()


def tmp():
    d = tempfile.mkdtemp(prefix="camnet-")
    KEEP.append(d)
    return d


def soap(op, extra="", ns="tptz"):
    return ('<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Header/><s:Body><%s:%s xmlns:%s="http://www.onvif.org/ver20/ptz/wsdl">%s</%s:%s></s:Body></s:Envelope>'
            % (ns, op, ns, extra, ns, op)).encode()


def http(body, path="/onvif/device_service", method="POST"):
    return ("%s %s HTTP/1.1\r\nHost: 10.0.2.101\r\nContent-Type: application/soap+xml\r\nContent-Length: %d\r\n\r\n" % (method, path, len(body))).encode() + body


def rtsp(method, url="rtsp://10.0.2.101:554/cam/realmonitor?channel=1&subtype=1", cseq=1, extra=""):
    return ("%s %s RTSP/1.0\r\nCSeq: %d\r\n%s\r\n" % (method, url, cseq, extra)).encode()


def run(role, data, ptz=False, chunk=0):
    f = C.Filter(role, ptz_ok=lambda: ptz)
    fwd, rep, close = b"", b"", False
    pieces = [data[i:i + chunk] for i in range(0, len(data), chunk)] if chunk else [data]
    for p in pieces:
        a, b, c = f.feed(p)
        fwd, rep, close = fwd + a, rep + b, close or c
    return fwd, rep, close


def test_build_targets_has_no_secrets():
    d = tmp()
    src = os.path.join(d, "kameras.json")
    json.dump({"kameras": [
        {"name": "Garten", "ip": "192.168.0.31", "ref": "kamera-31", "typ": "ptz_dome"},
        {"name": "Reolink", "ip": "192.168.0.54", "ref": "kamera-54", "typ": "zoom_fix", "port_rtsp": 554, "port_onvif": 8000, "rtsp_pfad_haupt": "/SECRETPFAD1", "passwort": "GEHEIMXYZ"},
        {"name": "Boese", "ip": "8.8.8.8", "ref": "kamera-x", "typ": "ptz_dome"},
        {"name": "Loop", "ip": "127.0.0.1", "ref": "kamera-l", "typ": "ptz_dome"}]}, open(src, "w"))
    out = os.path.join(d, "targets.json")
    n = C.build_targets(src, out)
    t = json.load(open(out))
    txt = open(out).read()
    assert n == 2 and sorted(t["slots"]) == ["1", "2"], t
    assert "GEHEIMXYZ" not in txt and "SECRETPFAD1" not in txt and "passwort" not in txt.lower(), "secret leaked into targets"
    assert t["slots"]["1"]["ip"] == "192.168.0.31" and t["slots"]["1"]["ports"] == {"rtsp": 554, "onvif": 80}, t["slots"]["1"]   # Imou default: ONVIF on 80
    assert t["slots"]["2"]["ports"] == {"rtsp": 554, "onvif": 8000}, t["slots"]["2"]
    assert t["slots"]["1"]["vip"] == "10.0.2.101" and t["slots"]["2"]["vip"] == "10.0.2.102"
    assert (os.stat(out).st_mode & 0o777) in (0o640, 0o600), oct(os.stat(out).st_mode)


def test_target_policy():
    ok = C.target_ok
    assert ok("192.168.0.31", False) and ok("192.168.1.5", False)
    for bad in ("8.8.8.8", "10.0.2.2", "10.0.2.15", "169.254.1.1", "172.16.0.1", "0.0.0.0", "224.0.0.1", "127.0.0.1", "::1", "example.com", "192.168.0.31:80", ""):
        assert not ok(bad, False), bad
    assert ok("127.0.0.1", True) and not ok("8.8.8.8", True)    # loopback only for tests


def test_rtsp_read_methods_pass():
    for m in ("OPTIONS", "DESCRIBE", "SETUP", "PLAY", "PAUSE", "TEARDOWN", "GET_PARAMETER"):
        data = rtsp(m, extra="Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n" if m == "SETUP" else "")
        fwd, rep, close = run("rtsp", data)
        assert fwd == data and rep == b"" and not close, m


def test_rtsp_write_methods_denied():
    for m in ("ANNOUNCE", "RECORD", "SET_PARAMETER", "REDIRECT", "FOO"):
        fwd, rep, close = run("rtsp", rtsp(m))
        assert fwd == b"" and rep.startswith(b"RTSP/1.0 4") and b"CSeq: 1" in rep, (m, rep)


def test_rtsp_backchannel_and_record_denied():
    fwd, rep, _ = run("rtsp", rtsp("DESCRIBE", extra="Require: www.onvif.org/ver20/backchannel\r\n"))
    assert fwd == b"" and rep.startswith(b"RTSP/1.0 4"), rep
    fwd, rep, _ = run("rtsp", rtsp("SETUP", extra="Transport: RTP/AVP/TCP;unicast;interleaved=0-1;mode=record\r\n"))
    assert fwd == b"" and rep.startswith(b"RTSP/1.0 4"), rep


def test_rtsp_interleaved_frames_from_client():
    rtcp = b"$\x01\x00\x04abcd"          # channel 1 = RTCP receiver report, fine
    rtp = b"$\x00\x00\x04abcd"           # channel 0 = RTP from the client = audio push, never
    fwd, rep, close = run("rtsp", rtcp)
    assert fwd == rtcp and not close
    fwd, rep, close = run("rtsp", rtp)
    assert fwd == b"" and close
    fwd, rep, close = run("rtsp", rtcp + rtsp("PLAY"), chunk=1)   # byte by byte
    assert fwd == rtcp + rtsp("PLAY") and not close


def test_rtsp_oversize_header_closes():
    fwd, rep, close = run("rtsp", b"DESCRIBE rtsp://x RTSP/1.0\r\n" + b"X: " + b"a" * 40000)
    assert close and fwd == b""


def test_onvif_read_ops_pass():
    for op in ("GetProfiles", "GetStreamUri", "GetCapabilities", "GetSystemDateAndTime", "GetDeviceInformation", "GetStatus", "CreatePullPointSubscription", "PullMessages", "Renew", "Unsubscribe", "GetServices"):
        d = http(soap(op))
        fwd, rep, close = run("onvif", d)
        assert fwd == d and rep == b"" and not close, op
        fwd, rep, close = run("onvif", d, chunk=7)
        assert fwd == d and rep == b"", op + " fragmented"


def test_onvif_everything_else_denied():
    for op in ("SetRelayOutputState", "SetRelayOutputSettings", "SendAuxiliaryCommand", "SetSystemDateAndTime", "SystemReboot", "SetUser", "CreateUsers", "AbsoluteMove", "GotoPreset",
               "SetPreset", "SetImagingSettings", "SetAudioOutputConfiguration", "SetVideoEncoderConfiguration", "SetSynchronizationPoint", "StartFirmwareUpgrade", "SetHostname"):
        fwd, rep, close = run("onvif", http(soap(op)))
        assert fwd == b"" and rep.startswith(b"HTTP/1.1 403"), (op, rep[:40])


def test_onvif_ptz_needs_flag_and_timeout_and_stop_is_free():
    mv = lambda extra: http(soap("ContinuousMove", extra))
    ok_body = '<tptz:ProfileToken>p1</tptz:ProfileToken><tptz:Velocity><tt:PanTilt xmlns:tt="http://www.onvif.org/ver10/schema" x="0.3" y="0"/></tptz:Velocity><tptz:Timeout>PT2S</tptz:Timeout>'
    d = mv(ok_body)
    fwd, rep, _ = run("onvif", d, ptz=False)
    assert fwd == b"" and rep.startswith(b"HTTP/1.1 403"), "PTZ without flag must be denied"
    fwd, rep, _ = run("onvif", d, ptz=True)
    assert fwd == d, "PTZ with flag and PT2S must pass"
    no_to = mv('<tptz:ProfileToken>p1</tptz:ProfileToken><tptz:Velocity><tt:PanTilt xmlns:tt="x" x="0.3" y="0"/></tptz:Velocity>')
    assert run("onvif", no_to, ptz=True)[0] == b"", "no timeout: denied"
    long = mv(ok_body.replace("PT2S", "PT60S"))
    assert run("onvif", long, ptz=True)[0] == b"", "timeout above 5 s: denied"
    stop = http(soap("Stop", "<tptz:ProfileToken>p1</tptz:ProfileToken><tptz:PanTilt>true</tptz:PanTilt>"))
    assert run("onvif", stop, ptz=False)[0] == stop, "Stop is always allowed"


def test_onvif_path_and_method_policy():
    assert run("onvif", http(soap("GetProfiles"), path="/cgi-bin/configManager.cgi"))[0] == b""
    assert run("onvif", http(b"", path="/", method="GET"))[0] == b""
    assert run("onvif", http(soap("GetProfiles"), path="/onvif/../cgi-bin/x"))[0] == b""
    chunked = b"POST /onvif/device_service HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
    fwd, rep, close = run("onvif", chunked)
    assert fwd == b"" and close
    big = b"POST /onvif/device_service HTTP/1.1\r\nContent-Length: 99999999\r\n\r\n"
    fwd, rep, close = run("onvif", big)
    assert fwd == b"" and close


def test_ptz_flag_function():
    d = tmp()
    flag, aus = os.path.join(d, "PTZ_AN"), os.path.join(d, "PTZ_AUS")
    f = C.ptz_gate(flag, aus)
    assert f() is False
    open(flag, "w").close()
    assert f() is True
    open(aus, "w").close()
    assert f() is False, "the host stop file PTZ_AUS wins"


def serve_echo(tag=b""):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    got = []

    def th():
        c, _ = srv.accept()
        c.settimeout(3)
        try:
            while True:
                b = c.recv(4096)
                if not b:
                    break
                got.append(b)
                c.sendall(tag + b)
        except Exception:
            pass
        c.close()
    threading.Thread(target=th, daemon=True).start()
    return srv, got


def relay_proc(d, ip, port, role_port, env_extra=None, slot="1"):
    t = os.path.join(d, "targets.json")
    json.dump({"slots": {"1": {"ref": "kamera-t", "ip": ip, "vip": "10.0.2.101", "ports": {"rtsp": role_port, "onvif": 1}}}, "ptz_flag": os.path.join(d, "PTZ_AN"), "ptz_stop": os.path.join(d, "PTZ_AUS")}, open(t, "w"))
    env = dict(os.environ, MGD_HOME=d, **(env_extra or {}))
    return subprocess.Popen([sys.executable, RELAY, t, slot, str(role_port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def test_end_to_end_pump_and_log_without_secrets():
    d = tmp()
    srv, got = serve_echo(b"R:")
    port = srv.getsockname()[1]
    p = relay_proc(d, "127.0.0.1", port, port, {"MGD_CAM_ALLOW_LOOPBACK": "1"})
    req = rtsp("DESCRIBE", extra="Authorization: Digest username=\"admin\", response=\"SUPERGEHEIM\"\r\n")
    p.stdin.write(req)
    p.stdin.flush()
    out = p.stdout.read(len(req) + 2)
    p.stdin.close()
    p.wait(timeout=5)
    assert out == b"R:" + req, out
    assert got and b"".join(got) == req
    log = os.path.join(d, "cam", "relay.log")
    txt = open(log).read() if os.path.exists(log) else ""
    assert "SUPERGEHEIM" not in txt and "Authorization" not in txt, "log must not carry credentials"
    assert "kamera-t" in txt, txt


def test_relay_refuses_without_loopback_flag_and_unknown_slot_or_port():
    d = tmp()
    srv, got = serve_echo()
    port = srv.getsockname()[1]
    p = relay_proc(d, "127.0.0.1", port, port)               # loopback without the test flag: refused
    p.stdin.write(b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\n\r\n")
    p.stdin.flush()
    p.stdin.close()
    assert p.wait(timeout=5) != 0 and not got
    p = relay_proc(d, "127.0.0.1", port, port, {"MGD_CAM_ALLOW_LOOPBACK": "1"}, slot="7")     # unknown slot
    p.stdin.close()
    assert p.wait(timeout=5) != 0
    t = os.path.join(d, "targets.json")
    p = subprocess.Popen([sys.executable, RELAY, t, "1", "9999"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, MGD_HOME=d, MGD_CAM_ALLOW_LOOPBACK="1"))
    p.stdin.close()
    assert p.wait(timeout=5) != 0 and not got                # port that is not listed for the slot


def test_no_secret_reading_in_relay_source():
    src = open(RELAY).read()
    for bad in ("zugang", "sk-", "keys.env", "frank_vault"):
        assert bad not in src, bad


def test_zugang_vm_werkzeug():
    tool = os.path.abspath(os.path.join(HERE, "..", "..", "..", "bin", "mgd-cam-zugang"))
    d = tmp()
    host = os.path.join(d, "zugang.json")
    json.dump({"kamera-31": "rtsp://admin:GEHEIM1@192.168.0.31:554/cam/realmonitor?channel=1&subtype=0", "kamera-77": "rtsp://admin:X@192.168.0.77:554/y"}, open(host, "w"))
    tg = os.path.join(d, "targets.json")
    json.dump({"slots": {"1": {"ref": "kamera-31", "ip": "192.168.0.31", "vip": "10.0.2.101", "ports": {"rtsp": 554, "onvif": 80}}}}, open(tg, "w"))
    out = os.path.join(d, "out.json")
    r = subprocess.run([sys.executable, tool, host, tg, out], capture_output=True, text=True)
    assert r.returncode == 0 and "GEHEIM1" not in r.stdout + r.stderr, r.stdout + r.stderr
    o = json.load(open(out))
    assert list(o) == ["kamera-31"] and "10.0.2.101:554" in o["kamera-31"] and "192.168" not in o["kamera-31"], "only listed cameras, host IP replaced by the virtual IP"
    assert (os.stat(out).st_mode & 0o777) == 0o600


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
