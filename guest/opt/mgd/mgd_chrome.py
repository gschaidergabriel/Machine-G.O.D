#!/usr/bin/env python3
"""mgd_chrome: Machine God's OWN real Google Chrome (own profile ~/mgd/chrome-agent, visible window) driven over the DevTools protocol.
It speaks the same tool surface as the browser extension Claude uses (tabs_context_mcp, tabs_create_mcp, navigate, read_page, get_page_text, find,
computer{left_click,type,key,scroll,wait,hover}, form_input) so the agent's habits carry over. Own code, stdlib only; nothing of any extension is copied.
The user logs in (Google, WhatsApp, ...) once in THIS window; the session stays in the profile. Host side only. DevTools port is 127.0.0.1 only."""
import base64, json, os, re, socket, struct, subprocess, time, urllib.request

HOME = os.environ.get("MGD_HOME", os.path.expanduser("~/mgd"))
PROFILE = os.path.join(HOME, "chrome-agent")
PORT = int(os.environ.get("MGD_CHROME_PORT", "9333"))
BASE = "http://127.0.0.1:%d" % PORT
ids = {}      # public numeric tabId -> CDP target id
nxt = [1001]
last_tab = None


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
    subprocess.Popen(["google-chrome", "--user-data-dir=" + PROFILE, "--remote-debugging-port=%d" % PORT, "--remote-debugging-address=127.0.0.1",
                      "--remote-allow-origins=http://127.0.0.1", "--enable-unsafe-extension-debugging", "--no-first-run", "--no-default-browser-check", "--class=MGD-Chrome", "--window-size=1100,800", "about:blank"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        time.sleep(0.5)
        try:
            http("/json/version", timeout=1.5)
            load_extension()      # a fresh process: unpacked extensions do not survive a restart, so load ours every time Chrome starts
            return
        except OSError:
            pass
    raise RuntimeError("Machine God's Chrome did not start")


OWNER = False                                            # set by the bridge for the duration of one call while the owner is typing in the side panel
EXT_STORE = os.path.expanduser("~/mgd/ext-installed")    # extensions Frank installed: one folder each, loaded again on every Chrome start
EXT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ext")
EXT = {"id": None, "error": None}


def load_extension():
    """Load the Machine God extension (chat dock) into this Chrome over the browser websocket (Chrome 157 ignores --load-extension; Extensions.loadUnpacked needs
    --enable-unsafe-extension-debugging, set in ensure()). Never raises: the browser works without it, the reason stays in EXT['error']."""
    try:
        w = WS(http("/json/version")["webSocketDebuggerUrl"], timeout=10)
        try:
            EXT["id"], EXT["error"] = w.call("Extensions.loadUnpacked", {"path": EXT_DIR}).get("id"), None
        finally:
            w.s.close()
        for d in sorted(glob.glob(os.path.join(EXT_STORE, "*", "manifest.json"))):
            w = WS(http("/json/version")["webSocketDebuggerUrl"], timeout=10)
            try:
                w.call("Extensions.loadUnpacked", {"path": os.path.dirname(d)})
            except RuntimeError:
                pass
            finally:
                w.s.close()
    except (OSError, RuntimeError, KeyError, EOFError) as e:
        EXT["id"], EXT["error"] = None, "%s: %s" % (type(e).__name__, e)
    return dict(EXT)


CRX_URL = "https://clients2.google.com/service/update2/crx?response=redirect&prodversion=157.0&acceptformat=crx3&x=id%%3D%s%%26uc"


def _download(url, cap=60 << 20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=60).read(cap + 1)
    if len(data) > cap:
        raise ValueError("download larger than %d MB" % (cap >> 20))
    return data


def _unzip_crx(data, dest):
    """A .crx is a small header + a zip; a plain zip works too. Refuses paths that climb out of dest."""
    if data[:4] == b"Cr24":
        data = data[12 + struct.unpack("<I", data[8:12])[0]:] if struct.unpack("<I", data[4:8])[0] == 3 else data[16 + struct.unpack("<I", data[8:12])[0] + struct.unpack("<I", data[12:16])[0]:]
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            if not os.path.realpath(os.path.join(dest, n)).startswith(os.path.realpath(dest) + os.sep):
                raise ValueError("unsafe path in archive: %s" % n)
        z.extractall(dest)


def ext_list():
    out = []
    try:
        pr = json.load(open(os.path.join(PROFILE, "Default", "Preferences")))["extensions"]["settings"]
    except (OSError, KeyError, ValueError):
        return "no extension list"
    for k, v in pr.items():
        if v.get("path", "").startswith("/opt/google/chrome") or not v.get("path"):
            continue
        out.append("%s  %s  %s" % (k, (v.get("manifest") or {}).get("name", ""), v.get("path")))
    try:                                                   # Preferences is written lazily: what Frank installed this session is listed from ids.json
        for k, d in json.load(open(os.path.join(EXT_STORE, "ids.json"))).items():
            if not any(l.startswith(k) for l in out):
                out.append("%s  %s  %s" % (k, "(installed by Frank)", d))
    except (OSError, ValueError):
        pass
    return "\n".join(out) or "none"


def ext_install(source):
    """source: a Chrome Web Store id or URL, an https URL of a .crx/.zip, or a folder on this machine that holds a manifest.json. Unpacks into ~/mgd/ext-installed and loads it now."""
    source = str(source).strip()
    m = re.search(r"\b([a-p]{32})\b", source)
    if m and ("chromewebstore" in source or "chrome.google.com" in source or re.fullmatch(r"[a-p]{32}", source)):
        name, data = m.group(1), _download(CRX_URL % m.group(1))
    elif source.startswith("https://"):
        name, data = re.sub(r"\W+", "_", urlparse(source).path.strip("/").split("/")[-1])[:40] or "ext", _download(source)
    elif os.path.isfile(os.path.join(os.path.expanduser(source), "manifest.json")):
        name, data = re.sub(r"\W+", "_", os.path.basename(os.path.expanduser(source).rstrip("/")))[:40], None
    else:
        raise ValueError("ext_install: give a Web Store id/URL, an https .crx/.zip URL or a folder with manifest.json")
    dest = os.path.join(EXT_STORE, name)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    if data is None:
        shutil.copytree(os.path.expanduser(source), dest)
    else:
        _unzip_crx(data, dest)
    ensure()
    w = WS(http("/json/version")["webSocketDebuggerUrl"], timeout=15)
    try:
        r = w.call("Extensions.loadUnpacked", {"path": dest})
    finally:
        w.s.close()
    try:
        ids_f = os.path.join(EXT_STORE, "ids.json")
        m = json.load(open(ids_f)) if os.path.exists(ids_f) else {}
        m[r.get("id")] = dest
        json.dump(m, open(ids_f, "w"))
    except OSError:
        pass
    return "installed %s as id %s from %s (loaded now, reloaded on every start)" % (name, r.get("id"), dest)


def ext_remove(ext_id):
    ext_id = str(ext_id).strip()
    if not re.fullmatch(r"[a-p]{32}", ext_id):
        raise ValueError("ext_remove: need the 32-letter extension id (ext_list shows them)")
    ensure()
    w = WS(http("/json/version")["webSocketDebuggerUrl"], timeout=15)
    try:
        w.call("Extensions.uninstall", {"id": ext_id})
    finally:
        w.s.close()
    try:                                                   # drop its folder too, else it comes back on the next start
        ids_f = os.path.join(EXT_STORE, "ids.json")
        m = json.load(open(ids_f))
        d = m.pop(ext_id, None)
        if d and os.path.realpath(d).startswith(os.path.realpath(EXT_STORE) + os.sep):
            shutil.rmtree(d, ignore_errors=True)
        json.dump(m, open(ids_f, "w"))
    except (OSError, ValueError):
        pass
    return "removed %s" % ext_id


def target(tab):
    global last_tab
    # Determine public tab identifier
    tab_key = str(tab)
    # Try direct lookup
    t = ids.get(tab_key)
    if t is not None:
        # Tab exists, check if it's live
        live_ids = {x["id"] for x in http("/json/list")}
        if t in live_ids:
            # Live tab: set last_tab and return
            last_tab = tab
            for x in http("/json/list"):
                if x["id"] == t:
                    return x
        # Tab is closed (t in ids but not live), fall through to fallback
    # If we reach here, tab is unknown or closed
    if last_tab is not None:
        # Try using the last known live tab
        t = ids.get(str(last_tab))
        if t is not None:
            # Check if that tab is still live
            live_ids = {x["id"] for x in http("/json/list")}
            if t in live_ids:
                for x in http("/json/list"):
                    if x["id"] == t:
                        return x
            # If not live, continue to create new tab
    # No live tab available, create a new one
    new_id = new_tab()
    last_tab = new_id
    # Get target for the new tab
    t = ids.get(str(new_id))
    for x in http("/json/list"):
        if x["id"] == t:
            return x
    # Should not happen
    raise KeyError("failed to get target for new tab %s" % new_id)


def new_tab(url="about:blank"):
    ensure()
    global last_tab
    x = http("/json/new?" + urllib.request.quote(url, safe=":/?&=%#"), method="PUT")
    i = nxt[0]
    nxt[0] += 1
    ids[str(i)] = x["id"]
    last_tab = i
    return i


def ev(w, expr):
    r = w.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    if "exceptionDetails" in r:
        raise RuntimeError(r["exceptionDetails"].get("text", "js error"))
    return r["result"].get("value")


READ_JS = r"""(()=>{const R=window.__mgd=window.__mgd||{els:[]};const out=[];
const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>1&&r.height>1&&s.visibility!=='hidden'&&s.display!=='none'};
const inter='a,button,input,textarea,select,[role=button],[role=link],[role=textbox],[role=tab],[role=menuitem],[role=checkbox],[contenteditable=true],[contenteditable=""],[tabindex]';
const walk=(n,d)=>{for(const e of n.children){if(!vis(e))continue;const t=e.matches(inter);
 if(t||/^(H[1-6]|LI|P|LABEL|TD|TH|SPAN|DIV)$/.test(e.tagName)&&e.children.length===0&&(e.innerText||'').trim()){R.els.push(e);
  const name=((e.getAttribute('aria-label')||e.innerText||e.value||e.placeholder||e.title||'')+'').replace(/\s+/g,' ').trim().slice(0,100);
  if(t||name)out.push('  '.repeat(Math.min(d,6))+'['+(e.getAttribute('role')||e.tagName.toLowerCase())+(t?' ref_'+(R.els.length-1):'')+'] '+name)}
 walk(e,d+1)}};walk(document.body,0);return out.join('\n')})()"""
BOX_JS = """((i)=>{const e=(window.__mgd||{}).els&&window.__mgd.els[i];if(!e)return null;e.scrollIntoView({block:'center',inline:'center'});const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})(%d)"""
KEYS = {"enter": ("Enter", 13), "tab": ("Tab", 9), "escape": ("Escape", 27), "esc": ("Escape", 27), "backspace": ("Backspace", 8), "delete": ("Delete", 46),
        "arrowdown": ("ArrowDown", 40), "arrowup": ("ArrowUp", 38), "arrowleft": ("ArrowLeft", 37), "arrowright": ("ArrowRight", 39), "space": (" ", 32)}


CURSOR_JS = """((x,y)=>{let c=document.getElementById('__mgd_cursor');if(!c){c=document.createElement('div');c.id='__mgd_cursor';c.style.cssText='position:fixed;z-index:2147483647;pointer-events:none;width:14px;height:14px;margin:-3px 0 0 -3px;border-radius:50%%;background:#e8590c;border:2px solid #fff;box-shadow:0 0 6px rgba(0,0,0,.6);transition:left .25s ease,top .25s ease;left:'+x+'px;top:'+y+'px';document.documentElement.appendChild(c)}c.style.left=x+'px';c.style.top=y+'px'})(%s,%s)"""
LAST_POS = {}


def glide(w, x, y):
    """Machine God's own pointer: events go straight into the page over DevTools (the desktop mouse is never touched, no focus is taken). The pointer travels in a few
    steps and an orange dot shows where it is, so hover menus fire like for a person and the owner can watch."""
    x0, y0 = LAST_POS.get("p", (x, y))
    for i in range(1, 5):
        w.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x0 + (x - x0) * i / 4, "y": y0 + (y - y0) * i / 4})
    try:
        ev(w, CURSOR_JS % (float(x), float(y)))
    except Exception:
        pass
    LAST_POS["p"] = (x, y)


