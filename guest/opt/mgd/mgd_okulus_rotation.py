#!/usr/bin/env python3
"""mgd_okulus_rotation: depth-aware, hard-to-break model rotation for the three Okulus pre-stages (Andreas 2026-12-16: "die Key-Rotation innerhalb von Okulus muss extrem robust sein, immer funktionieren und immer
den passenden Key/das passende Modell fuer die jeweilige Reflexion verwenden, gemessen daran, wie tief diese geht. Nicht immer sind schwere Reasoning-Modelle noetig").
stdlib only, no I/O of its own except the injected `fetch` / `llm` / `lerne` and an optional cache file; keys are never read here (the llm wrapper reads the guest key file per call and never logs it).

DEPTH (mechanical, from the thalamus numbers, see tiefe_bestimmen): flach = routine deviation or heartbeat -> fast small models (class json); mittel = a channel really deviates / news from the GWT / open readings
-> de, then json; tief = burst, contradiction between seeing and hearing, a person at night, interaction of the head with a person, or a surprise on top of a deviation -> reasoning class.
ROTATION (Rotation.denke): ALL healthy models of the depth's class are tried (not three), then the neighbour classes (a lighter model beats none); per model a breaker with cool-down (429 / 5xx / timeout / no JSON /
auth); provider spread (a model whose provider another stage is calling right now, or just called, goes back in the queue); the last known ranking is cached (memory + file) in case /api/waehle hangs; every outcome is
reported to the pool (/api/lerne); a time budget per tick; and as the very last resort a deterministic verdict from the thalamus numbers, marked "[ohne Modell]" (urteil_ohne_modell): Okulus ALWAYS delivers something.
Keys: the omnipool rotates the provider keys itself (random among the keys that are not resting, a 429 rests model+key); there is no key parameter on its API, so this module rotates model/provider and never touches a key."""
import json, os, re, socket, threading, time, urllib.error, urllib.request

TIEFEN = ("flach", "mittel", "tief")
KETTE = {"flach": ("json", "de", "reason"), "mittel": ("de", "json", "reason"), "tief": ("reason", "de", "json")}      # class order per depth: own class, then the nearest lighter, last the other one
# 2026-12-16 13:55 (time-out fix, measured live: 7 of 9 attempts timed out after 45 s, budget gone after 2 attempts): short attempts, room for >= 4 of them, compact answers for routine depths, learned per-model latency
BUDGET_S = {"flach": 60.0, "mittel": 100.0, "tief": 220.0}                     # whole tick, all attempts together (flach/mittel: >= 4 attempts of the default length fit)
VERSUCH_S = {"flach": 9.0, "mittel": 14.0, "tief": 60.0}                      # one attempt, model with no track record yet
VERSUCH_MAX = {"flach": 25.0, "mittel": 40.0, "tief": 90.0}                    # upper limit of the learned time limit (2.5 x the model's own measured latency + 3 s, at least MIN_LIMIT_S)
MIN_LIMIT_S = 8.0
MAX_TOKENS = {"flach": 1000, "mittel": 1300, "tief": 1800}                     # output room per depth. Measured 2026-12-16 with gpt-oss-120b: at 500 the hidden reasoning ate the budget and the JSON was cut off in 2 of 4 answers, at 900 and 1200 12 of 12 were whole (2.5 s). Routine depths still answer short because the system text asks for it
MIN_VERSUCH_S = 6.0                                                            # less budget left than this: no new attempt
SPEED_W = {"flach": 0.030, "mittel": 0.015, "tief": 0.002}                     # score = quality - w * latency(s): a routine reflection prefers fast models (measured: groq gpt-oss-120b 3 s vs nvidia reasoning 20-50 s), a deep one the best
LANGSAM_S = 120.0                                                              # after a time-out the provider is demoted for this long (the next attempt goes to another provider)
LANGSAM_STRAFE = 0.30
# depth thresholds (constants on purpose; justified in docs/umzug/okulus-drei-stufen.md and the report)
TIEF_Z = 8.0                                                                   # |z| from which a single deviation counts as a burst on its own (the thalamus burst_z is 6; the host original uses 6 too)
MITTEL_OFFENE = 3                                                              # this many open readings = enough unfinished business for a normal (not a flat) reflection
NACHT = (22, 6)                                                                # local hours [22, 6): a person at night is deep
RANG_ALTER_S = 120.0                                                           # a ranking younger than this is not asked again
RANG_HART_S = 6 * 3600.0                                                       # a cached ranking older than this is used only when nothing else exists (and says so)
FETCH_S = 5.0                                                                  # /api/waehle must answer within this
ANBIETER_FENSTER_S = 45.0                                                      # a provider used by another stage within this window is demoted (spread)
ANBIETER_STRAFE = 0.12                                                         # score penalty per call IN FLIGHT at that provider (three stages never pile onto one provider at the same moment)
ANBIETER_ZULETZT = 0.03                                                        # small penalty per use within ANBIETER_FENSTER_S (spread over time without pushing a stage onto an unproven slow model)
BREAKER = {"429": (90.0, 600.0), "5xx": (60.0, 1800.0), "timeout": (120.0, 1800.0), "kein_json": (30.0, 1800.0), "auth": (1800.0, 1800.0), "fehler": (60.0, 900.0)}   # (first cool-down, cap) in seconds, doubling
PERSON = re.compile(r"\b(person|personen|mensch|menschen|gesicht|gesichter|fussgaenger|fußgänger)\b", re.I)
KEINE_PERSON = re.compile(r"\b(niemand|keine\s+person|keiner|0\s+person)", re.I)
KOPPEL_VERHAELTNIS = {"beide_abweichend": "bestaetigt", "nur_sicht_abweichend": "nur_sicht", "nur_gehoer_abweichend": "nur_gehoer", "beide_ueblich": "unabhaengig"}


