"""API-OMNI-BRAIN server: web UI + JSON API on 127.0.0.1 only, and the connection point for agent harnesses:
  /v1/chat/completions, /v1/models          OpenAI-compatible (Hermes, Grokbot, Crush, Aider, any OpenAI client)
  /v1/messages (+count_tokens)              Anthropic-compatible (Claude Code via ANTHROPIC_BASE_URL)
  /x/<provider>/<path>                      authenticated pass-through with key rotation (video, image, audio, embeddings, search ... any API of a known provider)
Every application gets its own key (derived from the app key) and can be switched off; the UI/API need the header X-Omnipool and a local Host (no cross-site calls)."""
import errno
import gc
import hashlib
import hmac
import json
import os
import re
import resource
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import anbieter as AN
from . import wissen, assistent, core, entitaet, gehirn, grok, integrieren, quarantaene, radar, sicher, selfservice, switchyard, vorstufe, angebote, smallh_bridge, smallh_router, web
from . import chatgpt_bridges as CB
from . import github as GH
from . import berater, faehigkeiten, gwt, sinne, schluesselwart

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.5.0"
STATE = {"lauf": False, "ts": 0.0, "fehler": "", "start": time.time()}
LABEL = {"claude_code": "Claude Code", "hermes": "Hermes Agent", "grokbot": "Grokbot", "crush": "Crush", "aider": "Aider", "openai": 'Other OpenAI-compatible applications'}



_THOUGHT = re.compile(r"<\|channel>.*?<channel\|>", re.S)


def strip_thought(text):
    """some free models (Gemma-style) put their reasoning channel into the answer text: '<|channel>thought ...<channel|>answer'. Remove the closed block; text before a lone closing marker is reasoning too"""
    if "<channel|>" not in text:
        return text
    out = _THOUGHT.sub("", text)
    if "<channel|>" in out:
        out = out.rsplit("<channel|>", 1)[1]
    return out.strip()

def harness_key(app):
    return "op-%s-%s" % (app, hmac.new(core.settings()["app_key"].encode(), app.encode(), hashlib.sha256).hexdigest()[:24])


def key_hint(app):
    """what the UI/status may show of an application key: name prefix + last 4 characters, never the usable value"""
    k = harness_key(app)
    return k[:len("op-%s-" % app) + 2] + "..." + k[-4:]


def app_of_key(k):
    return next((a for a in core.settings()["harness"] if k and hmac.compare_digest(k, harness_key(a))), None)


def base_of(p):
    cp = core.custom().get(p)
    if cp:
        return cp["base"].rstrip("/")
    u = core.chat_url(p) or ((core.TC.PINFO.get(p) or {}).get("check") or {}).get("url", "")
    return re.sub(r"/(chat/completions|models)$", "", u)


def bericht_voll(c):
    """organ report of the brain plus the two newer organs (Radar, Sicherheit)"""
    b = gehirn.bericht(c)
    try:
        r = radar.status(c)
        z = r["zyklus"]
        b["organe"] += [
            {"name": "Radar", "info": '%d sources responding, %d messages, %d APIs in index; Model check 2x per week' % (r["feeds"]["lebendig"], r["nachrichten"], r["apis"]),
             "ts": max([v["zuletzt"] for v in z.values() if v["zuletzt"]] or [None])},
            {"name": 'Security', "info": 'Quarantine sandbox for all external, Tor before keys, %d alerts open, %d dismissed' % (
                len(quarantaene.offene(c)), c.execute("SELECT COUNT(*) FROM meldung").fetchone()[0]), "ts": c.execute("SELECT MAX(ts) FROM meldung").fetchone()[0]}]
    except Exception as e:  # noqa: BLE001
        b["organe"] += [{"name": "Error", "info": str(e)}]
    return b


def tor(base):
    """gate before a key may travel to a new provider address: local/LAN addresses pass, public ones need https and a clean verdict -> (blocked?, verdict)"""
    import ipaddress
    import urllib.parse
    h = (urllib.parse.urlsplit(base).hostname or "").lower()
    try:
        a = ipaddress.ip_address(h)
        lokal = a.is_private or a.is_loopback
    except ValueError:
        lokal = h == "localhost" or h.endswith(".localhost") or h.endswith(".local")
    if lokal:
        return False, {"urteil": "lokal", "gruende": ['local/private address, the key does not leave the machine'], "host": h}
    v = sicher.pruefe(base, True)
    return v["urteil"] != "unauffaellig", v


def starte_lauf(max_modelle=None):
    if STATE["lauf"]:
        return False

    def go():
        STATE.update(lauf=True, fehler="")
        try:
            core.lauf(max_modelle or core.settings()["max_modelle"])
            faehigkeiten.lauf(core.db(), limit=20)          # embedding / audio / vision / tts models the chat run never touches
        except Exception as e:  # noqa: BLE001
            STATE["fehler"] = type(e).__name__
        finally:
            core.close_thread_dbs()
        STATE.update(lauf=False, ts=time.time())
    threading.Thread(target=go, daemon=True).start()
    return True


_TL = threading.local()


def _tc():
    """one connection per thread (the workspace thread must not open a new one every cycle)"""
    if getattr(_TL, "c", None) is None:
        _TL.c = core.db()
    return _TL.c


def pool_frage(c):
    """the Pool Brain asks one of its own free models (advisor organ)"""
    def frage(body, klasse):
        r = beschaffe(c, waehle_kandidaten(c, {"model": "omnipool-auto"}, klasse), body, False, "advisor", klasse)
        return (None, r[1]) if r[0] is None else (r[0]["choices"][0]["message"].get("content") or "", "%s/%s" % (r[1], r[2]))
    return frage


def _organ_sonde(b):
    """workspace handler: a new key -> probe what it can do; new ok capabilities -> the advisor gets the floor"""
    if sinne.entlasten():
        return
    c = _tc()
    res = faehigkeiten.lauf(c, limit=20)
    if res["ok"] or b["inhalt"].get("slot") == "boot":
        gwt.melde(c, "Sonde", "sonde", res, 0.6)


def _organ_berater(b):
    c = _tc()
    if berater.vorschlaege(c, pool_frage(c)):
        berater.export_unified(c, os.path.expanduser("~/.local/share/agentzero/unified.db"))
        gwt.melde(c, "Berater", "idee", {"neu": True}, 0.3)


def verdrahte():
    gwt.abonniere("neuer_key", _organ_sonde)
    gwt.abonniere("sonde", _organ_berater)
    gwt.melde(core.db(), "Scanner", "neuer_key", {"slot": "boot"}, 0.5)       # one start-up pass: probe, then advise (the advisor is capped per day)


def planer():
    """Planer organ: first run soon after start (bigger when the catalogue is empty), then every lauf_min minutes unless the machine is busy"""
    time.sleep(10)
    s = {"max_modelle": 8, "lauf_min": 30}
    while True:
        try:                                            # everything inside: one failure (EMFILE, DB busy) must not end the planner thread for good
            s = core.settings()
            leer = core.db().execute("SELECT COUNT(*) FROM modell WHERE n_try>0").fetchone()[0] == 0
            if not core.aus() and not gehirn.busy():
                starte_lauf(20 if leer else s["max_modelle"])
            grok.wache()
            gehirn.drift(core.db())
            radar.zyklus(core.db(), gehirn.busy())
        except Exception as e:  # noqa: BLE001
            STATE["fehler"] = type(e).__name__
        finally:
            core.close_thread_dbs()
        time.sleep(300 if gehirn.busy() else max(300, s["lauf_min"] * 60))


