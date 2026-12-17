#!/usr/bin/env python3
"""Acceptance checks for mgd_kamera.py: the camera service INSIDE the VM (unit KAMERAS, Umzug 2026-12-09).
Reads only approved cameras (new = OFF), frames only in RAM, classic motion features (no model), writes only text/numbers in the Okulus feed grammar (docs/umzug/vorstufen.md,
line prefix K), never sound/light, PTZ only with flag + calm property + short timeout + Stop (quarantine when Stop fails). Written BEFORE the module.
Standalone: prints {check: [PASS|FAIL, detail]} JSON; pytest also works. Dummies only: no camera, no VM."""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_kamera as K

KEEP = []
W, H = K.W, K.H


def tmp():
    d = tempfile.mkdtemp(prefix="kam-")
    KEEP.append(d)
    return d


def frame(val=60, blocks=(), noise=0):
    f = bytearray([val] * (W * H))
    for (x, y, w, h, v) in blocks:
        for j in range(y, min(H, y + h)):
            for i in range(x, min(W, x + w)):
                f[j * W + i] = v
    if noise:
        for i in range(0, W * H, 7):
            f[i] = max(0, min(255, f[i] + (noise if (i // 7) % 2 else -noise)))
    return bytes(f)


def warm(d, t0=0.0, val=60, n=8):
    t = t0
    for _ in range(n):
        d.schritt(frame(val, noise=2), t)
        t += 0.5
    return t


def test_detektor_ruhig_und_bewegung():
    d = K.Detektor()
    t = warm(d)
    r = d.schritt(frame(60, noise=2), t)
    assert not r["bewegt"] and r["objekte"] == [] and r["bewegung"] < 0.01, r
    r = d.schritt(frame(60, [(4, 3, 6, 6, 200)], noise=2), t + 0.5)
    assert r["bewegt"] and len(r["objekte"]) == 1, r
    o = r["objekte"][0]
    assert o["lage"] == "oben links" and o["gr"] in ("mittel", "klein"), o
    assert 0.0 < r["bewegung"] < 0.5


def test_detektor_zaehlt_objekte_und_groesse():
    d = K.Detektor()
    t = warm(d)
    r = d.schritt(frame(60, [(4, 3, 3, 3, 220), (58, 30, 4, 4, 230), (30, 12, 22, 14, 10)]), t)
    assert len(r["objekte"]) == 3, r
    assert sorted(o["gr"] for o in r["objekte"]) == ["gross", "klein", "klein"] or {"gross", "klein"} <= {o["gr"] for o in r["objekte"]}, [o["gr"] for o in r["objekte"]]


def test_detektor_szenenwechsel_ist_kein_objekt():
    d = K.Detektor()
    t = warm(d, val=40)
    r = d.schritt(frame(200), t)          # IR switch / light on: whole picture changes
    assert r["szene"] and r["objekte"] == [] and not r["bewegt"], r
    r = d.schritt(frame(200, noise=2), t + 0.5)    # new background accepted
    assert not r["szene"] and r["objekte"] == [], r


def test_detektor_maske_und_nacht():
    d = K.Detektor(masken=[(0.0, 0.0, 0.5, 0.5)])      # top left ignored (dirty dome, host mask like Kamera 210)
    t = warm(d, val=30)
    r = d.schritt(frame(30, [(2, 2, 8, 8, 250)]), t)
    assert r["objekte"] == [] and not r["bewegt"], r
    r = d.schritt(frame(30, [(50, 25, 8, 8, 250)]), t + 0.5)
    assert len(r["objekte"]) == 1 and r["objekte"][0]["lage"] == "unten rechts", r
    assert r["nacht"] is True and 0.0 <= r["lum"] <= 1.0
    d2 = K.Detektor()
    warm(d2, val=180)
    assert d2.schritt(frame(180), 99)["nacht"] is False


def test_detektor_geschwindigkeit():
    d = K.Detektor()
    t = warm(d)
    d.schritt(frame(60, [(4, 10, 5, 5, 220)]), t)
    r = d.schritt(frame(60, [(14, 10, 5, 5, 220)]), t + 0.5)
    assert r["objekte"] and r["objekte"][0]["v"] > 0.1, r
    assert r["objekte"][0]["bewegt"] is True


def test_zeile_grammatik():
    d = K.Detektor()
    t = warm(d)
    r = d.schritt(frame(60, [(4, 3, 6, 6, 200)]), t)
    line = K.feed_zeile("Zufahrt", r)
    p = line.split("|")
    assert p[0] == "K" and p[1] == "zufahrt" and len(p) in (3, 4), line
    assert len(p[2]) <= 240 and "|" not in p[2] and "\n" not in line, line
    assert "Zufahrt" in p[2] and "Objekt" in p[2], p[2]
    assert "Person" not in p[2] and "Fahrzeug" not in p[2], "no class claims without a model"
    assert K.slug("Kühlschrank Tor/Zufahrt") == "kuehlschrank-tor-zufahrt" and K.slug("") == "kamera"
    ruhig = K.feed_zeile("Tor", d.schritt(frame(60), t + 1))
    assert "ruhig" in ruhig.lower(), ruhig


def test_register_neue_kameras_aus_und_notaus():
    d = tmp()
    R = K.Register(d)
    R.kennen(["kamera-31", "kamera-112"])
    assert R.aktive() == set(), "new cameras are OFF"
    R.freigeben("kamera-31", "andreas")
    assert R.aktive() == {"kamera-31"}
    R2 = K.Register(d)
    assert R2.aktive() == {"kamera-31"}, "persisted"
    open(os.path.join(d, "PAUSE"), "w").close()
    assert R2.aktive() == set(), "PAUSE file stops everything"
    os.remove(os.path.join(d, "PAUSE"))
    open(os.path.join(d, "NOTAUS"), "w").close()
    assert R2.aktive() == set(), "NOTAUS"
    os.remove(os.path.join(d, "NOTAUS"))
    R2.sperren("kamera-31")
    assert R2.aktive() == set()
    open(os.path.join(d, "register.json"), "w").write("{kaputt")
    assert K.Register(d).aktive() == set(), "broken register: fail closed"


def test_feed_takt_nur_aenderung_herzschlag_und_403():
    posts, now = [], [1000.0]

    def post(path, body):
        posts.append(body)
        return 200, {}
    f = K.FeedSender(post, clock=lambda: now[0], ids={"id": "ab12cd34", "token": "T0K3N"})
    f.senden({"zufahrt": "K|zufahrt|Zufahrt: ruhig"})
    assert len(posts) == 1 and posts[0]["id"] == "ab12cd34" and posts[0]["text"].startswith("K|zufahrt|")
    now[0] += 6
    f.senden({"zufahrt": "K|zufahrt|Zufahrt: ruhig"})
    assert len(posts) == 1, "unchanged: nothing sent"
    now[0] += 6
    f.senden({"zufahrt": "K|zufahrt|Zufahrt: Bewegung klein"})
    assert len(posts) == 2
    now[0] += 1
    f.senden({"zufahrt": "K|zufahrt|Zufahrt: ruhig"})
    assert len(posts) == 2, "at most one push per 5 s"
    now[0] += 130
    f.senden({"zufahrt": "K|zufahrt|Zufahrt: ruhig"})
    assert len(posts) == 3, "heartbeat after 120 s"
    big = {("k%d" % i): "K|k%d|%s" % (i, "x" * 200) for i in range(30)}
    now[0] += 10
    f.senden(big)
    sizes = [len(p["text"]) for p in posts[3:]]
    assert sizes and max(sizes) <= 2000, sizes


def test_feed_403_nicht_freigegeben_wartet():
    calls, now = [], [0.0]

    def post(path, body):
        calls.append(now[0])
        return 403, {"error": "device not approved"}
    f = K.FeedSender(post, clock=lambda: now[0], ids={"id": "ab12cd34", "token": "T"})
    for i in range(40):
        now[0] += 6
        f.senden({"a": "K|a|x%d" % i})
    assert 1 <= len(calls) <= 5, "403 must back off (no hammering): %d calls in 240 s" % len(calls)


def test_ffmpeg_kommando_regeln():
    c = K.ffmpeg_cmd("rtsp://u:p@10.0.2.101:554/x", fps=2)
    s = " ".join(c)
    assert c[0] == "ffmpeg" and "-an" in c and "-rtsp_transport" in c and "tcp" in c, s
    assert "rawvideo" in c and c[-1] in ("-", "pipe:1"), s
    assert "gray" in s and "scale=%d:%d" % (W, H) in s, s
    assert "-allowed_media_types" in c and c[c.index("-allowed_media_types") + 1] == "video", s
    assert not any(x.endswith((".jpg", ".png", ".mp4", ".mkv", ".wav")) for x in c), "no output file: frames stay in RAM"
    assert "-vn" not in c


def test_ffmpeg_quelle_echt_mit_testvideo():
    if not shutil.which("ffmpeg"):
        return
    d = tmp()
    clip = os.path.join(d, "t.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10", "-t", "3", "-pix_fmt", "yuv420p", clip], check=True)
    src = K.FfmpegSource(clip, fps=2, rtsp=False)
    n, last = 0, None
    for fr in src.frames():
        assert isinstance(fr, bytes) and len(fr) == W * H
        n += 1
        last = fr
        if n >= 4:
            break
    src.close()
    assert n >= 4 and last and len(set(last)) > 3
    assert not any(f.endswith((".jpg", ".png")) for f in os.listdir(d)), "no image written"


def test_zugang_url_nur_im_speicher():
    d = tmp()
    sec = os.path.join(d, "kamera.json")
    json.dump({"kamera-31": "rtsp://admin:PW%21x@10.0.2.101:554/cam/realmonitor?channel=1&subtype=0", "kamera-54": "rtsp://admin:PW2@10.0.2.105:554/Preview_01_main"}, open(sec, "w"))
    os.chmod(sec, 0o600)
    z = K.Zugang(sec)
    u = z.url("kamera-31", "ptz_dome")
    assert u.endswith("subtype=1") and "10.0.2.101" in u, "sub stream, virtual IP"
    assert z.url("kamera-54", "zoom_fix").endswith("Preview_01_sub")
    assert z.url("kamera-99", "ptz_dome") is None
    os.chmod(sec, 0o644)
    assert K.Zugang(sec).url("kamera-31", "ptz_dome") is None, "loose permissions: refuse to read credentials"
    assert "PW" not in repr(z) and "PW" not in str(z)


class FakeOnvif(http.server.BaseHTTPRequestHandler):
    log = []
    stop_fails = False

    def do_POST(self):
        b = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        op = "GetProfiles" if "GetProfiles" in b else "ContinuousMove" if "ContinuousMove" in b else "Stop" if "Stop" in b else "other"
        FakeOnvif.log.append((op, b))
        if op == "Stop" and FakeOnvif.stop_fails:
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = ('<s:Envelope xmlns:s="x"><s:Body><trt:GetProfilesResponse xmlns:trt="y"><trt:Profiles token="prof1"/></trt:GetProfilesResponse></s:Body></s:Envelope>' if op == "GetProfiles"
                else "<s:Envelope xmlns:s='x'><s:Body/></s:Envelope>").encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def onvif_server():
    FakeOnvif.log, FakeOnvif.stop_fails = [], False
    srv = http.server.HTTPServer(("127.0.0.1", 0), FakeOnvif)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def mkptz(d, port, now):
    return K.Ptz(d, creds=lambda ref: ("admin", "pw"), addr=lambda ref: ("127.0.0.1", port), clock=lambda: now[0], sleep=lambda s: None)


def test_ptz_gates_flag_ruhe_timeout_stop():
    d, now = tmp(), [5000.0]
    srv = onvif_server()
    try:
        p = mkptz(d, srv.server_port, now)
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert not ok and "PTZ_AN" in why, why
        assert not [l for l in FakeOnvif.log if l[0] == "ContinuousMove"]
        open(os.path.join(d, "PTZ_AN"), "w").close()
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: now[0] - 30)
        assert not ok and "Zuschauer" in why, why           # activity 30 s ago: someone may be watching
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 9.0, letzte_aktivitaet=lambda: None)
        assert not ok and "Dauer" in why, why
        open(os.path.join(d, "PTZ_AUS"), "w").close()
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert not ok and "PTZ_AUS" in why, why
        os.remove(os.path.join(d, "PTZ_AUS"))
        FakeOnvif.log.clear()
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: now[0] - 900)
        ops = [l[0] for l in FakeOnvif.log]
        assert ok and ops == ["GetProfiles", "ContinuousMove", "Stop"], (ok, why, ops)
        mv = [l[1] for l in FakeOnvif.log if l[0] == "ContinuousMove"][0]
        assert "<tptz:Timeout>PT" in mv and "prof1" in mv, "move must carry a timeout"
    finally:
        srv.shutdown()