# ---------------------------------------------------------------- depth
def ist_nacht(jetzt, stunden=NACHT):
    h = time.localtime(jetzt).tm_hour
    a, b = stunden
    return h >= a or h < b


def signale_aus(v, neu_n=0, offene_n=0, ueberraschung=False, texte=(), interaktion=False, jetzt=0.0):
    """thalamus result + context -> the numbers the depth is decided on. v = the (stage) thalamus result {bedeutsam, burst, lernt, kanaele{k:{x,z,relay,burst}}, kopplung{art|je_geraet}} or None."""
    kan = (v or {}).get("kanaele") or {}
    zs = [abs(float(k.get("z") or 0.0)) for k in kan.values() if isinstance(k, dict)]
    koppl = (v or {}).get("kopplung") or {}
    arten = list((koppl.get("je_geraet") or {}).values()) or ([koppl["art"]] if koppl.get("art") else [])
    text = " ".join(str(t) for t in texte)
    person = bool(PERSON.search(text)) and not KEINE_PERSON.search(text)
    return {"bedeutsam": bool((v or {}).get("bedeutsam")), "burst": bool((v or {}).get("burst")) or any(z >= TIEF_Z for z in zs),
            "n_kanaele": sum(1 for k in kan.values() if isinstance(k, dict) and (k.get("relay") or k.get("burst"))), "z_max": max(zs, default=0.0),
            "widerspruch": any(a in ("nur_sicht_abweichend", "nur_gehoer_abweichend") for a in arten), "lernt": bool((v or {}).get("lernt")),
            "neu_gwt": int(neu_n or 0), "offene": int(offene_n or 0), "ueberraschung": bool(ueberraschung), "person": person,
            "person_nachts": person and ist_nacht(jetzt), "interaktion": bool(interaktion), "kopplung": arten}


def tiefe_bestimmen(sig):
    """-> (tiefe, grund). Mechanical, no model: the more of the following hold, the deeper.
    tief  : burst | contradiction between seeing and hearing | person at night | the head interacts with a person | a surprise (Brier >= .5) on top of a deviation
    mittel: a channel deviates (relay) | the thalamus is still learning | news from the GWT | at least MITTEL_OFFENE open readings
    flach : everything else (heartbeat, habituated deviation)"""
    s = sig or {}
    if s.get("burst"):
        return "tief", "burst"
    if s.get("widerspruch"):
        return "tief", "widerspruch sehen/hoeren"
    if s.get("person_nachts"):
        return "tief", "person nachts"
    if s.get("interaktion"):
        return "tief", "kopf-interaktion"
    if s.get("ueberraschung") and s.get("bedeutsam"):
        return "tief", "ueberraschung"
    if s.get("bedeutsam") or s.get("lernt"):
        return "mittel", "abweichung" if s.get("bedeutsam") else "lernt"
    if s.get("neu_gwt"):
        return "mittel", "gwt-neuigkeit"
    if s.get("offene", 0) >= MITTEL_OFFENE:
        return "mittel", "offene deutungen"
    return "flach", "routine"


