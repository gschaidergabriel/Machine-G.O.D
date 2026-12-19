#!/usr/bin/env python3
"""mgd_thalamus_gate: the thalamus as its OWN GATE in front of the GWT router (spec: docs/72h/AMYGDALA-THALAMUS.md; tests: test_mgd_thalamus_gate.py).
Until now the only thalamus in the guest was the Okulus habituation gate (mgd_okulus_thalamus). This module is the workspace gating of machine-god-v1 `src/arbeitsraum/gating.rs`
(itself the original Frankenstein thalamus.py with two measured fixes: habituation recovers, burst/override only from real signals), constants and formulas unchanged:
  gain = base x (1 - 0.8 habit) x attention(mode) x vigilance(0.7..1.3) x novelty/burst (2.0 | 1 + .5 nov) x (1 + feedback) x (1 + min(.5 prediction error, .4)), clamp 0..1; below 0.25 a channel is not relayed.
`Gating` is the pure port (the reference); the Rust crate amythal (mgd_amythal.Gating) gives identical numbers and is used by `Gate` when the library loads.
`Gate` wraps a Router: `gate.post(...)` has the Router.post signature; a signal whose channel gain is under the relay threshold is dropped BEFORE the router (reason `thalamus`), except
(1) veto-lane signals (alarms, dead units, channel outages) from severity .5 and any signal from severity .8: never gated, they only feed the channel state (measured: gating alerts of lower rank lost real alerts, see docs/72h/AMYGDALA-THALAMUS.md), (2) kinds the table does not know.
Modes (flags dir ~/.machine-god/thalamus, env MGD_THALAMUS_GATE=off|shadow|active): AUS = off (pass-through), AKTIV file or env active = drops; default SHADOW (computes, counts and logs the would-be drops, passes everything).
Never stores raw text (hashes and numbers). Fails open: any error passes the signal through."""
import hashlib, json, math, os, threading, time
from dataclasses import dataclass

RELAY_SCHWELLE, WARMUP_CALLS, FEEDBACK_ZERFALL, FEEDBACK_BOOST, FEEDBACK_SUPPRESS = 0.25, 5, 0.87, 0.15, -0.05
EMA_ALPHA, ERHOLUNG_FAKTOR, OVERRIDE_COOLDOWN_S = 0.3, 4.0, 300.0
# channel order = gating::ALLE of the Rust crate: (name, base_gain, tau)
KANAELE = (("hardware", 0.5, 120.0), ("mood", 0.7, 300.0), ("user_presence", 0.9, 60.0), ("swarm", 0.05, 180.0), ("qr_coherence", 0.4, 180.0), ("perception_events", 0.6, 30.0),
           ("service_health", 0.5, 300.0), ("amygdala", 0.8, 60.0), ("acc_conflict", 0.6, 120.0), ("gedaechtnis", 0.7, 120.0), ("welt", 0.5, 300.0), ("ziele", 0.6, 120.0))
KANAL_IDX = {n: i for i, (n, _, _) in enumerate(KANAELE)}
MODI = ("chat_active", "idle_focus", "idle_diffuse", "consolidation", "reflecting", "gaming", "entity_session")
# attention weight per mode for the first nine channels (hardware, mood, user_presence, swarm, qr_coherence, perception_events, service_health, amygdala, acc_conflict); the last three weigh 1.0
GEWICHT = ((0.3, 1.3, 1.5, 0.05, 0.1, 0.8, 0.4, 1.2, 0.8), (0.6, 0.8, 1.0, 0.05, 0.6, 0.4, 0.5, 0.7, 0.8), (0.8, 0.7, 1.0, 0.05, 0.7, 0.7, 0.6, 0.6, 0.5), (0.2, 0.5, 1.2, 0.05, 0.3, 0.3, 0.3, 0.5, 0.4),
           (0.2, 1.0, 1.0, 0.05, 0.5, 0.2, 0.2, 0.8, 0.7), (0.8, 0.3, 0.5, 0.0, 0.0, 0.3, 0.3, 0.4, 0.2), (0.2, 1.2, 0.3, 0.05, 0.4, 0.3, 0.3, 0.9, 0.6))


def gewicht(modus, k):
    return GEWICHT[modus][k] if k < 9 else 1.0


def endgain(k, habit, burst, novelty, attention, vig_mod, feedback, pred_err):
    nb = 2.0 if burst else 1.0 + novelty * 0.5
    pred = 1.0 + min(pred_err * 0.5, 0.4)
    return max(0.0, min(1.0, KANAELE[k][1] * (1.0 - habit * 0.8) * attention * vig_mod * nb * (1.0 + feedback) * pred))


