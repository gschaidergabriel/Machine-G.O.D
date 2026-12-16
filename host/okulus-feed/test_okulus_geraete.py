#!/usr/bin/env python3
"""Checks for okulus_geraete.py and bin/mgd-retina-ensure (2026-12-15: one Retina device per real device, Andreas' choice per device name is remembered and never overridden).
No VM: a fake Retina (the real guest class) answers; ensure's HTTP calls are replaced. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import importlib.machinery, importlib.util, json, os, shutil, sys, tempfile, traceback, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "guest", "opt", "mgd"))
import okulus_geraete as G
import okulus_feed as F
import mgd_retina as RT

KEEP = []


def tmp():
    d = tempfile.mkdtemp(prefix="geraete-")
    KEEP.append(d)
    return d


def ensure_mod(conf, call):
    """bin/mgd-retina-ensure as a module, pointed at a temp config dir and a fake VM"""
    p = os.path.join(ROOT, "bin", "mgd-retina-ensure")
    spec = importlib.util.spec_from_loader("mgd_retina_ensure_t", importlib.machinery.SourceFileLoader("mgd_retina_ensure_t", p))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.CONF, m.call = conf, call
    return m


class Vm:
    def __init__(self):
        self.ret = RT.Retina(tmp())

    def call(self, path, body=None):
        if path == "/api/retina/devices":
            return {"devices": self.ret.list_devices(), "status": self.ret.status()}
        if path == "/api/retina/device":
            (self.ret.approve if body["approved"] else self.ret.revoke)(body["id"])
            return {"ok": True}
        if path == "/api/retina/register":
            i, t = self.ret.register(body["name"], "push", {"modality": body["modality"]})
            return {"id": i, "token": t}
        raise AssertionError(path)

    def req(self, path, body, timeout=5.0, base=None):
        if path == "/api/retina/push":
            try:
                self.ret.push(body["id"], body["token"], body["text"])
            except PermissionError as e:
                raise urllib.error.HTTPError("u", 403, str(e), {}, None)
            return {"ok": True}
        return self.call(path, body)

    def ids(self):
        return {d["name"]: d["id"] for d in self.ret.list_devices()}

    def state(self):
        return {d["name"]: d["approved"] for d in self.ret.list_devices()}


def test_every_record_belongs_to_exactly_one_named_device_and_the_groups_follow_the_name():
    G.merke_name("K", "torfixzuzufahrtreolink", "TorFixZuZufahrtReolink")
    cases = [(("S", "schirm-3"), "Bildschirm 3", "bildschirme"), (("S", "live-3"), "Bildschirm 3", "bildschirme"), (("S", "bild-3"), "Bildschirm 3", "bildschirme"),
             (("S", "chrome"), "Browser (Chrome-Tabs)", "sonstige"), (("S", "chrome-aktiv"), "Browser (Chrome-Tabs)", "sonstige"),
             (("K", "torfixzuzufahrtreolink"), "Kamera TorFixZuZufahrtReolink", "kameras"), (("K", "garten-wache"), "Kamera Garten Wache", "kameras"),
             (("H", "kamera-112"), "Mikrofon Kamera 112", "mikrofone"), (("Z", "kanal-mail"), "Kanal Mail", "kanaele"), (("Z", "kanal-wa"), "Kanal WhatsApp", "kanaele"), (("Z", "kanal-phone"), "Kanal Handy", "kanaele"),
             (("Z", "foto-lerner"), "Lernzahlen", "sonstige"), (("Z", "profil-waechter"), "Lernzahlen", "sonstige")]
    for (ch, key), name, gruppe in cases:
        d = G.geraet_fuer(ch, key)
        assert d.name == name and G.gruppe_von(d.name, d.modality) == gruppe and len(d.name) <= 40, (ch, key, d)
    assert G.geraet_fuer("S", "schirm-3") == G.geraet_fuer("S", "live-3") == G.geraet_fuer("S", "bild-3")      # screen N: its three kinds of line share ONE device
    assert G.geraet_fuer("H", "kamera-1").modality == "audio" and G.geraet_fuer("K", "tor").modality == "video"
    assert [d.name for d in G.STATIC_INHALT] == ["Inhalt Mail", "Inhalt WhatsApp", "Inhalt Handy"] and all(G.gruppe_von(d.name) == "inhalte" for d in G.STATIC_INHALT)
    assert G.gruppe_von("PIXY Kopf Ohren", "audio") == "mikrofone" and G.gruppe_von("PIXY Kopf Augen", "video") == "sonstige", "foreign devices still land in a group"


def test_the_transport_registers_blocked_pushes_only_through_the_given_device_and_prunes_a_rebuilt_vm():
    vm, conf = Vm(), tmp()
    t = G.Transport("feed", vm.req, conf, vm_ids=lambda: {d["id"] for d in vm.ret.list_devices()}, clock=lambda: 1000.0)
    a, b = G.geraet_fuer("K", "tor"), G.geraet_fuer("K", "garten-wache")
    try:
        t(a, "K|tor|x")
        assert False
    except PermissionError:
        pass
    assert vm.state() == {"Kamera Tor": False}, "the first push registered it, BLOCKED"
    vm.ret.approve(vm.ids()["Kamera Tor"])
    t(a, "K|tor|x")
    try:
        t(b, "K|garten-wache|x")                                            # another device: its own registration, still blocked
        assert False
    except PermissionError:
        pass
    assert [x["line"] for x in vm.ret.recent()] == ["K|tor|x"] and oct(os.stat(G.registry_path(conf, "feed")).st_mode & 0o777) == "0o600"
    vm.ret._devices.clear()                                                  # VM rebuilt
    t.letzte_pruefung = -1e18
    assert sorted(t.aufraeumen()) == ["kamera-garten-wache", "kamera-tor"] and G.registry_laden(conf, "feed") == {}
    t.vm_ids = lambda: None                                                  # VM silent: nothing is concluded
    t.letzte_pruefung = -1e18
    t.ensure(a)
    assert t.aufraeumen() == [] and len(G.registry_laden(conf, "feed")) == 1


def test_abgleich_records_follows_andreas_and_restores_only_what_was_approved_after_a_rebuild():
    d = lambda i, n, a: {"id": i, "name": n, "approved": a}
    # first sight: only recorded, nothing changed
    akt, w, _ = G.abgleich([d("1", "Kamera Tor", False), d("2", "PIXY Kopf Augen", True)], {}, {}, 10.0)
    assert akt == [] and w["Kamera Tor"]["approved"] is False and w["PIXY Kopf Augen"]["approved"] is True
    # Andreas blocks PIXY and approves the camera in the Desk (same ids): the record follows, NO action
    akt, w, _ = G.abgleich([d("1", "Kamera Tor", True), d("2", "PIXY Kopf Augen", False)], w, {}, 20.0)
    assert akt == [] and w["Kamera Tor"]["approved"] is True and w["PIXY Kopf Augen"]["approved"] is False
    # VM rebuilt: new ids, everything blocked -> only what Andreas had approved comes back, PIXY (blocked by him) stays blocked
    akt, w2, _ = G.abgleich([d("9", "Kamera Tor", False), d("8", "PIXY Kopf Augen", False), d("7", "Kamera Neu", False)], w, {}, 30.0)
    assert akt == [("Kamera Tor", "9", True, "restored")] and w2["Kamera Tor"]["id"] == "9" and w2["PIXY Kopf Augen"]["approved"] is False and w2["Kamera Neu"]["approved"] is False
    # a block of his is never lifted: same id, VM says blocked, the record follows the VM
    akt, w3, _ = G.abgleich([d("9", "Kamera Tor", False)], w2, {}, 40.0)
    assert akt == [] and w3["Kamera Tor"]["approved"] is False
    # orphan of a host-owned name (other id, approved) is blocked, the live one is untouched
    akt, _w, _ = G.abgleich([d("9", "Kamera Tor", True), d("5", "Kamera Tor", True)], w2, {"Kamera Tor": "9"}, 50.0)
    assert akt == [("Kamera Tor", "5", False, "orphan blocked")]
    # ambiguous duplicate of a foreign name: left alone
    akt, _w, notes = G.abgleich([d("3", "X", True), d("4", "X", False)], {}, {}, 60.0)
    assert akt == [] and notes and "X" in notes[0]


def test_migration_seeds_approved_only_for_devices_that_flowed_through_an_approved_collective_device():
    geraete = [G.geraet_fuer("S", "schirm-1"), G.geraet_fuer("H", "kamera-5"), G.inhalt_geraet("mail"), G.kanal_geraet("wa")]
    w, ja, nein = G.migration_seed({}, geraete, {"host-sehen": True, "host-hoeren": False, "host-inhalt": True}, 1.0)
    assert sorted(ja) == ["Bildschirm 1", "Inhalt Mail", "Kanal WhatsApp"] and nein == ["Mikrofon Kamera 5"], (ja, nein)
    assert w["Bildschirm 1"]["id"] is None, "seeded: applied when the device registers"
    w2, ja2, nein2 = G.migration_seed({"Bildschirm 1": {"id": "x", "approved": False}}, geraete, {"host-sehen": True}, 2.0)
    assert w2["Bildschirm 1"] == {"id": "x", "approved": False} and "Bildschirm 1" not in ja2 + nein2, "an existing record (Andreas' choice) is never overwritten"


def test_ensure_never_lifts_a_block_restores_after_a_rebuild_and_leaves_pixy_alone():
    vm, conf = Vm(), tmp()
    now = [1000.0]
    feed = G.Transport("feed", vm.req, conf, vm_ids=lambda: {d["id"] for d in vm.ret.list_devices()}, clock=lambda: now[0])
    cams = [G.geraet_fuer("K", "tor"), G.geraet_fuer("K", "garten-wache")]
    for c in cams:
        feed.ensure(c)
    pid, _ptok = vm.ret.register("PIXY Kopf Augen", "push", {"modality": "video"})         # the other session's device: registered over the API, never touched by the feeder
    vm.ret.approve(vm.ids()["Kamera Tor"])
    E = ensure_mod(conf, vm.call)
    assert "ok" in E.once() and vm.state() == {"Kamera Tor": True, "Kamera Garten Wache": False, "PIXY Kopf Augen": False}, "recorded, nothing changed"
    assert G.wahl_laden(conf)["Kamera Tor"]["approved"] is True
    vm.ret.revoke(vm.ids()["Kamera Tor"])                                                  # Andreas blocks the camera
    for _ in range(3):
        E.once()
    assert vm.state()["Kamera Tor"] is False and G.wahl_laden(conf)["Kamera Tor"]["approved"] is False, "ensure NEVER lifts his block"
    vm.ret.approve(vm.ids()["Kamera Garten Wache"])
    vm.ret.approve(pid)
    E.once()
    assert G.wahl_laden(conf)["Kamera Garten Wache"]["approved"] is True and G.wahl_laden(conf)["PIXY Kopf Augen"]["approved"] is True
    vm.ret._devices.clear()                                                                # VM rebuilt
    feed.letzte_pruefung = -1e18
    feed.aufraeumen()
    for c in cams:
        feed.ensure(c)
    vm.ret.register("PIXY Kopf Augen", "push", {"modality": "video"})                      # PIXY registers itself again
    assert not any(vm.state().values())
    E.once()
    assert vm.state() == {"Kamera Tor": False, "Kamera Garten Wache": True, "PIXY Kopf Augen": True}, vm.state()     # the choice came back, the blocked one stays blocked
    n = len(vm.ret.list_devices())
    E.once()
    assert len(vm.ret.list_devices()) == n, "ensure registers and removes nothing"


def test_migration_then_ensure_gives_a_new_device_the_approval_andreas_gave_its_collective_device():
    vm, conf = Vm(), tmp()
    sehen = vm.ret.register("host-sehen", "push", {"modality": "video"})[0]
    vm.ret.register("host-hoeren", "push", {"modality": "audio"})
    vm.ret.approve(sehen)                                                                  # Andreas' collective approval of 10.12.
    srcs = [lambda: [("S", "schirm-1", "t"), ("K", "tor", "leer"), ("Z", "kanal-mail", "z=ok")], lambda: [("H", "kamera-5", "abw=1")]]
    r = F.migrate(conf, srcs, vm=vm.ret.list_devices(), jetzt=5.0)
    assert sorted(r["freigegeben"]) == ["Bildschirm 1", "Kamera Tor", "Kanal Handy", "Kanal Mail", "Kanal WhatsApp"], r
    assert "Mikrofon Kamera 5" in r["gesperrt"] and sorted(x for x in r["gesperrt"] if x.startswith("Inhalt")) == ["Inhalt Handy", "Inhalt Mail", "Inhalt WhatsApp"], "host-hoeren/-inhalt were not approved: neither are their children"
    feed = G.Transport("feed", vm.req, conf)
    for d in (G.geraet_fuer("S", "schirm-1"), G.geraet_fuer("K", "tor"), G.geraet_fuer("H", "kamera-5"), G.geraet_fuer("K", "neue-kamera")):
        feed.ensure(d)
    E = ensure_mod(conf, vm.call)
    E.once()
    s = vm.state()
    assert s["Bildschirm 1"] and s["Kamera Tor"] and not s["Mikrofon Kamera 5"] and not s["Kamera Neue Kamera"], s      # inherited; not-approved stays blocked; a NEW camera starts blocked
    vm.ret.revoke(sehen)                                                                   # the collective device is blocked afterwards: the children keep their own state
    E.once()
    assert vm.state()["Bildschirm 1"] and vm.state()["host-sehen"] is False


def test_ensure_never_registers_anything_and_the_registry_files_are_private():
    ens = open(os.path.join(ROOT, "bin", "mgd-retina-ensure"), encoding="utf-8").read()
    assert "/api/retina/register" not in ens, "ensure never registers anything (the feeders do, and PIXY itself)"
    vm, conf = Vm(), tmp()
    G.Transport("inhalt", vm.req, conf).ensure(G.inhalt_geraet("mail"))
    G.wahl_speichern(conf, {"x": {"id": "1", "approved": False}})
    for f in ("geraete-inhalt.json", "wahl.json"):
        assert oct(os.stat(os.path.join(conf, f)).st_mode & 0o777) == "0o600", f
    assert "token" not in open(os.path.join(conf, "wahl.json")).read().lower()


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
