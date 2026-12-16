#!/usr/bin/env python3
"""mgd_tube_ui: EntityTube tab and pane injection (stdlib only)."""
import os
from pathlib import Path

ASSETS_DIR = Path(__file__).with_name("assets")
ASSET_FILES = [
    "tube_langs.js",
    "tube_i18n.js",
    "tube_i18n_ux.js",
    "tube_core.js",
    "tube_views.js",
    "tube_lib.js",
    "tube_watch.js",
    "tube_settings.js",
    "tube_preview.js",
    "tube_ux.js",
    "tube_cards.js",
    "tube.css",
    "tube_ux.css",
]

def _read_asset(name: str) -> str:
    p = ASSETS_DIR / name
    try:
        return p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""

# Build concatenated assets (CSS first, then JS in dependency order)
CSS = _read_asset("tube.css") + "\n" + _read_asset("tube_ux.css")
JS_PARTS = [_read_asset(n) for n in ASSET_FILES if n.endswith(".js")]
COMBINED_JS = "\n".join(js for js in JS_PARTS if js)
COMBINED_JS += """
(function(){var t=document.querySelector('.tab[data-t="tube"]'),p=document.getElementById('p-tube');if(!t||!p)return;var done=false;
t.onclick=function(){if(typeof act==="function")act("tube");else{document.querySelectorAll(".tab").forEach(function(x){x.classList.toggle("on",x===t)});document.querySelectorAll(".pane").forEach(function(x){x.classList.toggle("on",x===p)});}
if(!done){done=true;var H=location.protocol+"//entitytube.localhost:8872/";
var bar=document.createElement("div");bar.style.cssText="display:flex;align-items:center;gap:10px;padding:6px 12px;background:#111;border-bottom:1px solid #c81e28;color:#eee;font:13px sans-serif";
bar.innerHTML='<b style="color:#ff2d37">EntityTube</b><span style="flex:1;opacity:.6">'+H+'</span>';
var b=document.createElement("button");b.textContent="Go to browser ↗";b.style.cssText="background:#c81e28;color:#fff;border:0;padding:6px 14px;cursor:pointer";
b.onclick=function(){fetch(location.protocol+"//"+location.hostname+":8872/tube/open-browser",{method:"POST",headers:{"X-MGD":"1","Content-Type":"application/json"},body:"{}"}).then(function(r){if(!r.ok)throw 0}).catch(function(){window.open(H,"_blank")})};
bar.appendChild(b);var f=document.createElement("iframe");f.src=H;f.style.cssText="flex:1;border:0;width:100%;background:#000";f.allow="autoplay;fullscreen";
p.appendChild(bar);p.appendChild(f);document.querySelectorAll(".tab").forEach(function(x){if(x!==t)x.addEventListener("click",function(){try{f.contentWindow.postMessage("mgd-tube-pause","*")}catch(e){}})});}};})();
"""

TAB_MARKER = '<div class="tab" data-t="tube">EntityTube</div>'
PANE_MARKER = '<div class="pane" id="p-tube"></div>'
INIT_MARKER = 'data-tube-inited="1"'

def inject(page: str) -> str:
    if not isinstance(page, str):
        return page
    if INIT_MARKER in page:
        return page

    # Inject CSS before </head>
    if CSS:
        h = page.find("</head>")
        if h != -1:
            page = page[:h] + f"<style>{CSS}</style>" + page[h:]

    # Inject HTML (tab + pane) and JS before </body>
    e = page.rfind("</body>")
    if e != -1:
        # Insert tab after first tab in #bar
        bar_pos = page.find('<div id="bar">')
        if bar_pos != -1:
            # Find first .tab inside #bar
            tab_search = page.find('class="tab"', bar_pos)
            if tab_search != -1:
                tab_end = page.find("</div>", tab_search)
                if tab_end != -1:
                    page = page[:tab_end + 6] + TAB_MARKER + page[tab_end + 6:]

        # Insert pane into #panes (as last child before </div> of #panes)
        panes_pos = page.find('<div id="panes">')
        if panes_pos != -1:
            # Find the matching closing </div> for #panes (handle nested divs)
            depth = 0
            i = panes_pos
            while i < len(page):
                if page.startswith("<div", i):
                    depth += 1
                    i += 4
                elif page.startswith("</div>", i):
                    depth -= 1
                    if depth == 0:
                        panes_end = i
                        page = page[:panes_end] + PANE_MARKER + page[panes_end:]
                        break
                    i += 6
                else:
                    i += 1

        # Inject JS
        if COMBINED_JS:
            e = page.rfind("</body>")  # offsets moved after the inserts above
            page = page[:e] + f"<script>{COMBINED_JS}</script>" + page[e:]

        # Mark as inited
        body_start = page.find("<body")
        if body_start != -1:
            body_end = page.find(">", body_start)
            if body_end != -1:
                page = page[:body_end] + f' {INIT_MARKER}' + page[body_end:]

    return page