def CLICK_MODS(text):
    """'ctrl+shift' -> CDP modifier bitmask (alt 1, ctrl 2, meta/cmd 4, shift 8)"""
    parts = [p.strip().lower() for p in str(text or "").replace(",", "+").split("+") if p.strip()]
    return (1 if "alt" in parts else 0) | (2 if ("ctrl" in parts or "control" in parts) else 0) | (4 if ("cmd" in parts or "meta" in parts or "win" in parts or "windows" in parts) else 0) | (8 if "shift" in parts else 0)


def mouse(w, x, y, kind="click", n=1, button="left", mods=0):
    glide(w, x, y)
    if kind == "hover":
        return
    for t in ("mousePressed", "mouseReleased"):
        w.call("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": button, "clickCount": n, "modifiers": mods})


def drag(w, x0, y0, x1, y1, mods=0):
    """press at the start, move in steps, release at the end (the pointer glides like for a person)"""
    glide(w, x0, y0)
    w.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x0, "y": y0, "button": "left", "clickCount": 1, "modifiers": mods})
    for i in range(1, 5):
        w.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x0 + (x1 - x0) * i / 4, "y": y0 + (y1 - y0) * i / 4, "button": "left", "buttons": 1, "modifiers": mods})
    LAST_POS["p"] = (x1, y1)
    w.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x1, "y": y1, "button": "left", "clickCount": 1, "modifiers": mods})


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
            w.call("Input.dispatchKeyEvent", {"type": t, "key": name, "windowsVirtualKeyCode": code, "modifiers": mod, "text": "\r" if name == "Enter" and t == "keyDown" else ""})


