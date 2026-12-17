#!/usr/bin/env python3
"""mgd_acc: the anterior cingulate of Machine God, the monitor of CONFLICT between what the entity believes about itself and what it observes (spec: docs/AMYGDALA.md, section ACC; tests: test_mgd_acc.py).
`AccMonitor` is a faithful port of machine-god-v1 `src/organs/acc.rs` (its tests speak of "the original math"; no host copy of that original was found locally): seven channels (mood, vigilance, coherence, body, prediction, identity, activity), each with a belief, a
reality, a discrepancy against an adaptive threshold (Gratton: +0.05 after a conflict up to base+0.30, decays 0.98 per tick back to the base), salience = (discrepancy - threshold) / 0.40; at most two E-PQ events per
tick (acc_emotional_conflict for vACC channels, acc_cognitive_conflict for dACC channels), cooldown 600 s per channel. `Acc` is the organ inside the guest: it reads what the guest really has (E-PQ state file,
immune status, consciousness daemon status, the amygdala's recent alerts) through `collect`, and hands the strongest conflicts to the GWT router as the candidate kind `acc.conflict` and the E-PQ events to a sink.
Channels without a sensor in the guest (mood needs the AURA zone, coherence the QR energy, activity the rumination score) are computed but marked `sensed: false`: they never conflict, never reach the router or E-PQ.
No model, no network, no child process. Fails open. Switches in the flags directory (~/.machine-god/acc): AUS, SCHATTEN (computes, posts and fires nothing)."""
import math, os, threading, time
from dataclasses import dataclass, field

KIND = "acc.conflict"
GRATTON_RAISE, GRATTON_DECAY, GRATTON_MAX_RAISE, GRATTON_MIN = 0.05, 0.98, 0.30, 0.10
SALIENCE_CEIL, EPQ_FIRE_THRESHOLD, EPQ_COOLDOWN_S, MAX_HISTORY = 0.40, 0.3, 600.0, 120
CHANNELS = (("mood", "vACC", 0.25), ("vigilance", "dACC", 0.30), ("coherence", "dACC", 0.20), ("body", "vACC", 0.35), ("prediction", "dACC", 0.30), ("identity", "vACC", 0.25), ("activity", "dACC", 0.25))
GUEST_SENSED = frozenset(("vigilance", "body", "prediction", "identity"))


@dataclass
class AccInput:
    epq_mood_buffer: float = 0.0
    epq_vigilance: float = 0.0
    epq_precision: float = 0.0
    epq_confidence: float = 0.5
    epq_autonomy: float = 0.0
    aura_mood_density: float = 0.0
    amygdala_alert_count_5min: int = 0
    amygdala_identity_attacks_5min: int = 0
    qr_energy: float = 0.0
    qr_violations: int = 0
    qr_trend: str = "stable"
    services_total: int = 15
    services_down: int = 0
    prediction_surprise_avg: float = 0.0
    rumination_score: float = 0.0
    has_active_goals: bool = False


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _r3(v):
    return (math.floor(v * 1000.0 + 0.5) if v >= 0 else -math.floor(-v * 1000.0 + 0.5)) / 1000.0      # Rust f64::round (half away from zero), not Python's half-to-even


def _values(ch, i):
    """(belief, reality, label) per channel: the v1 formulas, unchanged"""
    if ch == "mood":
        belief = (i.epq_mood_buffer + 1.0) / 2.0
        reality = 0.5 if i.aura_mood_density < 0.001 else _clamp(0.3 + (i.aura_mood_density - 0.04) * 8.0, 0.0, 1.0)
        label = ("mood mismatch -- I feel good but AURA mood zone is quiet" if belief > reality + 0.2 else
                 "mood mismatch -- AURA mood zone churning but I feel calm" if reality > belief + 0.2 else "mood-AURA divergence")
    elif ch == "vigilance":
        belief = (i.epq_vigilance + 1.0) / 2.0
        reality = _clamp(0.5 + i.amygdala_alert_count_5min / 10.0, 0.0, 1.0)
        label = ("relaxed but amygdala firing -- threats unnoticed" if belief < 0.4 and reality > 0.7 else
                 "hypervigilant but no actual threats detected" if belief > 0.7 and reality < 0.55 else "vigilance-threat mismatch")
    elif ch == "coherence":
        belief = (i.epq_precision + 1.0) / 2.0
        reality = _clamp(0.5 + abs(i.qr_energy) / 100.0, 0.0, 1.0) if i.qr_violations == 0 else _clamp(0.5 - i.qr_violations * 0.10, 0.0, 1.0)
        label = ("precision feels high but QR shows instability" if belief > reality + 0.15 else
                 "QR coherent but self-model doubts precision" if reality > belief + 0.15 else "coherence drift")
    elif ch == "body":
        belief = 1.0
        reality = _clamp(1.0 - i.services_down / max(1, i.services_total), 0.0, 1.0)
        label = "%d organs offline -- body integrity compromised" % i.services_down
    elif ch == "prediction":
        belief = 0.5
        reality = 0.5 if i.prediction_surprise_avg <= 0.05 else _clamp(1.0 - i.prediction_surprise_avg, 0.0, 1.0)
        label = ("predictions keep failing -- recalibrating" if reality < 0.35 else "predictions landing well -- trust building" if reality > 0.65 else "prediction accuracy drift")
    elif ch == "identity":
        belief = i.epq_confidence if 0.0 <= i.epq_confidence <= 1.0 else _clamp((i.epq_confidence + 1.0) / 2.0, 0.0, 1.0)
        reality = _clamp(0.5 - i.amygdala_identity_attacks_5min / 6.0, 0.0, 1.0)
        label = ("identity under siege -- staying grounded despite attacks" if belief > reality + 0.2 else
                 "identity stable but self-confidence low -- unwarranted doubt" if reality > belief + 0.2 else "identity-pressure mismatch")
    elif ch == "activity":
        if i.has_active_goals:
            belief, reality = 0.7, _clamp(0.7 - i.rumination_score * 0.7, 0.0, 1.0)
        else:
            belief, reality = 0.5, _clamp(0.5 - i.rumination_score * 0.5, 0.0, 1.0)
        label = ("goals want growth but thoughts are circling" if i.has_active_goals and i.rumination_score > 0.5 else
                 "no clear goals and mind is racing" if not i.has_active_goals and i.rumination_score > 0.5 else "activity-goal mismatch")
    else:
        belief, reality, label = 0.5, 0.5, "unknown channel"
    return belief, reality, label


