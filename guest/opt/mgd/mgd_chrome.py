#!/usr/bin/env python3
"""mgd_chrome: Machine God's OWN real Google Chrome (own profile ~/mgd/chrome-agent, visible window) driven over the DevTools protocol.
It speaks the same tool surface as the browser extension Claude uses (tabs_context_mcp, tabs_create_mcp, navigate, read_page, get_page_text, find,
computer{left_click,type,key,scroll,wait,hover}, form_input) so the agent's habits carry over. Own code, stdlib only; nothing of any extension is copied.
The user logs in (Google, WhatsApp, ...) once in THIS window; the session stays in the profile. Host side only. DevTools port is 127.0.0.1 only."""
import base64, hashlib, json, os, re, socket, struct, subprocess, time, urllib.request
import mgd_overlay   # red arrow pointer + edge glow, same directory

HOME = os.environ.get("MGD_HOME", os.path.expanduser("~/mgd"))
PROFILE = os.path.join(HOME, "chrome-agent")
PORT = int(os.environ.get("MGD_CHROME_PORT", "9333"))
BASE = "http://127.0.0.1:%d" % PORT
ids = {}      # public numeric tabId -> CDP target id
nxt = [1001]


class WS:
    def __init__(self, url, timeout=30):
        host, rest = url[5:].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (rest, host, key)).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            c = self.s.recv(1)
            if not c:
                raise OSError("websocket handshake failed")
            buf += c
        if b" 101 " not in buf.split(b"\r\n")[0]:
            raise OSError("websocket refused: " + buf.split(b"\r\n")[0].decode())
        self.n = 0

    def _read(self, k):
        d = b""
        while len(d) < k:
            c = self.s.recv(k - len(d))
            if not c:
                raise EOFError
            d += c
        return d

    def send(self, obj):
        d = json.dumps(obj).encode()
        m = os.urandom(4)
        n = len(d)
        h = b"\x81" + (bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n))
        self.s.sendall(h + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))

    def recv(self):
        out = b""
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            n = struct.unpack(">H", self._read(2))[0] if n == 126 else struct.unpack(">Q", self._read(8))[0] if n == 127 else n
            d = self._read(n)
            if b0 & 0x0F == 8:
                raise EOFError
            if b0 & 0x0F in (0, 1, 2):
                out += d
                if b0 & 0x80:
                    return json.loads(out.decode())

    def call(self, method, params=None):
        self.n += 1
        self.send({"id": self.n, "method": method, "params": params or {}})
        while True:
            m = self.recv()
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message", "cdp error"))
                return m.get("result", {})


def http(path, method="GET", timeout=5):
    return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + path, method=method), timeout=timeout).read().decode() or "null")


