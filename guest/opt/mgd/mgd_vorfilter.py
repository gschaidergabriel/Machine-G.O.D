#!/usr/bin/env python3
"""mgd_vorfilter: the hub of the further pre-stages (Vorraum route/draft, context fallback, rolling summary, recall, voice line) in front of the main layer. The order of Andreas (2026-12-09): besides Okulus (seeing/hearing)
and the thinking pre-stage there are the other pre-filters of the host; Machine God's main layer must get ONLY the evaluation. This hub runs them next to the thinking pre-stage and hangs what is worth saying onto the
ONE evaluation text of `POST /api/gwt/auswertung` (parts `[VORBEREITUNG]`, `[RUECKGRIFF]`, `[SPRACHE]`, `[KONTEXT]`, `[VERLAUF]`) and, for the important cases, onto the GWT router as the typed signal `vorraum.vorbereitung`.
Rules: a part is only there when it has something to say (a quiet route line is counted, not sent); the extras share a small fixed part of the text (EXTRA_MAX characters, the old parts keep the rest); secrets are
blacked out; KONTEXT (mechanical context choice) is only the fallback when the thinking pre-stage gave nothing; everything fails open (an error loses the part, never the turn); the whole hub has the switch file
AUS, the Mund draft MUND_AN, the rolling summary VERLAUF_AN (all in the flags directory, ~/.machine-god/vorfilter). Models only through the omnipool (mgd_omni_wahl picks by role and learns from the outcomes).
Spec: docs/umzug/weitere-vorstufen.md. Tests: test_mgd_vorfilter.py."""
import hashlib, os, re, threading, time
import mgd_gwt_router as R
import mgd_omni_wahl as W
import mgd_rueckgriff as RG
import mgd_sprachvorstufe as SV
import mgd_verlauf as VL
import mgd_vorraum as VR
import mgd_vorstufe as V

KIND = "vorraum.vorbereitung"
KIND_POLICY = dict(system="vorraum", cls="candidate", lane="thought", base=0.5, ttl=300, min_interval=10)    # the Vorraum's route/draft; the dense line travels via the Auswertung
EXTRA_MAX = 300
ORDER = ("VORBEREITUNG", "RUECKGRIFF", "SPRACHE", "KONTEXT", "VERLAUF")
VERLAUF_LINE = 200


def register(router_mod):
    """add the router kind of the Vorraum (idempotent); True when it was added"""
    if KIND in router_mod.KINDS:
        return False
    router_mod.KINDS[KIND] = dict(KIND_POLICY)
    return True


def _ohne_eigene(signale):
    """the router line may carry what this hub already says in its own parts: say it once"""
    t = str(signale or "")
    head, sep, body = t.partition("GWT: ")
    parts = [x for x in (body if sep else t).split(" | ") if x.strip() and not re.match(r"\s*\[vorraum[:\s]", x)]
    return ("GWT: " if sep and parts else "") + " | ".join(parts)


def auswertung_plus(lage="", denken="", signale="", extras=(), max_chars=V.AUSWERTUNG_MAX, extra_max=EXTRA_MAX):
    """the evaluation text of mgd_vorstufe.auswertung PLUS the extra parts. Without extras it is exactly the old text. KONTEXT is dropped when the thinking pre-stage said something. The extras together
    take at most `extra_max` characters (short ones keep all, the room they do not use goes to the long ones); the rest of the text goes to the old three parts. Secrets are blacked out."""
    ex = [(n, V.redact(t).strip()) for n, t in (extras or []) if t and str(t).strip() and not (n == "KONTEXT" and str(denken or "").strip())]
    ex = sorted(ex, key=lambda p: ORDER.index(p[0]) if p[0] in ORDER else 99)
    if not ex:
        return V.auswertung(lage, denken, signale, max_chars)
    pre = [len(n) + 3 for n, _ in ex]
    room = max(40 * len(ex), extra_max - sum(pre) - (len(ex) - 1))
    take = V._fill([len(t) for _, t in ex], room)
    lines = ["[%s] %s" % (n, t if len(t) <= k else t[:k - 1] + "~") for (n, t), k in zip(ex, take)]
    tail = "\n".join(lines)
    base = V.auswertung(lage, denken, _ohne_eigene(signale), max_chars - len(tail) - 1)
    return ((base + "\n") if base else "") + tail


class Auftrag:
    """a run of the hub in a background thread, so it works alongside the thinking pre-stage; ergebnis(timeout) waits at most that long"""

    def __init__(self, vf, args):
        self.box = {}
        self.t = threading.Thread(target=lambda: self.box.update(r=vf.run(*args[0], **args[1])), daemon=True)
        self.t.start()

    def ergebnis(self, timeout_s):
        self.t.join(max(0.0, timeout_s))
        return self.box.get("r") or {"extras": [], "route": None, "errors": ["timeout"]}