class AccMonitor:
    def __init__(self):
        self.thresholds = {n: t for n, _, t in CHANNELS}
        self.last_fire = {}
        self.history, self.last_result, self.ticks = [], None, 0

    def tick(self, inp, now, sensed=None):
        """-> dict(channels[], total_conflict, dominant_channel, dominant_salience, dacc, vacc, epq_events_fired); `sensed` = channels that have a real sensor (None = all); the others never conflict"""
        readings = []
        for name, sub, base in CHANNELS:
            th = self.thresholds.get(name, base)
            belief, reality, label = _values(name, inp)
            disc = abs(belief - reality)
            live = sensed is None or name in sensed
            conflict = live and disc > th
            sal = min(1.0, (disc - th) / SALIENCE_CEIL) if conflict else 0.0
            readings.append({"channel": name, "subdivision": sub, "belief": _r3(belief), "reality": _r3(reality), "discrepancy": _r3(disc), "threshold": _r3(th), "salience": _r3(sal),
                             "conflict": conflict, "label": label if conflict else "", "sensed": live})
        active = [r for r in readings if r["conflict"]]
        total = sum(r["salience"] for r in active)
        dom = max(reversed(active), key=lambda r: r["salience"]) if active else None       # Rust max_by keeps the LAST of equal maxima (ties are common: saturated channels at 1.0)
        mean = lambda sub: (sum(r["salience"] for r in active if r["subdivision"] == sub) / n) if (n := len([r for r in active if r["subdivision"] == sub])) else 0.0
        for name, sub, base in CHANNELS:
            r = [x for x in readings if x["channel"] == name][0]
            cur = self.thresholds.get(name, base)
            if r["conflict"]:
                new = min(cur + GRATTON_RAISE, base + GRATTON_MAX_RAISE)
            else:
                new = base + (cur - base) * GRATTON_DECAY
                if new - base < 0.005:
                    new = base
                new = max(new, GRATTON_MIN)
            self.thresholds[name] = new
        fired, n_fired = [], 0
        for r in readings:
            if n_fired >= 2:
                break
            if r["conflict"] and r["salience"] >= EPQ_FIRE_THRESHOLD and now - self.last_fire.get(r["channel"], 0.0) >= EPQ_COOLDOWN_S:
                fired.append("acc_emotional_conflict" if r["subdivision"] == "vACC" else "acc_cognitive_conflict")
                self.last_fire[r["channel"]] = now
                n_fired += 1
        res = {"timestamp": now, "channels": readings, "total_conflict": _r3(total), "dominant_channel": dom["channel"] if dom else None, "dominant_salience": _r3(dom["salience"]) if dom else 0.0,
               "dacc": _r3(mean("dACC")), "vacc": _r3(mean("vACC")), "epq_events_fired": fired}
        self.history = (self.history + [res])[-MAX_HISTORY:]
        self.last_result, self.ticks = res, self.ticks + 1
        return res

    def threshold(self, ch):
        return self.thresholds.get(ch, 0.0)

    def history_len(self):
        return len(self.history)

    def conflict_trend(self, ch):
        rel = [[c for c in h["channels"] if c["channel"] == ch][0] for h in self.history if any(c["channel"] == ch and c["conflict"] for c in h["channels"])]
        if len(rel) < 4:
            return "stable"
        mid = len(rel) // 2
        recent = sum(c["salience"] for c in rel[mid:]) / (len(rel) - mid)
        early = sum(c["salience"] for c in rel[:mid]) / mid
        return "escalating" if recent > early + 0.1 else "resolving" if recent < early - 0.1 else "stable"


