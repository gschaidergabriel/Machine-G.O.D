#!/usr/bin/env bash
# CHECK one design system: the GUI page, the Sessions panel and the Omni Brain theme use only Console palette colors, the shared form/scrollbar rules exist,
# no page carries its own inline style block, and the Omni theme re-points every color variable. Static, no VM, no omnipool.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
python3 - "$ROOT/guest/opt/mgd" <<'EOF' || { echo "FAIL: theme" >&2; exit 1; }
import ast, os, re, sys
d = sys.argv[1]
def consts(path, *names):
    t = ast.parse(open(path).read())
    return {n.targets[0].id: n.value.value for n in t.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names}
g = consts(os.path.join(d, "mgd-gui.py"), "PAGE", "OMNI_THEME")
s = consts(os.path.join(d, "mgd_sessions.py"), "UI_CSS", "UI_HTML", "UI_JS")
PAL = {"0b0b0d", "101012", "151518", "28282e", "ececf0", "a5a5b0", "7f7f8c", "ef5359", "a72b32", "271416", "9be0a8", "2c5a37"}
# v3 shell (owner redesign, see docs/UI-STATUS.md "v3 shell": hero header, HUD panel, gunmetal buttons): second, deliberate palette of the page; every color of it is
# listed here (a new color still fails). Neutrals 000/fff are shadows and highlights. Status 11.12.2026: the page was measured with these 34 values.
PAL |= {"000000", "ffffff", "050608", "06070a", "07080a", "08090b", "0a0b0e", "0a0c0f", "0b0d10", "0c0e12", "0d0f12", "0e1014", "12151a", "1a0d10", "1f232a",
        "20242b", "3a1c20", "3a3f48", "4fdc8a", "8a909c", "a3202a", "aab0ba", "c81e28", "c9ccd2", "dfe2e8", "f0f1f4", "ff2d37", "ff4d55", "ff8a90",
        "c81e28", "ff2d37"}
def bad(text):
    out = []
    for m in re.finditer(r"(?:#|%23)([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])|rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", text):
        if m.group(1):
            h = m.group(1).lower(); h = "".join(c * 2 for c in h) if len(h) == 3 else h[:6]
        else:
            h = "%02x%02x%02x" % tuple(int(m.group(i)) for i in (2, 3, 4))
        if h not in PAL:
            out.append(m.group(0))
    return out
page = g["PAGE"]
# ids like #p-roles or #mb are selectors, not colors: only look at CSS values and JS color strings
css_vals = " ".join(re.findall(r":\s*([^;{}]*)", "".join(re.findall(r"<style>(.*?)</style>", page, re.S)) + s["UI_CSS"]))
js_cols = " ".join(re.findall(r"""["'](#[0-9a-fA-F]{3,8})["']""", page + s["UI_JS"]))
svg = " ".join(re.findall(r'(?:stroke|fill)="([^"]+)"', page))
for name, text in (("page css", css_vals), ("page js", js_cols), ("page svg", svg), ("omni theme", g["OMNI_THEME"])):
    b = bad(text)
    assert not b, (name, sorted(set(b)))
# shared rules once in the stylesheet: form controls, checkboxes, scrollbars, section headers; no Inter/sans fonts; no inline style attributes on the panes
for need in ("accent-color:var(--red)", "scrollbar-color:var(--line) var(--bg)", "::-webkit-scrollbar-thumb", ".page-h::before", ".term-sec h3::before",
             "input,select,textarea:not(.xterm-helper-textarea)", ".tag.enf", ".tag.rec", "#bm{"):
    assert need in page, need
assert "Inter," not in page and "sans-serif" not in page, "non-mono font left in the page"
assert not re.search(r'<div class="pane[^"]*" id="p-[a-z]+" style=', page), "inline pane style"
assert "document.createElement(\"style\")" not in page, "page injects its own style block at runtime"
# the Omni theme re-points every color variable of the Omni stylesheet (list of 2026-12 ui.css :root)
root = re.search(r":root\{([^}]*)\}", g["OMNI_THEME"]).group(1)
for v in ("bg", "bg-elev", "bg-glass", "bg-input", "bg-card", "line", "line-strong", "line-focus", "ink", "ink-dim", "ink-muted", "ink-subtle", "ink-faint",
          "ac", "ac-dim", "ac-bg", "ac-strong", "ac-glow", "ok", "ok-bg", "ok-strong", "ok-glow", "wa", "wa-bg", "wa-strong", "wa-glow",
          "er", "er-bg", "er-strong", "er-glow", "info", "info-bg", "info-strong", "info-glow", "glass", "glass-strong", "focus-ring",
          "shadow-1", "shadow-2", "shadow-3", "shadow-glass", "font-sans", "font-mono"):
    assert re.search(r"(^|;)--%s:" % re.escape(v), root), v
assert "--ac:#ef5359" in root and "monospace" in root
assert "header>img,header>h1{display:none}" in g["OMNI_THEME"], "omni banner shown"
EOF
echo THEME_OK
