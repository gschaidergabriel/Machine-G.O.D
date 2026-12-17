#!/usr/bin/env python3
"""mgd_okulus_thalamus: the thalamus of Okulus as the HOST original has it (~/okulus/okulus_vorstufe.py), now stdlib-only (the host version needs numpy).
Same algorithm and the same constants, not an approximation:
  - HashEncoder = smallH `memory/embed.py` (sha256 f9471b0e...): signed feature hashing (crc32) over words (w:), char 3/4/5-grams (c3:/c4:/c5:, weight 0.35) and bigrams (b:, weight 0.6), 384 dims, L2-normalised;
  - GainCtl GC1 = smallH `thalamus/gainctl.py` (sha256 de2fb713...), itself a port of OrganKit OK-2 (omega_kit_gainctl.go): EMA baseline + robust z (MAD), adaptation h that rises while a channel keeps being
    relayed unchanged, burst (|z| >= burst_z) always relays and dishabituates;
  - channel configs and the Kopplung table (Sehen x Hoeren) of okulus_vorstufe.py, unchanged.
Added on top (not in the host original): channel `kamera_neu` (same config as `sicht_neu`) over the camera lines alone, so a quiet camera cannot hide behind screen text and the other way round.
smallH: Gabriel Gschaider, MIT. No wall clock inside (`jetzt` is passed), no I/O, no network, never sound or image. Errors -> (state, None): Okulus then thinks as if there were no thalamus."""
import math, zlib
from dataclasses import dataclass, asdict, fields

DIM, TAU_EMA_S, KEIN_REFRESH = 384, 90.0, 1e12
NAMEN = {"sicht_neu": "Sicht-Neuheit", "kamera_neu": "Kamera-Neuheit", "hoer_abw": "Gehoer-Abweichung", "hoer_n30": "Hoer-Ereignisse/30min"}


# ---- HashEncoder (smallH memory/embed.py) -------------------------------------------------
import re
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def encode(text, dim=DIM):
    v = [0.0] * dim

    def add(feat, weight):
        h = zlib.crc32(feat.encode("utf-8"))
        v[h % dim] += (1.0 if (h >> 16) & 1 else -1.0) * weight
    words = _TOKEN.findall((text or "").lower())
    for w in words:
        add("w:" + w, 1.0)
        padded = "<%s>" % w
        for n in (3, 4, 5):
            if len(padded) < n:
                continue
            for i in range(len(padded) - n + 1):
                add("c%d:%s" % (n, padded[i:i + n]), 0.35)
    for a, b in zip(words, words[1:]):
        add("b:%s_%s" % (a, b), 0.6)
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 0.0 else v


_CACHE = {}


def _vek(t):
    if t not in _CACHE:
        if len(_CACHE) > 16:
            _CACHE.clear()
        _CACHE[t] = encode(t)                           # the same text every 30 s: encode once
    return _CACHE[t]


def neuheit(vec, ema):
    """1 - cosine (ema is renormalised). identical text = 0, a completely different one up to ~1. None while there is no (matching) average yet."""
    if not ema or len(ema) != len(vec):
        return None
    n = math.sqrt(sum(x * x for x in ema))
    if n <= 0.0:
        return None
    return max(0.0, 1.0 - sum(a * b for a, b in zip(vec, ema)) / n)


# ---- GainCtl (smallH thalamus/gainctl.py, GC0/GC1 only; GC2 is not used by Okulus) --------------
@dataclass
class Cfg:
    tau_baseline: float = 300.0
    tau_attack: float = 60.0
    tau_release: float = 300.0
    h_max: float = 0.9
    relay_z: float = 1.5
    burst_z: float = 4.0
    refresh: float = 300.0
    mad_floor: float = 0.02


@dataclass
class State:
    init: bool = False
    baseline: float = 0.0
    mad: float = 0.0
    adapt: float = 0.0
    since_relay: float = 0.0
    relays: int = 0
    suppressed: int = 0
    bursts: int = 0
    steps: int = 0


