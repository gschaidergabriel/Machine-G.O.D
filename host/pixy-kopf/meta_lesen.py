"""meta_lesen.py -- liest ein paar UVC-Metadaten-Puffer von /dev/video1 (V4L2 META_CAPTURE, nur Lesen). Der Strom laeuft nur, solange video0 streamt (macht retina-sichtd)."""
import fcntl, mmap, os, select, struct, sys, time
G_FMT, REQBUFS, QUERYBUF, QBUF, DQBUF, STREAMON, STREAMOFF = 0xC0D05604, 0xC0145608, 0xC0585609, 0xC058560F, 0xC0585611, 0x40045612, 0x40045613
META = 13
BUF = "IIIII4xqqIIBBBB4sIIQIIi4x"


def finde_meta_knoten():
    import glob
    for p in sorted(glob.glob("/sys/class/video4linux/video*/name")):
        try:
            if "PIXY" in open(p).read().upper() and open(os.path.dirname(p) + "/index").read().strip() == "1":
                return "/dev/" + p.split("/")[4]
        except OSError:
            pass
    return None


def lesen(node=None, n=6, frist=6.0):
    node = node or finde_meta_knoten()
    fd = os.open(node, os.O_RDWR)
    f = bytearray(208)
    struct.pack_into("I", f, 0, META)
    fcntl.ioctl(fd, G_FMT, f)
    fourcc, size = struct.unpack_from("II", f, 8)
    info = {"format": struct.pack("I", fourcc).decode("latin1"), "puffer": size}
    rb = bytearray(struct.pack("IIII20x"[:16], 4, META, 1, 0))
    rb = bytearray(20)
    struct.pack_into("III", rb, 0, 4, META, 1)
    fcntl.ioctl(fd, REQBUFS, rb)
    maps = []
    for i in range(4):
        b = bytearray(88)
        struct.pack_into("II", b, 0, i, META)
        struct.pack_into("I", b, 60, 1)
        fcntl.ioctl(fd, QUERYBUF, b)
        length = struct.unpack_from("I", b, 72)[0]
        off = struct.unpack_from("Q", b, 64)[0]
        maps.append(mmap.mmap(fd, length, mmap.MAP_SHARED, mmap.PROT_READ, offset=off))
        q = bytearray(88)
        struct.pack_into("III", q, 0, i, META, 0)
        struct.pack_into("I", q, 60, 1)
        fcntl.ioctl(fd, QBUF, q)
    fcntl.ioctl(fd, STREAMON, struct.pack("I", META))
    out, t0 = [], time.time()
    while len(out) < n and time.time() - t0 < frist:
        if not select.select([fd], [], [], 0.5)[0]:
            continue
        b = bytearray(88)
        struct.pack_into("II", b, 0, 0, META)
        struct.pack_into("I", b, 60, 1)
        fcntl.ioctl(fd, DQBUF, b)
        idx, _, used = struct.unpack_from("III", b, 0)
        out.append(bytes(maps[idx][:used]))
        q = bytearray(88)
        struct.pack_into("III", q, 0, idx, META, 0)
        struct.pack_into("I", q, 60, 1)
        fcntl.ioctl(fd, QBUF, q)
    fcntl.ioctl(fd, STREAMOFF, struct.pack("I", META))
    os.close(fd)
    return info, out


if __name__ == "__main__":
    info, out = lesen()
    print(info, len(out))
    for b in out:
        print(len(b), b.hex())