def ensure():
    """Start Machine God's Chrome (visible) when it is not running."""
    try:
        http("/json/version", timeout=1.5)
        return
    except OSError:
        pass
    os.makedirs(PROFILE, exist_ok=True)
    apply_theme()
    subprocess.Popen(["google-chrome", "--user-data-dir=" + PROFILE, "--remote-debugging-port=%d" % PORT, "--remote-debugging-address=127.0.0.1",
                      "--remote-allow-origins=http://127.0.0.1", "--enable-unsafe-extension-debugging", "--no-first-run", "--no-default-browser-check", "--class=MGD-Chrome", "--window-size=1100,800", HOME_URL],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(200):
        time.sleep(0.1)          # Chrome answers after ~1 s; a fine poll gets the launcher back sooner
        try:
            http("/json/version", timeout=1.5)
            load_extension()      # a fresh process: unpacked extensions do not survive a restart, so load ours every time Chrome starts
            return
        except OSError:
            pass
    raise RuntimeError("Machine God's Chrome did not start")


# Blue frame so Machine God's Chrome is told apart from the owner's own Chrome at a glance. Chrome reads these profile prefs at start
# (the same keys "Customize Chrome > colour" writes); system_theme 0 = not GTK, else the GTK theme hides the colour.
THEME_ARGB = 0xFF1C63B7          # the icon's blue; only the fallback until the gradient theme (THEME_DIR) is loaded right after start
THEME = {"user_color2": THEME_ARGB - (1 << 32), "color_variant2": 3, "color_scheme2": 1}   # signed int32, vibrant, light
HOME_URL = os.environ.get("MGD_HOME_URL", "http://127.0.0.1:8873/")    # Omnisearchy (mgd_omnihome.py): start page, home button, new tab (ext/newtab.html)


def apply_theme():
    """Write the blue theme into the profile before Chrome starts (Chrome is not running here, so it cannot overwrite it). Never raises."""
    f = os.path.join(PROFILE, "Default", "Preferences")
    try:
        try:
            d = json.load(open(f))
        except (OSError, ValueError):
            d = {}
        b = d.setdefault("browser", {}).setdefault("theme", {})
        e = d.setdefault("extensions", {}).setdefault("theme", {})
        if all(b.get(k) == v for k, v in THEME.items()) and e.get("system_theme") == 0 and not e.get("id") and d.get("homepage") == HOME_URL:
            return
        d["homepage"], d["homepage_is_newtabpage"] = HOME_URL, False
        d["browser"]["show_home_button"] = True
        b.update(THEME)
        b.pop("saved_local_theme", None)
        e["system_theme"] = 0
        e.pop("id", None)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + ".mgd-tmp"
        with open(tmp, "w") as o:
            json.dump(d, o)
        os.replace(tmp, f)
    except OSError:
        pass


EXT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ext")
EXT = {"id": None, "error": None, "theme": None}
THEME_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "theme")   # blue gradient theme like the icon (frame/toolbar images)


def load_extension():
    """Load the Machine God extension (chat dock) into this Chrome over the browser websocket (Chrome 157 ignores --load-extension; Extensions.loadUnpacked needs
    --enable-unsafe-extension-debugging, set in ensure()). Never raises: the browser works without it, the reason stays in EXT['error']."""
    try:
        w = WS(http("/json/version")["webSocketDebuggerUrl"], timeout=10)
        try:
            EXT["id"], EXT["error"] = w.call("Extensions.loadUnpacked", {"path": EXT_DIR}).get("id"), None
        except RuntimeError as e:
            EXT["id"], EXT["error"] = None, "RuntimeError: %s" % e
        try:          # the theme is an unpacked extension too, so it is gone after every restart and comes back here
            EXT["theme"] = w.call("Extensions.loadUnpacked", {"path": THEME_DIR}).get("id")
        except RuntimeError:
            EXT["theme"] = None
        finally:
            w.s.close()
    except (OSError, RuntimeError, KeyError, EOFError) as e:
        EXT["id"], EXT["error"] = None, "%s: %s" % (type(e).__name__, e)
    return dict(EXT)


def target(tab):
    t = ids.get(str(tab))
    if not t:
        raise KeyError("unknown tabId %s" % tab)
    for x in http("/json/list"):
        if x["id"] == t:
            return x
    raise KeyError("tab %s is closed" % tab)


def new_tab(url="about:blank"):
    ensure()
    x = http("/json/new?" + urllib.request.quote(url, safe=":/?&=%#"), method="PUT")
    i = nxt[0]
    nxt[0] += 1
    ids[str(i)] = x["id"]
    return i


def ev(w, expr):
    r = w.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    if "exceptionDetails" in r:
        raise RuntimeError(r["exceptionDetails"].get("text", "js error"))
    return r["result"].get("value")


