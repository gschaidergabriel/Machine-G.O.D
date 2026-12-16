#!/usr/bin/env python3
"""Checks for okulus_feed.py (host side of Okulus' senses). Written against docs/umzug/vorstufen.md 'Feed-Format'. No VM needed: the transport is a fake that talks to the real guest Retina class.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import json, os, shutil, sys, tempfile, time, traceback, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
GUEST = os.path.join(HERE, "..", "..", "guest", "opt", "mgd")
sys.path.insert(0, HERE)
sys.path.insert(0, GUEST)
import okulus_feed as F
import okulus_geraete as G
import mgd_retina as RT
import mgd_okulus as O

KEEP = []


def tmp():
    d = tempfile.mkdtemp(prefix="feed-")
    KEEP.append(d)
    return d


HOOK = {"zustand": "ok", "grund": "", "zeilen": ["Schirm 1: Web, hell; Themen: hofer, feldkirchen", "Schirm 2: Terminal, dunkel; Fehler sichtbar | pipe"], "live": ["Schirm 2 tippt gerade"],
        "bild": ["Schirm 1 zeigt ein Foto, password=hunter2"], "kameras": ["Kamera Tor: Person nah 4 s (0.8)", "Kamera 112: keine frischen Daten (aus)"], "alter_s": 1.0, "gedaechtnis": [], "verlauf": []}


def test_sehen_records_follow_the_hosts_own_gate():
    r = F.sehen_records(HOOK)
    ch = {(c, k) for c, k, _t in r}
    assert ("S", "schirm-1") in ch and ("S", "schirm-2") in ch and ("S", "live-2") in ch and ("S", "bild-1") in ch and ("K", "tor") in ch and ("K", "112") in ch, ch
    txt = " ".join(t for _c, _k, t in r)
    assert "hunter2" not in txt and "|" not in txt, txt                                      # secrets scrubbed, the field separator cannot appear inside a text
    for z in ("aus", "pause", "keine_daten"):
        assert F.sehen_records(dict(HOOK, zustand=z)) == [], z                               # switched off / paused / locked: nothing leaves
    assert F.sehen_records(None) == [] and F.sehen_records({}) == []
    assert not [x for x in F.sehen_records(HOOK, kameras=False) if x[0] == "K"] and [x for x in F.sehen_records(HOOK, kameras=False) if x[0] == "S"]    # KAMERAS_AUS: the VM has its own cameras


def test_zahlen_only_fresh_files():
    d = tmp()
    open(os.path.join(d, "foto_lage.txt"), "w").write("Foto-Lerner (24 h): 87 Fotos")
    open(os.path.join(d, "profil_wacht.txt"), "w").write("old numbers")
    old = time.time() - 4 * 3600
    os.utime(os.path.join(d, "profil_wacht.txt"), (old, old))
    r = F.zahlen_records(d)
    assert r == [("Z", "foto-lerner", "Foto-Lerner (24 h): 87 Fotos")], r


def _hoer_dir(**over):
    kam, conf = tmp(), tmp()
    now = time.time()
    z = {"ts": now, "quellen": {"kamera-216": {"status": "hoert zu", "ts": now, "db": -49.7, "abw": 0.01, "lernt": False, "tz": "tag", "aktuell": []},
                                "kamera-54": {"status": "hoert zu", "ts": now, "db": -40.1, "abw": 5.2, "lernt": True, "tz": "tag", "aktuell": ["knall"]},
                                "kamera-9": {"status": "stumm", "ts": now}},
         "letzte_ereignisse": [{"art": "knall", "ts": now - 30, "quelle": "kamera-54"}, {"art": "knall", "ts": now - 5000, "quelle": "kamera-54"}]}
    z.update(over)
    json.dump(z, open(os.path.join(kam, "hoersinn_zustand.json"), "w"))
    return kam, conf, now


def test_hearing_needs_the_opt_in_and_the_audio_switch_and_sends_numbers_only():
    kam, conf, now = _hoer_dir()
    assert F.hoeren_records(kam, now, conf) == []                                              # no HOEREN_AN, no AUDIO_AN: nothing (Gabriel's 2026-11-30 rule stays the default)
    open(os.path.join(conf, "HOEREN_AN"), "w").close()
    assert F.hoeren_records(kam, now, conf) == []                                              # AUDIO_AN missing
    open(os.path.join(kam, "AUDIO_AN"), "w").close()
    r = F.hoeren_records(kam, now, conf)
    assert [k for _c, k, _t in r] == ["kamera-216", "kamera-54"], r                              # the one that is not listening is not sent
    t = dict((k, t) for _c, k, t in r)["kamera-54"]
    assert "abw=5.20" in t and "aktiv=knall" in t and "n30=1" in t and "lernt=1" in t and "ev=knall@%d" % int(now - 30) in t, t
    open(os.path.join(kam, "HOERSINN_AUS"), "w").close()
    assert F.hoeren_records(kam, now, conf) == []                                              # the hearing's own emergency stop wins
    os.unlink(os.path.join(kam, "HOERSINN_AUS"))
    assert F.hoeren_records(kam, now + 200, conf) == []                                        # stale state (> 90 s): silence is not sent as 'quiet'


def test_each_microphone_line_carries_the_place_of_its_own_camera_proven_from_the_configuration():
    kam0, conf, now = _hoer_dir()
    vis = tmp()                                                                                  # its own <vision>/kamerad layout: never the real or the shared temp directory
    kam = os.path.join(vis, "kamerad")
    shutil.copytree(kam0, kam)
    open(os.path.join(conf, "HOEREN_AN"), "w").close(), open(os.path.join(kam, "AUDIO_AN"), "w").close()
    json.dump([{"name": "Kamera 216", "ip": "x", "ref": "kamera-216"}, {"name": "Reolink", "ip": "x", "ref": "kamera-54"}], open(os.path.join(vis, "kameras.json"), "w"))
    json.dump({"Kamera 216": {"ort": "Werkstatt"}, "Reolink": {"ort": "TorFixZuZufahrtReolink"}}, open(os.path.join(kam, "orte.json"), "w"))
    r = dict((k, t) for _c, k, t in F.hoeren_records(kam, now, conf))
    assert r["kamera-216"].endswith("ort=werkstatt") and r["kamera-54"].endswith("ort=torfixzuzufahrtreolink"), r         # the DEVICE key stays kamera-<n> (Andreas' release untouched), the place rides along
    json.dump([{"name": "Kamera 216", "ip": "x", "ref": "kamera-216"}], open(os.path.join(vis, "kameras.json"), "w"))
    r = dict((k, t) for _c, k, t in F.hoeren_records(kam, now, conf))
    assert "ort=" not in r["kamera-54"] and "ort=werkstatt" in r["kamera-216"], r                                          # a microphone the configuration does not know: no place, nothing guessed
    os.unlink(os.path.join(vis, "kameras.json"))
    assert all("ort=" not in t for _c, _k, t in F.hoeren_records(kam, now, conf))


def test_what_the_host_sends_is_read_back_by_the_guest_exactly():
    kam, conf, now = _hoer_dir()
    open(os.path.join(conf, "HOEREN_AN"), "w").close(), open(os.path.join(kam, "AUDIO_AN"), "w").close()
    lines = F.lines_for(F.sehen_records(HOOK) + F.hoeren_records(kam, now, conf))
    st = O.feed_state([{"age_s": 1, "name": "x", "line": ln} for v in lines.values() for ln in v])
    assert st["S"]["schirm-1"].startswith("Web, hell") and "Person nah" in st["K"]["tor"], st
    g = O.gehoer_text(st, now)
    assert g and g["zahlen"]["abw"] == 5.2 and g["zahlen"]["n30"] == 1 and "Knall/Impuls" in g["text"], g


class Vm:
    """the VM's Retina endpoints, faked on top of the real guest Retina class"""

    def __init__(self):
        self.ret = RT.Retina(tmp())
        self.pushes = []

    def req(self, path, body, timeout=5.0, base=None):
        if path == "/api/retina/register":
            i, t = self.ret.register(body["name"], "push", {"modality": body["modality"]})
            return {"id": i, "token": t}
        if path == "/api/retina/push":
            try:
                self.ret.push(body["id"], body["token"], body["text"])
            except PermissionError as e:
                raise urllib.error.HTTPError("u", 403, str(e), {}, None)
            self.pushes.append(body["text"])
            return {"ok": True}
        raise AssertionError(path)


