#!/usr/bin/env python3
"""U5 acceptance: banner face assets (mouth visemes with teeth, eyes following the addressee).
Units under test: guest/opt/mgd/assets/face.js and face.css. Contract (checked with node, no browser):
  face.js is UMD-style: `module.exports` in node, `window.MGDFace` in the page, exposing
    VISEMES (the same eight names as speak.py: rest closed open wide round teeth tongue smile)
    mouthShape(name) -> {open, wide, round: 0..1, teeth: bool, tongue: bool}   (unknown name -> the rest shape, never throws)
    eyeOffset(tx, ty, max) -> {x, y}  target in -1..1 scaled by max px, clamped to +-max
    ease(cur, target, dt_ms, tau_ms=120) -> number between cur and target (eased gaze)
    nextBlinkMs(rng) -> ms between 2000 and 7000 using the given rng() in [0,1)
    createFace(host, opts) -> {setViseme(name), lookAt(x, y), setReducedMotion(bool), destroy()} (needs a DOM; only typeof is checked)
  The mouth is SVG with teeth layer; no external URL anywhere except the SVG namespace; no eval/fetch/XHR; pure CSS+JS.
  face.css has an `@media (prefers-reduced-motion: reduce)` block and the classes mgd-mouth, mgd-teeth, mgd-eye, mgd-pupil.
Marker: VOICE-FACE-PASS
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import ROOT, check, finish  # noqa: E402

JS = os.path.join(ROOT, "guest/opt/mgd/assets/face.js")
CSS = os.path.join(ROOT, "guest/opt/mgd/assets/face.css")
for p in (JS, CSS):
    if not os.path.isfile(p):
        print("FAIL missing unit file:", os.path.relpath(p, ROOT))
        sys.exit(1)
js, css = open(JS, encoding="utf-8").read(), open(CSS, encoding="utf-8").read()

# static rules
urls = [u for u in re.findall(r"https?://[^\s'\"`)>]+", js + css) if u.rstrip("/") != "http://www.w3.org/2000/svg"]
check("no_external_urls", urls == [], str(urls))
check("no_eval_fetch_xhr", not re.search(r"\beval\s*\(|\bfetch\s*\(|XMLHttpRequest|\bimport\s*\(|new Function", js))
check("reduced_motion_in_css", re.search(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)", css) is not None)
check("reduced_motion_in_js", "prefers-reduced-motion" in js)
for cls in ("mgd-mouth", "mgd-teeth", "mgd-eye", "mgd-pupil"):
    check("css_class_" + cls, "." + cls in css)
check("svg_mouth_with_teeth", "mgd-teeth" in js and "svg" in js.lower())
check("size_sane", len(js) < 60000 and len(css) < 30000)

# behaviour under node
if not shutil.which("node"):
    check("node_available", False, "node missing")
else:
    prog = r"""
const fs=require('fs'); const code=fs.readFileSync(process.argv[1],'utf8');
const module={exports:{}}; const window={}; new Function('module','exports','window','document','self',code)(module,module.exports,window,undefined,window);
const F=(module.exports&&Object.keys(module.exports).length)?module.exports:window.MGDFace; const out={};
out.keys=Object.keys(F||{}); out.visemes=F.VISEMES; out.shapes={};
for(const v of F.VISEMES){out.shapes[v]=F.mouthShape(v);} out.unknown=F.mouthShape('does-not-exist');
out.eye=[F.eyeOffset(1,0,6),F.eyeOffset(5,-9,6),F.eyeOffset(0,0,6),F.eyeOffset(-0.5,0.5,10)];
out.ease=[F.ease(0,10,16),F.ease(0,10,5000),F.ease(10,0,16)];
let s=1; const rng=()=>{s=(s*16807)%2147483647; return (s-1)/2147483646;}; out.blink=[F.nextBlinkMs(()=>0),F.nextBlinkMs(()=>0.999999),F.nextBlinkMs(rng)];
out.createFace=typeof F.createFace; console.log(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", prog, JS], capture_output=True, text=True, timeout=30)
    ok = r.returncode == 0 and r.stdout.strip().startswith("{")
    check("node_loads_face_js", ok, (r.stderr or r.stdout)[-300:])
    if ok:
        o = json.loads(r.stdout)
        eight = ["rest", "closed", "open", "wide", "round", "teeth", "tongue", "smile"]
        check("viseme_table_complete", o["visemes"] == eight, str(o["visemes"]))
        sh = o["shapes"]
        check("shape_fields", all({"open", "wide", "round", "teeth", "tongue"} <= set(v) for v in sh.values()))
        if all({"open", "wide", "round", "teeth", "tongue"} <= set(v) for v in sh.values()):
            check("rest_is_closed_mouth", sh["rest"]["open"] <= 0.1 and not sh["rest"]["teeth"])
            check("closed_lips", sh["closed"]["open"] == 0)
            check("open_is_wide_open", sh["open"]["open"] >= 0.7)
            check("wide_is_wide", sh["wide"]["wide"] >= 0.6)
            check("round_is_round", sh["round"]["round"] >= 0.6)
            check("teeth_shows_teeth", sh["teeth"]["teeth"] is True)
            check("tongue_shows_tongue", sh["tongue"]["tongue"] is True and sh["tongue"]["open"] > 0.2)
            check("values_in_range", all(0 <= v[k] <= 1 for v in sh.values() for k in ("open", "wide", "round")))
            check("unknown_viseme_is_rest", o["unknown"] == sh["rest"])
        e = o["eye"]
        check("eye_follow_right", abs(e[0]["x"] - 6) < 1e-9 and abs(e[0]["y"]) < 1e-9, str(e[0]))
        check("eye_clamped", abs(e[1]["x"]) <= 6 and abs(e[1]["y"]) <= 6 and abs(e[1]["x"]) == 6, str(e[1]))
        check("eye_center", e[2] == {"x": 0, "y": 0} or (abs(e[2]["x"]) < 1e-9 and abs(e[2]["y"]) < 1e-9))
        check("eye_scaled", abs(e[3]["x"] + 5) < 1e-9 and abs(e[3]["y"] - 5) < 1e-9, str(e[3]))
        ea = o["ease"]
        check("ease_moves_toward_target", 0 < ea[0] < 10 and ea[1] > 9.9 and 0 < ea[2] < 10, str(ea))
        b = o["blink"]
        check("blink_range", b[0] == 2000 and 6999 <= b[1] <= 7000 and 2000 <= b[2] <= 7000, str(b))
        check("createFace_exported", o["createFace"] == "function")

finish("VOICE-FACE-PASS", 26)