READ_JS = r"""(()=>{const R=window.__mgd=window.__mgd||{els:[]};const out=[];
const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>1&&r.height>1&&s.visibility!=='hidden'&&s.display!=='none'};
const inter='a,button,input,textarea,select,[role=button],[role=link],[role=textbox],[role=tab],[role=menuitem],[role=checkbox],[contenteditable=true],[contenteditable=""],[tabindex]';
const walk=(n,d)=>{for(const e of n.children){if(getComputedStyle(e).display==='none')continue;if(!vis(e)){walk(e,d);if(e.shadowRoot)walk(e.shadowRoot,d);continue}const t=e.matches(inter);
 if(t||/^(H[1-6]|LI|P|LABEL|TD|TH|SPAN|DIV)$/.test(e.tagName)&&e.children.length===0&&(e.innerText||'').trim()){let k=R.els.indexOf(e);if(k<0){R.els.push(e);k=R.els.length-1}
  const name=((e.getAttribute('aria-label')||e.innerText||e.value||e.placeholder||e.title||'')+'').replace(/\s+/g,' ').trim().slice(0,100);
  if(t||name)out.push('  '.repeat(Math.min(d,6))+'['+(e.getAttribute('role')||e.tagName.toLowerCase())+(t?' ref_'+k:'')+'] '+name)}
 walk(e,d+1);if(e.shadowRoot)walk(e.shadowRoot,d+1)}};walk(document.body,0);return out.join('\n')})()"""
BOX_JS = """((i)=>{const e=(window.__mgd||{}).els&&window.__mgd.els[i];if(!e)return null;e.scrollIntoView({block:'center',inline:'center'});const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})(%d)"""
KEYS = {"enter": ("Enter", 13), "tab": ("Tab", 9), "escape": ("Escape", 27), "esc": ("Escape", 27), "backspace": ("Backspace", 8), "delete": ("Delete", 46),
        "arrowdown": ("ArrowDown", 40), "arrowup": ("ArrowUp", 38), "arrowleft": ("ArrowLeft", 37), "arrowright": ("ArrowRight", 39), "space": (" ", 32)}


LAST_POS = {}


def glide(w, x, y, click=False):
    """Machine God's own pointer: events go straight into the page over DevTools (the desktop mouse is never touched, no focus is taken). The pointer travels in a few
    steps and a glowing red arrow (mgd_overlay) shows where it is, so hover menus fire like for a person and the owner can watch."""
    x0, y0 = LAST_POS.get("p", (x, y))
    for i in range(1, 5):
        w.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x0 + (x - x0) * i / 4, "y": y0 + (y - y0) * i / 4})
    mgd_overlay.show(w, x, y, click=click)      # never raises
    LAST_POS["p"] = (x, y)


def mouse(w, x, y, kind="click", n=1):
    glide(w, x, y, click=kind != "hover")
    if kind == "hover":
        return
    for t in ("mousePressed", "mouseReleased"):
        w.call("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": n})


def xy(w, a):
    if a.get("ref"):
        p = ev(w, BOX_JS % int(str(a["ref"]).replace("ref_", "")))
        if not p:
            raise KeyError("ref %s not on the page (read_page again)" % a["ref"])
        return p
    return a["coordinate"]


def key(w, text):
    for combo in text.split():
        parts = ["ctrl" if x in ("control", "cmd", "meta", "command") else x for x in combo.lower().split("+")]
        mod = (2 if "ctrl" in parts else 0) | (1 if "alt" in parts else 0) | (8 if "shift" in parts else 0)
        cmds = {"a": ["selectAll"], "c": ["copy"], "x": ["cut"], "v": ["paste"], "z": ["undo"]}.get(parts[-1], []) if parts[:-1] == ["ctrl"] else []
        k = parts[-1]
        name, code = KEYS.get(k, (k, ord(k.upper()) if len(k) == 1 else 0))
        for t in ("keyDown", "keyUp"):
            w.call("Input.dispatchKeyEvent", {"type": t, "key": name, "windowsVirtualKeyCode": code, "modifiers": mod, "text": "\r" if name == "Enter" and t == "keyDown" else "", **({"commands": cmds} if cmds and t == "keyDown" else {})})


