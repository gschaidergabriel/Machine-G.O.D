"""uvc.py -- reine ioctl-Anbindung an die UVC-Controls der PIXY (kein v4l2-ctl noetig). Pan/Tilt in Bogensekunden (3600 = 1 Grad).
Nur Steuer-ioctls (VIDIOC_QUERYCTRL/G_CTRL/S_CTRL); es wird kein Bild gelesen."""
import fcntl
import glob
import os
import struct

QUERYCTRL = 0xC0445624
G_CTRL = 0xC008561B
S_CTRL = 0xC008561C
NEXT_CTRL = 0x80000000
CID_PAN, CID_TILT, CID_ZOOM = 0x009A0908, 0x009A0909, 0x009A090D   # V4L2_CID_PAN_ABSOLUTE / TILT_ABSOLUTE / ZOOM_ABSOLUTE(Kamera-Klasse 0x009A090D)
PRO_GRAD = 3600
PAN_MAX_G, TILT_MAX_G = 150.0, 90.0
TILT_SICHER_MIN_G = -60.0     # Firmware-Privatfalle: Tilt <= -85 Grad deckt die Linse ab (emeet-pixyd privacy_trap.go) -> weit davor stoppen
TYPEN = {1: "int", 2: "bool", 3: "menu", 4: "button", 5: "int64", 6: "ctrl_class", 7: "string", 8: "bitmask", 9: "int_menu"}


def finde_knoten():
    """Der Capture-Knoten der PIXY (der mit Pan/Tilt), nicht der Metadaten-Knoten."""
    for p in sorted(glob.glob("/sys/class/video4linux/video*/name")):
        try:
            if "PIXY" in open(p).read().upper():
                node = "/dev/" + p.split("/")[4]
                try:
                    fd = os.open(node, os.O_RDWR)
                except OSError:
                    continue
                try:
                    q(fd, CID_PAN)
                    return node
                except OSError:
                    pass
                finally:
                    os.close(fd)
        except OSError:
            pass
    return None


def q(fd, cid):
    b = bytearray(struct.pack("II32siiiiIII", cid, 0, b"", 0, 0, 0, 0, 0, 0, 0))
    fcntl.ioctl(fd, QUERYCTRL, b)
    cid, typ, name, mn, mx, st, df, fl, _, _ = struct.unpack("II32siiiiIII", b)
    return {"id": cid, "typ": TYPEN.get(typ, typ), "name": name.rstrip(b"\0").decode(), "min": mn, "max": mx, "step": st, "default": df, "flags": fl}


def alle(fd):
    out, cid = [], NEXT_CTRL
    while True:
        try:
            info = q(fd, cid)
        except OSError:
            break
        out.append(info)
        cid = info["id"] | NEXT_CTRL
    return out


def get(fd, cid):
    b = bytearray(struct.pack("Ii", cid, 0))
    fcntl.ioctl(fd, G_CTRL, b)
    return struct.unpack("Ii", b)[1]


def set_(fd, cid, v):
    fcntl.ioctl(fd, S_CTRL, bytearray(struct.pack("Ii", cid, int(v))))


class KopfWeg(OSError):
    """Kamera gerade nicht da (abgezogen/umgesteckt); der Dienst sucht selbst weiter"""


class Kopf:
    """Pan/Tilt in Grad (gerundet auf 1 Grad-Raster der Firmware), geklemmt auf sichere Grenzen.
    Selbstheilend: verschwindet der Videoknoten (Kamera umgesteckt, neuer Knoten), wird er neu gesucht und neu geoeffnet -- kein Dienstneustart noetig. Oeffnet erst bei der ersten Benutzung."""
    FEHLER = (19, 9, 25, 5, 2, 71, 32)           # ENODEV, EBADF, ENOTTY, EIO, ENOENT, EPROTO, EPIPE

    def __init__(self, node=None, finder=None):
        self.node0 = node
        self.finder = finder or finde_knoten
        self.node, self.fd = None, None
        self.neuoeffnungen = 0
        self.letzter_fehler = None
        try:
            self._oeffne()
        except OSError:
            pass                                         # Kamera beim Start nicht da: spaeter weiter versuchen

    def _oeffne(self):
        self._zu()
        n = self.node0 or self.finder()
        if not n:
            raise KopfWeg(19, "PIXY-Videoknoten nicht gefunden")
        self.fd = os.open(n, os.O_RDWR)
        self.node = n

    def _zu(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.fd, self.node = None, None

    def close(self):
        self._zu()

    def _mit_heilung(self, fn):
        for versuch in (0, 1):
            try:
                if self.fd is None:
                    self._oeffne()
                    self.neuoeffnungen += 1
                return fn(self.fd)
            except OSError as e:
                self.letzter_fehler = "%s: %s" % (type(e).__name__, e)
                if versuch == 0 and (isinstance(e, KopfWeg) or e.errno in self.FEHLER):
                    self._zu()                           # neu suchen, ein zweiter Versuch
                    continue
                if isinstance(e, KopfWeg):
                    raise
                if e.errno in self.FEHLER:
                    self._zu()
                    raise KopfWeg(19, "PIXY nicht erreichbar (%s)" % e)
                raise

    def lies(self):
        return self._mit_heilung(lambda fd: (get(fd, CID_PAN) / PRO_GRAD, get(fd, CID_TILT) / PRO_GRAD))

    def setze(self, pan=None, tilt=None):
        def f(fd):
            if pan is not None:
                p = max(-PAN_MAX_G + 5, min(PAN_MAX_G - 5, float(pan)))
                set_(fd, CID_PAN, round(p) * PRO_GRAD)
            if tilt is not None:
                t = max(TILT_SICHER_MIN_G, min(TILT_MAX_G - 5, float(tilt)))
                set_(fd, CID_TILT, round(t) * PRO_GRAD)
            return (get(fd, CID_PAN) / PRO_GRAD, get(fd, CID_TILT) / PRO_GRAD)
        return self._mit_heilung(f)

    def zoom(self, wert=None):
        def f(fd):
            if wert is not None:
                set_(fd, CID_ZOOM, int(wert))
            return get(fd, CID_ZOOM)
        return self._mit_heilung(f)
