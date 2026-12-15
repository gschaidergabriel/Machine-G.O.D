#!/usr/bin/env python3
"""Inline src/md.js, conn.js, lage.js, store.js, app.js into src/shell.html -> index.html (one self-contained file)."""
import os, re, sys
d = os.path.dirname(os.path.abspath(__file__))
rd = lambda n: open(os.path.join(d, "src", n), encoding="utf-8").read()
page = rd("shell.html")
logo = re.search(r"var LOGO = '(.*?)';", rd("app.js")).group(1)
for mark, f in (("/*@@MD@@*/", "md.js"), ("/*@@CONN@@*/", "conn.js"), ("/*@@LAGE@@*/", "lage.js"), ("/*@@STORE@@*/", "store.js"), ("/*@@APP@@*/", "app.js")):
    js = rd(f).replace("</script", "<\\/script")
    page = page.replace(mark, js)
page = page.replace("<!--LOGO-->", logo.replace('width="100%" height="100%"', 'width="22" height="22"'))
open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page)
print("built index.html", len(page), "bytes")
