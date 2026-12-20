#!/usr/bin/env python3
"""mgd_omni_wahl: model choice by omnipool role for the pre-stage family (Vorraum, Mund, Verlauf, Kontext). Port of the host's vorraum/omni_wahl.py without any model name or URL of its own.
The omnipool (API-OMNI-BRAIN) knows which free models answer right now and how well per class (code, json, de, reason, long, tool). A ROLE is bound to a class; an optional STRENGTH FLOOR per role
(file `floor.json` in the switch directory: {"vorraum": ["<model id>", ...], "retired": [...]}) limits the choice to models the owner trusts for that role, the omnipool ranks inside it, and every real outcome
goes back (`/api/lerne`) so the pool learns from these calls. Offline pool: the floor order, said honestly in the receipt; no floor and no pool: nothing (the caller then does without a model, fail open).
The pool is reached only through the injected `fetch(path, body)` (see mgd_roles / mgd-gui.gwt_roles); stub provider 't' and failed probes are never used; models resting after a respawn are skipped.
Spec: docs/umzug/weitere-vorstufen.md. Tests: test_mgd_omni_wahl.py."""
import json, os, re, time

ROLLEN = {"vorraum": "de", "mund": "de", "verlauf": "long", "kontext": "json"}   # role -> omnipool class
APP = "machine-god"
EFFECT_TOOLS = {"Bash", "Write", "Edit"}
CODE = re.compile(r"\b(def|class|import|function|python|pytest|traceback|refactor|bug|compile|\.py|\.go|\.js|\.ts)\b", re.I)
DE = {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "mit", "fuer", "für", "auf", "wie", "was", "bitte", "warum"}


def klasse(task, tools=None, prompt_chars=0):
    """the task's class in the omnipool's terms, mechanical: long for big prompts, tool work when effect tools are chosen, code / German / reason by the task text"""
    if prompt_chars > 24000:
        return "long"
    if set(tools or []) & EFFECT_TOOLS:
        return "tool"
    if CODE.search(task or ""):
        return "code"
    words = re.findall(r"[a-zäöüß]+", (task or "").lower())
    if words and sum(w in DE for w in words) / len(words) > 0.12:
        return "de"
    return "reason"


def load_floor(directory):
    """(floor {role: [model ids]}, retired {model ids}) from <directory>/floor.json; a missing or broken file = no floor"""
    try:
        d = json.load(open(os.path.join(directory, "floor.json")))
        ret = {str(m) for m in d.pop("retired", []) or []}
        return {k: [str(m) for m in v] for k, v in d.items() if isinstance(v, list) and v}, ret
    except Exception:                                   # noqa: BLE001
        return {}, set()


def _order_key(r):
    return (-(r.get("p") or 0.0), r["lat"] if r.get("lat") is not None else 99.0, r["model"])


class Wahl:
    def __init__(self, fetch, floor=None, retired=None, skip=None, clock=time.time):
        self.fetch, self.floor, self.retired, self.skip, self.clock = fetch, dict(floor or {}), set(retired or ()), skip, clock
        self.stats = {"waehle": 0, "offline": 0, "lerne": 0, "lerne_fehler": 0}

    def waehle(self, rolle, kl=None):
        """-> (ordered model ids, receipt). The pool's healthy models of the class, best p first (the pool's own order is exploratory, so sort: p desc, latency asc, name), minus stub provider,
        failed probes, retired and resting models; with a floor only floor models, floor models the pool has no evidence for following in floor order."""
        kl, floor, t0 = kl or ROLLEN.get(rolle, "reason"), self.floor.get(rolle) or [], self.clock()
        self.stats["waehle"] += 1
        try:
            rest = set(self.skip() or ()) if self.skip else set()
            rang = self.fetch("/api/waehle", {"klasse": kl}).get("rang", [])
            ok = sorted((r for r in rang if r.get("status") == "ok" and r.get("provider") != "t" and r.get("model")), key=_order_key)
            ranked = [r["model"] for r in ok if r["model"] not in rest and r["model"] not in self.retired]
            order = [m for m in ranked if m in floor] + [m for m in floor if m not in ranked and m not in rest and m not in self.retired] if floor else ranked
            top = next((r for r in ok if order and r["model"] == order[0]), {})
            return order, {"omni": "ok", "klasse": kl, "pick": order[0] if order else None, "p": top.get("p"), "floor": len(floor), "ms": int((self.clock() - t0) * 1000)}
        except Exception as e:                          # noqa: BLE001
            self.stats["offline"] += 1
            order = [m for m in floor if m not in self.retired]
            return order, {"omni": "offline:" + type(e).__name__, "klasse": kl, "pick": order[0] if order else None, "floor": len(floor), "ms": int((self.clock() - t0) * 1000)}

    def picker(self, rolle, kl=None):
        """a callable for the pre-stages (`picker() -> [model ids]`), the shape mgd_vorstufe / mgd_vorraum expect"""
        return lambda: self.waehle(rolle, kl)[0]

    def lerne(self, rolle, kl, model, ok, lat_s):
        """report one real outcome back to the pool (fail soft; True = the pool took it)"""
        provider = ""
        try:
            for r in self.fetch("/api/waehle", {"klasse": kl}).get("rang", []):
                if r.get("model") == model:
                    provider = r.get("provider", "")
                    break
            res = self.fetch("/api/lerne", {"app": APP, "klasse": kl, "provider": provider, "model": model, "ok": ok is True, "lat_s": round(float(lat_s), 1)})
            self.stats["lerne"] += 1
            return bool(res.get("ok"))
        except Exception:                               # noqa: BLE001
            self.stats["lerne_fehler"] += 1
            return False
