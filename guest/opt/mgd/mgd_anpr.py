#!/usr/bin/env python3
"""mgd_anpr: license plate recognition (ANPR, Kennzeichen-Erkennung), local and offline, CPU only.

One module for both sides:
  - Machine God (guest VM): /opt/mgd/bin/mgd-kennzeichen uses it with the runtime unpacked from /opt/mgd/anpr-runtime.tar.gz.
  - Retina (andreas host): bin/retina-kennzeichen runs it in ~/.local/share/retina-venv (onnxruntime, numpy, cv2 already there).

Models (free, MIT, ONNX, never downloaded at run time; see docs/anpr/SPEC.md and anpr_models/SHA256SUMS):
  detector.onnx    open-image-models yolo-v9-t-384-license-plates-end2end (1x3x384x384 float in, Nx7 [batch,x1,y1,x2,y2,cls,score] out)
  ocr.onnx         fast-plate-ocr cct_xs_v2_global (Nx64x128x3 uint8 in, plate Nx10x37 + region Nx66 out)
  ocr_config.json  alphabet, pad char, image size, region names

Privacy: plates are personal data. The image and the result stay in RAM; this module writes nothing and logs nothing.
Needs only numpy + onnxruntime; images are decoded by cv2, PIL or ffmpeg (whichever exists); resizing is numpy, so host and VM agree.
"""
import json
import os
import re
import shutil
import subprocess
import sys

DET_FILE, OCR_FILE, CFG_FILE = "detector.onnx", "ocr.onnx", "ocr_config.json"
DET_SIZE = 384
DET_MIN_SCORE = 0.30
MIN_CONF = 0.40              # below this a plate is reported as UNSURE, not dropped
MARGIN = 0.06                # border added around the detected plate before OCR
MAX_PLATES = 5
AT_PATTERN = re.compile(r"^[A-Z]{1,2}\d{1,5}[A-Z]{1,3}$")   # Austria: district, digits, letters (W12345A, GU1234X)
MAX_PIXELS = 40_000_000
DOT = "•"


def model_dirs():
    return [os.environ.get("MGD_ANPR_MODELS", ""), "/opt/mgd/anpr/models",
            os.path.expanduser("~/.cache/mgd-anpr/models"), os.path.expanduser("~/.local/share/mgd-anpr/modelle")]


def _np():
    import numpy as np  # noqa: PLC0415 (late: in the VM numpy comes from the unpacked runtime)
    return np


# ------------------------------------------------------------------ image loading -> RGB uint8 HxWx3
def load_rgb(path):
    """Decode an image file to RGB uint8. Tries cv2, then PIL, then ffmpeg. ValueError if nothing can read it."""
    np = _np()
    if not os.path.isfile(path):
        raise ValueError("no such file")
    try:
        import cv2  # noqa: PLC0415
        bgr = cv2.imread(path, cv2.IMREAD_COLOR)
        if bgr is not None:
            return np.ascontiguousarray(bgr[:, :, ::-1])
    except ImportError:
        pass
    try:
        from PIL import Image  # noqa: PLC0415
        try:
            with Image.open(path) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise ValueError("image too large")
                return np.asarray(im.convert("RGB"), dtype=np.uint8)
        except OSError as e:
            raise ValueError("unreadable image") from e
    except ImportError:
        pass
    return _ffmpeg_rgb(path)


