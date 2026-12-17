#!/usr/bin/env python3
"""mgd_chrome: Machine God's OWN real Google Chrome (own profile ~/mgd/chrome-agent, visible window) driven over the DevTools protocol.
It speaks the same tool surface as the browser extension Claude uses (tabs_context_mcp, tabs_create_mcp, navigate, read_page, get_page_text, find,
computer{left_click,type,key,scroll,wait,hover}, form_input) so the agent's habits carry over. Own code, stdlib only; nothing of any extension is copied.
The user logs in (Google, WhatsApp, ...) once in THIS window; the session stays in the profile. Host side only. DevTools port is 127.0.0.1 only."""
import base64, json, os, re, socket, struct, subprocess, time, urllib.request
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


# ONE flag list for every way Chrome is started (bridge fallback, systemd unit `mgd-chrome.service` via `mgd_chrome.py run`). No --enable-automation, no headless: the
# page sees a normal Chrome (navigator.webdriver stays false). --enable-unsafe-extension-debugging is needed for Extensions.loadUnpacked.
CHROME_FLAGS = ["--user-data-dir=" + PROFILE, "--remote-debugging-port=%d" % PORT, "--remote-debugging-address=127.0.0.1", "--remote-allow-origins=http://127.0.0.1",
                "--enable-unsafe-extension-debugging", "--no-first-run", "--no-default-browser-check", "--hide-crash-restore-bubble", "--disable-session-crashed-bubble",
                "--disable-features=OutdatedUpgradeBubble", "--class=MGD-Chrome", "--window-size=1100,800"]
UNIT = "mgd-chrome.service"
UNIT_FILE = os.path.expanduser("~/.config/systemd/user/" + UNIT)


def chrome_argv(extra=()):
    return ["google-chrome"] + CHROME_FLAGS + list(extra)


def alive(timeout=1.5):
    try:
        http("/json/version", timeout=timeout)
        return True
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
        time.sleep(0.5)
    raise RuntimeError("Machine God's Chrome did not start")


# Blue frame so Machine God's Chrome is told apart from the owner's own Chrome at a glance. Chrome reads these profile prefs at start
# (the same keys "Customize Chrome > colour" writes); system_theme 0 = not GTK, else the GTK theme hides the colour.
THEME_ARGB = 0xFF1C63B7          # the icon's blue; only the fallback until the gradient theme (THEME_DIR) is loaded right after start
THEME = {"user_color2": THEME_ARGB - (1 << 32), "color_variant2": 3, "color_scheme2": 1}   # signed int32, vibrant, light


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


def ext_id(path=None):
    """The id Chrome gives an unpacked extension is derived from its path (sha256 of the path, first 128 bits, hex digits mapped to a-p): known without asking Chrome."""
    import hashlib
    h = hashlib.sha256(os.path.realpath(path or EXT_DIR).encode()).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in h)


def ext_loaded():
    """true when our extension's service worker is up (its poll loop keeps it awake), so a second loadUnpacked (which reloads the extension) is not needed"""
    try:
        return any(t.get("url", "").startswith("chrome-extension://%s/" % ext_id()) for t in http("/json/list", timeout=2))
    except OSError:
        return False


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


READ_JS = r"""(()=>{const R=window.__mgd=window.__mgd||{els:[]};R.els=[];const out=[];
const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>1&&r.height>1&&s.visibility!=='hidden'&&s.display!=='none'};
const inter='a,button,input,textarea,select,[role=button],[role=link],[role=textbox],[role=tab],[role=menuitem],[role=checkbox],[contenteditable=true],[contenteditable=""],[tabindex]';
const walk=(n,d)=>{for(const e of n.children){const cs=getComputedStyle(e);if(cs.display==='none')continue;if(cs.display==='contents'){walk(e,d);continue}const ok=vis(e);let t=false;
 if(ok){t=e.matches(inter);
 if(t||/^(H[1-6]|LI|P|LABEL|TD|TH|SPAN|DIV)$/.test(e.tagName)&&e.children.length===0&&(e.innerText||'').trim()){R.els.push(e);
  const name=((e.getAttribute('aria-label')||e.innerText||e.value||e.placeholder||e.title||'')+'').replace(/\s+/g,' ').trim().slice(0,100);
  if(t||name)out.push('  '.repeat(Math.min(d,6))+'['+(e.getAttribute('role')||e.tagName.toLowerCase())+(t?' ref_'+(R.els.length-1):'')+'] '+name)}}
 walk(e,d+1);if(e.shadowRoot)walk(e.shadowRoot,d+1)}};walk(document.body,0);return out.join('\n')})()"""