def step(c, r, x, dt):
    """GC1 transition (omega_kit_gainctl.go:124-217, line by line as in smallH). -> (state, {y,z,relay,burst})"""
    r.steps += 1
    dt = dt if (dt is not None and dt >= 0 and not math.isnan(dt) and not math.isinf(dt)) else 0.0
    if dt > 0:
        r.adapt *= math.exp(-dt / c.tau_release)
        r.since_relay += dt
    if x is None or math.isnan(x) or math.isinf(x):
        return r, {"y": 0.0, "z": 0.0, "relay": False, "burst": False}
    if not r.init:
        r.init, r.baseline, r.mad, r.relays, r.since_relay = True, x, c.mad_floor, r.relays + 1, 0.0
        return r, {"y": 0.0, "z": 0.0, "relay": True, "burst": False}
    z = (x - r.baseline) / max(r.mad, c.mad_floor)
    az = abs(z)
    relay_z = c.relay_z / (1.0 - r.adapt) if r.adapt > 0 else c.relay_z      # a habituated channel needs a bigger change
    burst = az >= c.burst_z
    relay, refreshed = burst or az >= relay_z, False
    if not relay and c.refresh > 0 and r.since_relay >= c.refresh:
        relay = refreshed = True
    y = math.tanh(az / c.burst_z) * (1.0 - r.adapt)
    if burst:
        r.bursts += 1
        r.adapt = 0.0                                                          # a change dishabituates
    elif relay and not refreshed:
        r.adapt += (c.h_max - r.adapt) * (1.0 - math.exp(-dt / c.tau_attack))  # relayed and (per the baseline) unchanged: habituate toward h_max
    r.adapt = min(c.h_max, max(0.0, r.adapt))
    if relay:
        r.relays, r.since_relay = r.relays + 1, 0.0
    else:
        r.suppressed += 1
    if dt > 0:                                                                 # baseline/MAD follow by EMA, after the decision
        a = 1.0 - math.exp(-dt / c.tau_baseline)
        r.mad += a * (1.4826 * abs(x - r.baseline) - r.mad)
        r.baseline += a * (x - r.baseline)
    return r, {"y": y, "z": z, "relay": relay, "burst": burst}


CFG = {
    "sicht_neu": Cfg(tau_baseline=900.0, tau_attack=120.0, tau_release=600.0, relay_z=3.0, burst_z=6.0, mad_floor=0.04, refresh=KEIN_REFRESH),
    "kamera_neu": Cfg(tau_baseline=900.0, tau_attack=120.0, tau_release=600.0, relay_z=3.0, burst_z=6.0, mad_floor=0.04, refresh=KEIN_REFRESH),
    "hoer_abw": Cfg(tau_baseline=900.0, tau_attack=120.0, tau_release=600.0, relay_z=3.0, burst_z=6.0, mad_floor=0.6, refresh=KEIN_REFRESH),
    "hoer_n30": Cfg(tau_baseline=1800.0, tau_attack=300.0, tau_release=900.0, relay_z=3.0, burst_z=6.0, mad_floor=1.5, refresh=KEIN_REFRESH),
}
_FIELDS = {f.name for f in fields(State)}


def neuer_zustand():
    return {"ts": None, "ema": None, "ema_k": None, "kan": {k: asdict(State()) for k in CFG}}


def koppeln(kan):
    """Sehen x Hoeren from the channel numbers alone (no model): both deviate / only sight / only hearing / both usual / one sense missing."""
    def abw(ks):
        return any(k in kan and (kan[k]["relay"] or kan[k]["burst"]) for k in ks)
    hat_s, hat_h = bool({"sicht_neu", "kamera_neu"} & set(kan)), bool({"hoer_abw", "hoer_n30"} & set(kan))
    s, h = abw(("sicht_neu", "kamera_neu")), abw(("hoer_abw", "hoer_n30"))
    if not hat_s and not hat_h:
        art = "keine"
    elif not hat_h:
        art = "nur_sicht_da"
    elif not hat_s:
        art = "nur_gehoer_da"
    elif s and h:
        art = "beide_abweichend"
    elif s:
        art = "nur_sicht_abweichend"
    elif h:
        art = "nur_gehoer_abweichend"
    else:
        art = "beide_ueblich"
    return {"art": art, "sicht_abw": bool(s), "gehoer_abw": bool(h), "text": art.replace("_", " ")}


