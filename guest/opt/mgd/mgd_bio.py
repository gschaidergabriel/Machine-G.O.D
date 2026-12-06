"""Glue between the GWT Store and the bio mechanisms (docs/BIO_GWT_SPEC.md). Pure RAM + a small snapshot the Store persists.
MGD_BIO=off|shadow(default); MGD_BIO_<IGNITION|HABIT|NEUROMOD|HOMEO>=off|shadow|on override per mechanism (master off beats all).
shadow: compute and report in cycle()['bio'], change nothing. on: the mechanism changes selection/learning. Never raises into the Store."""
import os
import mgd_bio_habit as H
import mgd_bio_homeo as HO
import mgd_bio_ignition as I
import mgd_bio_neuromod as N
import mgd_bio_appraisal as AP
import mgd_bio_spontaneous as SP
import re

NAMES = ("ignition", "habit", "neuromod", "homeo", "appraisal", "spontaneous")
# crude fast-route feature (low road): failure/alert words in the first 200 chars of a payload, or an explicit cand["urgent"]
_URGENT = re.compile(r"\b(error|fail(ed|ure)?|critical|crash(ed)?|down|panic|fatal|alert|fehler|ausfall|kaputt)\b", re.I)


def fast_flag(cand):
    if cand.get("urgent"):
        return True
    return bool(_URGENT.search(str(cand.get("payload", ""))[:200]))


def mode(name):
    master = os.environ.get("MGD_BIO", "").strip().lower()
    if master == "off":
        return "off"
    v = os.environ.get("MGD_BIO_" + name.upper(), "").strip().lower()
    if v in ("off", "shadow", "on"):
        return v
    return "on" if master == "on" else "shadow"


class Bio:
    def __init__(self):
        self.ign, self.hab, self.nm, self.sp = I.Ignition(), H.Habituation(), N.Neuromod(), HO.SleepPressure()
        self.app = AP.DualRoute(window=4, extinction=15)  # B7b configuration
        self.spo = SP.Spontaneous()
        self.turn = 0
        self.last = {}

    def habit_prior(self):
        if mode("habit") != "on":
            return None
        t = float(self.turn)
        return lambda c: self.hab.gain(c.get("id", ""), t) - 1.0

    def after_scoring(self, scored):
        """Observe a finished competition. Returns the report for cycle()['bio']."""
        self.turn += 1
        t = float(self.turn)
        vals = {s["cand"]["id"]: s["value"] for s in scored if s["relevance"] > 0}
        ig = self.ign.step(vals)
        gains = {s["cand"]["id"]: round(self.hab.gain(s["cand"]["id"], t), 4) for s in scored}
        for s in scored:
            self.hab.present(s["cand"]["id"], t, min(1.0, max(0.0, s["relevance"])))
        top = sorted(ig["x"].items(), key=lambda kv: -kv[1])[:3]
        fast = {s["cand"]["id"]: fast_flag(s["cand"]) for s in scored}
        ap = self.app.step(fast, ig["active"]) if mode("appraisal") != "off" else {"active": [], "provisional": [], "retracted": []}
        self.last = {"turn": self.turn, "modes": {n: mode(n) for n in NAMES},
                     "ignition": {"active": ig["active"], "ignited_now": ig["ignited_now"], "top": [[k, round(v, 4)] for k, v in top]},
                     "habit": gains, "neuromod": {"alpha_scale": round(self.nm.alpha_scale(), 4), "gain": round(self.nm.gain(), 4)},
                     "sleep_pressure": round(self.sp.value, 4),
                     "appraisal": {"provisional": ap["provisional"], "retracted": ap["retracted"]}}
        return self.last

    def spontaneous_step(self, memory, load):
        """Idle-gated surfacing of a stored candidate id (B12). off: None. shadow/on: returns the id; the CALLER decides whether to act (nothing in the Store calls this yet)."""
        if mode("spontaneous") == "off":
            return None
        return self.spo.step(memory, load)

    def select(self, selected, scored=None):
        if mode("ignition") == "on" and self.last.get("ignition", {}).get("active"):
            act = set(self.last["ignition"]["active"])
            selected = [c for c in selected if c["id"] in act] or selected
        if mode("appraisal") == "on" and scored:  # provisional admission of fast-flagged candidates (B7b), only the ones the hurdles left out
            prov = set(self.last.get("appraisal", {}).get("provisional", []))
            have = {c["id"] for c in selected}
            selected = list(selected) + [s["cand"] for s in scored if s["cand"]["id"] in prov and s["cand"]["id"] not in have]
        return selected

    def alpha_scale(self):
        return self.nm.alpha_scale() if mode("neuromod") == "on" else 1.0

    def after_learn(self, predicted, outcome, n_activity):
        r = self.nm.observe(min(1.0, max(0.0, predicted)), min(1.0, max(0.0, outcome)))
        self.sp.add_activity(n_activity)
        return r

    def homeo(self, boosts):
        """boosts: {key: float}. on: returns the scaled table (and sleeps when due); otherwise None. shadow only reports the factor in self.last."""
        if not boosts:
            return None
        m = mode("homeo")
        if m == "off":
            return None
        scaled = HO.synaptic_scale(boosts, target_mean=0.35, rate=0.1)
        if self.last is not None:
            self.last["homeo_mean_before"] = round(sum(boosts.values()) / len(boosts), 4)
        if m != "on":
            return None
        if self.sp.due():
            scaled = HO.shy_downscale(scaled, factor=0.9, prune_below=0.02)
            for _ in range(100):
                self.sp.sleep_step()
        return scaled

    def snapshot(self):
        return {"ign": self.ign.snapshot(), "hab": self.hab.snapshot(), "nm": self.nm.snapshot(), "sp": self.sp.snapshot(), "turn": self.turn, "app": self.app.snapshot(), "spo": self.spo.snapshot()}

    def restore(self, d):
        self.ign.restore(d["ign"]); self.hab.restore(d["hab"]); self.nm.restore(d["nm"]); self.sp.restore(d["sp"]); self.turn = int(d.get("turn", 0))
        if "app" in d: self.app.restore(d["app"])
        if "spo" in d: self.spo.restore(d["spo"])