def computer(w, a):
    act = a.get("action", "")
    if act in ("left_click", "double_click", "triple_click", "hover"):
        x, y = xy(w, a)
        mouse(w, x, y, "hover" if act == "hover" else "click", {"double_click": 2, "triple_click": 3}.get(act, 1))
    elif act == "type":
        w.call("Input.insertText", {"text": a.get("text", "")})
    elif act == "key":
        key(w, a.get("text", ""))
    elif act in ("scroll", "scroll_to"):
        if act == "scroll_to":
            xy(w, a)
        else:
            x, y = a.get("coordinate", [400, 300])
            d = {"down": (0, 1), "up": (0, -1), "right": (1, 0), "left": (-1, 0)}[a.get("scroll_direction", "down")]
            k = 100 * int(a.get("scroll_amount", 3))
            w.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": d[0] * k, "deltaY": d[1] * k})
    elif act == "wait":
        time.sleep(min(float(a.get("duration", 1)), 10))
    else:
        raise ValueError("action %r not supported (no screenshots by design)" % act)
    return "%s done" % act


def _store_image(b64, mime, name):
    """Store a base64 image under ~/mgd/outbox/images/ with sanitised name.

    Returns {"path","bytes","sha256","mime"}."""
    allowed = {"image/png", "image/jpeg", "image/webp"}
    if mime not in allowed:
        raise ValueError("mime %r not allowed (only png/jpeg/webp)" % mime)
    data = base64.b64decode(b64, validate=True)
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("image over 20 MB")
    # sanitise name: strip path parts, keep [A-Za-z0-9._-] only
    base = os.path.basename(name or "image")
    safe = re.sub(r"[^A-Za-z0-9._]", "_", base)
    # replace running dots/ones at start
    safe = safe.lstrip(".")
    # add extension from mime
    ext = ".png" if mime == "image/png" else ".jpg" if mime == "image/jpeg" else ".webp"
    safe = safe if safe.endswith(ext) else safe + ext
    # ensure directory exists
    outdir = os.path.join(HOME, "outbox", "images")
    os.makedirs(outdir, exist_ok=True)
    # never overwrite: add -2, -3 suffix
    stem, ex = os.path.splitext(safe)
    dest = os.path.join(outdir, safe)
    n = 2
    while os.path.exists(dest):
        dest = os.path.join(outdir, "%s-%d%s" % (stem, n, ex))
        n += 1
    with open(dest, "wb") as f:
        f.write(data)
    sha = hashlib.sha256(data).hexdigest()
    return {"path": dest, "bytes": len(data), "sha256": sha, "mime": mime}


