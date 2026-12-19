#!/usr/bin/env python3
"""okulus_geraete: one Retina device per REAL device (Andreas 2026-12-15: "alle Geraete einzeln freigeben"). Shared by okulus_feed.py, okulus_inhalt.py and bin/mgd-retina-ensure.
  geraet_fuer(channel, key)  feed record -> Geraet(key, name, modality): Bildschirm N, Kamera <X>, Mikrofon <X>, Browser, Kanal Mail/WhatsApp/Handy, Inhalt Mail/WhatsApp/Handy, Lernzahlen.
                             The name starts with the group word (Bildschirm, Kamera, Mikrofon, Kanal, Inhalt); the Desk groups by that prefix (the VM's register call carries only name + modality).
  Transport                  per feeder: registers a device the first time a record needs it (it starts BLOCKED), pushes only through the record's own device, 403 = PermissionError
                             (blocked or unknown). Token file geraete-<owner>.json (0600) in the config dir; stale entries (VM rebuilt) are pruned here, by the owner.
  abgleich / wahl_*          Andreas' choice per device NAME (wahl.json, 0600): remembered, restored after a VM rebuild, a block of his is NEVER lifted. Used by mgd-retina-ensure.
Never prints a token."""
import json, os, re, time, urllib.error
from collections import namedtuple

Geraet = namedtuple("Geraet", "key name modality")
LEGACY = ("host-sehen", "host-hoeren", "host-inhalt")           # the three collective devices of before 2026-12-15 (migration source, then blocked)
KANAL_NAMEN = {"mail": "Mail", "wa": "WhatsApp", "phone": "Handy"}
GRUPPEN = (("Bildschirm", "bildschirme"), ("Kamera", "kameras"), ("Mikrofon", "mikrofone"), ("Kanal", "kanaele"), ("Inhalt", "inhalte"))
NAME_MAX = 40
_LABEL = {}                                                     # ('K', slug) -> raw camera name as the host calls it (filled by the source)


def merke_name(ch, key, name):
    _LABEL[(ch, key)] = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f|]+", " ", str(name or ""))).strip()


def _kappe(name):
    return re.sub(r"\s+", " ", str(name)).strip()[:NAME_MAX]


def geraet_fuer(ch, key):
    """(channel, key) of a feed line -> Geraet. Every line belongs to exactly one device."""
    key = str(key or "")
    if ch == "S":
        m = re.fullmatch(r"(?:schirm|live|bild)-?(\d+)", key)
        if m:
            n = str(int(m.group(1)))
            return Geraet("schirm-" + n, "Bildschirm " + n, "video")
        if key in ("chrome", "chrome-aktiv"):
            return Geraet("browser", "Browser (Chrome-Tabs)", "video")
        return Geraet("schirm-sonst", "Bildschirm (sonstige)", "video")
    if ch == "K":
        lab = _LABEL.get(("K", key)) or key.replace("-", " ").title()
        return Geraet("kamera-" + key, _kappe("Kamera " + lab), "video")
    if ch == "H":
        lab = _LABEL.get(("H", key)) or key.replace("-", " ").capitalize()
        return Geraet("mikrofon-" + key, _kappe("Mikrofon " + lab), "audio")
    if ch == "Z":
        m = re.fullmatch(r"kanal-(mail|wa|phone)", key)
        if m:
            return Geraet("kanal-" + m.group(1), "Kanal " + KANAL_NAMEN[m.group(1)], "video")
        if key in ("foto-lerner", "profil-waechter"):
            return Geraet("lernzahlen", "Lernzahlen", "video")
        return Geraet("zahlen-sonst", "Sonstige Zahlen", "video")
    return Geraet("sonst-" + re.sub(r"[^a-z0-9]+", "-", (str(ch) + "-" + key).lower())[:30], _kappe("Sonstige " + str(ch) + " " + key), "video")


def inhalt_geraet(kanal):
    return Geraet("inhalt-" + kanal, "Inhalt " + KANAL_NAMEN.get(kanal, kanal), "video")


def kanal_geraet(kanal):
    return Geraet("kanal-" + kanal, "Kanal " + KANAL_NAMEN.get(kanal, kanal), "video")


STATIC_FEED = (kanal_geraet("mail"), kanal_geraet("wa"), kanal_geraet("phone"), Geraet("lernzahlen", "Lernzahlen", "video"), Geraet("browser", "Browser (Chrome-Tabs)", "video"))
STATIC_INHALT = tuple(inhalt_geraet(k) for k in ("mail", "wa", "phone"))


def legacy_fuer(dev):
    """which collective device carried this device's lines before (for the one-time migration)"""
    if dev.name.startswith("Mikrofon"):
        return "host-hoeren"
    if dev.name.startswith("Inhalt"):
        return "host-inhalt"
    return "host-sehen"


def gruppe_von(name, modality=None):
    """the Desk's grouping, mirrored here for tests/status: bildschirme, kameras, mikrofone, kanaele, inhalte, sonstige"""
    n = str(name or "")
    for pre, g in GRUPPEN:
        if n == pre or n.startswith(pre + " "):
            return g
    return "mikrofone" if modality == "audio" else "sonstige"


