"""Capability organ: probe and route the non-chat models (embedding, audio, vision, tts) that the pool knows but never used."""
import base64
import io
import json
import re
import struct
import time
import urllib.error
import urllib.request
import wave
import zlib

KINDS = ("embedding", "audio", "vision", "tts")
_COOL = {}                                     # (provider, model) -> epoch until which a failing route is skipped


def http(method, url, headers, body, timeout):
    """default transport -> (status, body bytes); never raises"""
    rq = urllib.request.Request(url, body, {"User-Agent": "API-OMNI-BRAIN/1.0", **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:2000]
    except Exception:  # noqa: BLE001
        return 0, b""


def _wav():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 8000)                       # 0.5 s of silence
    return buf.getvalue()


def _png():
    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + b"\xff\0\0" * 8 for _ in range(8))     # 8x8 red square
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _multipart(fields, fname, data):
    b = "----pool" + str(int(time.time() * 1000))
    out = b"".join(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode() for k, v in fields.items())
    out += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\nContent-Type: audio/wav\r\n\r\n' % (b, fname)).encode() + data + ("\r\n--%s--\r\n" % b).encode()
    return out, "multipart/form-data; boundary=" + b


def _scrub(text, key):
    return text.replace(key, "[key]") if key else text


def probe(base_url, key, model, faehigkeit, http=http):
    """one tiny request per kind -> (ok, detail); the key never appears in detail"""
    base = base_url.rstrip("/")
    auth = {"Authorization": "Bearer " + key}
    js = {**auth, "Content-Type": "application/json"}
    if faehigkeit not in KINDS:
        return False, "unsupported"
    try:
        if faehigkeit == "embedding":
            body = {"model": model, "input": ["ping"]}
            if "nvidia" in base:
                body["input_type"] = "query"
            st, raw = http("POST", base + "/embeddings", js, json.dumps(body).encode(), 30)
            if st != 200:
                return False, "http %s" % st
            v = json.loads(raw)["data"][0]["embedding"]
            return (True, "dims %d" % len(v)) if isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v) else (False, "empty embedding")
        if faehigkeit == "audio":
            body, ct = _multipart({"model": model}, "t.wav", _wav())
            st, raw = http("POST", base + "/audio/transcriptions", {**auth, "Content-Type": ct}, body, 45)
            return (True, "ok") if st == 200 and "text" in json.loads(raw) else (False, "http %s" % st)
        if faehigkeit == "vision":
            url = "data:image/png;base64," + base64.b64encode(_png()).decode()
            body = {"model": model, "max_tokens": 20, "messages": [{"role": "user", "content": [
                {"type": "text", "text": "Describe the image in three words."}, {"type": "image_url", "image_url": {"url": url}}]}]}
            st, raw = http("POST", base + "/chat/completions", js, json.dumps(body).encode(), 45)
            return (True, "ok") if st == 200 and json.loads(raw).get("choices") else (False, "http %s" % st)
        st, raw = http("POST", base + "/audio/speech", js, json.dumps({"model": model, "input": "ok", "voice": "alloy"}).encode(), 45)
        return (True, "%d bytes" % len(raw)) if st == 200 and len(raw) > 100 else (False, "http %s" % st)
    except Exception as e:  # noqa: BLE001
        return False, _scrub("%s: %s" % (type(e).__name__, e), key)[:120]


def _base(p):
    from . import core
    cp = core.custom().get(p)
    if cp:
        return cp["base"].rstrip("/")
    u = core.chat_url(p) or ((core.TC.PINFO.get(p) or {}).get("check") or {}).get("url", "")
    return re.sub(r"/(chat/completions|models)$", "", u)


def lauf(c, http=http, limit=None, now=None):
    """probe the known non-chat models that are not yet ok (or stale) -> {geprobt, ok, fehler}"""
    from . import core
    now = now or time.time()
    q = ("SELECT provider, model, faehigkeit FROM modell WHERE faehigkeit IN (%s) AND gone<3 AND (status!='ok' OR COALESCE(probed,0)<?) "
         "ORDER BY COALESCE(probed,0)" % ",".join("'%s'" % k for k in KINDS))
    rows = c.execute(q, (now - 7 * 86400,)).fetchall()
    out = {"geprobt": 0, "ok": 0, "fehler": 0}
    for p, m, f in rows[: limit or len(rows)]:
        if core.aus():
            break
        base, toks = _base(p), core.tokens_of(p)
        if not base or not toks:
            continue
        for tok in toks[:4]:                            # a dead or rate-limited key must not condemn the model: try the next one
            ok, det = probe(base, tok, m, f, http)
            if ok or det not in ("http 401", "http 403", "http 429", "http 0"):
                break
        c.execute("UPDATE modell SET status=?, probed=?, n_try=n_try+1 WHERE provider=? AND model=?", ("ok" if ok else "fehler", now, p, m))
        out["geprobt"] += 1
        out["ok" if ok else "fehler"] += 1
    c.commit()
    return out


def waehle(c, faehigkeit):
    """ok models of that kind, most recently verified first"""
    return [(p, m) for p, m in c.execute("SELECT provider, model FROM modell WHERE faehigkeit=? AND status='ok' AND gone<3 ORDER BY COALESCE(probed, first_seen) DESC, model", (faehigkeit,))]


def weiter(c, faehigkeit, path, body, ctype, http=http, now=None):
    """forward one request to the best ok model of a kind with failover across models and keys -> (status, bytes, 'provider/model'|None)"""
    from . import core
    now = now or time.time()
    last = (503, json.dumps({"error": "no ok %s model" % faehigkeit}).encode(), None)
    for p, m in waehle(c, faehigkeit):
        if _COOL.get((p, m), 0) > now:
            continue
        base = _base(p)
        for tok in core.tokens_of(p) if base else []:
            if "json" in ctype:
                try:
                    d = json.loads(body)
                    d["model"] = m
                    if faehigkeit == "embedding" and "nvidia" in base:
                        d.setdefault("input_type", "query")
                    data = json.dumps(d).encode()
                except ValueError:
                    return 400, b'{"error": "bad json"}', None
            else:
                data = re.sub(rb'(name="model"\r\n\r\n)[^\r]*', lambda mo: mo.group(1) + m.encode(), body, count=1)
            st, raw = http("POST", base + path, {**core.auth_kopf(p, tok), "Content-Type": ctype}, data, 90)
            if st == 200:
                return st, raw, "%s/%s" % (p, m)
            last = (st if st else 502, _scrub(raw.decode("utf-8", "replace"), tok)[:300].encode(), None)
            if st in (0, 429) or st >= 500:
                _COOL[(p, m)] = now + 60
                break
    return last