@dataclass
class Signal:
    kanal: int
    hash: int
    wert: float
    echtes_signal: bool = False
    override_grund: object = None


class _Z:
    __slots__ = ("habit", "last_relayed_hash", "last_relayed_value", "last_relayed_ts", "last_change_ts", "last_seen_ts", "gesehen", "predicted", "pred_err", "override_prev", "last_override_ts")

    def __init__(self):
        self.habit = self.last_relayed_value = self.last_relayed_ts = self.last_change_ts = self.last_seen_ts = self.predicted = self.pred_err = self.last_override_ts = 0.0
        self.last_relayed_hash = 0
        self.gesehen = self.override_prev = False


class Gating:
    """pure Python port of gating.rs (the reference for the native twin)"""
    def __init__(self, erholung=True, burst_streng=True):
        self.erholung, self.burst_streng = erholung, burst_streng
        self.z, self.fb, self.gate_count = {}, {}, 0

    def habituierung(self, k):
        z = self.z.get(k)
        return z.habit if z else 0.0

    def feedback_bias(self, k):
        return self.fb.get(k, 0.0)

    def rueckkanal(self, referenziert):
        for k in range(len(KANAELE)):
            if k in referenziert:
                self.fb[k] = FEEDBACK_BOOST
            elif self.feedback_bias(k) <= 0.0:
                self.fb[k] = FEEDBACK_SUPPRESS

    def _novelty(self, z, s, now):
        if z.last_relayed_hash == 0:
            return 1.0, False
        if s.hash == z.last_relayed_hash:
            return 0.0, False
        delta = abs(s.wert - z.last_relayed_value)
        since = now - z.last_relayed_ts
        stabil = s.echtes_signal if self.burst_streng else now - z.last_change_ts < 2.0
        burst = stabil and since > 120.0 and delta > 0.15
        return min(delta * 2.0 + min(since / 300.0, 1.0) * 0.3, 1.0), burst

    def _habituieren(self, z, s, tau, now):
        dt = max(now - z.last_seen_ts, 0.0) if z.gesehen else 0.0
        if z.last_relayed_hash == 0:
            pass
        elif s.hash != z.last_relayed_hash:
            z.habit *= 0.5
            z.last_change_ts = now
        elif dt > 0.0 and tau > 0.0:
            expo = min(dt, tau) if self.erholung else dt
            z.habit = 1.0 - (1.0 - z.habit) * math.exp(-expo / tau)
        if self.erholung and dt > 0.0 and tau > 0.0:
            z.habit *= math.exp(-dt / (ERHOLUNG_FAKTOR * tau))

    def gate(self, now, modus, vigilanz, signale):
        """-> {"warmup": bool, "gains": [(kanal, gain)], "bursts": [kanal], "overrides": [kanal]}; modus = index into MODI"""
        self.gate_count += 1
        warmup = self.gate_count <= WARMUP_CALLS
        self.fb = {k: v * FEEDBACK_ZERFALL for k, v in self.fb.items() if abs(v * FEEDBACK_ZERFALL) >= 0.005}
        vig_mod = 1.0 + max(-1.0, min(1.0, vigilanz)) * 0.3
        res = {"warmup": warmup, "gains": [], "bursts": [], "overrides": []}
        for s in signale:
            fb = self.feedback_bias(s.kanal)
            z = self.z.setdefault(s.kanal, _Z())
            neu_w, burst = self._novelty(z, s, now)
            if burst:
                res["bursts"].append(s.kanal)
            self._habituieren(z, s, KANAELE[s.kanal][2], now)
            z.pred_err = abs(s.wert - z.predicted)
            z.predicted += EMA_ALPHA * (s.wert - z.predicted)
            override_aktiv = False
            if s.override_grund is not None:
                flanke = (not z.override_prev) and now - z.last_override_ts >= OVERRIDE_COOLDOWN_S
                if not self.burst_streng or (s.echtes_signal and flanke):
                    override_aktiv = True
                    z.last_override_ts = now
                    res["overrides"].append(s.kanal)
            z.override_prev = s.override_grund is not None
            gain = 1.0 if (warmup or override_aktiv) else endgain(s.kanal, z.habit, burst, neu_w, gewicht(modus, s.kanal), vig_mod, fb, z.pred_err)
            if gain >= RELAY_SCHWELLE:
                z.last_relayed_hash, z.last_relayed_value, z.last_relayed_ts = s.hash, s.wert, now
            z.last_seen_ts, z.gesehen = now, True
            res["gains"].append((s.kanal, gain))
        return res