def test_register_stores_the_tokens_privately_and_nothing_arrives_before_approval():
    vm, conf = Vm(), tmp()
    ids = F.register(vm.req, conf)
    assert set(ids) == {d.name for d in G.STATIC_FEED} and F.register(vm.req, conf) == ids                  # once
    assert oct(os.stat(os.path.join(conf, "geraete-feed.json")).st_mode & 0o777) == "0o600"
    assert not any(d["approved"] for d in vm.ret.list_devices()), "a new device starts blocked"
    now = [1000.0]
    f = F.Feeder([lambda: F.sehen_records(HOOK)], F.real_push(conf, vm.req, vm=False), clock=lambda: now[0], static=G.STATIC_FEED)
    r = f.beat()
    assert set(r["denied"]) == {"schirm-1", "schirm-2", "kamera-tor", "kamera-112"} and vm.ret.recent() == [] and not vm.pushes, r      # 403: Andreas' gate is respected, never worked around
    names = {d["name"] for d in vm.ret.list_devices()}
    assert {"Bildschirm 1", "Bildschirm 2", "Kamera Tor", "Kamera 112", "Kanal Mail", "Lernzahlen", "Browser (Chrome-Tabs)"} <= names, names
    assert not any(d["approved"] for d in vm.ret.list_devices())


