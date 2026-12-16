"""firmware.py -- die HID-Schnittstelle der PIXY-Firmware. Nur BELEGTE Befehle:
  * Modus (Interface 0x01): 0 Leerlauf, 1 Tracking, 2 Privat   -- ~/.local/bin/pixy, github.com/LarsArtmann/emeet-pixyd hid.go (auf Hardware erprobt, hier ebenso)
  * Audio (Interface 0x05): 1 Rauschfilter (NC), 2 Live, 3 Original   -- hid.go
  * Geste (Interface 0x04): 0/1                                       -- hid.go
  * Abfragen (nur lesen): wie queryTracking/queryAudio/queryGesture in device.go
Alles andere (Motor-/Zielverfolgungs-Familie V2, Licht, Werksreset...) wird NICHT gesendet; nur GET-Proben zum Messen sind in `probe_get` ausdruecklich getrennt.
Rueckgabe/Ereignisse: rohe 32-Byte-Berichte werden nur als Hex im Speicher gehalten."""
import glob
import os
import select
import time

HID_LEN = 32
CFG, MARK = 0x09, 0x01
IF_TRACK, IF_GESTE, IF_AUDIO = 0x01, 0x04, 0x05
MODI = {"leerlauf": 0x00, "tracking": 0x01, "privat": 0x02}
AUDIO = {"nc": 0x01, "live": 0x02, "original": 0x03}


def hidraw_knoten():
    for p in sorted(glob.glob("/sys/class/hidraw/hidraw*/device/uevent")):
        try:
            if "328F:000000C0" in open(p).read().upper():
                return "/dev/" + p.split("/")[4]
        except OSError:
            pass
    return None


def _cfg(iface, byte):
    return bytes([CFG, iface, MARK, 0, 0, MARK, 0, MARK, byte]).ljust(HID_LEN, b"\0")


def _commit(iface):
    return bytes([CFG, iface, MARK, iface]).ljust(HID_LEN, b"\0")


def senden(node, config, commit):
    fd = os.open(node, os.O_WRONLY)
    try:
        os.write(fd, config)
        time.sleep(0.2)
        os.write(fd, commit)
    finally:
        os.close(fd)


def setze_modus(name, node=None):
    node = node or hidraw_knoten()
    if not node:
        raise OSError("PIXY-hidraw nicht gefunden")
    senden(node, _cfg(IF_TRACK, MODI[name]), _commit(IF_TRACK))


def setze_audio(name, node=None):
    node = node or hidraw_knoten()
    if not node:
        raise OSError("PIXY-hidraw nicht gefunden")
    senden(node, _cfg(IF_AUDIO, AUDIO[name]), _commit(IF_AUDIO))


def setze_geste(an, node=None):
    node = node or hidraw_knoten()
    if not node:
        raise OSError("PIXY-hidraw nicht gefunden")
    senden(node, _cfg(IF_GESTE, 1 if an else 0), _commit(IF_GESTE))


def anfrage(node, payload, frist=0.6):
    """Bericht senden, erste Antwort lesen (<= frist s). -> bytes oder None. Der hidraw-Knoten ist geteilt: nur kurz offen."""
    fd = os.open(node, os.O_RDWR | os.O_NONBLOCK)
    try:
        # alte, noch ungelesene Berichte verwerfen
        while select.select([fd], [], [], 0)[0]:
            try:
                os.read(fd, 64)
            except BlockingIOError:
                break
        os.write(fd, bytes(payload).ljust(HID_LEN, b"\0"))
        t0 = time.time()
        while time.time() - t0 < frist:
            if select.select([fd], [], [], 0.1)[0]:
                return os.read(fd, 64)
        return None
    finally:
        os.close(fd)


def lies_modus(node=None):
    node = node or hidraw_knoten()
    r = anfrage(node, [CFG, IF_TRACK, 0x01, 0x01])
    if r and len(r) >= 9 and r[0] == CFG and r[1] == IF_TRACK:
        return {0: "leerlauf", 1: "tracking", 2: "privat"}.get(r[8], "unbekannt(%d)" % r[8])
    return None


def lies_audio(node=None):
    node = node or hidraw_knoten()
    r = anfrage(node, [CFG, IF_AUDIO, 0x00, 0x04])
    if r and len(r) >= 9 and r[0] == CFG and r[1] == IF_AUDIO:
        return {1: "nc", 2: "live", 3: "original"}.get(r[8], "unbekannt(%d)" % r[8])
    return None


def lies_geste(node=None):
    node = node or hidraw_knoten()
    r = anfrage(node, [CFG, IF_GESTE, 0x02, 0x01, 0x00, MARK, 0x00, MARK, 0x02])
    if r and len(r) >= 9 and r[0] == CFG and r[1] == IF_GESTE:
        return bool(r[-1] == 1)
    return None


def probe_get(node, head4, extra=b""):
    """NUR LESEN: ein bekannter GET-Kopf (4 Byte) aus emeet-pixyd docs/hid-protocol-official-map.md. -> hex der Antwort oder None."""
    r = anfrage(node, bytes(head4) + extra)
    return None if r is None else r.hex()


def beobachte(node, sekunden, auf_bericht):
    """passiv mitlesen, was die Kamera von sich aus sendet. auf_bericht(ts, bytes)"""
    fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
    try:
        t0 = time.time()
        while time.time() - t0 < sekunden:
            if select.select([fd], [], [], 0.25)[0]:
                try:
                    auf_bericht(time.time(), os.read(fd, 64))
                except BlockingIOError:
                    pass
    finally:
        os.close(fd)