# ---------------------------------------------------------------- files (0600, atomic)
def _jload(p):
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _jsave(p, d):
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    fd = os.open(p + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(d, fh, sort_keys=True)
    os.replace(p + ".tmp", p)


def registry_path(conf, owner):
    return os.path.join(conf, "geraete-%s.json" % owner)


def registry_laden(conf, owner):
    return {k: v for k, v in _jload(registry_path(conf, owner)).items() if isinstance(v, dict) and v.get("id")}


def eigene_ids(conf):
    """{device name: id} of everything the host feeders registered (both registries); no tokens"""
    out = {}
    for owner in ("feed", "inhalt"):
        for v in registry_laden(conf, owner).values():
            if v.get("name"):
                out[v["name"]] = v["id"]
    return out


def wahl_laden(conf):
    return {k: v for k, v in _jload(os.path.join(conf, "wahl.json")).items() if isinstance(v, dict)}


def wahl_speichern(conf, w):
    _jsave(os.path.join(conf, "wahl.json"), w)


# ---------------------------------------------------------------- transport
class Transport:
    """Registers devices lazily and pushes through exactly the device handed in. req(path, body) is okulus_feed._req (or a stand-in); vm_ids() -> set of ids the VM knows, or None when unknown."""

    def __init__(self, owner, req, conf, vm_ids=None, clock=time.time, pruefen_s=60.0):
        self.owner, self.req, self.conf, self.vm_ids, self.clock, self.pruefen_s = owner, req, conf, vm_ids, clock, pruefen_s
        self.letzte_pruefung = -1e18

    def _reg(self):
        return registry_laden(self.conf, self.owner)

    def aufraeumen(self):
        """drop entries whose id the VM no longer knows (after a rebuild): they are registered again, blocked, at the next push. Only when the VM answered a real list."""
        if not self.vm_ids or self.clock() - self.letzte_pruefung < self.pruefen_s:
            return []
        self.letzte_pruefung = self.clock()
        try:
            ids = self.vm_ids()
        except Exception:                                   # noqa: BLE001
            return []
        if ids is None:
            return []
        reg = self._reg()
        weg = [k for k, v in reg.items() if v["id"] not in ids]
        if weg:
            for k in weg:
                reg.pop(k, None)
            _jsave(registry_path(self.conf, self.owner), reg)
        return weg

    def ensure(self, dev):
        """-> registry entry of the device; registers it (BLOCKED) when this feeder has none yet"""
        reg = self._reg()
        e = reg.get(dev.key)
        if e and e.get("name") == dev.name:
            return e
        r = self.req("/api/retina/register", {"name": dev.name, "modality": dev.modality})
        e = {"id": r["id"], "token": r["token"], "name": dev.name, "modality": dev.modality}
        reg[dev.key] = e
        _jsave(registry_path(self.conf, self.owner), reg)
        return e

    def __call__(self, dev, text):
        self.aufraeumen()
        e = self.ensure(dev)
        try:
            self.req("/api/retina/push", {"id": e["id"], "token": e["token"], "text": text})
        except urllib.error.HTTPError as ex:
            if ex.code == 403:
                raise PermissionError("not approved") from ex
            raise

    def geraete(self):
        return {k: {"id": v["id"], "name": v.get("name")} for k, v in self._reg().items()}


# ---------------------------------------------------------------- Andreas' choice per device name
def abgleich(devs, wahl, eigen, jetzt):
    """One pass of mgd-retina-ensure as a pure function.
    devs   [{id,name,approved}] of the VM Retina          wahl  {name: {id, approved, seit, seed?}}          eigen {name: id} of the host feeders' own devices
    -> (aktionen [(name, id, approved, text)], neue_wahl, notizen)
    Rules: a name without an entry is only RECORDED (state as found, a new device is blocked). Same id as recorded: the VM state IS Andreas' choice, the entry follows it (a block is never lifted).
    New id for a known name (VM rebuilt) or an entry seeded by the migration (id None): the recorded choice is restored (approve only when it was approved, never anything else).
    Own devices: a second device of the same name with another id is an orphan and is blocked if it is approved. Foreign devices (PIXY, kameras, ...) are treated like any other; ambiguous duplicates are left alone."""
    by_name = {}
    for d in devs:
        by_name.setdefault(d["name"], []).append(d)
    akt, notizen, neu = [], [], {k: dict(v) for k, v in wahl.items()}
    for name in sorted(by_name):
        lst = by_name[name]
        if name in eigen:
            for d in lst:
                if d["id"] != eigen[name] and d.get("approved"):
                    akt.append((name, d["id"], False, "orphan blocked"))
            lst = [d for d in lst if d["id"] == eigen[name]]
            if not lst:
                continue
        if len(lst) != 1:
            notizen.append("duplicate name left alone: " + name)
            continue
        d = lst[0]
        ap = bool(d.get("approved"))
        e = neu.get(name)
        if e is None:
            neu[name] = {"id": d["id"], "approved": ap, "seit": jetzt}
        elif e.get("id") == d["id"]:
            if bool(e.get("approved")) != ap:
                e["approved"], e["seit"] = ap, jetzt             # Andreas switched it in the Desk: remember
        else:
            if e.get("approved") and not ap:
                akt.append((name, d["id"], True, "restored"))
            elif ap and not e.get("approved"):
                e["approved"] = True                             # a new id that is already approved: only Andreas can have done that
            e["id"] = d["id"]
    return akt, neu, notizen


def migration_seed(wahl, geraete, legacy_approved, jetzt, marke="einzelgeraete-20261215"):
    """One-time migration (Andreas 2026-12-10 approved the collective devices): a device that already flows through an approved collective device inherits 'approved'.
    Never overwrites an existing entry. -> (neue_wahl, [names seeded approved], [names seeded blocked])"""
    neu, ja, nein = {k: dict(v) for k, v in wahl.items()}, [], []
    for dev in geraete:
        if dev.name in neu:
            continue
        ap = bool(legacy_approved.get(legacy_fuer(dev)))
        neu[dev.name] = {"id": None, "approved": ap, "seit": jetzt, "seed": marke}
        (ja if ap else nein).append(dev.name)
    return neu, ja, nein