def computer(w, a):
    act = a.get("action", "")
    if act in ("left_click", "right_click", "double_click", "triple_click", "hover"):
        x, y = xy(w, a)
        mouse(w, x, y, "hover" if act == "hover" else "click", {"double_click": 2, "triple_click": 3}.get(act, 1), "right" if act == "right_click" else "left", CLICK_MODS(a.get("modifiers")))
    elif act == "left_click_drag":
        sx, sy = a["start_coordinate"]
        x, y = xy(w, a)
        drag(w, sx, sy, x, y, CLICK_MODS(a.get("modifiers")))
    elif act == "type":
        w.call("Input.insertText", {"text": a.get("text", "")})
    elif act == "key":
        for _ in range(max(1, min(int(a.get("repeat", 1) or 1), 100))):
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


CONSOLE_HOOK_JS = """(()=>{if(window.__mgd_console)return;const b=window.__mgd_console=[];for(const k of ['log','info','warn','error','debug']){const o=console[k].bind(console);console[k]=(...a)=>{try{b.push({type:k==='warn'?'warning':k,text:a.map(x=>typeof x==='string'?x:(()=>{try{return JSON.stringify(x)}catch(e){return String(x)}})()).join(' ').slice(0,2000)});if(b.length>500)b.shift()}catch(e){}o(...a)}}addEventListener('error',e=>b.push({type:'error',text:String(e.message||e).slice(0,2000)}));addEventListener('unhandledrejection',e=>b.push({type:'error',text:('Unhandled rejection: '+(e.reason&&e.reason.message||e.reason)).slice(0,2000)}))})()"""
NETWORK_JS = """performance.getEntriesByType('resource').slice(-500).map(e=>({name:e.name,initiatorType:e.initiatorType,duration:e.duration,responseStatus:e.responseStatus||0}))"""


