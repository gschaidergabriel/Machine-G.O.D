#!/usr/bin/env python3
"""mgd_minibrowser: Machine God GUI mini browser (reader mode, stdlib only). No JS, no cookies, no auth, public IPs only.
Module pattern like mgd_sessions: inject(page) + handle(mb, method, path, body). CLI: fetch URL | search QUERY."""
import html, html.parser, http.client, ipaddress, json, os, re, socket, ssl, sys, threading, time, urllib.parse, zlib
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

CACHE_TTL = 120
CACHE_MAX = 64
MAX_BYTES = 2_000_000
TIMEOUT = 8.0
MAX_REDIRECTS = 5
UA = "MachineGod-MiniBrowser/1.0"
TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml", "application/json")


def _bad_ip(ip):
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified


def _addrs(host):
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        return [ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        return []


def _check(url, allow_private):
    """-> (error or None, ip string to connect to)"""
    if not isinstance(url, str) or not url or len(url) > 2048:
        return "bad url", None
    try:
        u = urllib.parse.urlsplit(url)
        host, port = u.hostname, u.port
    except ValueError:
        return "bad url", None
    if u.scheme not in ("http", "https") or not host:
        return "scheme or host not allowed", None
    if u.username or u.password:
        return "userinfo not allowed", None
    if not allow_private:
        if port not in (None, 80, 443):
            return "port not allowed", None
        if host.lower() == "localhost" or host.lower().endswith(".localhost"):
            return "private host", None
    ips = _addrs(host)
    if not ips:
        return "unresolvable", None
    if not allow_private and any(_bad_ip(i) for i in ips):
        return "private address", None
    return None, str(ips[0])


def check_url(url, allow_private=False):
    return _check(url, allow_private)[0]


class _P(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "aside"}
    BRK = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br", "tr", "pre", "blockquote", "ul", "ol", "table", "section", "article", "header", "footer"}

    def __init__(self, base):
        super().__init__()
        self.base, self.skip, self.in_title, self.title = base, 0, False, ""
        self.buf, self.blocks, self.links, self.cur = [], [], [], None

    def flush(self):
        t = " ".join("".join(self.buf).split())
        self.buf = []
        if t and re.search(r"\w", t) and len(self.blocks) < 400:
            self.blocks.append(t[:2000])

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self.in_title = True
        elif tag == "a" and not self.skip:
            self.cur = [dict(attrs).get("href") or "", []]
        elif tag in self.BRK:
            self.flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self.in_title = False
        elif tag == "a" and self.cur:
            href, parts = self.cur
            self.cur = None
            try:
                h = urllib.parse.urldefrag(urllib.parse.urljoin(self.base, href.strip()))[0]
            except ValueError:
                return
            if href.strip() and h.lower().startswith(("http://", "https://")) and len(self.links) < 300:
                self.links.append({"text": (" ".join("".join(parts).split()) or h)[:120], "href": h})
        elif tag in self.BRK:
            self.flush()

    def handle_data(self, d):
        if self.skip:
            return
        if self.in_title:
            self.title += d
            return
        self.buf.append(d)
        if self.cur:
            self.cur[1].append(d)


def extract(doc, base_url):
    p = _P(base_url)
    try:
        p.feed(doc if isinstance(doc, str) else "")
        p.close()
    except Exception:
        pass
    p.flush()
    return " ".join(p.title.split())[:300], p.blocks, p.links


class _Conn(http.client.HTTPConnection):
    """Connects to the already checked IP (DNS pinning); TLS is verified against the real host name."""
    def __init__(self, host, port, ip, tls, timeout):
        super().__init__(host, port, timeout=timeout)
        self._ip, self._tls = ip, tls

    def connect(self):
        s = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = ssl.create_default_context().wrap_socket(s, server_hostname=self.host) if self._tls else s


def _read(resp, cap, t0, timeout):
    d = zlib.decompressobj(16 + zlib.MAX_WBITS) if (resp.getheader("Content-Encoding") or "").lower() == "gzip" else None
    out = bytearray()
    while len(out) <= cap:
        if time.monotonic() - t0 > timeout:
            raise TimeoutError("timeout")
        ch = resp.read(16384)
        if not ch:
            break
        out += d.decompress(ch, cap - len(out) + 1) if d else ch
    return bytes(out[:cap]), len(out) > cap


def _fetch(r, url, allow_private, cap, timeout, t0):
    cur = url
    for _ in range(MAX_REDIRECTS + 1):
        err, ip = _check(cur, allow_private)
        if err:
            r["error"] = err
            return
        u = urllib.parse.urlsplit(cur)
        tls = u.scheme == "https"
        left = timeout - (time.monotonic() - t0)
        if left <= 0:
            r["error"] = "timeout"
            return
        c = _Conn(u.hostname, u.port or (443 if tls else 80), ip, tls, left)
        try:
            c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""),
                      headers={"User-Agent": UA, "Accept": "text/html,text/plain;q=0.9", "Accept-Encoding": "gzip", "Connection": "close"})
            resp = c.getresponse()
            r["status"], r["final_url"] = resp.status, cur
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location")
                if not loc:
                    r["error"] = "redirect without location"
                    return
                cur = urllib.parse.urljoin(cur, loc)
                continue
            ctype = (resp.getheader("Content-Type") or "").split(";")[0].strip().lower()
            if ctype not in TEXT_TYPES:
                r["error"] = "not text"
                return
            body, trunc = _read(resp, cap, t0, timeout)
            m = re.search(r"charset=([\w-]+)", resp.getheader("Content-Type") or "", re.I)
            try:
                text = body.decode(m.group(1) if m else "utf-8", "replace")
            except LookupError:
                text = body.decode("utf-8", "replace")
            if ctype == "text/html" or ctype == "application/xhtml+xml":
                title, blocks, links = extract(text, cur)
            else:
                title, links = "", []
                blocks = [l.strip()[:2000] for l in text.splitlines() if l.strip()][:400]
            r.update(ok=resp.status < 400, title=title, blocks=blocks, links=links, text="\n".join(blocks), bytes=len(body),
                     truncated=trunc, raw=text[:200000], error="" if resp.status < 400 else f"HTTP {resp.status}")
            return
        finally:
            c.close()
    r["error"] = "too many redirects"