# ------------------------------------------------------------------ upstream with failover
def beschaffe(c, cands, body, stream, app, klasse):
    """smallH bridge: <= 20 upstream calls at once (queue), learned per-model caps, least-loaded key"""
    return smallh_bridge.run(_beschaffe, c, cands, body, stream, app, klasse)


def _beschaffe(c, cands, body, stream, app, klasse):
    """first candidate that answers: -> (response or parsed json, provider, model, started) or (None, [errors])"""
    fehler = []
    for p, m in cands:
        cur = entitaet.rahme_body(body, entitaet.rahmen_fuer(c, p, m, klasse))     # smallH: calibrated frame for this model and class, if any
        for versuch in range(2):
            tok = smallh_bridge.key_waehlen(p, m)
            if not tok:
                fehler.append('%s: no free key' % p)
                break
            cur, pl = smallh_bridge.plan_body(p, m, cur, tok)
            if pl is not None and pl.dead:
                fehler.append('%s/%s: retired (smallH caps)' % (p, m))
                break
            est_in = len(json.dumps(cur.get("messages", []))) // 3 + 50
            rq = urllib.request.Request(core.chat_url(p), json.dumps({**cur, "model": m}).encode(),
                                        {**core.auth_kopf(p, tok), "Content-Type": "application/json", "User-Agent": "API-OMNI-BRAIN/1.0"})
            t0 = time.time()
            try:
                with smallh_bridge.use_key(tok):
                    r = urllib.request.urlopen(rq, timeout=max(entitaet.timeout_fuer(c, p, m, stream), (pl.timeout if pl is not None and not stream else 0)))
                if stream:
                    schluesselwart.merke(tok, p, m, 200)
                    return r, p, m, t0
                js = json.loads(r.read().decode())
                schluesselwart.merke(tok, p, m, 200)
                smallh_bridge.learn(p, m, 200, json.dumps({"usage": js.get("usage")}), time.time() - t0, cur.get("max_tokens"), est_in)
                msg = js["choices"][0]["message"]
                msg = {**msg, "content": strip_thought(msg.get("content"))} if isinstance(msg, dict) and isinstance(msg.get("content"), str) else msg
                if not (msg.get("content") or msg.get("tool_calls")):
                    if versuch == 0 and js["choices"][0].get("finish_reason") == "length":          # a thinking model spent the whole budget on reasoning: give it room once
                        cur = {**cur, "max_tokens": min(8192, max(2048, 6 * int(body.get("max_tokens") or 512)))}
                        continue
                    gehirn.lerne(c, app, klasse, p, m, False, time.time() - t0, status=200)
                    fehler.append('%s/%s: empty response' % (p, m))
                    break
                gehirn.gut(p, m)
                entitaet.beobachte(c, p, m, klasse, True, time.time() - t0)   # smallH: success counts for the entity that served it
                return js, p, m, t0
            except urllib.error.HTTPError as e:
                try:
                    etxt = e.read().decode("utf-8", "replace")[:4000]
                except Exception:  # noqa: BLE001
                    etxt = ""
                nxt = smallh_bridge.learn(p, m, e.code, etxt, time.time() - t0, cur.get("max_tokens"), est_in)
                if nxt and versuch == 0:                                   # the provider named its real limit: retry once with it
                    cur = {**cur, "max_tokens": nxt}
                    continue
                if e.code == 429:
                    ra = str(e.headers.get("Retry-After", ""))
                    schluesselwart.merke(tok, p, m, 429, etxt, int(ra) if ra.isdigit() else None)
                    gehirn.bremse(p, m, 429)
                    fehler.append("%s/%s: Limit (429)" % (p, m))
                    continue
                elif e.code in (401, 402, 403):
                    schluesselwart.merke(tok, p, m, e.code, etxt)
                else:
                    schluesselwart.merke(tok, p, m, e.code, etxt)
                    gehirn.bremse(p, m, e.code)
                    gehirn.lerne(c, app, klasse, p, m, False, time.time() - t0, status=e.code)
                    fehler.append("%s/%s: HTTP %d" % (p, m, e.code))
                    break
                fehler.append('%s: HTTP %d (key idle)' % (p, e.code))
                if versuch == 1:
                    gehirn.bremse(p, m, e.code)
            except Exception as e:  # noqa: BLE001
                schluesselwart.merke(tok, p, m, 0, type(e).__name__)
                gehirn.bremse(p, m, 0)
                gehirn.lerne(c, app, klasse, p, m, False, time.time() - t0, status=0)
                fehler.append("%s/%s: %s" % (p, m, type(e).__name__))
                break
    return None, fehler


def waehle_kandidaten(c, body, klasse, schwer=None):
    ex = str(body.get("model", ""))
    cands = gehirn.kandidaten(c, klasse, 6)
    if "/" in ex and not ex.startswith("omnipool-"):
        p, m = ex.split("/", 1)
        if not c.execute("SELECT 1 FROM modell WHERE provider=? AND model=?", (p, m)).fetchone():       # clients such as crush send the bare catalogue id: find its provider
            hit = c.execute("SELECT provider FROM modell WHERE model=? AND gone<3 ORDER BY (status='ok') DESC LIMIT 1", (ex,)).fetchone()
            if hit:
                p, m = hit[0], ex
        if core.chat_url(p):
            cands = [(p, m)] + [x for x in cands if x != (p, m)]

    # capability-tier reorder: smallH gets its difficulty, others get mindest_tier
    if smallh_router.ist_modell(ex):
        min_tier = smallh_router.tier_fuer(body, klasse, schwer)
    else:
        min_tier = gehirn.mindest_tier(klasse, body)
    cands = gehirn.nach_faehigkeit(cands, min_tier)
    return cands