def js_tool(w, code):
    """run page JavaScript (consent 'write' needed, checked by mgd_browser); the value comes back as text, a thrown error as its description"""
    r = w.call("Runtime.evaluate", {"expression": code, "returnByValue": True, "awaitPromise": True})
    if "exceptionDetails" in r:
        d = r["exceptionDetails"]
        return "Error: " + str((d.get("exception") or {}).get("description") or d.get("text") or "js error")[:2000]
    v = (r.get("result") or {}).get("value")
    return (v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False))[:20000]


def filter_console(entries, pattern="", only_errors=False, limit=100):
    """newest `limit` messages (oldest first), optionally only errors and/or matching a regular expression"""
    rx = re.compile(pattern, re.I) if pattern else None
    out = [e for e in entries if (not only_errors or e.get("type") == "error") and (rx is None or rx.search(str(e.get("text", ""))))]
    out = out[-max(1, int(limit)):]
    return "\n".join("[%s] %s" % (e.get("type", "log"), str(e.get("text", ""))) for e in out) or "no messages"


def format_network(entries, url_pattern="", limit=100):
    """one line per request: status, kind, duration, URL; newest `limit`, URL substring filter"""
    out = [e for e in entries if not url_pattern or url_pattern in str(e.get("name", ""))]
    out = out[-max(1, int(limit)):]
    return "\n".join("%s %s %.0fms %s" % (e.get("responseStatus") or "-", e.get("initiatorType", "?"), float(e.get("duration") or 0), e.get("name", "")) for e in out) or "no requests"