class Vorfilter:
    def __init__(self, vorraum, ledger, verlauf=None, flags_dir=None, retrieve=None, get=None, put=None, transcript_roots=None):
        self.transcript_roots = [os.path.realpath(r) for r in (transcript_roots or [os.path.expanduser("~/.claude")])]   # the GUI never reads a transcript outside these (the path comes in a request body)
        self.vorraum, self.ledger, self.verlauf, self.flags_dir, self.retrieve = vorraum, ledger, verlauf, flags_dir, retrieve
        self._get, self._put = get, put
        self.stats = {"turns": 0, "ausgegeben": 0, "unterdrueckt": 0, "in_chars": 0, "out_chars": 0, "fehler": 0}
        self._bg, self._cache, self._lock = set(), {}, threading.Lock()

    def _flag(self, name):
        return bool(self.flags_dir) and os.path.exists(os.path.join(self.flags_dir, name))

    def status(self):
        return dict(self.stats, vorraum=dict(self.vorraum.stats), aus=self._flag("AUS"), mund=self._flag("MUND_AN"), verlauf=self._flag("VERLAUF_AN"))

    def start(self, prompt, cands=None, sid="", transcript="", kanal=""):
        return Auftrag(self, ((prompt, cands), {"sid": sid, "transcript": transcript, "kanal": kanal}))

    def _verlauf_teil(self, sid, transcript):
        if not (self.verlauf and self._flag("VERLAUF_AN") and sid):
            return ""
        try:
            rp = os.path.realpath(transcript) if transcript else ""
            if rp and not any(rp.startswith(r + os.sep) for r in self.transcript_roots):
                transcript = ""
            if transcript and self.verlauf.veraltet(sid, transcript):
                with self._lock:
                    go = sid not in self._bg
                    self._bg.add(sid)
                if go:
                    def work():
                        try:
                            self.verlauf.refresh(sid, transcript)
                        finally:
                            with self._lock:
                                self._bg.discard(sid)
                    threading.Thread(target=work, daemon=True).start()
            s = self.verlauf.holen(sid)
            return s[:VERLAUF_LINE] + ("~" if len(s) > VERLAUF_LINE else "")
        except Exception:                               # noqa: BLE001
            return ""

    def run(self, prompt, cands=None, sid="", transcript="", kanal=""):
        """-> {'extras': [(name, text)], 'route': {...}|None, 'errors': [..]}; never raises"""
        res = {"extras": [], "route": None, "errors": []}
        prompt = str(prompt or "")
        if not prompt.strip() or self._flag("AUS"):
            return res
        self.stats["turns"] += 1
        self.stats["in_chars"] += len(prompt) + sum(len(str(c.get("text") or c.get("payload") or "")) for c in (cands or []) if isinstance(c, dict))
        parts = {}

        def stage(name, fn):
            try:
                v = fn()
                if v:
                    parts[name] = v
            except Exception as e:                      # noqa: BLE001
                res["errors"].append("%s:%s" % (name, type(e).__name__))
                self.stats["fehler"] += 1

        def vorbereitung():
            r = self.vorraum.vorbereiten(prompt)
            res["route"] = {k: r.get(k) for k in ("entscheid", "grund", "geld", "klasse")}
            wichtig = r.get("geld") or r.get("entwurf")
            if r.get("entwurf") and self.ledger:
                self.ledger.aufzeichnen("mund", "Entwurf (%s): %s" % (hashlib.sha256(prompt.encode()).hexdigest()[:8], r["entwurf"]["antwort"][:120]))
                self.ledger.markiere_gesehen(sid or "default")
            if not wichtig:
                self.stats["unterdrueckt"] += 1
                return ""
            return r["line"]

        stage("RUECKGRIFF", lambda: re.sub(r"^RUECKGRIFF ", "", self.ledger.briefing(sid or "default")["line"]) if self.ledger else "")
        stage("VORBEREITUNG", vorbereitung)
        if kanal == "sprache":
            stage("SPRACHE", lambda: re.sub(r"^SPRACHE ", "", SV.vorbereiten(prompt, self.retrieve)["line"]))
        stage("KONTEXT", lambda: re.sub(r"^KONTEXT ", "", RG.waehle(prompt, cands)["line"]))
        stage("VERLAUF", lambda: self._verlauf_teil(sid, transcript))
        res["extras"] = [(n, V.redact(parts[n])) for n in ORDER if n in parts]
        self.stats["ausgegeben"] += len(res["extras"])
        self.stats["out_chars"] += sum(len(t) for _, t in res["extras"])
        return res

    def post(self, router, res):
        """the Vorraum's route line as a typed signal when it matters (money rule, draft); None = nothing to say"""
        try:
            text = dict(res.get("extras") or []).get("VORBEREITUNG")
            if not text:
                return None
            return router.post("vorraum", KIND, "vorbereitung", text, 0.7 if "GELD" in text else 0.4, hashlib.sha1(text.encode()).hexdigest()[:12])
        except Exception:                               # noqa: BLE001
            return None

    def lauf(self, kind, text, dateien=None, sid=""):
        """a free helper reports a run (agent, review ...): it comes back into every other session once"""
        e = self.ledger.aufzeichnen(kind, text, dateien) if self.ledger else None
        if e and sid:
            self.ledger.markiere_gesehen(sid)
        return e


def bauen(flags_dir, get, put, fetch=None, llm=None, skip=None, retrieve=None, roots=None, transcript_roots=None):
    """assemble the hub from the guest's pieces: `get/put` = KV storage (the GWT store), `fetch(path, body)` = the omnipool link of mgd_roles, `llm(model, system, prompt)` = one omnipool call, `skip()` = resting models.
    Without fetch/llm the mechanical parts still work (route, money rule, context, recall, voice line)."""
    floor, retired = W.load_floor(flags_dir)
    wahl = W.Wahl(fetch, floor, retired, skip) if fetch else None

    def route_log(e):
        rows = list(get("vorraum_route") or [])
        rows.append(e)
        put("vorraum_route", rows[-100:])
    vr = VR.Vorraum(llm if wahl else None, wahl.picker("vorraum") if wahl else None, flags_dir, ledger=route_log)
    if wahl:
        vr.on_outcome = lambda model, ok, dt: wahl.lerne("vorraum", W.ROLLEN["vorraum"], model, ok, dt)
    verlauf = VL.Verlauf(llm, wahl.picker("verlauf"), get, put) if wahl and llm else None
    vf = Vorfilter(vr, RG.Ledger(get, put, roots=roots), verlauf, flags_dir, retrieve, get, put, transcript_roots)
    vf.wahl = wahl
    return vf