def urteil_ohne_modell(name, sig, vtext="", jetzt=None):
    """the last resort: a verdict computed from the thalamus numbers alone, clearly marked. Same shape as mgd_okulus.parse(), relevance capped below the GWT threshold so it never goes onto the bus as a model judgment."""
    s = sig or {}
    rel = round(min(0.5, 0.1 + 0.05 * float(s.get("z_max") or 0.0) + (0.15 if s.get("widerspruch") else 0.0)), 2)
    art = (s.get("kopplung") or ["keine"])[0]
    stark = [a for a in (s.get("kopplung") or []) if a in ("nur_sicht_abweichend", "nur_gehoer_abweichend", "beide_abweichend")]
    if stark:
        art = stark[0]
    wort = "nichts Auffaelliges" if not s.get("bedeutsam") else ("deutliche Abweichung (z bis %.1f)" % float(s.get("z_max") or 0.0))
    kurz = "[ohne Modell] %s: %s; Sehen x Hoeren: %s." % (name, wort, art.replace("_", " "))
    return {"urteil": {"relevanz": rel, "konfidenz": 0.2, "kurz": kurz[:220], "lage": "unklar", "warum": "kein Modell erreichbar, Urteil nur aus den Thalamus-Zahlen"},
            "moeglichkeiten": [], "bewertung": [], "lehre": None,
            "zusammenschau": {"verhaeltnis": KOPPEL_VERHAELTNIS.get(art, "unklar"), "text": ("Nur Zahlen der Vorstufe: " + (vtext or "")[:140]).strip(), "folgerung": "keine"} if vtext else None}


# ---------------------------------------------------------------- the real pool link (stdlib; the key file is read per call and never printed)
def fetch_bauen(base, timeout=FETCH_S):
    """fetch(klasse) -> ranking list [{provider, model, p, lat, status}] from POST /api/waehle; raises on any failure (the caller falls back to its cache)"""
    def fetch(klasse):
        rq = urllib.request.Request(base + "/api/waehle", json.dumps({"klasse": klasse}).encode(), {"content-type": "application/json", "X-Omnipool": "1"})
        return json.load(urllib.request.urlopen(rq, timeout=timeout)).get("rang", [])
    return fetch


def llm_bauen(base, key_file, max_tokens=1800):
    """llm(model, system, prompt, timeout) through the omnipool (anthropic format). HTTP errors propagate as urllib.error.HTTPError (classified by the rotation)."""
    def call(model, system, prompt, timeout=60.0, max_tokens=max_tokens):
        key = open(key_file).read().strip()
        body = {"model": model, "max_tokens": int(max_tokens or 1800), "system": system, "messages": [{"role": "user", "content": prompt}]}
        rq = urllib.request.Request(base + "/v1/messages", json.dumps(body).encode(), {"content-type": "application/json", "anthropic-version": "2023-06-01", "x-api-key": key})
        d = json.load(urllib.request.urlopen(rq, timeout=timeout))
        return "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
    return call


def lerne_bauen(base, app="machine-god-okulus", timeout=5.0):
    """lerne(klasse, provider, model, ok, lat_s) -> True when the pool took it (fail soft)"""
    def lerne(klasse, provider, model, ok, lat_s):
        try:
            rq = urllib.request.Request(base + "/api/lerne", json.dumps({"app": app, "klasse": klasse, "provider": provider, "model": model, "ok": bool(ok), "lat_s": round(float(lat_s), 1)}).encode(),
                                        {"content-type": "application/json", "X-Omnipool": "1"})
            return bool(json.load(urllib.request.urlopen(rq, timeout=timeout)).get("ok"))
        except Exception:                               # noqa: BLE001
            return False
    return lerne


def fehlerart(exc):
    """exception from the llm call -> breaker kind"""
    if isinstance(exc, urllib.error.HTTPError):
        c = exc.code
        return "429" if c == 429 else "auth" if c in (401, 403) else "5xx" if c >= 500 else "fehler"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        return "timeout" if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)) or "timed out" in str(exc) else "5xx"
    s = str(exc).lower()
    return "429" if "429" in s else "timeout" if "timed out" in s or "timeout" in s else "fehler"


