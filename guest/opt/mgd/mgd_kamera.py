#!/usr/bin/env python3
"""mgd_kamera: camera service of Machine God, INSIDE the VM (unit KAMERAS, Umzug 2026-12-09). stdlib + the ffmpeg binary only. No local model.
Reads ONLY cameras that Andreas approved in the guest register (new cameras are OFF; PAUSE/NOTAUS files stop everything), over the virtual camera IPs 10.0.2.10N that the host relay
(bin/mgd-cam-conn, switch MGD_CAM_NET=1) forwards read-only to the real cameras. Frames live only in RAM (tiny 64x36 gray, ffmpeg pipe), nothing is written but text/numbers.
Features are classic: mean brightness, motion fraction against an adaptive background, connected blobs (count, size class, position, speed). It does NOT name classes (no person/vehicle
claims): that needs a model and images may not leave the machine; Okulus/Vorstufe read the text. Output = Okulus feed lines `K|<ort>|<text>|<k=v;...>` (docs/umzug/vorstufen.md) pushed to the
guest Retina (/api/retina/push; the device is OFF until Andreas approves it) plus $DIR/state.json. Never sound out, never light, PTZ only through Ptz.bewege (flag file, calm, timeout, Stop).
CLI: run | status | freigeben <ref> | sperren <ref> | ptz <ref> <pan> <tilt> <sek>"""
import base64, hashlib, http.client, json, math, os, re, select, subprocess, sys, threading, time, urllib.request, uuid

W, H = 64, 36
DIR = os.environ.get("MGD_KAMERA_DIR", "/home/mg/.mgd/kamera")
SECRET = os.environ.get("MGD_KAMERA_SECRET", "/home/mg/.secret/kamera.json")
IDS = os.environ.get("MGD_KAMERA_FEED_IDS", "/home/mg/.secret/feed-kameras.json")
GUI = os.environ.get("MGD_KAMERA_GUI", "http://127.0.0.1:8851")
MIN_PUSH_S, HEARTBEAT_S, CHUNK = 5.0, 120.0, 2000
RUHE_S = 600.0            # PTZ only when no camera saw motion for this long (nobody to watch)


def slug(s):
    t = str(s or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:24].strip("-")
    return t or "kamera"


def lagewort(x, y):
    v = "oben" if y < 1 / 3 else "unten" if y >= 2 / 3 else ""
    h = "links" if x < 1 / 3 else "rechts" if x >= 2 / 3 else ""
    return (v + " " + h).strip() or "Mitte"