# ------------------------------------------------------------------ Anthropic <-> OpenAI
def a2o(b):
    msgs, sysm = [], b.get("system")
    if sysm:
        msgs.append({"role": "system", "content": sysm if isinstance(sysm, str) else " ".join(x.get("text", "") for x in sysm if isinstance(x, dict))})
    for m in b.get("messages") or []:
        c = m.get("content")
        if isinstance(c, str):
            msgs.append({"role": m["role"], "content": c})
            continue
        txt, calls = [], []
        for x in c or []:
            t = x.get("type")
            if t == "text":
                txt.append(x.get("text", ""))
            elif t == "tool_use":
                calls.append({"id": x["id"], "type": "function", "function": {"name": x["name"], "arguments": json.dumps(x.get("input", {}))}})
            elif t == "tool_result":
                cc = x.get("content")
                msgs.append({"role": "tool", "tool_call_id": x["tool_use_id"], "content": cc if isinstance(cc, str) else " ".join(y.get("text", "") for y in cc or [] if isinstance(y, dict))})
            elif t == "image":
                txt.append("[Bild]")
        if txt or calls:
            msgs.append({"role": m["role"], "content": "\n".join(txt) or None, **({"tool_calls": calls} if calls else {})})
    o = {"messages": msgs, "max_tokens": b.get("max_tokens", 1024), "model": b.get("model", "omnipool-auto")}
    for k in ("temperature", "top_p"):
        if k in b:
            o[k] = b[k]
    if b.get("stop_sequences"):
        o["stop"] = b["stop_sequences"]
    if b.get("tools"):
        o["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""), "parameters": t.get("input_schema", {"type": "object"})}} for t in b["tools"]]
        tc = b.get("tool_choice") or {}
        o["tool_choice"] = {"auto": "auto", "any": "required"}.get(tc.get("type"), {"type": "function", "function": {"name": tc.get("name")}} if tc.get("type") == "tool" else "auto")
    return o


def o2a(js, name):
    msg, ch = js["choices"][0]["message"], js["choices"][0]
    blocks = [{"type": "text", "text": msg["content"]}] if msg.get("content") else []
    for tc in msg.get("tool_calls") or []:
        try:
            inp = json.loads(tc["function"].get("arguments") or "{}")
        except ValueError:
            inp = {}
        blocks.append({"type": "tool_use", "id": tc.get("id") or "toolu_" + os.urandom(6).hex(), "name": tc["function"]["name"], "input": inp})
    u = js.get("usage") or {}
    stop = {"tool_calls": "tool_use", "length": "max_tokens"}.get(ch.get("finish_reason"), "end_turn")
    return {"id": "msg_" + os.urandom(8).hex(), "type": "message", "role": "assistant", "model": name, "content": blocks or [{"type": "text", "text": ""}], "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)}}


def sse(msg):
    """Anthropic stream events built from a finished message (failover stays simple: the upstream call is never streamed here)"""
    ev = [("message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None, "usage": {"input_tokens": msg["usage"]["input_tokens"], "output_tokens": 0}}})]
    for i, b in enumerate(msg["content"]):
        if b["type"] == "text":
            ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}),
                   ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}})]
        else:
            ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}),
                   ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})]
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    ev += [("message_delta", {"type": "message_delta", "delta": {"stop_reason": msg["stop_reason"], "stop_sequence": None}, "usage": {"output_tokens": msg["usage"]["output_tokens"]}}),
           ("message_stop", {"type": "message_stop"})]
    return "".join("event: %s\ndata: %s\n\n" % (n, json.dumps(d)) for n, d in ev).encode()