def _ffmpeg_rgb(path):
    np = _np()
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ff or not fp:
        raise ValueError("no image decoder (cv2, PIL or ffmpeg) available")
    p = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                       capture_output=True, text=True, timeout=30)
    try:
        w, h = [int(x) for x in p.stdout.strip().split(",")[:2]]
    except ValueError as e:
        raise ValueError("unreadable image") from e
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        raise ValueError("image too large")
    r = subprocess.run([ff, "-v", "error", "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60)
    if r.returncode or len(r.stdout) < w * h * 3:
        raise ValueError("unreadable image")
    return np.frombuffer(r.stdout[:w * h * 3], dtype=np.uint8).reshape(h, w, 3)


# ------------------------------------------------------------------ numpy image ops
def resize_bilinear(img, out_w, out_h):
    """Bilinear resize with half-pixel centers (like cv2 INTER_LINEAR). HxWxC uint8 -> out_h x out_w x C uint8."""
    np = _np()
    h, w = img.shape[:2]
    if (w, h) == (out_w, out_h):
        return img.copy()
    ys = np.clip((np.arange(out_h) + 0.5) * (h / out_h) - 0.5, 0, h - 1)
    xs = np.clip((np.arange(out_w) + 0.5) * (w / out_w) - 0.5, 0, w - 1)
    y0, x0 = np.floor(ys).astype(np.int64), np.floor(xs).astype(np.int64)
    y1, x1 = np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)
    wy, wx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    f = img.astype(np.float32)
    top = f[y0][:, x0] * (1 - wx) + f[y0][:, x1] * wx
    bot = f[y1][:, x0] * (1 - wx) + f[y1][:, x1] * wx
    return np.clip(top * (1 - wy) + bot * wy + 0.5, 0, 255).astype(np.uint8)


def letterbox(img, size):
    """Keep the aspect ratio, pad with grey 114. -> (size x size x 3, scale, pad_x, pad_y)."""
    np = _np()
    h, w = img.shape[:2]
    s = min(size / w, size / h)
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    px, py = (size - nw) // 2, (size - nh) // 2
    canvas[py:py + nh, px:px + nw] = resize_bilinear(img, nw, nh)
    return canvas, s, px, py


# ------------------------------------------------------------------ decoding (pure numpy, tested without models)
def decode_detections(out, scale, px, py, img_w, img_h, min_score=DET_MIN_SCORE):
    """(N,7) or (1,N,7) rows [batch,x1,y1,x2,y2,cls,score] in letterbox pixels -> [(score, (x1,y1,x2,y2))] in image pixels, best first."""
    np = _np()
    a = np.asarray(out, dtype=np.float32)
    if a.ndim == 3 and a.shape[0] == 1:
        a = a[0]
    if a.ndim != 2 or (a.size and a.shape[1] != 7):
        raise ValueError("unexpected detector output shape %s" % (a.shape,))
    boxes = []
    for r in a:
        sc = float(r[6])
        if sc < min_score:
            continue
        x1, x2 = [(float(v) - px) / scale for v in (r[1], r[3])]
        y1, y2 = [(float(v) - py) / scale for v in (r[2], r[4])]
        x1, x2 = max(0.0, min(img_w - 1.0, x1)), max(0.0, min(img_w - 1.0, x2))
        y1, y2 = max(0.0, min(img_h - 1.0, y1)), max(0.0, min(img_h - 1.0, y2))
        if x2 - x1 >= 4 and y2 - y1 >= 2:
            boxes.append((sc, (x1, y1, x2, y2)))
    return sorted(boxes, key=lambda t: -t[0])


def _softmax_rows(p):
    np = _np()
    e = np.exp(p - p.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def decode_plate(probs, alphabet, pad):
    """OCR head (slots x alphabet) -> (text without padding, mean char confidence). Logits are softmaxed first."""
    np = _np()
    p = np.asarray(probs, dtype=np.float32).reshape(-1, len(alphabet))
    if not np.allclose(p.sum(axis=1), 1.0, atol=0.05):
        p = _softmax_rows(p)
    idx, conf = p.argmax(axis=1), p.max(axis=1)
    chars = [(alphabet[int(i)], float(c)) for i, c in zip(idx, conf) if alphabet[int(i)] != pad]
    if not chars:
        return "", 0.0
    return "".join(c for c, _ in chars), sum(c for _, c in chars) / len(chars)


def decode_region(probs, regions):
    np = _np()
    if probs is None or not regions:
        return None, 0.0
    p = np.asarray(probs, dtype=np.float32).reshape(-1)
    if p.size != len(regions):
        return None, 0.0
    if not np.isclose(p.sum(), 1.0, atol=0.05):
        p = _softmax_rows(p)
    i = int(p.argmax())
    return regions[i], float(p[i])


def normalize(text):
    """Upper case, only A-Z and 0-9 (spaces, dashes and the coat of arms are not characters)."""
    return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def at_format(norm):
    return bool(norm and AT_PATTERN.match(norm))


def mask(norm):
    """Privacy view for anything that may reach a cloud model: first and last character, the rest as dots."""
    if not norm:
        return ""
    if len(norm) <= 2:
        return DOT * len(norm)
    return norm[0] + DOT * (len(norm) - 2) + norm[-1]


# ------------------------------------------------------------------ the pipeline
def find_model_dir():
    for d in model_dirs():
        if d and all(os.path.isfile(os.path.join(d, f)) for f in (DET_FILE, OCR_FILE, CFG_FILE)):
            return d
    return None


class Anpr:
    """Detector + OCR on CPU. Sessions can be injected (tests). read(rgb) -> list of plates, best first."""

    def __init__(self, model_dir=None, det=None, ocr=None, cfg=None, threads=2):
        if det is None or ocr is None or cfg is None:
            model_dir = model_dir or find_model_dir()
            if not model_dir:
                raise RuntimeError("ANPR models not found (looked in %s)" % ", ".join(d for d in model_dirs() if d))
            import onnxruntime as ort  # noqa: PLC0415
            so = ort.SessionOptions()
            so.intra_op_num_threads, so.inter_op_num_threads, so.log_severity_level = int(threads), 1, 3
            prov = ["CPUExecutionProvider"]
            det = det or ort.InferenceSession(os.path.join(model_dir, DET_FILE), sess_options=so, providers=prov)
            ocr = ocr or ort.InferenceSession(os.path.join(model_dir, OCR_FILE), sess_options=so, providers=prov)
            if cfg is None:
                with open(os.path.join(model_dir, CFG_FILE), encoding="utf-8") as fh:
                    cfg = json.load(fh)
        self._det, self._ocr, self.cfg, self.model_dir = det, ocr, cfg, model_dir
        self.alphabet, self.pad = str(cfg["alphabet"]), str(cfg.get("pad_char", "_"))
        self.ocr_h, self.ocr_w = int(cfg.get("img_height", 64)), int(cfg.get("img_width", 128))
        self.rgb = str(cfg.get("image_color_mode", "rgb")).lower() == "rgb"
        self.regions = list(cfg.get("plate_regions") or [])
        self._ocr_outs = [o.name for o in ocr.get_outputs()]

    def detect(self, rgb):
        np = _np()
        img, s, px, py = letterbox(rgb, DET_SIZE)
        x = np.ascontiguousarray(img.transpose(2, 0, 1)[None]).astype(np.float32) / 255.0
        out = self._det.run(None, {self._det.get_inputs()[0].name: x})[0]
        return decode_detections(out, s, px, py, rgb.shape[1], rgb.shape[0])

    def read_crop(self, crop):
        """One plate crop (RGB) -> (raw text, char confidence, region, region confidence)."""
        np = _np()
        g = resize_bilinear(crop, self.ocr_w, self.ocr_h)
        if not self.rgb:
            g = (g.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).round().astype(np.uint8)[:, :, None]
        outs = self._ocr.run(None, {self._ocr.get_inputs()[0].name: np.ascontiguousarray(g[None])})
        named = dict(zip(self._ocr_outs, outs))
        text, conf = decode_plate(named.get("plate", outs[0])[0], self.alphabet, self.pad)
        region, rconf = decode_region(named["region"][0] if "region" in named else None, self.regions)
        return text, conf, region, rconf

    def read(self, rgb):
        results = []
        for score, (x1, y1, x2, y2) in self.detect(rgb)[:MAX_PLATES]:
            mx, my = (x2 - x1) * MARGIN, (y2 - y1) * MARGIN
            a, b = int(max(0, x1 - mx)), int(max(0, y1 - my))
            c, d = int(min(rgb.shape[1], x2 + mx + 1)), int(min(rgb.shape[0], y2 + my + 1))
            raw, cconf, region, rconf = self.read_crop(rgb[b:d, a:c])
            norm = normalize(raw)
            if not norm:
                continue
            conf = round(cconf * score ** 0.5, 3)          # detector and OCR must both be convinced
            results.append({"text": norm, "confidence": conf, "ocr_confidence": round(cconf, 3), "detector_score": round(score, 3),
                            "region": region, "region_confidence": round(rconf, 3), "at_format": at_format(norm),
                            "sure": conf >= MIN_CONF, "box": [a, b, c, d]})
        return sorted(results, key=lambda r: -r["confidence"])


def read_image(path, anpr=None):
    """Path -> list of plate dicts (best first). ValueError for an unreadable image, RuntimeError without models."""
    rgb = load_rgb(path)
    return (anpr or Anpr()).read(rgb)


def format_line(r, masked=False):
    t = mask(r["text"]) if masked else r["text"]
    reg = (", country guess %s %.2f" % (r["region"], r["region_confidence"])) if r.get("region") else ""
    return "%s  confidence %.2f%s%s%s" % (t, r["confidence"], reg, ", AT format" if r["at_format"] else "", "" if r["sure"] else ", UNSURE")


def main(argv=None):
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(description="Local license plate recognition (offline, CPU). Prints plate text + confidence; stores nothing.")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--models", help="model directory (detector.onnx, ocr.onnx, ocr_config.json)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--masked", action="store_true", help="mask the plate text (first and last character only)")
    a = ap.parse_args(argv)
    try:
        anpr = Anpr(a.models)
    except RuntimeError as e:
        print("ANPR_NO_MODELS %s" % e, file=sys.stderr)
        return 3
    rc, out = 0, []
    for p in a.images:
        name = os.path.basename(p)
        try:
            res = read_image(p, anpr)
        except ValueError as e:
            rc = 2
            out.append({"image": name, "error": str(e)})
            if not a.json:
                print("%s: error: %s" % (name, e))
            continue
        if a.masked:
            res = [dict(r, text=mask(r["text"])) for r in res]
        out.append({"image": name, "plates": res})
        if not a.json:
            for line in ([format_line(r) for r in res] or ["no plate found"]):
                print("%s: %s" % (name, line))
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