def _ema(z, key, vec, a):
    e0 = z[key] if z.get(key) and len(z[key]) == len(vec) else vec
    e1 = [(1.0 - a) * p + a * q for p, q in zip(e0, vec)]
    n = math.sqrt(sum(x * x for x in e1))
    z[key] = [round(x / n, 5) for x in e1] if n > 0 else e1


def schritt(zustand, r, g, jetzt, normal=None, kamera_text=None):
    """One thalamus step. zustand=None -> fresh. r={'text'} or None, g={'zahlen':{abw,db,n30}} or None, kamera_text = the camera lines alone (str) or None.
    -> (new_state, result|None); result: bedeutsam, burst, lernt, kanaele{k:{x,z,relay,burst,y}}, kopplung{art,...}, text. Never raises (-> (zustand, None))."""
    try:
        z = zustand if (isinstance(zustand, dict) and "kan" in zustand) else neuer_zustand()
        for k in CFG:
            z["kan"].setdefault(k, asdict(State()))
        dt = None if z.get("ts") is None else max(0.0, float(jetzt) - float(z["ts"]))
        a = 1.0 if dt is None else 1.0 - math.exp(-dt / TAU_EMA_S)
        xs = {}
        for key, ema_key, text in (("sicht_neu", "ema", (r or {}).get("text")), ("kamera_neu", "ema_k", kamera_text)):
            if text and str(text).strip():
                vec = _vek(normal(text) if normal else text)
                xs[key] = neuheit(vec, z.get(ema_key))
                _ema(z, ema_key, vec, 1.0 if z.get(ema_key) is None else a)
        zahlen = (g or {}).get("zahlen") or {}
        if zahlen.get("abw") is not None:
            xs["hoer_abw"] = float(zahlen["abw"])
        if zahlen.get("n30") is not None:
            xs["hoer_n30"] = float(zahlen["n30"])
        kan, bedeutsam, burst, lernt = {}, False, False, False
        for k, x in xs.items():
            if x is None:
                continue
            st = State(**{f: v for f, v in (z["kan"].get(k) or {}).items() if f in _FIELDS})   # old/foreign keys (the earlier stdlib approximation stored mean/var/n) are ignored
            ers = st.steps == 0
            st, o = step(CFG[k], st, x, dt if dt is not None else 0.0)
            z["kan"][k] = asdict(st)
            kan[k] = {"x": round(x, 4), "z": round(o["z"], 2), "relay": bool(o["relay"] and not ers), "burst": bool(o["burst"]), "y": round(o["y"], 3)}
            lernt = lernt or st.steps < 3             # the first steps per channel: no normality yet -> never filter out
            burst = burst or o["burst"]
            bedeutsam = bedeutsam or o["burst"] or (o["relay"] and not ers)
        z["ts"] = float(jetzt)
        if not kan:
            return z, None
        bedeutsam = bedeutsam or lernt
        kopplung = koppeln(kan)
        teile = ["%s %.2f (z %+.1f%s)" % (NAMEN[k], v["x"], v["z"], ", BURST" if v["burst"] else (", Relais" if v["relay"] else ", gewoehnt/ueblich")) for k, v in kan.items()]
        text = ("Vorstufe (smallH-Thalamus, nur Zahlen; z = Abstand von der gelernten Normalitaet, BURST = deutlich anders, 'ueblich' = Rauschen): " + "; ".join(teile)
                + ("; Normalitaet wird noch gelernt" if lernt else "") + "; Kopplung Sehen x Hoeren: " + kopplung["text"])
        return z, {"bedeutsam": bool(bedeutsam), "burst": bool(burst), "lernt": bool(lernt), "kanaele": kan, "text": text, "kopplung": kopplung}
    except Exception:                                  # noqa: BLE001
        return zustand, None