# ---------------------------------------------------------------- the gate in front of the router
KIND_KANAL = {"immune.unit_down": "service_health", "kanal.ausfall": "service_health", "kanal.zustand": "service_health", "omni.backend": "service_health", "connector.changed": "service_health",
              "epq.mood": "mood", "retina.percept": "perception_events", "okulus.urteil": "perception_events", "okulus.kopf": "perception_events", "okulus.aussen": "perception_events", "okulus.inhalt": "perception_events", "vorstufe.package": "gedaechtnis",
              "vorraum.vorbereitung": "welt", "cdaemon.workspace": "ziele", "cdaemon.reflection": "ziele", "acc.conflict": "acc_conflict", "amygdala.alarm": "amygdala", "amygdala.prio": "amygdala"}
VETO_MIN_SEV = {"immune.unit_down": 0.5, "kanal.ausfall": 0.5, "amygdala.alarm": 0.5}     # router lane veto: from this severity on these kinds are never gated (below it they are recoveries / all-clears)
EXEMPT_SEV, CHAT_WINDOW_S = 0.8, 120.0                                                      # and ANY kind from severity .8 on (the router's interrupt level)
# E-PQ events of the thalamus (v7 omega_thalamus*.go, donor thalamic_overload / thalamic_deprivation), scaled to a router stream: overload = >= 3 distinct channels with gain > .7 inside 60 s (cooldown 300 s);
# deprivation = the last 12 gated signals relayed < 20 % (checked on 5 consecutive signals, cooldown 2 h)
MAX_ENGINES = 300
OVERLOAD_CHANNELS, OVERLOAD_GAIN, OVERLOAD_WINDOW_S, OVERLOAD_COOLDOWN_S = 3, 0.7, 60.0, 300.0
DEPRIV_WINDOW, DEPRIV_RELAY, DEPRIV_STREAK, DEPRIV_COOLDOWN_S = 12, 0.2, 5, 7200.0      # cooldown 2 h as v7 thalamus_v2 (a calm stream is not an emergency)


def _h64(s):
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).digest(), "little") or 1