# ---------------------------------------------------------------- rotation
class _Ende(Exception):
    pass


class Rotation:
    """ONE instance for all three stages (shared breakers and provider spread). fetch(klasse) -> ranking, llm(model, system, prompt, timeout) -> text, lerne(...) optional, skip() -> models to leave out (after a respawn)."""

    def __init__(self, fetch, llm, lerne=None, skip=None, clock=time.time, cache_pfad=None):
        self.fetch, self.llm, self.lerne, self.skip, self.clock, self.cache_pfad = fetch, llm, lerne, skip, clock, cache_pfad
        self.kuehl, self.rang, self.inflight, self.zuletzt, self.letzte = {}, {}, {}, {}, {}
        self.eigen, self.langsam = {}, {}                                  # own track record per model {n, ok, lat (EWMA of successes)}, providers demoted after a time-out
        self.stat = {"versuche": 0, "erfolge": 0, "fehler": {}, "ohne_modell": 0, "cache_genutzt": 0, "fetch_fehler": 0}
        self._l = threading.RLock()
        self._laden()

    # ---- cache of the last known ranking (memory + file)
    def _laden(self):
        try:
            d = json.load(open(self.cache_pfad, encoding="utf-8")) if self.cache_pfad else {}
            for m, e in (d.get("_eigen") or {}).items():
                if isinstance(e, dict) and all(isinstance(e.get(x), (int, float)) for x in ("n", "ok", "lat")):
                    self.eigen[m] = {"n": float(e["n"]), "ok": float(e["ok"]), "lat": float(e["lat"])}
            for k, v in d.items():
                if k in ("json", "de", "reason", "code", "long") and isinstance(v, dict) and isinstance(v.get("rang"), list):
                    self.rang[k] = (float(v.get("ts") or 0.0), v["rang"])
        except (OSError, ValueError, TypeError):
            pass

    def _sichern(self):
        if not self.cache_pfad:
            return
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.cache_pfad)), exist_ok=True)
            tmp = self.cache_pfad + ".tmp"
            json.dump(dict({k: {"ts": ts, "rang": r} for k, (ts, r) in self.rang.items()}, _eigen=self.eigen), open(tmp, "w", encoding="utf-8"))
            os.replace(tmp, self.cache_pfad)
        except OSError:
            pass

    def ranking(self, klasse):
        """-> (ranking, quelle) with quelle in frisch | cache | cache_alt | leer. Never raises, never blocks longer than the fetch timeout."""
        now = self.clock()
        with self._l:
            ts, r = self.rang.get(klasse, (0.0, []))
        if r and now - ts < RANG_ALTER_S:
            return r, "frisch"
        try:
            roh = self.fetch(klasse)
            gut = [{"provider": str(x.get("provider") or ""), "model": x["model"], "p": float(x.get("p") or 0.0), "lat": x.get("lat")} for x in roh
                   if isinstance(x, dict) and x.get("status") == "ok" and x.get("provider") != "t" and x.get("model")]
            if gut:
                with self._l:
                    self.rang[klasse] = (now, gut)
                    self._sichern()
                return gut, "frisch"
            raise ValueError("empty ranking")
        except Exception:                               # noqa: BLE001  the pool hangs, is down or has nothing: the last known ranking carries on
            self.stat["fetch_fehler"] += 1
            if r:
                self.stat["cache_genutzt"] += 1
                return r, "cache" if now - ts < RANG_HART_S else "cache_alt"
            return [], "leer"

    # ---- breakers
    def _kuehlen(self, modell, art):
        first, cap = BREAKER.get(art, BREAKER["fehler"])
        with self._l:
            b = self.kuehl.get(modell) or {"n": 0, "bis": 0.0, "art": ""}
            b["n"] = b["n"] + 1 if b["bis"] > self.clock() - 3600 else 1
            b["bis"], b["art"] = self.clock() + min(cap, first * 2 ** (b["n"] - 1)), art
            self.kuehl[modell] = b

    def _gut(self, modell):
        with self._l:
            self.kuehl.pop(modell, None)

    def kuehl_n(self):
        now = self.clock()
        with self._l:
            return sum(1 for b in self.kuehl.values() if b["bis"] > now)

    # ---- order
    def kandidaten(self, klasse, tiefe, vermeiden=()):
        """healthy, not resting, not skipped models of the class, best first; a model of a provider that another stage uses right now / just used goes back (provider spread)."""
        rang, quelle = self.ranking(klasse)
        return self._ordnen(rang, tiefe, vermeiden), quelle

    def _ordnen(self, rang, tiefe, vermeiden=()):
        try:
            rest = set(self.skip() or ()) if self.skip else set()
        except Exception:                               # noqa: BLE001
            rest = set()
        now, w = self.clock(), SPEED_W.get(tiefe, 0.004)
        with self._l:
            kuehl = {m for m, b in self.kuehl.items() if b["bis"] > now}
            eigen, langsam = dict(self.eigen), {p for p, t in self.langsam.items() if t > now}
            last = {p: [t for t in ts if now - t < ANBIETER_FENSTER_S] for p, ts in self.zuletzt.items()}
            fl = dict(self.inflight)
        out, seen = [], set()
        for x in rang:
            m = x["model"]
            if m in seen or m in kuehl or m in rest or m in vermeiden:
                continue
            seen.add(m)
            e = eigen.get(m)
            lat = x.get("lat")
            lat = float(lat) if lat is not None else 20.0
            if e and e["ok"] >= 1:
                lat = e["lat"]                                                   # own measurement beats the pool's average
            q = (e["ok"] + 1.0) / (e["n"] + 2.0) if e and e["n"] >= 1 else 0.5   # own success rate (neutral until the first try)
            score = x["p"] * min(1.0, 0.4 + 1.2 * q) - w * lat - ANBIETER_STRAFE * fl.get(x["provider"], 0) - ANBIETER_ZULETZT * len(last.get(x["provider"], []))
            if e and e["n"] >= 2 and e["ok"] == 0:
                score -= 0.6                                                     # tried and never answered usably
            if x["provider"] in langsam:
                score -= LANGSAM_STRAFE
            if tiefe != "tief" and lat > 2 * VERSUCH_S[tiefe]:
                score -= 0.5                                                     # a routine reflection does not wait for a slow model while fast ones are left
            out.append((score, m, x["provider"]))
        out.sort(key=lambda t: (-t[0], t[1]))
        return [(m, p) for _s, m, p in out]

    def _reservieren(self, rang, tiefe, vermeiden):
        """pick the best candidate AND mark its provider as in use in one step, so two stages deciding at the same moment cannot both choose the same provider"""
        with self._l:
            cands = self._ordnen(rang, tiefe, vermeiden)
            if not cands:
                return None
            m, prov = cands[0]
            self.inflight[prov] = self.inflight.get(prov, 0) + 1
            self.zuletzt.setdefault(prov, []).append(self.clock())
            self.zuletzt[prov] = self.zuletzt[prov][-8:]
            return m, prov

    def limit(self, modell, tiefe, rest):
        """time limit of one attempt: for a model with a track record 2.5 x its own latency + 3 s (between MIN_LIMIT_S and the depth's maximum), else the depth's default; never more than the budget left"""
        with self._l:
            e = self.eigen.get(modell)
        t = min(VERSUCH_MAX[tiefe], max(MIN_LIMIT_S, 2.5 * e["lat"] + 3.0)) if e and e["ok"] >= 1 else VERSUCH_S[tiefe]
        return min(t, rest)

    def _merke(self, modell, prov, fehler, lat):
        """own track record: success -> latency EWMA; timeout / no JSON / server error -> counts as a failure (429 and auth say nothing about the model); a time-out demotes the provider for a while"""
        if fehler in ("429", "auth"):
            return
        with self._l:
            e = self.eigen.setdefault(modell, {"n": 0.0, "ok": 0.0, "lat": lat})
            e["n"] += 1
            if not fehler:
                e["lat"] = lat if e["ok"] == 0 else 0.6 * e["lat"] + 0.4 * lat
                e["ok"] += 1
            if e["n"] > 20:
                e["n"], e["ok"] = e["n"] / 2, e["ok"] / 2
            if fehler == "timeout":
                self.langsam[prov] = self.clock() + LANGSAM_S
            self._sichern()

    # ---- one reflection
    def denke(self, stufe, tiefe, system, prompt, parse, budget_s=None):
        """-> {erg, modell, anbieter, klasse, tiefe, versuche[], fallback(bool), rangliste, ms}. erg = parse(text) of the first model that answers usable JSON, else None (the caller then uses urteil_ohne_modell).
        parse(text) -> dict|None. Never raises."""
        t0 = self.clock()
        tiefe = tiefe if tiefe in KETTE else "mittel"
        budget = float(budget_s if budget_s is not None else BUDGET_S[tiefe])
        versuche, quelle_summe, tried = [], "leer", set()
        res = {"erg": None, "modell": "", "anbieter": "", "klasse": "", "tiefe": tiefe, "versuche": versuche, "fallback": False, "rangliste": "leer", "ms": 0}
        try:
            for kl in KETTE[tiefe]:
                rang, quelle = self.ranking(kl)
                if quelle != "leer":
                    quelle_summe = quelle if quelle_summe in ("leer", "frisch") else quelle_summe
                while True:
                    rest = budget - (self.clock() - t0)
                    if rest < MIN_VERSUCH_S:
                        raise _Ende()
                    pick = self._reservieren(rang, tiefe, tried)
                    if not pick:
                        break
                    m, prov = pick
                    tried.add(m)
                    v = self._versuch(stufe, kl, tiefe, m, prov, system, prompt, parse, self.limit(m, tiefe, rest))
                    versuche.append(v["telemetrie"])
                    if v["erg"] is not None:
                        res.update(erg=v["erg"], modell=m, anbieter=prov, klasse=kl)
                        raise _Ende()
        except _Ende:
            pass
        except Exception:                               # noqa: BLE001  the rotation itself must never take the stage down
            pass
        res["rangliste"] = quelle_summe
        res["fallback"] = res["erg"] is None
        res["ms"] = int((self.clock() - t0) * 1000)
        if res["fallback"]:
            self.stat["ohne_modell"] += 1
        with self._l:
            self.letzte[stufe] = {"ts": self.clock(), "tiefe": tiefe, "modell": res["modell"], "anbieter": res["anbieter"], "klasse": res["klasse"], "versuche": len(versuche),
                                  "fehler": [x["fehler"] for x in versuche if x.get("fehler")][-4:], "fallback": res["fallback"], "rangliste": quelle_summe, "ms": res["ms"]}
        return res

    def _versuch(self, stufe, klasse, tiefe, modell, prov, system, prompt, parse, timeout):
        t0 = self.clock()                               # the provider was marked in use by _reservieren
        self.stat["versuche"] += 1
        fehler, erg = "", None
        try:
            text = self.llm(modell, system, prompt, timeout, max_tokens=MAX_TOKENS.get(tiefe, 900))
            erg = parse(text)
            if erg is None:
                fehler = "kein_json"
        except Exception as e:                          # noqa: BLE001
            fehler = fehlerart(e)
        finally:
            with self._l:
                self.inflight[prov] = max(0, self.inflight.get(prov, 1) - 1)
        lat = self.clock() - t0
        self._merke(modell, prov, fehler, lat)
        if fehler:
            self.stat["fehler"][fehler] = self.stat["fehler"].get(fehler, 0) + 1
            self._kuehlen(modell, fehler)
        else:
            self.stat["erfolge"] += 1
            self._gut(modell)
        if self.lerne and fehler not in ("429", "auth"):             # a rate limit / key problem says nothing about the model's quality: the pool has its own breakers for those, we do not teach it a wrong lesson
            try:
                self.lerne(klasse, prov, modell, not fehler, lat)
            except Exception:                           # noqa: BLE001
                pass
        return {"erg": erg if not fehler else None, "telemetrie": {"stufe": stufe, "tiefe": tiefe, "klasse": klasse, "modell": modell, "anbieter": prov, "fehler": fehler, "ms": int(lat * 1000)}}

    def status(self):
        with self._l:
            return {"kuehl": self.kuehl_n(), "stat": dict(self.stat, fehler=dict(self.stat["fehler"])), "letzte": {k: dict(v) for k, v in self.letzte.items()},
                    "rangliste_alter_s": {k: int(self.clock() - ts) for k, (ts, _r) in self.rang.items()},
                    "eigen": {m: {"n": round(e["n"], 1), "ok": round(e["ok"], 1), "lat_s": round(e["lat"], 1)} for m, e in sorted(self.eigen.items(), key=lambda kv: -kv[1]["n"])[:12]}}