class Detektor:
    """Classic motion features on a W*H gray frame. schritt(frame, t) -> dict."""
    THR, MIN_AREA, ALPHA, ALPHA_OBJ = 24, 3, 0.05, 0.005

    def __init__(self, masken=()):
        self.bg, self.prev_lum, self.prev, self.n = None, None, [], 0
        self.mask = [False] * (W * H)
        for (x0, y0, x1, y1) in masken:
            for j in range(int(y0 * H), min(H, int(math.ceil(y1 * H)))):
                for i in range(int(x0 * W), min(W, int(math.ceil(x1 * W)))):
                    self.mask[j * W + i] = True
        self.frei = max(1, W * H - sum(self.mask))

    def schritt(self, f, t):
        lum = sum(f) / (255.0 * len(f))
        r = {"lum": round(lum, 3), "nacht": lum < 0.30, "bewegung": 0.0, "szene": False, "bewegt": False, "objekte": []}
        if self.bg is None or len(f) != W * H:
            self.bg, self.prev_lum, self.t = [float(x) for x in f], lum, t
            return r
        bg, mk = self.bg, self.mask
        hot = [(not mk[i]) and abs(f[i] - bg[i]) > self.THR for i in range(W * H)]
        frac = sum(hot) / self.frei
        if abs(lum - self.prev_lum) > 0.15 or frac > 0.45:      # light/IR switch or camera moved: not an object
            self.bg, self.prev_lum, self.prev, self.t = [float(x) for x in f], lum, [], t
            r["szene"] = True
            return r
        objs = self._blobs(hot)
        dt = max(t - self.t, 0.1)
        for o in objs:
            near = min(self.prev, key=lambda p: (p["x"] - o["x"]) ** 2 + (p["y"] - o["y"]) ** 2, default=None)
            d = math.hypot(near["x"] - o["x"], near["y"] - o["y"]) if near else 0.0
            o["v"] = round(d / dt, 3) if near and d < 0.35 else 0.0
            o["bewegt"] = o["v"] > 0.05
        for i in range(W * H):
            a = self.ALPHA_OBJ if hot[i] else self.ALPHA
            bg[i] += a * (f[i] - bg[i])
        self.prev_lum, self.prev, self.t = lum, objs, t
        r.update(bewegung=round(frac, 4), objekte=objs, bewegt=bool(objs))
        return r

    def _blobs(self, hot):
        seen, out = [False] * (W * H), []
        for s in range(W * H):
            if not hot[s] or seen[s]:
                continue
            st, cells = [s], []
            seen[s] = True
            while st:
                c = st.pop()
                cells.append(c)
                cx, cy = c % W, c // W
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < W and 0 <= ny < H:
                            n = ny * W + nx
                            if hot[n] and not seen[n]:
                                seen[n] = True
                                st.append(n)
            if len(cells) < self.MIN_AREA:
                continue
            fl = len(cells) / float(W * H)
            x = (sum(c % W for c in cells) / len(cells) + 0.5) / W
            y = (sum(c // W for c in cells) / len(cells) + 0.5) / H
            out.append({"flaeche": round(fl, 4), "gr": "klein" if fl < 0.01 else "mittel" if fl < 0.06 else "gross", "x": round(x, 3), "y": round(y, 3), "lage": lagewort(x, y), "v": 0.0, "bewegt": False})
        out.sort(key=lambda o: -o["flaeche"])
        return out[:8]


def feed_zeile(ort, r, quelle_ok=True):
    """One Okulus feed line (grammar K|<ref>|<text>|<k=v;..>). Text only: sizes/places/counts, never a class name (no model)."""
    sl, nacht = slug(ort), " Nacht/dunkel." if r.get("nacht") else ""
    if not quelle_ok:
        txt = "%s: keine Bilder (Quelle gestoert)" % ort
    elif r.get("szene"):
        txt = "%s: Szene hat sich stark veraendert (Licht-/IR-Umschaltung?).%s" % (ort, nacht)
    elif not r.get("objekte"):
        txt = "%s: ruhig, nichts bewegt.%s" % (ort, nacht)
    else:
        o = r["objekte"]
        det = "; ".join("%s%s, %s" % (x["gr"], " bewegt" if x["bewegt"] else "", x["lage"]) for x in o[:3])
        txt = "%s: Bewegung, %d Objekt%s (%s), Klasse unbekannt.%s" % (ort, len(o), "" if len(o) == 1 else "e", det, nacht)
    txt = txt.replace("|", "/").replace("\n", " ")[:240]
    kv = "n=%d;bew=%.3f;lum=%.2f;nacht=%d;szene=%d" % (len(r.get("objekte") or []), r.get("bewegung", 0), r.get("lum", 0), int(bool(r.get("nacht"))), int(bool(r.get("szene"))))
    return "K|%s|%s|%s" % (sl, txt, kv)


def _atomic(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


class Register:
    """Camera approvals in the guest. New cameras are OFF. Broken file, PAUSE or NOTAUS = nothing runs (fail closed)."""

    def __init__(self, d):
        self.d, self.f = d, os.path.join(d, "register.json")

    def _lies(self):
        try:
            doc = json.load(open(self.f, encoding="utf-8"))
            return doc["kameras"] if isinstance(doc["kameras"], dict) else None
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def kennen(self, refs):
        k = self._lies()
        if k is None:
            return
        neu = [r for r in refs if r not in k]
        for r in neu:
            k[r] = {"approved": False}
        if neu:
            _atomic(self.f, {"schema": "MGD_KAMERA_REGISTER/v1", "kameras": k})

    def _setze(self, ref, ok, by):
        k = self._lies()
        if k is None:
            raise ValueError("register unreadable")
        k[ref] = {"approved": ok, "by": by, "ts": round(time.time())}
        _atomic(self.f, {"schema": "MGD_KAMERA_REGISTER/v1", "kameras": k})

    def freigeben(self, ref, by):
        self._setze(ref, True, by)

    def sperren(self, ref):
        self._setze(ref, False, "andreas")

    def aktive(self):
        if any(os.path.exists(os.path.join(self.d, n)) for n in ("PAUSE", "NOTAUS")):
            return set()
        k = self._lies()
        return {r for r, v in (k or {}).items() if isinstance(v, dict) and v.get("approved") is True}

    def maske(self, ref):
        k = self._lies() or {}
        m = (k.get(ref) or {}).get("masken") or []
        return [tuple(float(x) for x in r) for r in m if isinstance(r, (list, tuple)) and len(r) == 4]


class FeedSender:
    """Pushes feed lines to the guest Retina: only changed lines, at most one push per 5 s, heartbeat after 120 s, <= 2000 chars per push, back-off on 403 (device not approved)."""

    def __init__(self, post, clock=time.time, ids=None):
        self.post, self.clock, self.ids = post, clock, ids
        self.sent, self.pending, self.last_ok, self.last_try, self.fails, self.not_before = {}, [], 0.0, 0.0, 0, 0.0

    def senden(self, zeilen):
        now = self.clock()
        if not self.ids:
            return False
        for k, v in zeilen.items():
            if self.sent.get(k) != v and not any(p[0] == k for p in self.pending):
                self.pending.append((k, v))
        self.pending = [(k, zeilen.get(k, v)) for k, v in self.pending if k in zeilen]
        if not self.pending and zeilen and now - self.last_ok >= HEARTBEAT_S and self.last_ok:
            self.pending = list(zeilen.items())
        if not self.pending or now < self.not_before or now - self.last_try < MIN_PUSH_S:
            return False
        chunk, size = [], 0
        for k, v in self.pending:
            v = v[:500]
            if chunk and size + len(v) + 1 > CHUNK:
                break
            chunk.append((k, v))
            size += len(v) + 1
        self.last_try = now
        try:
            st, _ = self.post("/api/retina/push", {"id": self.ids["id"], "token": self.ids["token"], "text": "\n".join(v for _, v in chunk)})
        except Exception:
            st = 0
        if st == 200:
            self.fails, self.last_ok = 0, now
            for k, v in chunk:
                self.sent[k] = zeilen.get(k, v)
            self.pending = [p for p in self.pending if p[0] not in dict(chunk)]
            return True
        self.fails += 1
        self.not_before = now + min(600.0, 30.0 * 2 ** (self.fails - 1))
        return False


def ffmpeg_cmd(url, fps=2, w=W, h=H, ffmpeg="ffmpeg", rtsp=True):
    """Frames as raw gray bytes on stdout: no output file, no audio (-an, and for RTSP not even an audio track is set up)."""
    c = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error"]
    if rtsp:
        c += ["-rtsp_transport", "tcp", "-allowed_media_types", "video", "-timeout", "10000000"]
    return c + ["-i", url, "-an", "-vf", "fps=%d,scale=%d:%d,format=gray" % (fps, w, h), "-f", "rawvideo", "-pix_fmt", "gray", "-"]


class FfmpegSource:
    def __init__(self, url, fps=2, rtsp=True):
        self.p = subprocess.Popen(ffmpeg_cmd(url, fps, rtsp=rtsp), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, close_fds=True)

    def frames(self, stall_s=25.0):
        n = W * H
        while True:
            buf = b""
            while len(buf) < n:
                r, _, _ = select.select([self.p.stdout], [], [], stall_s)
                if not r:
                    raise TimeoutError("no frame for %d s" % stall_s)
                d = os.read(self.p.stdout.fileno(), n - len(buf))
                if not d:
                    return
                buf += d
            yield buf

    def close(self):
        try:
            self.p.kill()
            self.p.wait(timeout=5)
        except Exception:
            pass


class Zugang:
    """Camera URLs (with credentials) from a 0600 file; only kept in memory, never logged or printed."""

    def __init__(self, path=SECRET):
        self._d = {}
        try:
            st = os.stat(path)
            if st.st_uid == os.getuid() and not (st.st_mode & 0o077):
                self._d = {str(k): str(v) for k, v in json.load(open(path)).items()}
        except (OSError, ValueError, AttributeError):
            self._d = {}

    def url(self, ref, typ):
        u = self._d.get(ref)
        if not u:
            return None
        u = re.sub(r"subtype=\d", "subtype=1", u)
        return re.sub(r"Preview_01_main", "Preview_01_sub", u)

    def __repr__(self):
        return "Zugang(%d refs)" % len(self._d)


class Ptz:
    """Pan/tilt through ONVIF ContinuousMove, only when everything allows it: no PTZ_AUS, flag PTZ_AN, nobody to watch (no motion for 10 min), duration <= 3 s, camera not in
    quarantine. Always sends Stop; if Stop fails the camera is quarantined for 24 h (host rule: Imou domes only know continuous moves)."""

    def __init__(self, d, creds, addr, clock=time.time, sleep=time.sleep):
        self.d, self.creds, self.addr, self.clock, self.sleep, self.f = d, creds, addr, clock, sleep, os.path.join(d, "sperrschutz.json")
        self._ref = ""

    def _sp(self):
        try:
            return {k: float(v) for k, v in json.load(open(self.f)).items()}
        except (OSError, ValueError):
            return {}

    def gesperrt(self, ref):
        return self._sp().get(ref, 0) > self.clock()

    def _sperre(self, ref):
        s = self._sp()
        s[ref] = self.clock() + 24 * 3600
        _atomic(self.f, s)

    def _header(self, ref, off=0.0):
        user, pw = self.creds(ref)
        nonce = os.urandom(16)
        created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock() + off))
        dig = base64.b64encode(hashlib.sha1(nonce + created.encode() + pw.encode()).digest()).decode()
        return ('<s:Header><Security xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"><UsernameToken><Username>%s</Username>'
                '<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">%s</Password><Nonce>%s</Nonce>'
                '<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">%s</Created></UsernameToken></Security></s:Header>'
                % (user, dig, base64.b64encode(nonce).decode(), created))

    def _soap(self, addr, op, body, prof=None):
        ref, pfad = self._ref, "/onvif/media_service" if op == "GetProfiles" else "/onvif/ptz_service"
        env = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl" '
               'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" xmlns:tt="http://www.onvif.org/ver10/schema">%s<s:Body>%s</s:Body></s:Envelope>' % (self._header(ref), body))
        c = http.client.HTTPConnection(addr[0], addr[1], timeout=8)
        try:
            c.request("POST", pfad, body=env.encode(), headers={"Content-Type": "application/soap+xml; charset=utf-8", "Connection": "close"})
            r = c.getresponse()
            t = r.read(200000).decode("utf-8", "replace")
            if r.status >= 400 or "Fault" in t:
                raise OSError("%s: HTTP %s" % (op, r.status))
            return t
        finally:
            c.close()

    def bewege(self, ref, pan, tilt, sek, letzte_aktivitaet):
        if os.path.exists(os.path.join(self.d, "PTZ_AUS")):
            return False, "PTZ_AUS gesetzt"
        if not os.path.exists(os.path.join(self.d, "PTZ_AN")):
            return False, "PTZ_AN fehlt (Schwenken ist aus)"
        if not 0 < sek <= 3.0:
            return False, "Dauer ungueltig (max 3 s)"
        if self.gesperrt(ref):
            return False, "Sperrschutz aktiv"
        la = letzte_aktivitaet()
        if la is not None and self.clock() - la < RUHE_S:
            return False, "Zuschauer moeglich (Bewegung vor %d s)" % (self.clock() - la)
        addr, self._ref = self.addr(ref), ref
        pan, tilt = max(-1.0, min(1.0, float(pan))), max(-1.0, min(1.0, float(tilt)))
        try:
            t = self._soap(addr, "GetProfiles", "<trt:GetProfiles/>")
            m = re.search(r'token="([^"]+)"', t)
            if not m:
                return False, "kein Profil"
            prof = m.group(1)
        except Exception as e:
            return False, "Profil nicht lesbar (%s)" % type(e).__name__
        moved, fehler = False, ""
        try:
            self._soap(addr, "ContinuousMove", '<tptz:ContinuousMove><tptz:ProfileToken>%s</tptz:ProfileToken><tptz:Velocity><tt:PanTilt x="%.3f" y="%.3f"/></tptz:Velocity>'
                       '<tptz:Timeout>PT%dS</tptz:Timeout></tptz:ContinuousMove>' % (prof, pan, tilt, int(math.ceil(sek)) + 1), prof)
            moved = True
            self.sleep(sek)
        except Exception as e:
            fehler = "Fahrbefehl: %s" % type(e).__name__
        try:
            self._soap(addr, "Stop", '<tptz:Stop><tptz:ProfileToken>%s</tptz:ProfileToken><tptz:PanTilt>true</tptz:PanTilt><tptz:Zoom>true</tptz:Zoom></tptz:Stop>' % prof, prof)
        except Exception as e:
            self._sperre(ref)
            return False, "Stop fehlgeschlagen (%s): Kamera 24 h gesperrt" % type(e).__name__
        return (True, "ok") if moved else (False, fehler or "nicht bewegt")