def test_a_blocked_device_silences_exactly_its_own_lines_and_the_others_go_on():
    vm, conf = Vm(), tmp()
    now = [1000.0]
    f = F.Feeder([lambda: F.sehen_records(HOOK)], F.real_push(conf, vm.req, vm=False), clock=lambda: now[0])
    f.beat()                                                                                        # registers everything (blocked) and learns nothing
    by = {d["name"]: d["id"] for d in vm.ret.list_devices()}
    vm.ret.approve(by["Bildschirm 1"])
    vm.ret.approve(by["Kamera Tor"])
    now[0] += F.BACKOFF_S + 1
    r = f.beat()
    assert set(r["geraete"]) == {"schirm-1", "kamera-tor"} and set(r["denied"]) == {"schirm-2", "kamera-112"}, r
    got = {x["name"]: x["line"].split("|")[1] for x in vm.ret.recent()}
    assert got == {"Bildschirm 1": "bild-1", "Kamera Tor": "tor"} or set(got) == {"Bildschirm 1", "Kamera Tor"}, got
    assert all((x["line"].startswith("K|") and x["name"] == "Kamera Tor") or (x["line"].split("|")[1] in ("schirm-1", "bild-1") and x["name"] == "Bildschirm 1") for x in vm.ret.recent()), "every line sits under ITS device"
    vm.ret.revoke(by["Bildschirm 1"])                                                              # Andreas blocks screen 1: its lines stop, the camera goes on
    n0 = len(vm.ret.recent())
    now[0] += F.HEARTBEAT_S + 1
    r = f.beat()
    assert "schirm-1" in r["denied"] and "kamera-tor" in r["geraete"], r
    assert not any(x["name"] == "Bildschirm 1" for x in vm.ret.recent()) and len(vm.ret.recent()) >= 1 and n0 >= 1
    eyes = O.own_retina(vm.ret)()
    assert "Kamera tor" in eyes["text"] and "schirm-1" not in eyes["text"], eyes


def test_a_new_device_appears_automatically_and_starts_blocked_and_a_rebuilt_vm_is_registered_again():
    vm, conf = Vm(), tmp()
    recs = [[("K", "tor", "leer")]]
    ids_alive = [None]
    push = F.real_push(conf, vm.req, vm=lambda: {d["id"] for d in vm.ret.list_devices()})
    now = [1000.0]
    f = F.Feeder([lambda: recs[0]], push, clock=lambda: now[0])
    f.beat()
    recs[0] = [("K", "tor", "leer"), ("K", "neue-kamera", "Person")]
    G.merke_name("K", "neue-kamera", "Neue Kamera")
    f.beat()
    d = {x["name"]: x for x in vm.ret.list_devices()}
    assert "Kamera Neue Kamera" in d and d["Kamera Neue Kamera"]["approved"] is False, list(d)
    vm.ret._devices.clear()                                                                         # the VM was rebuilt: all ids are gone
    push.letzte_pruefung = -1e18
    now[0] += F.BACKOFF_S + 1
    f.beat()
    d = {x["name"]: x for x in vm.ret.list_devices()}
    assert {"Kamera Tor", "Kamera Neue Kamera"} <= set(d) and not any(x["approved"] for x in d.values()), "registered again, blocked"


