#!/usr/bin/env python3
"""Inline src/md.js, store.js, palette.js, app.js (+ intro.js if it exists) into src/shell.html -> index.html (one self-contained file).
The build also succeeds when src/intro.js is absent (the intro slot stays empty and the page starts without 'intro-pre')."""
import os, re
d = os.path.dirname(os.path.abspath(__file__))
src = lambda n: os.path.join(d, "src", n)
rd = lambda n: open(src(n), encoding="utf-8").read()
page = rd("shell.html")

def skull_svg():
    """Banner skull as '+' glyph SVG, generated from SK in intro2.js (digit = brightness, r/R = red eye)."""
    m = re.search(r"var SK = \[(.*?)\];", rd("intro2.js"), re.S)
    rows = re.findall(r"'([^']*)'", m.group(1))
    levels = {1: [], 2: [], 3: []}
    eyes = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in "rR":
                eyes.append((x, y))
            elif ch.isdigit() and ch != "0":
                levels[1 if int(ch) <= 3 else 2 if int(ch) <= 6 else 3].append((x, y))
    def d(cells):  # one plus per cell: vertical bar + horizontal bar
        return "".join("M%d.5 %.2fv.7M%.2f %d.5h.7" % (x, y + .15, x + .15, y) for x, y in cells)
    w, h = max(len(r) for r in rows), len(rows)
    out = ['<svg viewBox="0 0 %d %d" width="100%%" height="100%%" fill="none" stroke-linecap="round" aria-hidden="true" focusable="false">' % (w, h)]
    for lv, op in ((1, .32), (2, .62), (3, 1)):
        out.append('<path stroke="url(#mgG)" stroke-width=".26" opacity="%s" d="%s"/>' % (op, d(levels[lv])))
    out.append('<path class="sk-eye" stroke="#ff4d5e" stroke-width=".34" d="%s"/>' % d(eyes))
    out.append("</svg>")
    return "".join(out)

have_intro = os.path.exists(src("intro.js"))
parts = [("/*@@MD@@*/", "md.js"), ("/*@@STORE@@*/", "store.js"), ("/*@@PALETTE@@*/", "palette.js"), ("/*@@APP@@*/", "app.js"), ("/*@@INTRO@@*/", "intro.js")]
logo = skull_svg()
for mark, f in parts:
    js = rd(f) if os.path.exists(src(f)) else ""
    if f == "app.js":
        js = re.sub(r"var LOGO = '.*?';", lambda _m: "var LOGO = '" + logo + "';", js, count=1)  # Avatare/Hero = Skelett
    if f == "app.js" and os.path.exists(src("vocab.js")):
        js = rd("vocab.js") + "\n" + js
    if f == "app.js" and os.path.exists(src("dreams.js")):
        js = rd("dreams.js") + "\n" + js
    if f == "app.js" and os.path.exists(src("omni.js")):
        js = rd("omni.js") + "\n" + (rd("setup.js") + "\n" if os.path.exists(src("setup.js")) else "") + (rd("geraete.js") + "\n" if os.path.exists(src("geraete.js")) else "") + (rd("devices.js") + "\n" if os.path.exists(src("devices.js")) else "") + (rd("brain.js") + "\n" if os.path.exists(src("brain.js")) else "") + js  # Omnisearchy + Telegram/WhatsApp setup pages (Google-Look), nativ im Desk  # Wortliste (Loop/Reflexion/Probelauf) vor der App
    if f == "app.js" and os.path.exists(src("attach.js")):
        js = rd("attach.js") + "\n" + js  # Chat-Anhaenge: Strg+V, Drag&Drop, Knopf
    if f == "app.js" and os.path.exists(src("wartung.js")):
        js = rd("wartung.js") + "\n" + js  # Wartung: Aufraeumen/Pflege (Host-Bruecke 8883)
    if f == "app.js" and os.path.exists(src("avatar.js")) and os.path.exists(src("face.js")):
        import json
        js = rd("face.js") + "\n" + rd("avatar.js").replace("'/*@@FACECSS@@*/'", json.dumps(rd("face.css"))) + "\n" + js  # Avatar of the live speech mode (appears/vanishes with the button)
    if f == "app.js" and os.path.exists(src("sprache.js")):
        js = rd("sprache.js") + "\n" + js  # Live-Sprachmodus: Knopf neben dem Status
    if f == "app.js" and os.path.exists(src("shot.js")):
        js = rd("shot.js") + "\n" + js  # Strg+Z Screenshot (tippen/halten)
    if f == "intro.js" and js and os.path.exists(src("intro2.js")):
        js += "\n" + (rd("introsound.js") if os.path.exists(src("introsound.js")) else "") + "\n" + rd("intro2.js")  # v2 wraps the old intro and keeps it as fallback
    js = js.replace("</script", "<\\/script")
    page = page.replace(mark, js)
page = page.replace("<!--INTROCLASS-->", "intro-pre" if have_intro else "")
page = page.replace("<!--LOGO-->", logo)  # CSS sizes the emblem; the svg is width/height 100%
open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page)
print("built index.html", len(page), "bytes", "(with intro.js)" if have_intro else "(no intro.js)")

# Skin fuer die klassischen Ansichten: desk/skin/classic.{css,js} (der Rust-Server haengt sie in /classic/ ein)
sk = os.path.join(d, "skin"); os.makedirs(sk, exist_ok=True)
open(os.path.join(sk, "classic.css"), "w", encoding="utf-8").write(rd("classic.css"))
open(os.path.join(sk, "classic.js"), "w", encoding="utf-8").write(rd("vocab.js") + "\n" + rd("classic.js"))
print("built skin/classic.{css,js}")

# Android-Werkbank: Seite und Stil kommen aus dem Gast-Asset und werden vom Skin im Modulmodus geladen (kein VM-Deploy noetig)
for n in ("android.js", "android.css", "android_phone.js", "android_phone.css"):
    open(os.path.join(sk, n), "w", encoding="utf-8").write(open(os.path.join(d, "..", "guest", "opt", "mgd", "assets", n), encoding="utf-8").read())
print("copied skin/android.{js,css}")