def run(tool, a):
    """-> text result or raises. tabId in a is the public number."""
    if tool == "tabs_context_mcp":
        ensure()
        live = {x["id"] for x in http("/json/list")}
        for k in [k for k, v in ids.items() if v not in live]:   # forget tabs that were closed, else createIfEmpty keeps returning a dead id
            del ids[k]
        if a.get("createIfEmpty") and not ids:
            new_tab()
        return "tabs: " + ", ".join("tabId %s" % i for i in ids)
    if tool == "tabs_create_mcp":
        i = new_tab(a.get("url") or "about:blank")
        return "created tabId %d" % i
    if tool == "tabs_close_mcp":
        raise ValueError("closing tabs is not allowed")
    ensure()
    x = target(a["tabId"])
    w = WS(x["webSocketDebuggerUrl"])
    try:
        if tool == "navigate":
            w.call("Page.navigate", {"url": a["url"] if "://" in a["url"] else "https://" + a["url"]})
            for _ in range(60):
                time.sleep(0.5)
                if ev(w, "document.readyState") in ("complete", "interactive") and ev(w, "location.href") != "about:blank":
                    break
            return "navigated tabId %s to %s title %r" % (a["tabId"], ev(w, "location.href"), ev(w, "document.title"))
        if tool == "get_page_text":
            return (ev(w, "location.href + '\\n---\\n' + document.body.innerText") or "")[:int(a.get("max_chars", 50000))]
        if tool == "read_page":
            return (ev(w, READ_JS) or "")[:int(a.get("max_chars", 50000))]
        if tool == "find":
            q = str(a.get("query", "")).lower()
            return "\n".join(l for l in (ev(w, READ_JS) or "").split("\n") if q in l.lower())[:8000] or "no match"
        if tool == "form_input":
            v = json.dumps(a.get("value"))
            ok = ev(w, "((i,v)=>{const e=window.__mgd&&window.__mgd.els[i];if(!e)return false;e.scrollIntoView({block:'center'});if(e.type==='checkbox')e.checked=!!v;else if(e.tagName==='SELECT'){for(const o of e.options)if(o.value==v||o.text==v)e.value=o.value}else{const p=Object.getPrototypeOf(e),d=Object.getOwnPropertyDescriptor(p,'value');d?d.set.call(e,v):e.textContent=v}e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return true})(%d,%s)" % (int(str(a["ref"]).replace("ref_", "")), v))
            return "set" if ok else "ref not found"
        if tool == "save_image":
            src = a.get("url")
            if a.get("ref") is not None:   # an <img> from read_page/find (stable window.__mgd refs)
                src = ev(w, "((i)=>{const e=(window.__mgd||{}).els&&window.__mgd.els[i];return e?(e.currentSrc||e.src||null):null})(%d)" % int(str(a["ref"]).replace("ref_", "")))
            if not src or not str(src).startswith(("https://", "blob:", "data:image/")):
                raise ValueError("save_image: no usable image source (need an <img> ref or an https:/blob:/data:image URL)")
            data_url = ev(w, "(async s=>{const r=await fetch(s,{credentials:'include'});const b=await r.blob();return await new Promise(o=>{const f=new FileReader();f.onloadend=()=>o(f.result);f.readAsDataURL(b)})})(%s)" % json.dumps(str(src)))
            m = re.match(r"data:([^;,]+);base64,(.*)$", data_url or "", re.S)
            if not m:
                raise ValueError("save_image: could not read the image (empty or blocked)")
            result = _store_image(m.group(2), m.group(1), a.get("name") or "")
            return "saved %s (%d bytes, sha256 %s)" % (result["path"], result["bytes"], result["sha256"][:12])
        if tool == "file_upload":
            outbox = os.path.realpath(os.path.expanduser("~/mgd/outbox"))
            files = [os.path.realpath(os.path.expanduser(str(f))) for f in (a.get("paths") or [])]
            if not files or any(not f.startswith(outbox + os.sep) or not os.path.isfile(f) for f in files):
                raise ValueError("file_upload: paths must be existing files under ~/mgd/outbox")
            ref = a.get("ref")
            if ref is not None:   # the file input belonging to this button: climb until an ancestor holds one
                r = w.call("Runtime.evaluate", {"expression": "((i)=>{let e=(window.__mgd||{}).els&&window.__mgd.els[i];while(e){const x=e.querySelector&&e.querySelector('input[type=file]');if(x)return x;e=e.parentElement}return null})(%d)" % int(str(ref).replace("ref_", ""))})
            else:
              r = w.call("Runtime.evaluate", {"expression": "(()=>{const f=n=>{for(const e of n.querySelectorAll('*')){if(e.tagName==='INPUT'&&e.type==='file')return e;if(e.shadowRoot){const x=f(e.shadowRoot);if(x)return x}}return null};return f(document)})()"})
            oid = r["result"].get("objectId")
            if not oid:
                return "no file input on the page: click the upload/change button first"
            w.call("DOM.setFileInputFiles", {"files": files, "objectId": oid})
            return "uploaded %d file(s) into the page's file input" % len(files)
        if tool == "computer":
            return computer(w, a)
        raise ValueError("tool %r not supported by Machine God's Chrome" % tool)
    finally:
        w.s.close()


def call(tool, a):
    """Same shape the bridge expects from ext_call: {"result": {"content": [{"text": ...}]}} or {"error": ...}."""
    try:
        return {"result": {"content": [{"type": "text", "text": run(tool, dict(a))}]}}
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, str(e)[:300])}
