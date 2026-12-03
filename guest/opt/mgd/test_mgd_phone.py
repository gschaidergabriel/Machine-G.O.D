"""Acceptance for docs/PHONE_BRIDGE_SPEC.md. No real phone: adb is replaced by an injected runner."""
import json
import os
import stat
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_phone as P  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


def runner(table):
    calls = []

    def run(argv):
        calls.append(list(argv))
        for key, val in table.items():
            if key in " ".join(argv):
                return val
        return 1, ""
    run.calls = calls
    return run


DEV = "List of devices attached\nR58M123ABC         device usb:1-2 product:x model:Pixel_8 device:y transport_id:3\n\n"
UNAUTH = "List of devices attached\nR58M123ABC         unauthorized usb:1-2 transport_id:3\n\n"
NONE = "List of devices attached\n\n"


def test_status_steps():
    w = lambda n: "/usr/bin/adb"  # noqa: E731
    assert P.status(run=runner({"devices": (0, NONE)}), which=w)["schritt"] == "kein_geraet"
    assert P.status(run=runner({"devices": (0, UNAUTH)}), which=w)["schritt"] == "nicht_autorisiert"
    st = P.status(run=runner({"devices": (0, DEV)}), which=w)
    assert st["schritt"] == "verbunden" and st["geraete"][0]["serial"] == "R58M123ABC" and "Pixel" in st["geraete"][0]["modell"]
    st = P.status(run=runner({}), which=lambda n: None)
    assert st["adb"] is False and st["schritt"] == "adb_fehlt"


def test_guide_is_english_and_complete():
    txt = lambda s, **k: "\n".join(P.anleitung(s, **k))  # noqa: E731
    k = txt("kein_geraet")
    assert "Build number" in k and "7 times" in k and "Developer options" in k and "USB debugging" in k
    w = txt("kein_geraet", modus="wifi")
    assert "Wireless debugging" in w and "Pair device with pairing code" in w and "adb pair" in w and "adb connect" in w
    n = txt("nicht_autorisiert")
    assert "Allow USB debugging" in n and "Always allow" in n
    for fam, cmd in (("debian", "apt"), ("fedora", "dnf"), ("arch", "pacman"), ("suse", "zypper")):
        a = txt("adb_fehlt", distro=fam)
        assert cmd in a and "sudo" in a and "yourself" in a
    assert P.anleitung("verbunden")


def test_questions_and_usecase_roundtrip(tmp_path):
    q = P.fragen()
    assert q and all({"id", "text", "optionen"} <= set(x) for x in q)
    blob = json.dumps(q).lower()
    for need in ("battery", "link", "notification", "tap", "photo"):
        assert need in blob
    P.usecase_speichern({"zweck": ["battery", "link"]}, state=str(tmp_path))
    assert P.usecase_laden(state=str(tmp_path))["zweck"] == ["battery", "link"]
    assert stat.S_IMODE(os.stat(next(tmp_path.rglob("*.json"))).st_mode) == 0o600


def test_default_allows_nothing(tmp_path):
    run = runner({"": (0, "x")})
    r = P.aktion("info", {}, run=run, state=str(tmp_path), serial="R58M123ABC")
    assert r["ok"] is False and "zustimmung" in r["grund"].lower() and not run.calls


def test_low_risk_after_consent(tmp_path):
    run = runner({"getprop": (0, "Pixel 8"), "battery": (0, "level: 77")})
    P.zustimmen("battery", True, state=str(tmp_path))
    r = P.aktion("battery", {}, run=run, state=str(tmp_path), serial="R58M123ABC")
    assert r["ok"] is True and "77" in r["ausgabe"] and os.path.basename(run.calls[0][0]) == "adb"
    assert P.aktion("info", {}, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is False   # other capability still off


def test_high_risk_needs_per_call_approval(tmp_path):
    run = runner({"": (0, "done")})
    for cap in ("tap", "text", "send_message", "call"):
        assert P.KAPAZITAETEN[cap]["risiko"] == "hoch"
        P.zustimmen(cap, True, state=str(tmp_path))
    r = P.aktion("tap", {"x": 1, "y": 2}, run=run, state=str(tmp_path), serial="R58M123ABC")
    assert r["ok"] is False and "genehmigung" in r["grund"].lower() and not run.calls
    assert P.aktion("tap", {"x": 1, "y": 2}, genehmigt=True, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is True
    assert P.aktion("screen", {}, genehmigt=True, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is False   # never stores or posts the screen


def test_no_injection(tmp_path):
    run = runner({"": (0, "ok")})
    P.zustimmen("open_url", True, state=str(tmp_path))
    bad = "https://x.example/a; rm -rf /sdcard"
    r = P.aktion("open_url", {"url": bad}, run=run, state=str(tmp_path), serial="R58M123ABC")
    if r["ok"]:
        assert "'" + bad + "'" in " ".join(run.calls[-1])          # accepted only quoted as one single shell word
    assert P.aktion("open_url", {"url": "file:///etc/passwd"}, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is False
    assert P.aktion("open_url", {"url": "javascript:alert(1)"}, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is False
    assert P.aktion("open_url", {"url": "https://ok.example"}, run=run, state=str(tmp_path), serial="a b; rm")["ok"] is False
    assert P.aktion("nonsense", {}, run=run, state=str(tmp_path), serial="R58M123ABC")["ok"] is False


def test_output_is_capped(tmp_path):
    P.zustimmen("apps", True, state=str(tmp_path))
    r = P.aktion("apps", {}, run=runner({"": (0, "x" * 100000)}), state=str(tmp_path), serial="R58M123ABC")
    assert len(r["ausgabe"]) <= 8192


def _server(tmp_path):
    srv = P.serve(0, 8861, state=str(tmp_path), run=runner({"devices": (0, NONE)}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def _req(url, data=None, headers=None):
    rq = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(), headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(rq, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_helper_http_rules(tmp_path):
    srv, base = _server(tmp_path)
    try:
        assert srv.server_address[0] == "127.0.0.1"
        gui = {"Origin": "http://127.0.0.1:8861"}
        assert _req(base + "/health", headers=gui)[0] == 200
        code, hdr, body = _req(base + "/status", headers=gui)
        assert code == 200 and json.loads(body)["schritt"] in ("kein_geraet", "adb_fehlt") and hdr.get("Access-Control-Allow-Origin") == "http://127.0.0.1:8861"
        assert _req(base + "/status", headers={"Origin": "http://evil.example"})[0] == 403
        assert _req(base + "/zustimmung", {"cap": "info", "ja": True}, headers=gui)[0] == 403                       # no X-MGD
        assert _req(base + "/zustimmung", {"cap": "info", "ja": True}, headers={**gui, "X-MGD": "1", "Content-Type": "application/json"})[0] == 200
        assert _req(base + "/zustimmung", {"cap": "info", "ja": True}, headers={"Origin": "http://evil.example", "X-MGD": "1"})[0] == 403
        assert P.zugestimmt("info", state=str(tmp_path)) is True
        assert "info" in json.loads(_req(base + "/kapazitaeten", headers=gui)[2])
    finally:
        srv.shutdown()


def test_wiring_in_launcher_and_gui():
    mgd = open(os.path.join(ROOT, "bin", "mgd")).read()
    assert "mgd-phone" in mgd and os.access(os.path.join(ROOT, "bin", "mgd-phone"), os.X_OK)
    gui = open(os.path.join(HERE, "mgd-gui.py")).read()
    for need in ("phone-bridge", "Smartphone bridge", "127.0.0.1:8864", "Developer options"):
        assert need in gui