BOX_JS = """((i)=>{const e=(window.__mgd||{}).els&&window.__mgd.els[i];if(!e)return null;e.scrollIntoView({block:'center',inline:'center'});const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2,r.width,r.height]})(%d)"""
KEYS = {"enter": ("Enter", 13), "tab": ("Tab", 9), "escape": ("Escape", 27), "esc": ("Escape", 27), "backspace": ("Backspace", 8), "delete": ("Delete", 46),
        "arrowdown": ("ArrowDown", 40), "arrowup": ("ArrowUp", 38), "arrowleft": ("ArrowLeft", 37), "arrowright": ("ArrowRight", 39), "space": (" ", 32)}


LAST_POS = {}

# ---- human pointer and keyboard (DevTools Input.* only: the desktop mouse/keyboard is never touched, no focus is taken) ----
RNG = random.Random()            # tests replace this with a seeded generator, so every path is reproducible
SLEEP = {"f": time.sleep}             # tests replace this with a recorder
ABORT = threading.Event()        # set by the bridge's stop button: every pause raises Stopped, so a long typing/scroll/move ends at once

def glide(w, x, y, click=False):
    """Machine God's own pointer: events go straight into the page over DevTools (the desktop mouse is never touched, no focus is taken). The pointer travels in a few
    steps and a glowing red arrow (mgd_overlay) shows where it is, so hover menus fire like for a person and the owner can watch."""
    x0, y0 = LAST_POS.get("p", (x, y))
    for i in range(1, 5):
        w.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x0 + (x - x0) * i / 4, "y": y0 + (y - y0) * i / 4})
    mgd_overlay.show(w, x, y, click=click)      # never raises
    LAST_POS["p"] = (x, y)


def CLICK_MODS(text):
    """'ctrl+shift' -> CDP modifier bitmask (alt 1, ctrl 2, meta/cmd 4, shift 8)"""
    parts = [p.strip().lower() for p in str(text or "").replace(",", "+").split("+") if p.strip()]
    return (1 if "alt" in parts else 0) | (2 if ("ctrl" in parts or "control" in parts) else 0) | (4 if ("cmd" in parts or "meta" in parts or "win" in parts or "windows" in parts) else 0) | (8 if "shift" in parts else 0)


def mouse(w, x, y, kind="click", n=1, button="left", mods=0):
    glide(w, x, y, click=kind != "hover")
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
        b = ev(w, BOX_JS % int(str(a["ref"]).replace("ref_", "")))
        if not b:
            raise KeyError("ref %s not on the page (read_page again)" % a["ref"])
        return pick_point(b[0], b[1], b[2] if len(b) > 2 else 0, b[3] if len(b) > 3 else 0)
    return a["coordinate"]


def key(w, text):
    for combo in text.split():
        parts = combo.lower().split("+")
        mod = (2 if "ctrl" in parts else 0) | (1 if "alt" in parts else 0) | (8 if "shift" in parts else 0)
        k = parts[-1]
        name, code = KEYS.get(k, (k, ord(k.upper()) if len(k) == 1 else 0))
        for t in ("keyDown", "keyUp"):
            w.call("Input.dispatchKeyEvent", {"type": t, "key": name, "windowsVirtualKeyCode": code, "modifiers": mod, "text": "\r" if name == "Enter" and t == "keyDown" else ""})
            if t == "keyDown":
                pause(RNG.uniform(0.03, 0.09))


SHIFTED = set('~!@#$%^&*()_+{}|:"<>?')
VK_PUNCT = {" ": (32, "Space"), ",": (188, "Comma"), ".": (190, "Period"), "-": (189, "Minus"), "/": (191, "Slash"), ";": (186, "Semicolon"), "'": (222, "Quote"), "=": (187, "Equal")}