class Kamera:
    def __init__(self, slot, det, clock):
        self.slot, self.det, self.clock, self.last, self.t_last, self.t_bew, self.gen, self.src = slot, det, clock, None, 0.0, None, None, None

    def pull(self, source, max_frames=50):
        if self.gen is None:
            self.gen = source.frames()
        for _ in range(max_frames):
            try:
                f = next(self.gen)
            except StopIteration:
                self.gen = None
                return False
            t = max(self.clock(), self.t_last + 0.1)
            self.last, self.t_last = self.det.schritt(f, t), t
            if self.last["bewegt"]:
                self.t_bew = t
        return True


class Dienst:
    def __init__(self, d, slots, register, source_factory, feed, clock=time.time):
        self.d, self.slots, self.R, self.factory, self.feed, self.clock = d, slots, register, source_factory, feed, clock
        self.kam, self.srcs = {}, {}
        self.R.kennen([s["ref"] for s in slots.values()])

    def letzte_aktivitaet(self):
        ts = [k.t_bew for k in self.kam.values() if k.t_bew]
        return max(ts) if ts else None

    def lauf_einmal(self):
        akt = self.R.aktive()
        for s in self.slots.values():
            ref = s["ref"]
            if ref not in akt:                        # not approved / paused: close and forget everything about it
                src = self.srcs.pop(ref, None)
                if src:
                    src.close()
                self.kam.pop(ref, None)
                continue
            if ref not in self.srcs:
                self.srcs[ref] = self.factory(s)
                self.kam[ref] = Kamera(s, Detektor(self.R.maske(ref)), self.clock)
            k = self.kam[ref]
            try:
                alive = k.pull(self.srcs[ref])
            except Exception:
                alive = False
            if not alive:
                try:
                    self.srcs.pop(ref).close()
                except Exception:
                    pass
        self.publish()

    def publish(self):
        zeilen, st = {}, []
        now = self.clock()
        for s in self.slots.values():
            ref, ort = s["ref"], s.get("ort") or s.get("name") or s["ref"]
            k = self.kam.get(ref)
            e = {"ref": ref, "ort": ort, "aktiv": k is not None}
            if k is not None:
                ok = k.last is not None and now - k.t_last < 30 and ref in self.srcs
                r = k.last or {"lum": 0, "nacht": False, "bewegung": 0, "szene": False, "objekte": []}
                zeilen[slug(ort)] = feed_zeile(ort, r, quelle_ok=ok)
                e.update(t_bew=round(k.t_bew, 1) if k.t_bew else None, status="ok" if ok else "keine Bilder", bewegung=r["bewegung"], objekte=len(r["objekte"]), lum=r["lum"], nacht=r["nacht"], alter_s=max(0.0, round(now - k.t_last, 1)) if k.t_last else None)
            else:
                e["status"] = "aus"
            st.append(e)
        _atomic(os.path.join(self.d, "state.json"), {"schema": "MGD_KAMERA_STATE/v1", "ts": round(now, 1), "kameras": st}, 0o640)
        if zeilen:
            self.feed.senden(zeilen)

    def laufen(self, takt=2.0, stop=lambda: False):
        threads = {}

        def loop(ref):
            back = 5.0
            while not stop() and ref in self.R.aktive():
                try:
                    src = self.factory(self.slots_by_ref[ref])
                    k = self.kam.setdefault(ref, Kamera(self.slots_by_ref[ref], Detektor(self.R.maske(ref)), self.clock))
                    self.srcs[ref] = src
                    k.gen = None
                    while not stop() and ref in self.R.aktive() and k.pull(src, 1):
                        back = 5.0
                except Exception:
                    pass
                finally:
                    s = self.srcs.pop(ref, None)
                    if s:
                        s.close()
                time.sleep(min(back, 60.0))
                back *= 2
        self.slots_by_ref = {s["ref"]: s for s in self.slots.values()}
        while not stop():
            for ref in self.R.aktive():
                if ref in self.slots_by_ref and (ref not in threads or not threads[ref].is_alive()):
                    threads[ref] = threading.Thread(target=loop, args=(ref,), daemon=True)
                    threads[ref].start()
            self.publish()
            time.sleep(takt)