def resize(w, width, height):
    win = w.call("Browser.getWindowForTarget")
    w.call("Browser.setWindowBounds", {"windowId": win["windowId"], "bounds": {"width": int(width), "height": int(height), "windowState": "normal"}})
    return "resized to %dx%d" % (int(width), int(height))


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
    if tool == "ext_list":
        return ext_list()
    if tool == "ext_install":
        if not OWNER:
            raise ValueError("ext_install only while the owner is typing in the side panel")
        return ext_install(a.get("source", ""))
    if tool == "ext_remove":
        if not OWNER:
            raise ValueError("ext_remove only while the owner is typing in the side panel")
        return ext_remove(a.get("id", ""))
    if tool == "tabs_close_mcp":
        if not OWNER:
            raise ValueError("closing tabs is not allowed")
        ensure()
        http("/json/close/" + target(a.get("tabId"))["id"])
        return "closed tabId %s" % a.get("tabId")
    ensure()
    x = target(a.get("tabId"))
    w = WS(x["webSocketDebuggerUrl"])
    try:
        if tool == "navigate":
            w.call("Page.navigate", {"url": a["url"] if "://" in a["url"] else "https://" + a["url"]})
            for _ in range(60):
                time.sleep(0.5)
                if ev(w, "document.readyState") in ("complete", "interactive") and ev(w, "location.href") != "about:blank":
                    break
            return "navigated tabId %s to %s title %r" % (a.get("tabId"), ev(w, "location.href"), ev(w, "document.title"))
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
              r = w.call("Runtime.evaluate", {"expression": "(()=>{const search = n=>{for(const e of n.querySelectorAll('*')){if(e.tagName==='INPUT'&&e.type==='file'&&!e.disabled)return e;if(e.shadowRoot){const r=search(e.shadowRoot);if(r)return r}}return null};return search(document)})()"})
            oid = r["result"].get("objectId")
            if not oid:
                return "no file input on the page: click the upload/change button first"
            w.call("DOM.setFileInputFiles", {"files": files, "objectId": oid})
            return "uploaded %d file(s) into the page's file input" % len(files)
        if tool == "computer":
            return computer(w, a)
        if tool == "javascript_tool":
            return js_tool(w, str(a.get("text", "")))
        if tool == "read_console_messages":
            ev(w, CONSOLE_HOOK_JS)   # the page keeps no console history: from the first call on a small buffer records it
            return filter_console(ev(w, "window.__mgd_console||[]") or [], a.get("pattern", ""), bool(a.get("onlyErrors")), a.get("limit", 100))
        if tool == "read_network_requests":
            return format_network(ev(w, NETWORK_JS) or [], a.get("urlPattern", ""), a.get("limit", 100))
        if tool == "resize_window":
            if a.get("preset") in ("mobile", "tablet", "desktop"):
                return resize(w, *{"mobile": (375, 812), "tablet": (768, 1024), "desktop": (1280, 900)}[a["preset"]])
            return resize(w, a["width"], a["height"])
        raise ValueError("tool %r not supported by Machine God's Chrome" % tool)
    finally:
        w.s.close()


def call(tool, a):
    """Same shape the bridge expects from ext_call: {"result": {"content": [{"text": ...}]}} or {"error": ...}."""
    try:
        return {"result": {"content": [{"type": "text", "text": run(tool, dict(a))}]}}
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, str(e)[:300])}