def key_char(w, ch):
    """one printable ASCII character as a real key press (keyDown carrying the text -> keydown, keypress, input; keyUp). Returns the hold time used."""
    d = {"key": ch, "text": ch, "unmodifiedText": ch, "modifiers": 8 if (ch.isupper() or ch in SHIFTED) else 0}
    if ch.isalpha():
        d["windowsVirtualKeyCode"], d["code"] = ord(ch.upper()), "Key" + ch.upper()
    elif ch.isdigit():
        d["windowsVirtualKeyCode"], d["code"] = ord(ch), "Digit" + ch
    elif ch in VK_PUNCT:
        d["windowsVirtualKeyCode"], d["code"] = VK_PUNCT[ch]
    w.call("Input.dispatchKeyEvent", dict(d, type="keyDown"))
    hold = RNG.uniform(0.02, 0.06)
    pause(hold)
    w.call("Input.dispatchKeyEvent", {k: v for k, v in d.items() if k not in ("text", "unmodifiedText")} | {"type": "keyUp"})
    return hold


def type_interval(ch, n):
    """pause after one typed character: 35-170 ms, longer after a space or punctuation, now and then a thinking pause; long texts type faster"""
    if n > 300:
        return RNG.uniform(0.008, 0.025) + (RNG.uniform(0.04, 0.12) if ch in ".!?\n" else 0)
    t = 0.035 + RNG.betavariate(2, 3.2) * 0.135
    if ch == " ":
        t += RNG.uniform(0.03, 0.12)
    elif ch in ".,;:!?\n":
        t += RNG.uniform(0.1, 0.3)
    if RNG.random() < 0.03:
        t += RNG.uniform(0.25, 0.6)
    return t


def type_text(w, text, fast=False):
    """Type like a person: every ASCII character is a key press with its own pause; newline, tab, non-ASCII and emoji go in per character with Input.insertText (a newline
    stays a line break, never a send). fast=True (bulk) or a very long text (> 1200 characters) inserts in one go / in chunks."""
    text = str(text or "")
    if not text:
        return
    if fast:
        w.call("Input.insertText", {"text": text})
        return
    if len(text) > 1200:
        for i in range(0, len(text), 40):
            w.call("Input.insertText", {"text": text[i:i + 40]})
            pause(RNG.uniform(0.05, 0.15))
        return
    n = len(text)
    for ch in text:
        if 32 <= ord(ch) < 127:
            hold = key_char(w, ch)
        else:
            w.call("Input.insertText", {"text": ch})
            hold = 0.0
        pause(max(0.0, type_interval(ch, n) - hold))


def wheel(w, x, y, dx, dy):
    """scroll in several small wheel ticks (about 100 px each) with short pauses, like a wheel turned by a hand"""
    glide(w, x, y)
    left = abs(dx) + abs(dy)
    while left > 0:
        tick = min(left, RNG.randint(80, 120))
        f = tick / float(abs(dx) + abs(dy))
        w.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": dx * f, "deltaY": dy * f})
        left -= tick
        pause(RNG.uniform(0.04, 0.14))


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
        type_text(w, a.get("text", ""), fast=bool(a.get("fast")))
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
            wheel(w, x, y, d[0] * k, d[1] * k)
    elif act == "wait":
        pause(min(float(a.get("duration", 1)), 10))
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


def main(argv):
    """CLI (used by the systemd unit): run = Chrome in the foreground (the unit's main process) | load-ext = wait for DevTools, load the extension | install-unit | prepare | status"""
    cmd = argv[0] if argv else "status"
    if cmd == "run":
        if alive():
            print("Machine God's Chrome already runs (DevTools answers): not starting a second one on the same profile")
            return 0
        os.makedirs(PROFILE, exist_ok=True)
        prepare_profile()
        os.execvp("google-chrome", chrome_argv())
    if cmd == "load-ext":
        for _ in range(80):
            if alive():
                print(json.dumps(load_extension()))
                return 0
            time.sleep(0.5)
        print("DevTools did not answer")
        return 1
    if cmd == "install-unit":
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "host", "chrome", UNIT)
        os.makedirs(os.path.dirname(UNIT_FILE), exist_ok=True)
        shutil.copyfile(src, UNIT_FILE)
        for c in (["daemon-reload"], ["enable", UNIT]):
            r = subprocess.run(["systemctl", "--user"] + c, capture_output=True, text=True)
            print(" ".join(c), "->", r.returncode, r.stderr.strip()[:200])
        return 0
    if cmd == "prepare":
        print("prepared" if not alive() and prepare_profile() else "skipped (Chrome runs or no profile yet)")
        return 0
    print(json.dumps({"alive": alive(), "unit": os.path.exists(UNIT_FILE), "extension": dict(EXT)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