def http_post(path, body):
    r = urllib.request.Request(GUI + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    try:
        with urllib.request.urlopen(r, timeout=5) as x:
            return x.status, json.loads(x.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return 0, {}


def ids_laden(path=IDS, post=http_post):
    try:
        i = json.load(open(path))
        if i.get("id") and i.get("token"):
            return i
    except (OSError, ValueError):
        pass
    st, j = post("/api/retina/register", {"name": "kameras", "modality": "video"})
    if st == 200 and j.get("id") and j.get("token"):
        _atomic(path, {"id": j["id"], "token": j["token"]})
        return {"id": j["id"], "token": j["token"]}
    return None


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    R = Register(DIR)
    if cmd == "freigeben" and len(argv) == 3:
        R.freigeben(argv[2], "andreas")
        print("freigegeben:", argv[2])
    elif cmd == "sperren" and len(argv) == 3:
        R.sperren(argv[2])
        print("gesperrt:", argv[2])
    elif cmd == "status":
        print(json.dumps({"aktiv": sorted(R.aktive()), "register": R._lies()}, ensure_ascii=False))
    elif cmd == "ptz" and len(argv) == 6:
        t = json.load(open(os.path.join(DIR, "targets.json")))
        sl = {s["ref"]: s for s in t["slots"].values()}
        z = Zugang()
        import urllib.parse
        def creds(ref):
            u = urllib.parse.urlsplit(z._d[ref])
            return urllib.parse.unquote(u.username or ""), urllib.parse.unquote(u.password or "")
        p = Ptz(DIR, creds, lambda ref: (sl[ref]["vip"], sl[ref]["ports"]["onvif"]))
        ok, why = p.bewege(argv[2], float(argv[3]), float(argv[4]), float(argv[5]), lambda: _lies_aktivitaet())
        print(ok, why)
    elif cmd == "run":
        t = json.load(open(os.path.join(DIR, "targets.json")))
        z = Zugang()

        def factory(slot):
            u = z.url(slot["ref"], slot.get("typ", ""))
            if not u:
                raise RuntimeError("no credentials for %s" % slot["ref"])
            return FfmpegSource(u)
        d = Dienst(DIR, t["slots"], R, factory, FeedSender(http_post, ids=ids_laden()))
        d.laufen()
    else:
        print(__doc__.splitlines()[-1])
        return 2
    return 0


def _lies_aktivitaet():
    """last known motion on any camera (unix ts) from state.json; None = calm and the state is fresh; unknown or stale state = now (assume someone is watching)."""
    try:
        st = json.load(open(os.path.join(DIR, "state.json")))
        if time.time() - st["ts"] > 60:
            return time.time()
        ts = [k["t_bew"] for k in st["kameras"] if k.get("t_bew")]
        return max(ts) if ts else None
    except (OSError, ValueError, KeyError, TypeError):
        return time.time()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