class Gate:
    def __init__(self, router, clock=time.time, flags_dir=None, native=False, vigilance=None, per_source=True, epq_sink=None, profile=None):
        self.router, self.clock, self.vigilance, self.epq_sink = router, clock, vigilance, epq_sink
        self.win, self.recent_relay, self.low_streak, self.last_over, self.last_depr = [], [], 0, -1e9, -1e9
        self.flags = flags_dir or os.path.join(os.path.expanduser("~"), ".machine-god", "thalamus")
        self.per_source, self.native, self._lock = per_source, bool(native), threading.RLock()
        self.engines, self.last_user = {}, -1e9
        self.stats = {"seen": 0, "relayed": 0, "dropped": 0, "would_drop": 0, "exempt": 0, "unmapped": 0, "errors": 0, "overload": 0, "deprivation": 0, "epq_fired": 0}
        self.by_kind, self.log = {}, []
        self.by_reason, self._src, self._prof, self._prof_chk, self._prof_mt = {}, {}, None, -1e9, None
        if profile is not None:
            self._prof, self._prof_mt = self._clean_profile(profile), "explicit"

    # ---- calibration profile (cal2): optional, backwards compatible. No profile = exactly the behaviour of the first gate.
    # {"name": ..., "transition_kinds": [kinds], "heartbeat_s": {kind: seconds}, "veto_min_sev": {kind: sev}}
    #   transition_kinds: a CHANGED value/text of the same source (e.g. unit red -> green, channel back) is never gated (a state change is news, also a recovery below the veto severity)
    #   heartbeat_s: an identical repeat is let through once per this many seconds (freshness for state consumers, must stay below the kind's router TTL)
    #   veto_min_sev: extra kinds that are never gated from this severity on (added to VETO_MIN_SEV)
    # loaded from env MGD_THALAMUS_PROFILE (path) or <flags>/profile.json, re-checked every 10 s (mtime), file removed = back to no profile
    @staticmethod
    def _clean_profile(p):
        if not isinstance(p, dict):
            return None
        hb = {}
        for k, v in (p.get("heartbeat_s") or {}).items():
            try:
                if float(v) > 0:
                    hb[str(k)] = float(v)
            except (TypeError, ValueError):
                pass
        vm = {}
        for k, v in (p.get("veto_min_sev") or {}).items():
            try:
                vm[str(k)] = min(1.0, max(0.0, float(v)))
            except (TypeError, ValueError):
                pass
        return {"name": str(p.get("name", "profile")), "transition_kinds": frozenset(str(x) for x in (p.get("transition_kinds") or [])), "heartbeat_s": hb, "veto_min_sev": vm}

    def _profile(self):
        if self._prof is not None and self._prof_mt == "explicit":
            return self._prof
        now = time.time()
        if now - self._prof_chk < 10.0:
            return self._prof
        self._prof_chk = now
        path = os.environ.get("MGD_THALAMUS_PROFILE", "").strip() or os.path.join(self.flags, "profile.json")
        try:
            mt = os.stat(path).st_mtime
        except OSError:
            self._prof, self._prof_mt = None, None
            return None
        if mt != self._prof_mt:
            try:
                with open(path, encoding="utf-8") as f:
                    self._prof = self._clean_profile(json.load(f))
            except Exception:                                                 # noqa: BLE001
                self._prof = None
            self._prof_mt = mt
        return self._prof

    def mode(self):
        env = os.environ.get("MGD_THALAMUS_GATE", "").strip().lower()
        if env in ("0", "off", "aus", "false") or os.path.exists(os.path.join(self.flags, "AUS")):
            return "aus"
        if env == "active" or (env != "shadow" and os.path.exists(os.path.join(self.flags, "AKTIV"))):
            return "active"
        return "shadow"

    def touch_user(self, now=None):
        """the user spoke: chat_active attention for CHAT_WINDOW_S"""
        self.last_user = self.clock() if now is None else float(now)

    def _engine(self, key):
        e = self.engines.get(key)
        if e is None:
            if self.native:
                try:
                    import mgd_amythal
                    e = mgd_amythal.Gating() if mgd_amythal.available() else Gating()
                except Exception:                                             # noqa: BLE001
                    e = Gating()
            else:
                e = Gating()
            self.engines[key] = e
        return e

    def decide(self, kind, key, text, sev, value=None, now=None):
        """-> dict(relay, gain, kanal, reason) without touching the router"""
        now = self.clock() if now is None else float(now)
        kn = KIND_KANAL.get(kind)
        if kn is None:
            self.stats["unmapped"] += 1
            return {"relay": True, "gain": 1.0, "kanal": None, "reason": "unmapped"}
        k = KANAL_IDX[kn]
        try:
            sev = min(1.0, max(0.0, float(sev)))
        except (TypeError, ValueError):
            sev = 0.0
        prof = self._profile()
        vmin = VETO_MIN_SEV.get(kind)
        if prof and kind in prof["veto_min_sev"]:
            vmin = prof["veto_min_sev"][kind] if vmin is None else min(vmin, prof["veto_min_sev"][kind])
        veto = sev >= EXEMPT_SEV or (vmin is not None and sev >= vmin)
        modus = 0 if now - self.last_user <= CHAT_WINDOW_S else 1
        try:
            vig = float(self.vigilance()) if self.vigilance else 0.0
        except Exception:                                                     # noqa: BLE001
            vig = 0.0
        h = _h64("%s|%s|%s" % (kind, key, value if value is not None else text))
        with self._lock:
            ek = ("%s|%s" % (kind, key)) if self.per_source else "all"
            if ek not in self.engines and len(self.engines) >= MAX_ENGINES:
                old_k = next(iter(self.engines))
                self.engines.pop(old_k)                                          # bounded: the oldest source state goes (it starts with a warm-up again)
                self._src.pop(old_k, None)
            eng = self._engine(ek)
            src = self._src.get(ek)
            trans = bool(prof and kind in prof["transition_kinds"] and src is not None and src[0] != h)
            echt, ovr = (sev >= 0.5 or veto or trans), (veto or trans)
            if isinstance(eng, Gating):
                r = eng.gate(now, modus, vig, [Signal(k, h, sev, echtes_signal=echt, override_grund="veto" if ovr else None)])
                gain = r["gains"][0][1]
            else:
                _w, out = eng.gate(now, modus, vig, [(k, h, sev, (1 if echt else 0) | (2 if ovr else 0))])
                gain = out[0][0]
            relay, reason = gain >= RELAY_SCHWELLE, "gain"
            if veto:
                relay, reason = True, "veto-exempt"
            elif prof and not relay:
                hb = prof["heartbeat_s"].get(kind)
                if trans:
                    relay, reason = True, "transition"
                elif hb and src is not None and now - src[1] >= hb:
                    relay, reason = True, "heartbeat"
            self._src[ek] = [h, now if relay else (src[1] if src else -1e9)]
        return {"relay": relay, "gain": gain, "kanal": kn, "reason": reason}

    def _epq(self, mode, now, kanal, gain, relayed):
        """thalamic_overload / thalamic_deprivation: counted always (not in AUS), fired into the E-PQ sink only in active mode"""
        self.win = [w for w in self.win if now - w[0] <= OVERLOAD_WINDOW_S] + [(now, kanal, gain)]
        high = {k for _, k, g in self.win if g > OVERLOAD_GAIN}
        fire = []
        if len(high) >= OVERLOAD_CHANNELS and now - self.last_over >= OVERLOAD_COOLDOWN_S:
            self.last_over = now
            self.stats["overload"] += 1
            fire.append("thalamic_overload")
        self.recent_relay = (self.recent_relay + [1 if relayed else 0])[-DEPRIV_WINDOW:]
        if len(self.recent_relay) >= DEPRIV_WINDOW and sum(self.recent_relay) / len(self.recent_relay) < DEPRIV_RELAY:
            self.low_streak += 1
            if self.low_streak >= DEPRIV_STREAK and now - self.last_depr >= DEPRIV_COOLDOWN_S:
                self.last_depr = now
                self.stats["deprivation"] += 1
                fire.append("thalamic_deprivation")
        else:
            self.low_streak = 0
        if mode == "active" and self.epq_sink:
            for ev in fire:
                try:
                    self.epq_sink(ev, "neutral")
                    self.stats["epq_fired"] += 1
                except Exception:                                             # noqa: BLE001
                    self.stats["errors"] += 1

    def post(self, system, kind, key, text, severity=0.0, value=None):
        """Router.post signature; fail open"""
        mode = self.mode()
        if mode == "aus":
            return self.router.post(system, kind, key, text, severity, value)
        try:
            d = self.decide(kind, key, text, severity, value)
        except Exception:                                                     # noqa: BLE001
            self.stats["errors"] += 1
            return self.router.post(system, kind, key, text, severity, value)
        self.stats["seen"] += 1
        if d["reason"] != "unmapped":
            try:
                self._epq(mode, self.clock(), d["kanal"], d["gain"], d["relay"])
            except Exception:                                                 # noqa: BLE001
                self.stats["errors"] += 1
        bk = self.by_kind.setdefault(kind, {"seen": 0, "dropped": 0})
        bk["seen"] += 1
        self.by_reason[d["reason"]] = self.by_reason.get(d["reason"], 0) + 1
        if d["reason"] == "veto-exempt":
            self.stats["exempt"] += 1
        if not d["relay"]:
            self.stats["would_drop" if mode == "shadow" else "dropped"] += 1
            bk["dropped"] += 1
            self.log = (self.log + [{"t": round(self.clock()), "kind": kind, "gain": round(d["gain"], 3), "mode": mode}])[-40:]
            if mode == "active":
                return {"accepted": False, "reason": "thalamus", "sig": 0.0, "seq": 0}
        else:
            self.stats["relayed"] += 1
        return self.router.post(system, kind, key, text, severity, value)

    def feedback(self, cited_ids):
        """top-down: ids of the signals the answer used ('sig:<kind>:<key>') -> channels referenced get +.15, the others -.05"""
        mask = set()
        for i in cited_ids or []:
            if isinstance(i, str) and i.startswith("sig:"):
                kn = KIND_KANAL.get(i.split(":", 2)[1])
                if kn:
                    mask.add(KANAL_IDX[kn])
        with self._lock:
            for eng in self.engines.values():
                if isinstance(eng, Gating):
                    eng.rueckkanal(mask)
                else:
                    eng.rueckkanal(sum(1 << k for k in mask))

    def __getattr__(self, name):                       # everything else (inbox, absorb, cycle ...) is the router's
        if name.startswith("__") or name in ("router",):
            raise AttributeError(name)
        return getattr(self.router, name)

    def gate_status(self):
        """the gate's own counters (the router's status() stays reachable through the proxy)"""
        with self._lock:
            return dict(self.stats, mode=self.mode(), engines=len(self.engines), native=any(not isinstance(e, Gating) for e in self.engines.values()), by_kind={k: dict(v) for k, v in self.by_kind.items()}, by_reason=dict(self.by_reason), profile=(self._prof or {}).get("name"), recent=list(self.log[-10:]))
