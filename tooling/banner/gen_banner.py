#!/usr/bin/env python3
"""Convert the Machine God banner GIF into braille terminal frames (MGB1 files) for src/ui/machine_god_art.rs.

usage: gen_banner.py BANNER.gif OUTDIR [cols ...]
MGB1 (little endian): b"MGB1", u16 cols, u16 rows, u16 frames, u16 frame_ms,
  frame 0: cols*rows braille bit bytes (U+2800 + byte), then cols*rows colour bytes (0 off, 1 dim, 2 bright, 3 red),
  frames 1..: u16 count, then count * (u16 cell index, u8 bits, u8 colour) = cells that differ from the previous frame.
"""
import struct, sys
from PIL import Image, ImageChops, ImageFilter

STEP, TH, K = 2, 100, 3            # every 2nd GIF frame (10 fps), lit threshold, max-filter size
BIT = (0x01, 0x08, 0x02, 0x10, 0x04, 0x20, 0x40, 0x80)   # braille dot bits, row-major (dy*2+dx)

def cells(f, cols, rows):
    r, g, b = f.split()
    lum = ImageChops.lighter(r, ImageChops.lighter(g, b)).filter(ImageFilter.MaxFilter(K)).resize((cols * 2, rows * 4), Image.BOX)
    red = Image.eval(ImageChops.subtract(r, ImageChops.add(g, g)), lambda v: 255 if v > 30 else 0).resize((cols, rows), Image.BOX).tobytes()
    whi = Image.eval(g, lambda v: 255 if v > 90 else 0).resize((cols, rows), Image.BOX).tobytes()
    L, w = lum.tobytes(), cols * 2
    bits, col = bytearray(cols * rows), bytearray(cols * rows)
    for cy in range(rows):
        for cx in range(cols):
            v = mx = 0
            for d in range(8):
                p = L[(cy * 4 + d // 2) * w + cx * 2 + d % 2]
                if p > TH:
                    v |= BIT[d]; mx = max(mx, p)
            i = cy * cols + cx
            bits[i] = v
            col[i] = 0 if not v else 3 if red[i] > whi[i] and red[i] > 2 else 2 if mx > 170 else 1
    return bytes(bits), bytes(col)

def main():
    gif, out = sys.argv[1], sys.argv[2]
    im = Image.open(gif); W, H = im.size
    frames = []
    for i in range(0, im.n_frames, STEP):
        im.seek(i); frames.append(im.convert("RGB"))
    ms = (im.info.get("duration") or 50) * STEP
    for cols in [int(a) for a in sys.argv[3:]] or [160, 140, 120, 100, 80]:
        rows = round(cols * H / W / 2)
        fr = [cells(f, cols, rows) for f in frames]
        buf = bytearray(b"MGB1" + struct.pack("<4H", cols, rows, len(fr), ms) + fr[0][0] + fr[0][1])
        for prev, cur in zip(fr, fr[1:]):
            d = [j for j in range(cols * rows) if prev[0][j] != cur[0][j] or prev[1][j] != cur[1][j]]
            buf += struct.pack("<H", len(d)) + b"".join(struct.pack("<HBB", j, cur[0][j], cur[1][j]) for j in d)
        # the loop must close: last frame -> frame 0 is done by the reader re-loading frame 0
        open("%s/banner_%d.mgb" % (out, cols), "wb").write(buf)
        print("banner_%d.mgb" % cols, cols, "x", rows, len(fr), "frames", len(buf), "bytes")

if __name__ == "__main__":
    main()