def fetch_page(url, allow_private=False, max_bytes=MAX_BYTES, timeout=TIMEOUT):
    t0 = time.monotonic()
    r = {"ok": False, "url": url, "final_url": url, "status": 0, "title": "", "text": "", "blocks": [], "links": [],
         "bytes": 0, "truncated": False, "ms": 0, "error": "", "raw": ""}
    try:
        _fetch(r, url, allow_private, max_bytes, timeout, t0)
    except TimeoutError:
        r["error"] = "timeout"
    except Exception as e:
        r["error"] = r["error"] or type(e).__name__
    r["ms"] = int((time.monotonic() - t0) * 1000)
    return r


def _plain(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def parse_ddg(text):
    try:
        anchors = [(m.start(), m.group(1), m.group(2)) for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", text, re.S) if "result-link" in m.group(1)]
        snips = [(m.start(), m.group(1)) for m in re.finditer(r"<td[^>]*result-snippet[^>]*>(.*?)</td>", text, re.S)]
        out = []
        for i, (pos, attrs, label) in enumerate(anchors):
            h = re.search(r"href=['\"]([^'\"]*)['\"]", attrs)
            if not h:
                continue
            href = html.unescape(h.group(1))
            if "uddg=" in href:
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("uddg")
                href = q[0] if q else ""
            elif href.startswith("//"):
                href = "https:" + href
            if not href.startswith(("http://", "https://")):
                continue
            nxt = anchors[i + 1][0] if i + 1 < len(anchors) else len(text) + 1
            sn = next((s for p, s in snips if pos < p < nxt), "")
            out.append({"title": _plain(label)[:200], "url": href, "snippet": _plain(sn)[:300], "source": "ddg"})
        return out[:10]
    except Exception:
        return []


def parse_wiki(text, lang):
    try:
        items = json.loads(text)["query"]["search"]
        return [{"title": i["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(i["title"].replace(" ", "_")),
                 "snippet": _plain(i.get("snippet", ""))[:300], "source": "wiki"} for i in items[:10]]
    except Exception:
        return []


def search(q, fetch=fetch_page, lang="en"):
    qq = urllib.parse.quote_plus(q)
    jobs = [("https://lite.duckduckgo.com/lite/?q=" + qq, parse_ddg),
            (f"https://{lang}.wikipedia.org/w/api.php?action=query&list=search&srsearch={qq}&format=json&srlimit=5", lambda t: parse_wiki(t, lang))]

    def run(j):
        try:
            return j[1](fetch(j[0]).get("raw", ""))
        except Exception:
            return []
    with ThreadPoolExecutor(2) as ex:
        lists = list(ex.map(run, jobs))
    seen, out = set(), []
    for it in lists[0] + lists[1]:
        if it["url"] not in seen:
            seen.add(it["url"])
            out.append(it)
    return out[:12]


class MiniBrowser:
    def __init__(self, state_dir, now=time.time, allow_private=False, fetch=None):
        self.dir, self.now, self.allow_private, self.fetch = state_dir, now, allow_private, fetch or fetch_page
        self.cache, self.lock = OrderedDict(), threading.Lock()

    def open(self, url):
        url = url.strip()
        with self.lock:
            e = self.cache.get(url)
            hit = e is not None and self.now() - e[0] <= CACHE_TTL
            if hit:
                self.cache.move_to_end(url)
        r = dict(e[1]) if hit else self.fetch(url, allow_private=self.allow_private)
        if not hit and r.get("ok"):
            with self.lock:
                self.cache[url] = (self.now(), dict(r))
                while len(self.cache) > CACHE_MAX:
                    self.cache.popitem(last=False)
        r["cached"] = hit
        self._log({"t": self.now(), "url": url, "title": r.get("title", ""), "ok": bool(r.get("ok"))})
        return r

    def search(self, q):
        return {"ok": True, "results": search(q, fetch=lambda u: self.fetch(u, allow_private=self.allow_private))}

    def _log(self, row):
        try:
            os.makedirs(self.dir, exist_ok=True)
            with open(os.path.join(self.dir, "history.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def history(self, n=50):
        try:
            with open(os.path.join(self.dir, "history.jsonl"), encoding="utf-8") as f:
                lines = f.read().splitlines()[-500:]
            return [json.loads(l) for l in reversed(lines) if l.strip()][:n]
        except (OSError, ValueError):
            return []


def _off():
    return os.environ.get("MGD_MB_OFF") == "1" or os.path.exists(os.path.expanduser("~/.machine-god/mb.off"))


def handle(mb, method, path, body):
    try:
        if _off():
            return 503, {"error": "off"}
        if method == "POST" and path == "/api/mb/open":
            if not isinstance(body, dict) or not isinstance(body.get("url"), str) or not body["url"].strip():
                return 400, {"error": "bad request"}
            r = mb.open(body["url"])
            r.pop("raw", None)
            r.pop("text", None)
            return 200, r
        if method == "POST" and path == "/api/mb/search":
            q = body.get("q") if isinstance(body, dict) else None
            if not isinstance(q, str) or not 1 <= len(q.strip()) <= 200:
                return 400, {"error": "bad request"}
            return 200, mb.search(q.strip())
        if method == "GET" and path == "/api/mb/history":
            return 200, {"history": mb.history()}
        return 404, {"error": "not found"}
    except Exception:
        return 500, {"error": "internal error"}


UI_CSS = r"""#p-browser{padding:12px}#p-browser.on{display:flex;flex-direction:column}
#mbp{display:none;flex-direction:column;min-height:0;background:var(--surface);color:var(--text);border:1px solid var(--line);padding:8px 10px}
#mbp.tab{display:flex;flex:1}
#mbp.mini{display:flex;position:fixed;right:16px;bottom:16px;width:min(480px,92vw);height:min(360px,62vh);z-index:40;border-color:var(--deep);box-shadow:0 0 14px rgba(167,43,50,.35);resize:both;overflow:hidden}
.mbh{display:flex;gap:6px;align-items:center}.mbh button{padding:4px 9px}
.mbn{color:var(--red);font-size:12px;letter-spacing:1px;white-space:nowrap}.mbn::before{content:">_ ";font-weight:700}
#mbu{flex:1;min-width:0;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:3px;padding:5px 8px;font:inherit;outline:none}#mbu:focus{border-color:var(--red)}
#mbs{color:var(--dim);font-size:12px;min-height:16px;margin:6px 0 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#mbr{flex:1;min-height:0;overflow:auto;border-top:1px solid var(--line);padding-top:6px;line-height:1.5}
#mbr .t{color:var(--red);margin:8px 0 4px}#mbr .p{margin:4px 0;white-space:pre-wrap;word-break:break-word}
#mbr .l{display:block;margin:2px 0;color:var(--text);text-decoration:none}#mbr .l:hover{color:#fff;text-decoration:underline}#mbr .d{color:var(--dim);font-size:12px;margin-bottom:4px}"""

UI_HTML = r"""<div id="mbp"><div class="mbh"><span class="mbn">BROWSER</span><button id="mbk" type="button" title="back">&larr;</button><button id="mbf" type="button" title="forward">&rarr;</button><button id="mbl" type="button" title="reload">&#8635;</button><input id="mbu" type="text" placeholder="URL or search" autocomplete="off" spellcheck="false" maxlength="2048"><button id="mbg" type="button">Go</button><button id="mbm" type="button"></button><button id="mbx" type="button" title="close">&times;</button></div><div id="mbs"></div><div id="mbr"></div></div>"""

# The GUI page runs in the host's Chrome, the VM has no internet (restrict=on): pages are fetched by the host service bin/mgd-minibrowser
# on 127.0.0.1:MB_PORT (it only answers this GUI's origin). Uses the GUI's globals act/cur/stopStream/stopOkulusPoll.
UI_JS = r"""(function(){
var MB=location.protocol+"//"+location.hostname+":"+(window.MGD_MB_PORT||8863);
var bar=document.getElementById("bar"),panes=document.getElementById("panes"),p=document.getElementById("mbp");
if(!bar||!panes||!p)return;
var u=document.getElementById("mbu"),r=document.getElementById("mbr"),s=document.getElementById("mbs"),mm=document.getElementById("mbm"),mx=document.getElementById("mbx");
var tabs=bar.querySelectorAll(".tab"),tab=document.createElement("div");tab.className="tab";tab.setAttribute("data-t","browser");tab.textContent="Browser";
tabs[tabs.length-1].insertAdjacentElement("afterend",tab);
var pane=document.createElement("div");pane.className="pane";pane.id="p-browser";panes.appendChild(pane);
var back=[],fwd=[],cur0=null,mode="off",prev="mg";
function post(path,obj){return fetch(MB+path,{method:"POST",headers:{"Content-Type":"application/json","X-MGD":"1"},body:JSON.stringify(obj)}).then(function(x){return x.json().then(function(j){j.__c=x.status;return j;});});}
function say(t){s.textContent=t;}
function clear(){while(r.firstChild)r.removeChild(r.firstChild);}
function add(cls,t){var d=document.createElement("div");d.className=cls;d.textContent=t;r.appendChild(d);return d;}
function link(label,href,sub){var a=document.createElement("a");a.className="l";a.href="#";a.textContent=label;a.title=href;a.onclick=function(e){e.preventDefault();go(href,true);};r.appendChild(a);if(sub)add("d",sub);}
function show(j){clear();r.scrollTop=0;
 if(j.__c!==200||j.ok===false){say("Error: "+(j.error||j.__c));return;}
 if(j.results){say(j.results.length+" results");for(var i=0;i<j.results.length;i++){var x=j.results[i];link(x.title||x.url,x.url,x.url+" - "+(x.snippet||""));}return;}
 say((j.final_url||"")+" | "+j.ms+" ms | "+j.bytes+" bytes"+(j.truncated?" | truncated":"")+(j.cached?" | cached":""));
 add("t",j.title||j.final_url);
 for(var k=0;k<(j.blocks||[]).length;k++)add("p",j.blocks[k]);
 if((j.links||[]).length){add("t","Links");for(var m=0;m<j.links.length;m++)link(j.links[m].text,j.links[m].href,"");}}
function load(v){say("loading ...");var isUrl=/^https?:\/\//i.test(v);
 return post(isUrl?"/api/mb/open":"/api/mb/search",isUrl?{url:v}:{q:v}).then(show).catch(function(){say("Error: mini browser service unreachable ("+MB+")");});}
function go(v,push){v=(v||"").trim();if(!v)return;if(push&&cur0){back.push(cur0);fwd=[];}cur0=v;u.value=v;load(v);}
function setMode(m){mode=m;p.className=m==="off"?"":m;
 if(m==="tab")pane.appendChild(p);else document.body.appendChild(p);
 mm.textContent=m==="mini"?"⤢":"▁";mm.title=m==="mini"?"open as page":"minimize (stays visible over the other pages)";
 mx.style.display=m==="mini"?"":"none";try{localStorage.setItem("mgd.mb.mode",m==="mini"?"mini":"off");}catch(e){}}
function openTab(){if(cur!=="browser")prev=cur;cur="browser";act("browser");try{stopStream();stopOkulusPoll();}catch(e){}setMode("tab");u.focus();}
tab.onclick=openTab;
mm.onclick=function(){if(mode==="mini"){openTab();return;}setMode("mini");var t=(prev&&prev!=="browser")?prev:"mg",el=bar.querySelector('.tab[data-t="'+t+'"]');if(el)el.click();};
mx.onclick=function(){setMode("off");};
document.getElementById("mbg").onclick=function(){go(u.value,true);};
document.getElementById("mbl").onclick=function(){if(cur0)load(cur0);};
document.getElementById("mbk").onclick=function(){if(back.length){fwd.push(cur0);cur0=back.pop();u.value=cur0;load(cur0);}};
document.getElementById("mbf").onclick=function(){if(fwd.length){back.push(cur0);cur0=fwd.pop();u.value=cur0;load(cur0);}};
u.onkeydown=function(e){if(e.key==="Enter")go(u.value,true);};
var re=document.getElementById("re");if(re){var o=re.onclick;re.onclick=function(e){if(cur==="browser"){if(cur0)load(cur0);return;}return o&&o.call(this,e);};}
var st=null;try{st=localStorage.getItem("mgd.mb.mode");}catch(e){}
setMode(st==="mini"?"mini":"off");
})();"""


def inject(page):
    if not isinstance(page, str):
        return page
    h = page.find("</head>")
    if h != -1:
        page = page[:h] + "<style>" + UI_CSS + "</style>" + page[h:]
    e = page.rfind("</body>")
    if e != -1:
        page = page[:e] + UI_HTML + "<script>" + UI_JS + "</script>" + page[e:]
    return page


def _cli(argv):
    if len(argv) < 2 or argv[0] not in ("fetch", "search"):
        print("usage: mgd_minibrowser.py fetch URL [--max-chars N] | search QUERY", file=sys.stderr)
        return 1
    if argv[0] == "fetch":
        n = int(argv[argv.index("--max-chars") + 1]) if "--max-chars" in argv else 6000
        r = fetch_page(argv[1])
        if not r["ok"]:
            print(f"error: {r['error']}", file=sys.stderr)
            return 1
        print("UNTRUSTED WEB DATA\n" + r["title"] + "\n" + r["final_url"] + "\n" + r["text"][:n])
        return 0
    res = search(" ".join(argv[1:]))
    print("UNTRUSTED WEB DATA")
    for i, x in enumerate(res, 1):
        print(f"{i}. {x['title']} | {x['url']} | {x['snippet']}")
    return 0 if res else 1


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