def test_ptz_stop_fehler_sperrt_kamera():
    d, now = tmp(), [5000.0]
    srv = onvif_server()
    try:
        open(os.path.join(d, "PTZ_AN"), "w").close()
        p = mkptz(d, srv.server_port, now)
        FakeOnvif.stop_fails = True
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert not ok and "Stop" in why, why
        FakeOnvif.stop_fails = False
        FakeOnvif.log.clear()
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert not ok and "Sperrschutz" in why and not FakeOnvif.log, (why, FakeOnvif.log)
        now[0] += 25 * 3600
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert ok, why
        p2 = mkptz(d, srv.server_port, now)
        assert p2.gesperrt("kamera-31") is False
    finally:
        srv.shutdown()


def test_ptz_stop_auch_bei_fehler_im_move():
    d, now = tmp(), [5000.0]
    srv = onvif_server()
    try:
        open(os.path.join(d, "PTZ_AN"), "w").close()
        p = mkptz(d, srv.server_port, now)
        orig = p._soap

        def boom(addr, op, body, prof=None):
            if op == "ContinuousMove":
                orig(addr, op, body, prof)       # reached the camera ...
                raise OSError("link dropped after move")      # ... but the answer was lost
            return orig(addr, op, body, prof)
        p._soap = boom
        ok, why = p.bewege("kamera-31", 0.3, 0.0, 1.0, letzte_aktivitaet=lambda: None)
        assert [l[0] for l in FakeOnvif.log][-1] == "Stop", [l[0] for l in FakeOnvif.log]
    finally:
        srv.shutdown()


