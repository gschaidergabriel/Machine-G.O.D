#!/usr/bin/env python3
"""EntityTube standalone hosting: full page at '/', browser bookmark + start page (stdlib only).
Chrome rewrites Bookmarks/Preferences on exit, so files are only touched while no Chrome runs."""
import json
import subprocess
import threading
import time
import uuid
from pathlib import Path

import mgd_tube_ui as ui

NAME = "EntityTube"
URL = "http://entitytube.localhost:8872/"
BASES = [Path.home() / ".config/google-chrome", Path.home() / ".config/chromium"]
BANNER = """<div id="et-start" style="display:none;position:fixed;top:0;left:0;right:0;z-index:99999;background:#111;border-bottom:2px solid #c81e28;color:#eee;padding:10px 16px;font:14px sans-serif">
Make EntityTube your start page? <button id="et-y" style="margin:0 8px;background:#c81e28;color:#fff;border:0;padding:6px 14px;cursor:pointer">Yes</button>
<button id="et-n" style="background:#333;color:#eee;border:0;padding:6px 14px;cursor:pointer">Not now</button> <span id="et-m"></span></div>
<script>(function(){var b=document.getElementById('et-start'),m=document.getElementById('et-m');
if(localStorage.getItem('et_start_asked'))return;b.style.display='block';
function done(v){localStorage.setItem('et_start_asked',v);setTimeout(function(){b.style.display='none'},5000)}
document.getElementById('et-n').onclick=function(){done('no');b.style.display='none'};
document.getElementById('et-y').onclick=function(){fetch('/tube/startpage',{method:'POST',headers:{'X-MGD':'1','Content-Type':'application/json'},body:'{}'})
.then(function(r){return r.json()}).then(function(j){m.textContent=j.applied?'Done: set as start page.':'Saved. Applies when Chrome is closed (the browser rewrites its settings on exit).';done('yes')})};})();</script>"""


def page() -> bytes:
    html = ('<!doctype html><html><head><meta charset="utf-8"><title>EntityTube</title>'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<style>html,body{margin:0;background:#000;color:#eee}</style>'
            f'<style>{ui.CSS}</style></head><body><div id="p-tube" class="pane on"></div>{BANNER}'
            f'<script>{ui.COMBINED_JS}\nwindow.EntityTube.init(document.getElementById("p-tube"));</script>'
            '</body></html>')
    return html.encode()


def chrome_running() -> bool:
    for name in ("chrome", "chromium"):
        if subprocess.run(["pgrep", "-x", name], capture_output=True).returncode == 0:
            return True
    return False


def _ensure_bookmark(path: Path) -> bool:
    data = json.loads(path.read_text(encoding="utf-8"))
    bar = data["roots"]["bookmark_bar"]
    if any(c.get("url") == URL for c in bar.get("children", [])):
        return False
    now = str(int((time.time() + 11644473600) * 1e6))
    bar.setdefault("children", []).insert(0, {"date_added": now, "guid": str(uuid.uuid4()),
                                              "id": str(int(time.time())), "name": NAME, "type": "url", "url": URL})
    data.pop("checksum", None)
    path.write_text(json.dumps(data, indent=3), encoding="utf-8")
    return True


def _set_start(path: Path) -> bool:
    p = json.loads(path.read_text(encoding="utf-8"))
    s = p.setdefault("session", {})
    if s.get("restore_on_startup") == 4 and s.get("startup_urls") == [URL]:
        return False
    s["restore_on_startup"], s["startup_urls"] = 4, [URL]
    p["homepage"], p["homepage_is_newtabpage"] = URL, False
    p.pop("protection", None)  # integrity MACs; Chrome recomputes
    path.write_text(json.dumps(p), encoding="utf-8")
    return True


def apply(data_dir: Path) -> dict:
    """Bookmark always; start page only after the user said yes. Skips while the browser runs."""
    if chrome_running():
        return {"applied": False, "reason": "browser running"}
    want_start = (data_dir / "startpage.yes").exists()
    done = []
    for base in BASES:
        for prof in [d for d in base.glob("*") if (d / "Bookmarks").exists()]:
            try:
                if _ensure_bookmark(prof / "Bookmarks"):
                    done.append(str(prof / "Bookmarks"))
                if want_start and (prof / "Preferences").exists() and _set_start(prof / "Preferences"):
                    done.append(str(prof / "Preferences"))
            except (OSError, ValueError, KeyError):
                pass
    return {"applied": True, "changed": done}


def start_watcher(data_dir: Path) -> None:
    def loop():
        while True:
            apply(data_dir)
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()