def _num(x, default=0.0):
    try:
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def collect(epq, amygdala_recent, immune, cdaemon):
    """-> (AccInput, sensed channels) from what the guest has; every source may be missing or broken (then its channels are simply not sensed)"""
    i, sensed = AccInput(), set()
    vec = epq.get("vectors") if isinstance(epq, dict) and isinstance(epq.get("vectors"), dict) else None
    if vec is not None:
        i.epq_vigilance, i.epq_precision, i.epq_autonomy = _num(vec.get("vigilance_val")), _num(vec.get("precision_val")), _num(vec.get("autonomy_val"))
        i.epq_mood_buffer, i.epq_confidence = _num(epq.get("mood_buffer")), _num(epq.get("confidence_anchor"), 0.5)
    alerts = list(amygdala_recent) if isinstance(amygdala_recent, (list, tuple)) else None
    if alerts is not None:
        i.amygdala_alert_count_5min = len(alerts)
        i.amygdala_identity_attacks_5min = sum(1 for a in alerts if getattr(a, "category", "") == "identity_attack")
        if vec is not None:
            sensed.update(("vigilance", "identity"))
    dienste = immune.get("dienste") if isinstance(immune, dict) else None
    if isinstance(dienste, dict) and dienste:
        i.services_total = len(dienste)
        i.services_down = sum(1 for v in dienste.values() if v == "rot")
        sensed.add("body")
    if isinstance(cdaemon, dict) and cdaemon.get("pred_err") is not None and isinstance(cdaemon.get("pred_err"), (int, float)):
        i.prediction_surprise_avg = _num(cdaemon.get("pred_err"))
        sensed.add("prediction")
    if isinstance(cdaemon, dict):
        i.has_active_goals = _num(cdaemon.get("goals")) > 0
    return i, sensed


class Acc:
    def __init__(self, router=None, clock=time.time, flags_dir=None, epq_sink=None, providers=None):
        self.router, self.clock, self.epq_sink, self.providers = router, clock, epq_sink, providers
        self.flags = flags_dir or os.path.join(os.path.expanduser("~"), ".machine-god", "acc")
        self.monitor, self.lock = AccMonitor(), threading.RLock()
        self.stats = {"ticks": 0, "conflicts": 0, "posted": 0, "events": 0, "errors": 0}

    def mode(self):
        env = os.environ.get("MGD_ACC", "").strip().lower()
        if env in ("0", "off", "aus", "false") or os.path.exists(os.path.join(self.flags, "AUS")):
            return "aus"
        return "shadow" if env == "shadow" or os.path.exists(os.path.join(self.flags, "SCHATTEN")) else "active"

    def tick(self):
        mode = self.mode()
        if mode == "aus":
            return {"mode": "aus"}
        out = {"mode": mode, "conflicts": 0, "posted": 0, "events": 0, "dominant": None}
        try:
            got = self.providers() if self.providers else (AccInput(), set())
            inp, sensed = got
            now = self.clock()
            with self.lock:
                res = self.monitor.tick(inp, now, sensed)
        except Exception as e:                                                # noqa: BLE001
            self.stats["errors"] += 1
            return dict(out, error="%s: %s" % (type(e).__name__, str(e)[:80]))
        self.stats["ticks"] += 1
        top = sorted((r for r in res["channels"] if r["conflict"]), key=lambda r: -r["salience"])
        out["conflicts"], out["dominant"] = len(top), res["dominant_channel"]
        self.stats["conflicts"] += len(top)
        if mode != "active":
            return out
        for r in top[:2]:
            text = ("%s (belief %.2f, reality %.2f)" % (r["label"], r["belief"], r["reality"]))[:150]
            try:
                p = self.router.post("acc", KIND, r["channel"], text, 0.5 + 0.5 * r["salience"], "%s|%d" % (r["label"][:30], int(r["salience"] * 10)))   # severity .5 + .5 salience: a first conflict is news, not a router baseline
                if p.get("accepted"):
                    out["posted"] += 1
            except Exception:                                                 # noqa: BLE001
                self.stats["errors"] += 1
        self.stats["posted"] += out["posted"]
        for ev in res["epq_events_fired"]:
            out["events"] += 1
            self.stats["events"] += 1
            if self.epq_sink:
                try:
                    self.epq_sink(ev, "negative")
                except Exception:                                             # noqa: BLE001
                    self.stats["errors"] += 1
        return out

    def status(self):
        with self.lock:
            last = self.monitor.last_result
            ch = {r["channel"]: {"sensed": r["sensed"], "conflict": r["conflict"], "salience": r["salience"], "threshold": r["threshold"], "trend": self.monitor.conflict_trend(r["channel"])} for r in (last["channels"] if last else [])}
            if not ch:
                ch = {n: {"sensed": n in GUEST_SENSED, "conflict": False, "salience": 0.0, "threshold": t, "trend": "stable"} for n, _, t in CHANNELS}
            return dict(self.stats, mode=self.mode(), channels=ch, total_conflict=last["total_conflict"] if last else 0.0, dominant=last["dominant_channel"] if last else None)