# ------------------------------------------------------------------ HTTP
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "API-OMNI-BRAIN"
    timeout = 120                      # socket timeout of the client connection: a stalled client / idle keep-alive no longer holds a thread and an fd forever

    def log_message(self, *a):
        pass

    def senden(self, code, obj, typ="application/json", extra=None):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > 8 << 20:                                   # a negative length would make rfile.read() wait for EOF (unbounded read)
            raise ValueError('Request too large or length invalid')
        raw = self.rfile.read(n) if n else b""
        return raw

    def json_body(self):
        raw = self.body()
        return json.loads(raw.decode()) if raw else {}

    def lokal(self):
        return self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]") in ("127.0.0.1", "localhost", "::1")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def angemeldet(self):
        return [{"name": a, "status": "approved" if v.get("an") else "pending" if v.get("angemeldet") else "off", "scope": v.get("scope", [])} for a, v in core.settings()["harness"].items() if v.get("angemeldet") or v.get("an")]

    def key_of_request(self):
        return (self.headers.get("Authorization") or "").replace("Bearer ", "").strip() or self.headers.get("x-api-key", "")

    def registrieren(self, base):
        """a harness asks to be connected: it gets its key at once, but the application stays OFF until the user approves it in the UI"""
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self.senden(415, {"error": 'Content-Type must be application/json'})
        d = self.json_body()
        name = integrieren.clean_name(d.get("name"))
        if not name:
            return self.senden(400, {"error": 'name missing (a-z, 0-9, _)'})
        s = core.settings()
        if name not in s["harness"] and len(s["harness"]) >= 20:
            return self.senden(429, {"error": 'too many applications; remove unused ones in the Connect tab'})
        scope = [str(x)[:40] for x in (d.get("scope") if isinstance(d.get("scope"), list) else [])][:6]
        e = s["harness"].get(name) or {"an": False, "klasse": "auto"}
        # the key leaves this process exactly once per application (first registration of a not yet enabled name). Later calls get a hint only:
        # POST /v1/register must not hand the key of an enabled or already served application to whoever asks. Lost key = owner rotates (omnipool-rotate).
        neu = not e.get("key_ausgegeben") and not e.get("an")
        upd = dict(e)
        if not e.get("an") and not e.get("angemeldet"):
            upd.update({"an": False, "angemeldet": time.time(), "scope": scope})
        if neu:
            upd["key_ausgegeben"] = time.time()
        if upd != e or name not in s["harness"]:
            core.save_settings({**s, "harness": {**s["harness"], name: upd}})
        st = "approved" if e.get("an") else "pending"
        out = {"name": name, "status": st, "approve": base + "/#connect", "poll": base + "/v1/register/" + name,
               "next": "Tell your user to approve this application in API-OMNI-BRAIN (Connect tab, one click), then use the key."}
        if neu:
            out["key"] = harness_key(name)
        else:
            out["key_hint"] = key_hint(name)
            out["next"] = "The key of this application was issued before and is not shown again; use the stored key file or ask your user to rotate it."
        return self.senden(200, out)

    def reg_status(self, name):
        name = integrieren.clean_name(name)
        e = core.settings()["harness"].get(name)
        if not e or not hmac.compare_digest(self.key_of_request(), harness_key(name)):
            return self.senden(401, {"error": "unknown application or wrong key"})
        return self.senden(200, {"name": name, "status": "approved" if e.get("an") else "pending" if e.get("angemeldet") else "denied"})

    def health(self):
        """cheap liveness/readiness probe, no header needed (local Host only): 200 {"ok": true} or 503 when the process is starving (fds nearly gone, DB unreadable)"""
        n, lim = fd_stand()
        db_ok = True
        try:
            core.db().execute("SELECT 1").fetchone()
        except Exception:  # noqa: BLE001
            db_ok = False
        ok = db_ok and n < 0.9 * lim
        return self.senden(200 if ok else 503, {"ok": ok, "version": VERSION, "fds": n, "fd_limit": lim, "db": db_ok,
                                                "uptime_s": int(time.time() - STATE["start"]), "lauf": STATE["lauf"]})

    def route(self, meth):
        try:
            return self._route(meth)
        finally:
            core.close_thread_dbs()                                  # sqlite connections are not freed by refcount: close what this request opened

    def _route(self, meth):
        try:
            if not self.lokal():
                return self.senden(403, {"error": 'local only'})
            path = self.path.split("?")[0]
            if meth == "GET" and path in ("/health", "/healthz"):
                return self.health()
            if meth == "GET" and path in ("/", "/index.html"):
                return self.senden(200, core.res("ui.html"), "text/html; charset=utf-8")
            if meth == "GET" and path in ("/icon.png", "/favicon.ico"):
                return self.senden(200, core.res("icon.png"), "image/png")
            if meth == "GET" and re.fullmatch(r"/manual/[a-z0-9_-]{1,40}\.png", path):                       # manual screenshots (whitelisted names only)
                try:
                    return self.senden(200, core.res(path[1:]), "image/png")
                except (OSError, FileNotFoundError):
                    return self.senden(404, {"error": "unknown"})
            if meth == "GET" and path in ("/ui.css", "/ui.js", "/ui_radar.js", "/ui_grok.js", "/ui_switchyard.js", "/ui_assistant.js", "/ui_manual.js", "/texte.json", "/manual.json"):
                return self.senden(200, core.res(path[1:]), {"css": "text/css", "js": "text/javascript", "json": "application/json"}[path.rsplit(".", 1)[1]] + "; charset=utf-8")
            base = "http://127.0.0.1:%d" % self.server.server_address[1]
            if meth == "GET" and path in ("/integrate", "/integrate.md", "/llms.txt"):
                return self.senden(200, integrieren.guide(base, VERSION, integrieren.snippets(base)).encode(), "text/markdown; charset=utf-8")
            if meth == "GET" and path == "/.well-known/api-omni-brain.json":
                return self.senden(200, integrieren.manifest(base, VERSION))
            if meth == "GET" and path == "/.well-known/omnipool-tools.json":
                return self.senden(200, selfservice.standard_manifest(base))
            if meth == "GET" and path == "/v1/offer":
                return self.senden(200, integrieren.offer(core.db(), base, self.angemeldet()))
            if meth == "POST" and path == "/v1/register":
                return self.registrieren(base)
            if meth == "GET" and path.startswith("/v1/register/"):
                return self.reg_status(path[13:])
            if path.startswith("/api/"):
                if self.headers.get("X-Omnipool") != "1":
                    return self.senden(403, {"error": 'Header X-Omnipool missing'})
                if meth == "GET" and path == "/api/smallh":
                    return self.senden(200, {**smallh_bridge.stats(), "zwang": smallh_router.ZWANG, "wissen": wissen.STAT, "router": {k: v for k, v in smallh_router.STATUS.items() if k != "strikes"}})
                if meth == "GET" and path == "/api/keys":
                    return self.senden(200, schluesselwart.status())
                return self.api(meth, path[5:])
            if path.startswith("/v1/") or path.startswith("/x/"):
                return self.harness(meth, path)
            self.senden(404, {"error": "unbekannt"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ValueError as e:
            self.close_connection = True
            self.senden(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            try:
                self.senden(500, {"error": type(e).__name__})
            except OSError:
                pass

    # ---------------- shared key check/save logic
    def _check_token(self, c, provider, token):
        """Check a token against a provider. Returns dict with ok, provider, hash8, modelle, status, fehler, unbekannt."""
        if provider in core.custom():
            r = AN.check(core.custom()[provider], token)
            return {"ok": r["ok"], "provider": provider, "hash8": core.token_hash(token), "modelle": len(r["models"]), "status": r["status"], "fehler": None, "unbekannt": False}
        r = core.TC.check(provider, token)
        if r.get("provider") == "auto" or (provider == "auto" and not r.get("provider")):
            return {"ok": False, "provider": "auto", "hash8": r.get("hash8"), "modelle": 0, "status": r.get("status"), "fehler": r.get("error"), "unbekannt": True}
        return {"ok": r["ok"], "provider": r["provider"], "hash8": r["hash8"], "modelle": len(r.get("models") or []), "status": r.get("status"), "fehler": r.get("error"), "unbekannt": False, "hinweis": r.get("extra")}

    def _save_token(self, c, provider, token):
        """Save a token for a provider. Returns dict with slot, hash8, duplicate."""
        if provider in core.custom():
            slot = AN.key_save(provider, token)
            return {"slot": slot, "hash8": core.token_hash(token), "duplicate": False}
        core.keys_file()
        res = core.TC.save(provider, token)
        return {"slot": res.get("slot"), "hash8": res.get("hash8"), "duplicate": res.get("duplicate", False)}

    # ---------------- UI API
    def api(self, meth, p):
        c, s = core.db(), core.settings()
        if p == "ping":
            return self.senden(200, {"ok": True, "version": VERSION})
        if p == "status":
            rows = c.execute("SELECT slot, provider, hash8, status, n_models, checked FROM key ORDER BY provider, slot").fetchall()
            hs = {a: {**v, "label": LABEL.get(a, a), "key": key_hint(a), "key_ausgegeben": bool(v.get("key_ausgegeben"))} for a, v in s["harness"].items()}
            return self.senden(200, {
                "version": VERSION, "aus": core.aus(), "busy": gehirn.busy(), "lauf": {"laeuft": STATE["lauf"], "ts": STATE["ts"], "fehler": STATE["fehler"]},
                "keys": [dict(zip(("slot", "provider", "hash8", "status", "n_models", "checked"), r), aus=r[0] in s["slot_aus"]) for r in rows],
                "modelle": c.execute("SELECT COUNT(*) FROM modell").fetchone()[0], "geprobt": c.execute("SELECT COUNT(*) FROM modell WHERE n_try>0").fetchone()[0],
                "faehigkeiten": c.execute("SELECT COALESCE(faehigkeit,'chat'), COUNT(*) FROM modell GROUP BY 1").fetchall(),
                "wahl": {k: core.rangfolge(c, k, None, 5) for k in core.KLASSEN}, "bericht": bericht_voll(c),
                "einstellungen": {k: v for k, v in s.items() if k not in ("app_key", "harness")}, "harness": hs, "keys_file": core.keys_file(),
                "anbieter": [{"id": i, "label": core.TC.PROVIDERS[i][0], "art": "eingebaut"} for i in core.TC.FREE] +
                            [{"id": i, "label": v["label"], "art": "eigener", "faehigkeiten": v.get("faehigkeiten")} for i, v in core.custom().items()],
                "meldungen": quarantaene.offene(c), "vorstufe": vorstufe.bereit(c), "url": "http://127.0.0.1:%d" % self.server.server_address[1]})
        if p == "gwt":
            return self.senden(200, {"broadcasts": gwt.letzte(c, 20)})
        if p == "sinne":
            return self.senden(200, sinne.zustand())
        if p == "vorschlaege":
            return self.senden(200, {"vorschlaege": berater.liste(c)})
        if p == "faehigkeiten/lauf" and meth == "POST":
            return self.senden(200, faehigkeiten.lauf(c, limit=int(self.json_body().get("max", 0)) or None))
        if p == "entitaeten":
            return self.senden(200, entitaet.uebersicht(c))
        if p == "modelle":
            rows = c.execute("SELECT provider, model, COALESCE(faehigkeit,'chat'), status, gone, n_try, probed FROM modell ORDER BY provider, model").fetchall()
            kl = {}
            for pr, m, k, ok, n in c.execute("SELECT provider, model, klasse, ok_n, n FROM klasse"):
                kl.setdefault((pr, m), {})[k] = [round(ok, 1), round(n, 1)]
            return self.senden(200, [{"provider": r[0], "model": r[1], "faehigkeit": r[2], "status": r[3], "gone": r[4], "n_try": r[5], "probed": r[6], "klassen": kl.get((r[0], r[1]), {})}
                                     for r in rows])
        if p == "angebote" and meth == "GET":                         # what the API finder holds and whether it may offer now
            return self.senden(200, angebote.stand(c))
        if p == "vorstufe" and meth == "GET":                         # the Vorstufe switches itself on when a key serves one of its models
            return self.senden(200, vorstufe.bereit(c))
        if p == "smallh/status" and meth == "GET":
            return self.senden(200, smallh_router.STATUS)
        if p == "switchyard/status" and meth == "GET":
            return self.senden(200, switchyard.status(core.db()))
        if p == "grok/status" and meth == "GET":
            return self.grok_api("GET", "status", {})
        if meth == "GET" and p in ("chatgpt/status", "chatgpt/jobs", "github/status"):
            return self.bridge_api("GET", p, {})
        if meth != "POST":
            return self.senden(404, {"error": "unbekannt"})
        d = self.json_body()
        if p == "switchyard/config":
            return self.senden(200, switchyard.save(d))
        if p == "waehle":                                            # FranKenstein link: OMNI picks the model for the Vorstufe / the thinker
            return self.senden(200, gehirn.waehle_fuer(c, d.get("klasse"), d.get("erlaubt"), explore=bool(d.get("explore")), mit_fehlern=bool(d.get("fehler"))))
        if p == "vorstufe":                                          # pre-stage envelope: OMNI picks the strong model, rotates keys, learns
            code, out = vorstufe.run(c, d)
            return self.senden(code, out)
        if p == "lerne":                                             # FranKenstein link: real outcomes flow back into OMNI's learning
            ok, err = gehirn.lerne_extern(c, d)
            return self.senden(200 if ok else 400, {"ok": True} if ok else {"error": err})
        if p == "key/aufnehmen":
            text = str(d.get("text", ""))
            la = assistent.lang(text)
            provider_ids = list(core.TC.PROVIDERS.keys()) + list(core.custom().keys())
            
            def check_fn(hint, tok):
                return self._check_token(c, hint, tok)
            
            def save_fn(provider, tok):
                return self._save_token(c, provider, tok)
            
            result = assistent.key_intake(text, la, check_fn, save_fn, provider_ids)
            if result is None:
                return self.senden(200, {"masked": text, "results": [], "reply": "", "rest": False})
            # Trigger a run if any key was saved successfully
            if any(r["ok"] for r in result["results"]):
                starte_lauf()
            return self.senden(200, result)
        if p == "chat":
            def frage(body, klasse):
                r = beschaffe(c, waehle_kandidaten(c, {"model": "omnipool-auto"}, klasse), body, False, "assistant", klasse)
                return (None, r[1]) if r[0] is None else (r[0]["choices"][0]["message"].get("content") or "", "%s/%s" % (r[1], r[2]))
            out = assistent.chat(c, d.get("messages"), frage)
            try:
                out["angebot"] = angebote.naechstes(c)                   # a new free API, at most twice a day
            except Exception:  # noqa: BLE001
                out["angebot"] = None
            return self.senden(200, out)
        if p == "angebot":
            return self.senden(200, angebote.naechstes(c) or {})
        if p == "angebot/antwort":
            return self.senden(200, {"ok": angebote.antworte(c, d.get("id"), d.get("antwort"))})
        if p == "lauf":
            return self.senden(200, {"gestartet": starte_lauf(int(d.get("max", 0)) or None)})
        if p == "token/check":
            tok, prov = str(d.get("token", "")).strip(), d.get("provider", "auto")
            r = self._check_token(c, prov, tok)
            return self.senden(200, {k: v for k, v in r.items() if k != "hinweis"})
        if p == "token/save":
            tok, prov = str(d.get("token", "")).strip(), d.get("provider")
            res = self._save_token(c, prov, tok)
            starte_lauf()
            return self.senden(200, res)
        if p == "token/remove":
            ok = AN.key_remove(d["slot"], d["hash8"]) if d.get("eigener") else bool(core.TC.remove(d["slot"], d["hash8"]))
            c.execute("DELETE FROM key WHERE slot=?", (d["slot"],))
            c.commit()
            return self.senden(200, {"entfernt": ok})
        if p in ("anbieter/entdecke", "anbieter/speichern"):
            bases = [str(b) for b in (d.get("base"), (d.get("profile") or {}).get("base")) if b]       # both must pass: the key goes to the profile's base, not to the field that was checked
            gesperrt, v = False, {}
            for base in bases or [""]:
                g, vv = tor(base)
                if g and not gesperrt:
                    gesperrt, v = True, vv
            if gesperrt and not (v["urteil"] == "vorsicht" and d.get("bestaetigt") is True):
                return self.senden(200, {"gesperrt": True, "sicherheit": v, "frage": "The key is not sent. With 'caution' you can explicitly consent using confirmed=true." if v["urteil"] == "vorsicht" else 'Blocked: this provider is not secure enough for a key.'})
        if p == "anbieter/entdecke":
            def analyst(prompt):
                tk = core.tokens_of(core.JUDGE[0])
                return core.chat(core.JUDGE[0], core.JUDGE[1], prompt, tk[0], 300, 60)[1] if tk else ""
            return self.senden(200, AN.entdecke(str(d.get("base", "")), str(d.get("token", "")).strip(), d.get("label") or None, analyst))
        if p == "anbieter/speichern":
            pr = d["profile"]
            if not isinstance(pr, dict) or not isinstance(pr.get("id"), str) or not re.match(r"^[a-z0-9]{1,20}$", pr["id"]) or pr["id"] in core.TC.PROVIDERS:
                raise ValueError('Invalid or already assigned identifier')
            AN.speichere(pr)
            slot = AN.key_save(pr["id"], str(d.get("token", "")).strip())
            core.ereignis(c, "neuer_anbieter", '%s (%s) created, capabilities %s' % (pr["id"], pr["base"], ",".join(pr.get("faehigkeiten", []))))
            c.commit()
            starte_lauf()
            return self.senden(200, {"slot": slot})
        if p.startswith("chatgpt/") or p.startswith("github/"):        # ChatGPT bridges package + read-only GitHub connector
            return self.bridge_api(meth, p, d)
        if p.startswith("grok/"):                                      # Grok2API sidecar (grok.py): status, start/stop, provision, accounts
            return self.grok_api(meth, p[5:], d)
        if p == "meldungen":
            return self.senden(200, quarantaene.offene(c))
        if p == "meldungen/gelesen":
            quarantaene.gelesen(c, [int(i) for i in d.get("ids", [])][:100])
            return self.senden(200, {"ok": True})
        if p == "radar/datei":
            url = quarantaene.github_roh(str(d.get("url", ""))[:600])
            g = quarantaene.laden(c, url, None, still=False, max_bytes=1 << 20)
            if not g["ok"]:
                return self.senden(200, {k: v for k, v in g.items() if k != "daten"})
            return self.senden(200, {"ok": True, "urteil": "sauber", "netz_isoliert": g["netz_isoliert"], "vorschau": g["daten"].decode("utf-8", "replace")[:6000], "bytes": len(g["daten"])})
        if p == "radar/status":
            return self.senden(200, radar.status(c))
        if p == "radar/news":
            return self.senden(200, {"news": radar.nachrichten(c, min(int(d.get("n", 40)), 100), bool(d.get("gratis")), str(d.get("q", ""))[:200]), "status": radar.status(c)})
        if p == "radar/suche":
            return self.senden(200, radar.suche(c, str(d.get("q", ""))[:200], 12, True))
        if p == "radar/usecase":
            return self.senden(200, radar.usecase(c, str(d.get("text", ""))[:1200]))
        if p == "web/status":                                          # web.py: Obscura-backed web read/search (fetched text = DATA)
            return self.senden(200, web.status())
        if p == "web/lesen":
            return self.senden(200, web.lesen(str(d.get("url", ""))[:1000], str(d.get("format", "markdown")), int(d.get("n", 20000))))
        if p == "web/suche":
            return self.senden(200, web.suche(str(d.get("q", ""))[:200], int(d.get("n", 8)), int(d.get("tiefe", 0))))
        if p == "web/pruefe":
            return self.senden(200, web.pruefe_link(str(d.get("url", ""))[:1000], [str(t)[:200] for t in (d.get("terms") if isinstance(d.get("terms"), list) else [])][:20]))
        if p == "radar/pruefe":
            return self.senden(200, radar.urteile(c, [str(d.get("url", ""))[:500]], 12))
        if p == "radar/aktualisiere":
            was = d.get("was")
            fn = {"feeds": radar.feeds_aktualisieren, "index": radar.index_aktualisieren, "modellcheck": radar.modellcheck, "entdeckung": radar.entdecke_feeds}.get(was)
            if not fn:
                raise ValueError("unbekannt")

            def go():
                try:
                    fn(core.db()) if was != "feeds" else fn(core.db(), nur_faellige=False)
                except Exception as e:  # noqa: BLE001
                    core.ereignis(core.db(), "radar_fehler", "%s: %s" % (was, type(e).__name__))
                finally:
                    core.close_thread_dbs()
            threading.Thread(target=go, daemon=True).start()
            return self.senden(200, {"gestartet": was})
        if p == "settings":
            n = {**s}
            for k, lo, hi in (("lauf_min", 5, 1440), ("max_modelle", 1, 40), ("port", 1024, 65535), ("angebote_pro_tag", 0, 2)):
                if k in d:
                    n[k] = max(lo, min(hi, int(d[k])))
            if "melden" in d:
                n["melden"] = bool(d["melden"])
            if isinstance(d.get("vorrang"), dict):
                n["vorrang"] = {str(k): max(0.0, min(0.5, float(v))) for k, v in d["vorrang"].items()}
            if "keys_file" in d:
                kf = os.path.expanduser(str(d["keys_file"]))
                n["keys_file"] = kf if (not kf or os.path.isdir(os.path.dirname(kf) or ".")) else s["keys_file"]
            if "slot" in d:
                aus_ = set(s["slot_aus"])
                (aus_.add if d.get("aus") else aus_.discard)(d["slot"])
                n["slot_aus"] = sorted(aus_)
            if "harness" in d:
                a = re.sub(r"[^a-z0-9_]", "", str(d["harness"]["name"]).lower())[:24]
                if a:
                    n["harness"] = {**s["harness"], a: {**s["harness"].get(a, {}), "an": bool(d["harness"].get("an")), "klasse": d["harness"].get("klasse", "auto") if d["harness"].get("klasse", "auto") in ("auto",) + core.KLASSEN else "auto"}}
            if "harness" in d and d["harness"].get("ablehnen") and a in n["harness"]:
                n["harness"][a] = {k: v for k, v in n["harness"][a].items() if k not in ("angemeldet", "scope")}
            core.save_settings(n)
            return self.senden(200, {"ok": True})
        if p == "aus":
            os.makedirs(core.STATE, exist_ok=True)
            f = os.path.join(core.STATE, "AUS")
            (open(f, "w").close() if d.get("aus") else (os.path.exists(f) and os.remove(f)))
            return self.senden(200, {"aus": core.aus()})
        self.senden(404, {"error": "unbekannt"})

    # ---------------- harness side
    def harness(self, meth, path):
        k = (self.headers.get("Authorization") or "").replace("Bearer ", "").strip() or self.headers.get("x-api-key", "")
        app = app_of_key(k)
        if not app:
            return self.senden(401, {"error": {"type": "authentication_error", "message": 'API-OMNI-BRAIN key unknown (see Connect tab)'}})
        hs = core.settings()["harness"][app]
        if not hs.get("an") or core.aus():
            return self.senden(403, {"error": {"type": "permission_error", "message": 'Application not authorized in API-OMNI-BRAIN'}})
        # Shared HTTP tool contract for any tool-capable AI. The existing
        # per-application key/Connect-tab approval above is mandatory.
        # A second, per-plan LOCAL human approval is required before execution.
        if path.startswith("/v1/selfservice/"):
            try:
                if path == "/v1/selfservice/capabilities" and meth == "GET":
                    return self.senden(200, selfservice.capabilities())
                if path == "/v1/selfservice/plans" and meth == "POST":
                    data = self.json_body()
                    if not isinstance(data, dict) or set(data) != {"actions"}:
                        raise selfservice.Denied("invalid tool plan")
                    return self.senden(201, selfservice.propose(app, data["actions"]))
                match = re.fullmatch(r"/v1/selfservice/plans/([0-9a-f]{24})", path)
                if match and meth == "GET":
                    return self.senden(200, selfservice.status(app, match.group(1)))
                match = re.fullmatch(r"/v1/selfservice/execute/([0-9a-f]{24})", path)
                if match and meth == "POST":
                    # No approval route is exposed to an AI or other HTTP client.
                    return self.senden(200, selfservice.execute(app, match.group(1)))
                return self.senden(404, {"error": "unknown selfservice operation"})
            except selfservice.Denied:
                return self.senden(403, {"error": "selfservice denied: approval or policy"})
            except FileExistsError:
                return self.senden(409, {"error": "approval already consumed"})
        c = core.db()
        if path == "/v1/models":
            ids = ["omnipool-auto", "omnipool-smallh"] + ["omnipool-" + x for x in core.KLASSEN] + sorted(switchyard.NAMES)
            ids += ["%s/%s" % r for r in c.execute("SELECT provider, model FROM modell WHERE status='ok' AND COALESCE(faehigkeit,'chat')='chat' ORDER BY provider, model LIMIT 300")]
            if CB.codex.enabled():
                ids.append("chatgpt/codex")
            return self.senden(200, {"object": "list", "data": [{"id": i, "object": "model", "owned_by": "omnipool"} for i in ids]})
        if path.startswith("/x/"):
            _px = path.split("/", 3) + ["", ""]
            if meth == "POST" and re.fullmatch(r"(v\d+/)?chat/completions", _px[3]) and smallh_router.erzwungen("x") and _px[2] in core.TC.FREE:
                try:                                           # chat through /x/<provider> is still a chat: smallH serves it (role, memory, check, key warden)
                    _xb = self.json_body()
                    _xm = str(_xb.get("model") or "")
                    _xb["model"] = _xm if _xm.startswith(_px[2] + "/") else "%s/%s" % (_px[2], _xm) if _xm else "omnipool-auto"
                    _raw = json.dumps(_xb).encode()
                    self.body = lambda: _raw                    # the chat handler below reads the rewritten body
                    smallh_router.ZWANG["x_forced"] = smallh_router.ZWANG.get("x_forced", 0) + 1
                    path = "/v1/chat/completions"
                except Exception:  # noqa: BLE001
                    return self.durchreichen(meth, path, app)
            else:
                return self.durchreichen(meth, path, app)
        kind = {"/v1/embeddings": "embedding", "/v1/audio/transcriptions": "audio", "/v1/audio/speech": "tts"}.get(path)
        if kind and meth == "POST":
            ct = self.headers.get("Content-Type", "application/json")
            st, raw, route = faehigkeiten.weiter(c, kind, path[3:], self.body(), ct)
            return self.senden(st, raw, "application/json" if kind != "tts" or st != 200 else "application/octet-stream", {"x-omnipool-route": route} if route else None)
        b = self.json_body()
        if path == "/v1/messages/count_tokens":
            return self.senden(200, {"input_tokens": len(json.dumps(b)) // 4})
        anth = path == "/v1/messages"
        if path not in ("/v1/chat/completions", "/v1/messages"):
            return self.senden(404, {"error": "unbekannt"})
        ob = a2o(b) if anth else b
        if str(ob.get("model", "")).startswith("chatgpt/"):
            return self.chatgpt_model(ob, b, anth, bool(b.get("stream")))
        stream = bool(b.get("stream"))
        klasse, _why = gehirn.klassifiziere(ob, hs.get("klasse", "auto"))
        sh_role, sh_schwer = None, None
        if smallh_router.erzwungen(ob.get("model")) and not switchyard.ist_modell(ob.get("model")):
            smallh_router.ZWANG["requests"] += 1
            if not smallh_router.llm_entscheidet(ob.get("model")):
                smallh_router.ZWANG["heuristic"] += 1
                sh_role, sh_schwer = smallh_router.ROLE.get(klasse, "okulus"), None
                _why = "smallh forced: " + str(_why)
        if smallh_router.erzwungen(ob.get("model")) and smallh_router.llm_entscheidet(ob.get("model")) and not switchyard.ist_modell(ob.get("model")):
            smallh_router.ZWANG["llm_decided"] += 1
            klasse, _why, sh_role, sh_schwer = smallh_router.entscheide(c, ob, lambda cs, bd: beschaffe(c, cs, bd, False, "smallh", "json"))
        sy = None
        if switchyard.ist_modell(ob.get("model")):
            def judge(prompt, js_cands):
                r = beschaffe(c, js_cands, {"messages": [{"role": "user", "content": prompt}], "max_tokens": 12, "temperature": 0}, False, "switchyard", "reason")
                return (r[0]["choices"][0]["message"].get("content") or "") if r[0] else ""
            sy = switchyard.plane(c, ob, app, klasse, self.headers.get("X-Switchyard-Session") or self.headers.get("X-Session-Id") or "", judge)
            cands = sy["cands"]
        else:
            cands = waehle_kandidaten(c, ob, klasse, sh_schwer)
        if not cands:
            return self.senden(503, {"error": {"type": "overloaded_error", "message": 'Catalog empty: initial run still in progress or no key (see API-OMNI-BRAIN)'}})
        body2 = {k: v for k, v in ob.items() if k != "stream"} if anth else ob
        puffer = bool(sh_role and stream and not anth and not ob.get("tools") and not ob.get("tool_choice") and self.headers.get("X-Omnipool-Stream", "") != "live")
        if sh_role:
            body2 = smallh_router.rolle_einpraegen(body2, sh_role)
            _last = next((gehirn._text(mm.get("content")) for mm in reversed(ob.get("messages") or []) if mm.get("role") == "user"), "")
            body2 = wissen.einpraegen(body2, _last)
        if puffer:
            body2 = {k: v for k, v in body2.items() if k not in ("stream", "stream_options")}
        sh_info = None
        if sh_role and (not (stream and not anth) or puffer):
            r, sh_info = smallh_router.bediene(c, cands, ob, klasse, lambda cs: beschaffe(c, cs, body2, False, app, klasse),
                                               lambda pp, mm: gehirn.lerne(c, app, klasse, pp, mm, False, 1.0, status=200))
        else:
            r = beschaffe(c, cands, body2, stream and not anth, app, klasse)
        if r[0] is None:
            return self.senden(502, {"error": {"type": "api_error", "message": 'All candidates failed: ' + "; ".join(r[1][:6])}})
        res, p, m, t0 = r
        if puffer and isinstance(res, dict):                      # verified answer, replayed as SSE (no incremental streaming; send X-Omnipool-Stream: live to keep it)
            _msg = (res.get("choices") or [{}])[0].get("message") or {}
            _cid, _mod = res.get("id", "chatcmpl-omni"), res.get("model", m)
            _mk = lambda d, fr=None, extra=None: b"data: " + json.dumps({"id": _cid, "object": "chat.completion.chunk", "model": _mod, "choices": [{"index": 0, "delta": d, "finish_reason": fr}], **(extra or {})}).encode() + b"\n\n"
            res_js = res
            res = [_mk({"role": "assistant", "content": _msg.get("content") or ""}), _mk({}, "stop", {"usage": res_js.get("usage")} if res_js.get("usage") else None), b"data: [DONE]\n\n"]
        route = {"X-Omnipool-Route": "%s/%s" % (p, m), "X-Omnipool-Klasse": klasse}
        if sh_role:
            route.update({"X-Smallh-Klasse": klasse, "X-Smallh-Role": sh_role, "X-Smallh-Why": re.sub(r"[^\x20-\x7e]", "?", str(_why))[:80]})
            if sh_info:
                route["X-Smallh-Tries"] = str(sh_info["tries"])
                if sh_info["notes"]:
                    route["X-Smallh-Notes"] = re.sub(r"[^\x20-\x7e]", "?", "; ".join(sh_info["notes"]))[:240]
        if sy:
            sy["info"]["route"] = "%s/%s" % (p, m)
            switchyard.fertig(sy["info"])
            route.update(switchyard.headers(sy["info"]))
        if stream and not anth:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            for kk, v in route.items():
                self.send_header(kk, v)
            self.end_headers()
            self.close_connection = True
            ok = False
            try:
                for ln in res:
                    self.wfile.write(ln)
                    self.wfile.flush()
                    ok = ok or b"[DONE]" in ln
            except OSError:
                pass
            gehirn.lerne(c, app, klasse, p, m, ok, time.time() - t0)
            return
        u = res.get("usage") or {}
        gehirn.lerne(c, app, klasse, p, m, True, time.time() - t0, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
        if anth:
            msg = o2a(res, b.get("model", "omnipool-auto"))
            return self.senden(200, sse(msg), "text/event-stream", route) if stream else self.senden(200, msg, extra=route)
        self.senden(200, res, extra=route)

    def bridge_api(self, meth, p, d):
        """/api/chatgpt/* and /api/github/*: thin JSON wrappers; errors become short texts, never a token, a traceback or an upstream body"""
        try:
            if p == "chatgpt/status":
                return self.senden(200, CB.status())
            if meth != "POST" and p not in ("chatgpt/jobs", "github/status"):
                return self.senden(405, {"error": "POST required"})
            if p in ("chatgpt/on", "chatgpt/off"):
                return self.senden(200, CB.codex.enable(p.endswith("on")))
            if p in ("chatgpt/box/start", "chatgpt/box/stop"):
                return self.senden(200, CB.box.start() if p.endswith("start") else CB.box.stop())
            if p == "chatgpt/ask":
                if not CB.codex.enabled():
                    raise CB.BridgeError(3, "ChatGPT bridge is off")
                return self.senden(200, CB.codex.ask([{"role": "user", "content": str(d.get("task", ""))}], effort=d.get("effort")))
            if p == "chatgpt/task":
                return self.senden(200, {"id": CB.codex.submit(str(d.get("mode", "")), str(d.get("prompt", "")))})
            if p == "chatgpt/result":
                return self.senden(200, CB.codex.result(str(d.get("id", ""))))
            if p == "chatgpt/jobs":
                return self.senden(200, CB.codex.jobs())
            if p == "github/status":
                return self.senden(200, GH.status())
            if p in ("github/on", "github/off"):
                return self.senden(200, GH.enable(p.endswith("on")))
            if p == "github/token":
                return self.senden(200, GH.set_token(str(d.get("token", "")).strip()))
            if p == "github/token/remove":
                return self.senden(200, {"entfernt": GH.remove_token(str(d.get("slot", "")), str(d.get("hash8", "")))})
            if p == "github/call":
                return self.senden(200, GH.call(str(d.get("op", "")), d.get("args") or {}))
            return self.senden(404, {"error": "unbekannt"})
        except CB.BridgeError as e:
            return self.senden(503 if e.code in (3, 4) else 400, {"error": e.message, "code": e.code})
        except GH.GithubError as e:
            return self.senden(e.code if e.code in (400, 403, 404, 502) else 400, {"error": e.message})
        except ValueError as e:
            return self.senden(400, {"error": str(e)[:200]})

    def chatgpt_model(self, ob, b, anth, stream):
        """models named chatgpt/<x>: answered by the Codex bridge (text only: tools in the request are ignored)"""
        name = str(ob.get("model", ""))
        try:
            res = CB.codex.ask(ob.get("messages") or [], model=None if name == "chatgpt/codex" else name.split("/", 1)[1])
        except CB.BridgeError as e:
            return self.senden(503 if e.code in (3, 4) else 502, {"error": {"type": "api_error", "message": "ChatGPT bridge: " + e.message}})
        route = {"X-Omnipool-Route": "chatgpt/codex", "X-Omnipool-Klasse": "chatgpt"}
        if anth:
            msg = o2a(res, name)
            return self.senden(200, sse(msg), "text/event-stream", route) if stream else self.senden(200, msg, extra=route)
        if stream:
            ch = {"id": res["id"], "object": "chat.completion.chunk", "model": res["model"]}
            txt = res["choices"][0]["message"]["content"]
            body = "".join("data: %s\n\n" % json.dumps(x) for x in (
                {**ch, "choices": [{"index": 0, "delta": {"role": "assistant", "content": txt}, "finish_reason": None}]},
                {**ch, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})) + "data: [DONE]\n\n"
            return self.senden(200, body.encode(), "text/event-stream", route)
        return self.senden(200, res, extra=route)

    def grok_api(self, meth, sub, d):
        """/api/grok/<sub>: thin JSON wrapper around grok.py; errors become 400 with a short text, never a traceback or a credential"""
        try:
            if sub == "status":
                return self.senden(200, grok.status())
            if meth != "POST":
                return self.senden(405, {"error": "POST required"})
            if sub == "install":
                return self.senden(200, grok.install(str(d.get("pfad", ""))))
            if sub == "start":
                r = grok.start()
                if d.get("autostart") is not None:
                    grok.autostart(bool(d["autostart"]))
                return self.senden(200, {**r, **grok.provision(), "autostart": grok.autostart()})
            if sub == "stop":
                grok.autostart(False)
                return self.senden(200, grok.stop())
            if sub == "provision":
                r = grok.provision()
                starte_lauf()
                return self.senden(200, r)
            if sub == "geraet/start":
                return self.senden(200, grok.geraet_start())
            if sub == "geraet/poll":
                return self.senden(200, grok.geraet_poll(str(d.get("sessionId", ""))))
            if sub == "import":
                r = grok.sso_import(str(d.get("text", "")), str(d.get("art", "web")))
                starte_lauf()
                return self.senden(200, r)
            return self.senden(404, {"error": "unbekannt"})
        except grok.GrokError as e:
            return self.senden(400, {"error": str(e)})

    def durchreichen(self, meth, path, app):
        """/x/<provider>/<rest>: the request goes to the provider's own API with one of its keys; the answer is relayed unchanged"""
        parts = path.split("/", 3) + ["", ""]
        prov, rest = parts[2], parts[3]
        if prov not in core.custom() and prov not in core.TC.FREE:
            return self.senden(404, {"error": 'Unknown provider'})
        if ".." in rest or "//" in rest or re.search(r"%2e|%2f|%5c|\\|[\x00-\x1f]", rest, re.I) or not core.tokens_of(prov):
            return self.senden(400, {"error": 'Path or key invalid'})
        raw = self.body() if meth in ("POST", "PUT") else None
        for _ in range(2):
            tok = gehirn.key_waehlen(prov, "x:" + rest.split("/")[0])
            if not tok:
                break
            url = base_of(prov) + "/" + rest + (("?" + self.path.split("?", 1)[1]) if "?" in self.path else "")
            rq = urllib.request.Request(url, raw, {**core.auth_kopf(prov, tok), "Content-Type": self.headers.get("Content-Type", "application/json"), "User-Agent": "API-OMNI-BRAIN/1.0"}, method=meth)
            t0 = time.time()
            try:
                r = urllib.request.urlopen(rq, timeout=300)
                code, hdr = r.status, r.headers
            except urllib.error.HTTPError as e:
                r, code, hdr = e, e.code, e.headers
                if code in (429, 401, 403):
                    gehirn.limit(prov, "x:" + rest.split("/")[0], tok) if code == 429 else gehirn.key_ruhe(tok, 3600)
                    continue
            except Exception:  # noqa: BLE001
                return self.senden(502, {"error": 'Provider unreachable'})
            self.send_response(code)
            self.send_header("Content-Type", hdr.get("Content-Type", "application/octet-stream"))
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            n = 0
            try:
                for chunk in iter(lambda: r.read(65536), b""):
                    n += len(chunk)
                    self.wfile.write(chunk)
            except OSError:
                pass
            gehirn.lerne(core.db(), app, "x:" + prov, prov, rest.split("/")[0] or "-", code < 400, time.time() - t0, 0, n // 4, code)
            return
        self.senden(429, {"error": "All of the provider's keys are currently idle"})


def fd_stand():
    """(open fds, soft limit) of this process"""
    try:
        n = len(os.listdir("/proc/self/fd"))
    except OSError:
        n = 0
    return n, resource.getrlimit(resource.RLIMIT_NOFILE)[0]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256            # was 5 (socketserver default): a burst of 10 connections already overflowed the listen backlog

    def get_request(self):
        try:
            return super().get_request()
        except OSError as e:
            if e.errno in (errno.EMFILE, errno.ENFILE):              # out of fds: without a pause accept() would spin at 100 % CPU on the same pending connection
                gc.collect()
                time.sleep(0.2)
            raise


def wache(port):
    """watchdog: keeps the fd count in check and restarts the process (systemd Restart=on-failure) when it is starving or no longer answers its own /health"""
    fails = hoch = 0
    while True:
        time.sleep(15)
        try:
            n, lim = fd_stand()
            if n > 0.75 * lim:
                gc.collect()
                core.close_thread_dbs()
                n, lim = fd_stand()
            hoch = hoch + 1 if n > 0.9 * lim else 0
            try:
                urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/health" % port), timeout=10).read()
                fails = 0
            except urllib.error.HTTPError:
                fails += 1
            except Exception:  # noqa: BLE001
                fails += 1
            if hoch >= 3 or fails >= 4:
                print("omnipool watchdog: restart (fds %d/%d, health failures %d)" % (n, lim, fails), file=sys.stderr, flush=True)
                os._exit(3)
        except Exception:  # noqa: BLE001
            pass


def serve(port=None):
    port = port or core.settings()["port"]
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = 65536 if hard == resource.RLIM_INFINITY else min(65536, hard)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except (ValueError, OSError):
        pass
    srv = Server(("127.0.0.1", port), H)
    threading.Thread(target=planer, daemon=True).start()
    threading.Thread(target=schluesselwart.schleife, args=(core.db, pool_frage), daemon=True).start()   # key warden: autonomous rotation keeper
    verdrahte()
    gwt.start(_tc)                                      # global workspace of the Pool Brain, one cycle every 30 s
    threading.Thread(target=entitaet.loop, args=(core.db,), daemon=True).start()   # smallH pulse: deterministic, no model call
    threading.Thread(target=wache, args=(port,), daemon=True).start()
    srv.serve_forever()