class FakeSrc:
    def __init__(self, frames):
        self.fr = list(frames)
        self.closed = False

    def frames(self):
        for f in self.fr:
            yield f

    def close(self):
        self.closed = True


def test_dienst_liest_nur_freigegebene_und_pusht_nur_text():
    d = tmp()
    opened, posts, now = [], [], [100.0]
    R = K.Register(d)
    R.kennen(["kamera-31", "kamera-112"])
    R.freigeben("kamera-31", "andreas")
    frs = [frame(60, noise=2)] * 8 + [frame(60, [(4, 3, 6, 6, 200)])]

    def factory(slot):
        opened.append(slot["ref"])
        return FakeSrc(frs)
    slots = {"1": {"ref": "kamera-31", "name": "Garten", "ort": "Garten", "typ": "ptz_dome", "vip": "10.0.2.101", "ports": {"rtsp": 554, "onvif": 80}},
             "2": {"ref": "kamera-112", "name": "Kamera 112", "ort": "Tor", "typ": "ptz_dome", "vip": "10.0.2.102", "ports": {"rtsp": 554, "onvif": 80}}}

    def post(path, body):
        posts.append(body)
        return 200, {}
    S = K.Dienst(d, slots, R, factory, K.FeedSender(post, clock=lambda: now[0], ids={"id": "ab12cd34", "token": "T"}), clock=lambda: now[0])
    S.lauf_einmal()
    assert opened == ["kamera-31"], "unapproved camera must never be opened: %s" % opened
    assert posts and posts[-1]["text"].startswith("K|garten|"), posts
    st = json.load(open(os.path.join(d, "state.json")))
    assert st["kameras"][0]["ref"] == "kamera-31" and "bewegung" in st["kameras"][0]
    txt = json.dumps(st) + json.dumps(posts)
    assert "10.0.2.101" not in txt and "192.168" not in txt and "T0K3N" not in txt, "no IPs/tokens in outputs"
    for f in os.listdir(d):
        assert not f.lower().endswith((".jpg", ".png", ".raw", ".yuv", ".mp4")), "no image data on disk: " + f


def test_quelltext_regeln():
    src = open(os.path.join(HERE, "mgd_kamera.py")).read()
    low = src.lower()
    for bad in ("audiooutput", "setrelay", "sendauxiliary", "sirene", "spotlight", "backchannel", "imwrite", ".jpg", ".png", "llama", "whisper", "ollama", "gguf", "onnx", "torch",
                "api.openai", "api.anthropic", "/vision/", "unified.db", "absolutemove", "gotopreset", "setrecord", "-f segment"):
        assert bad not in low, bad
    assert "-an" in src, "audio is never decoded"
    assert "sk-" not in src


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