def test_feeder_pushes_changes_and_a_heartbeat_not_the_same_thing_every_beat():
    sent, now = [], [1000.0]
    recs = [[("S", "schirm-1", "terminal build"), ("K", "tor", "leer")]]
    f = F.Feeder([lambda: recs[0]], lambda dev, text: sent.append((dev.name, text)), clock=lambda: now[0])
    f.beat()
    assert sorted(sent) == [("Bildschirm 1", "S|schirm-1|terminal build"), ("Kamera Tor", "K|tor|leer")], sent    # first beat: everything, each line under its device
    now[0] += 15
    f.beat()
    assert len(sent) == 2                                                                         # unchanged: silence
    recs[0] = [("S", "schirm-1", "terminal build"), ("K", "tor", "Person nah, 4 s, Konfidenz 0.8")]
    now[0] += 15
    f.beat()
    assert len(sent) == 3 and sent[2] == ("Kamera Tor", "K|tor|Person nah, 4 s, Konfidenz 0.8"), sent       # only the changed line
    recs[0] = [("S", "schirm-1", "terminal build 12:01:05"), ("K", "tor", "Person nah, 9 s, Konfidenz 0.7")]
    now[0] += 15
    f.beat()
    assert len(sent) == 3, "clock times, ages and confidences are no change"
    now[0] += F.HEARTBEAT_S
    f.beat()
    assert len(sent) == 5, sent                                                                   # heartbeat: all lines again, per device


def test_a_broken_source_or_a_down_vm_never_stops_the_beat():
    def boom():
        raise RuntimeError("x")

    def down(dev, text):
        raise urllib.error.URLError("refused")
    f = F.Feeder([boom, lambda: [("S", "a", "b")]], down)
    assert f.beat() == {"geraete": {}, "zeilen": 0, "denied": []}
    sent = []
    f2 = F.Feeder([boom, lambda: [("S", "a", "b")]], lambda d, t: sent.append(t))
    assert f2.beat()["zeilen"] == 1 and sent == ["S|a|b"]


def test_chunks_stay_inside_the_push_limit_and_lines_inside_500():
    lines = ["S|k%d|%s" % (i, "w " * 100) for i in range(30)] + ["S|long|" + "x" * 900]
    cs = list(F.chunks(lines))
    assert all(len(c) <= 2000 for c in cs) and len(cs) > 1 and all(len(ln) <= 500 for c in cs for ln in c.split("\n")), [len(c) for c in cs]


def test_see_source_needs_consent_and_gives_two_short_lines():
    c = tmp()
    consent = os.path.join(c, "consent.json")
    d = {"text": "Tab 1 [ACTIVE]: Inbox - Mail https://mail.example.org/\nvisible text of the active tab password=hunter2\n[OCR] Inbox 3 unread\nTab 2: \nTab 3: Docs https://docs.example.org/", "hash": "h", "tabs": 3}
    assert F.see_records(lambda: d, consent) == []                                              # no consent file: nothing is even asked
    json.dump({"hosts": {}}, open(consent, "w"))
    assert F.see_records(lambda: d, consent) == []                                              # no consented host
    json.dump({"hosts": {"mail.example.org": "read"}}, open(consent, "w"))
    r = F.see_records(lambda: d, consent)
    assert [k for _c, k, _t in r] == ["chrome", "chrome-aktiv"], r
    assert "Inbox - Mail" in r[0][2] and "Tab 2" not in r[0][2] and "hunter2" not in r[1][2] and "Inbox 3 unread" in r[1][2], r         # a tab without title/address (not consented) says nothing
    assert F.see_records(lambda: 1 / 0, consent) == []                                          # bridge down: nothing, no exception


def test_throttle_asks_the_costly_source_only_every_so_often():
    n, now = [0], [0.0]

    def src():
        n[0] += 1
        return [("S", "x", "y")]
    t = F.throttled(src, 60.0, clock=lambda: now[0])
    t(), t()
    now[0] += 30
    t()
    assert n[0] == 1
    now[0] += 31
    assert t() == [("S", "x", "y")] and n[0] == 2


def test_no_image_no_sound_no_provider_in_the_source():
    src = open(os.path.join(HERE, "okulus_feed.py")).read().lower().replace("hoersinn_zustand", "")
    for bad in ("screen" + "shot", "grim", "pyaudio", ".wav", "integrate.api.nvidia", "api.openai", "api.anthropic"):
        assert bad not in src, bad


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
