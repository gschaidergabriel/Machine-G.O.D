#!/usr/bin/env python3
"""List the hard-coded colors of the Omni Brain UI that the injected Console theme (/omni/mgd-theme.css) does not re-point.
usage: omni_theme_check.py <GUI base url, e.g. http://127.0.0.1:8899>
Fetches /omni/ through the GUI proxy, every stylesheet and script it references, and the theme. Checked:
  1. the theme itself only uses Console palette colors
  2. every color variable of the Omni :root is re-defined by the theme
  3. every non-palette color in a rule of ui.css or of a style block an Omni script injects is overridden by a theme rule for the same selector and property family
  4. every non-palette color in an inline style of the Omni scripts is caught by a [style*="..."] rule of the theme
Prints the leftovers and OMNI_THEME_CHECK_OK only when there are none (exit 0), else exit 1."""
import re
import sys
import urllib.request

PALETTE = {"0b0b0d", "101012", "151518", "28282e", "ececf0", "a5a5b0", "7f7f8c", "ef5359", "a72b32", "271416", "9be0a8", "2c5a37"}
COLOR = re.compile(r"(?:#|%23)([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)[^)]*\)|(?<![\w-])(white|black)(?![\w-])")
VAR_FALLBACK = re.compile(r"var\(\s*--[\w-]+\s*,[^()]*(?:\([^()]*\)[^()]*)*\)")


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"X-Omnipool": "1"}), timeout=10) as r:
        return r.read().decode("utf-8", "replace")


def colors(value):
    """non-palette colors in a CSS value (fallbacks of var() never apply while the variable is set, so they are skipped)"""
    out = []
    for m in COLOR.finditer(VAR_FALLBACK.sub("var()", value)):
        if m.group(1):
            h = m.group(1).lower()
            h = "".join(c * 2 for c in h[:3]) if len(h) in (3, 4) else h[:6]
            if h not in PALETTE:
                out.append(m.group(0))
        elif m.group(5):
            out.append(m.group(5))
        else:
            h = "%02x%02x%02x" % tuple(int(m.group(i)) for i in (2, 3, 4))
            if h not in PALETTE:
                out.append(m.group(0))
    return out


def rules(css):
    """-> [(selector, [(prop, value)])], @media print and @keyframes dropped, other @media unwrapped"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i, n = [], 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            break
        head = css[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        body = css[j + 1:k - 1]
        if head.startswith("@"):
            if head.startswith("@media") and "print" not in head:
                out += rules(body)
        else:
            decl = []
            for d in body.split(";"):
                if ":" in d:
                    p, v = d.split(":", 1)
                    decl.append((p.strip().lower(), v.strip()))
            out.append((head, decl))
        i = k
    return out


def family(prop):
    for f in ("background", "border", "outline", "box-shadow"):
        if prop.startswith(f):
            return f
    return prop


def norm(sel):
    return [re.sub(r"\s+", " ", s.strip()) for s in sel.split(",") if s.strip()]


def main(base):
    base = base.rstrip("/")
    html = get(base + "/omni/")
    if "/omni/mgd-theme.css" not in html:
        print("theme link missing in /omni/")
        return 1
    theme = get(base + "/omni/mgd-theme.css")
    sheets = re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="(/omni/[^"]+)"', html)
    scripts = re.findall(r'<script[^>]+src="(/omni/[^"]+)"', html)
    left = []
    # 1. theme palette
    for sel, decl in rules(theme):
        for p, v in decl:
            for c in colors(v):
                left.append("theme uses a non-palette color: %s { %s: %s }" % (sel, p, c))
    covered = {}
    for sel, decl in rules(theme):
        for s in norm(sel):
            covered.setdefault(s, set()).update(family(p) for p, _ in decl)
    theme_vars = {p for sel, decl in rules(theme) if sel == ":root" for p, _ in decl}
    sources = [(u, get(base + u)) for u in sheets if u != "/omni/mgd-theme.css"]
    css_blocks = [(u, t) for u, t in sources]
    for u in scripts:
        js = get(base + u)
        css_blocks += [(u, b) for b in re.findall(r"textContent\s*=\s*`([^`]*)`", js)]
        if re.search(r"(?:hsl|rgb)a?\(\$\{", js) and '[style*="hsl(' not in theme:   # colors computed at runtime (e.g. the class bars)
            left.append("%s computes inline colors at runtime (hsl/rgb with ${...}) and the theme has no [style*=...] rule for them" % u)
        for m in re.finditer(r"""style\s*[:=]\s*(["'])(.*?)\1""", js):   # inline styles: only an attribute selector of the theme reaches them
            for c in colors(m.group(2)):
                rgb = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", c)
                key = "%s,%s,%s" % rgb.groups() if rgb else c
                if '[style*="%s"]' % key not in theme:
                    left.append("%s inline style: %s" % (u, m.group(2)[:90]))
    # 2. + 3.
    for u, css in css_blocks:
        for sel, decl in rules(css):
            for p, v in decl:
                cs = colors(v)
                if not cs:
                    continue
                if p.startswith("--"):
                    if sel == ":root" and p not in theme_vars:
                        left.append("%s :root %s: %s not re-pointed" % (u, p, v[:60]))
                    continue
                miss = [s for s in norm(sel) if family(p) not in covered.get(s, set())]
                if miss:
                    left.append("%s %s { %s: %s }" % (u, ", ".join(miss)[:70], p, ", ".join(cs)))
    for x in left:
        print(x)
    print("sheets %d, scripts %d, leftovers %d" % (len(sheets), len(scripts), len(left)))
    if left:
        return 1
    print("OMNI_THEME_CHECK_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8899"))
