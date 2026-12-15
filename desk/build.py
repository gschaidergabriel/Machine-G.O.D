#!/usr/bin/env python3
"""Inline src/md.js, store.js, palette.js, app.js (+ intro.js if it exists) into src/shell.html -> index.html (one self-contained file).
The build also succeeds when src/intro.js is absent (the intro slot stays empty and the page starts without 'intro-pre')."""
import os, re
d = os.path.dirname(os.path.abspath(__file__))
src = lambda n: os.path.join(d, "src", n)
rd = lambda n: open(src(n), encoding="utf-8").read()
page = rd("shell.html")
logo = re.search(r"var LOGO = '(.*?)';", rd("app.js")).group(1)
have_intro = os.path.exists(src("intro.js"))
parts = [("/*@@MD@@*/", "md.js"), ("/*@@STORE@@*/", "store.js"), ("/*@@PALETTE@@*/", "palette.js"), ("/*@@APP@@*/", "app.js"), ("/*@@INTRO@@*/", "intro.js")]
for mark, f in parts:
    js = rd(f) if os.path.exists(src(f)) else ""
    if f == "intro.js" and js and os.path.exists(src("intro2.js")):
        js += "\n" + rd("intro2.js")  # v2 wraps the old intro and keeps it as fallback
    js = js.replace("</script", "<\\/script")
    page = page.replace(mark, js)
page = page.replace("<!--INTROCLASS-->", "intro-pre" if have_intro else "")
page = page.replace("<!--LOGO-->", logo)  # CSS sizes the emblem; the svg is width/height 100%
open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page)
print("built index.html", len(page), "bytes", "(with intro.js)" if have_intro else "(no intro.js)")
