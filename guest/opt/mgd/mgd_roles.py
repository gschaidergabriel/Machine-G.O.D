#!/usr/bin/env python3
"""Roles of the free API models in Machine God: who works for which role, whether it works right now, and a respawn button.
A role = one job in the GWT (head of the GWT, thinking pre-stage, Okulus) bound to an omnipool class (code / json / reason ...). The omnipool
(API-OMNI-BRAIN, reached only through the injected `fetch(path, body)`) ranks the models; `llm(model, system, prompt)` is one call through it.
Respawn = ban the current model of that role for BAN_S, take the next healthy one, and PROVE it with one tiny live call (up to MAX_ATTEMPTS models).
Bans are in memory (a restart clears them) and are read by the pickers through `banned_models()`. Spec: docs/ROLES.md. Tests: test_mgd_roles.py."""
import time

BAN_S = 900
MAX_ATTEMPTS = 3
PROBE_SYSTEM = "You are a health probe. Answer with the single word OK and nothing else."
PROBE_PROMPT = "Reply with exactly: OK"
ROLES = (
    ("head", "Head of the GWT (immune system)", "code", "improves the GWT daily; always the best coding model"),
    ("vorstufe", "Thinking pre-stage (Vorstufe)", "json", "pre-filters what the thinker reads; strict JSON out"),
    ("okulus", "Okulus (seeing and hearing)", "reason", "weighs what the senses saw; possibility space plus judgment"),
)


def order_key(r):
    return (-(r.get("p") or 0.0), r.get("lat") if r.get("lat") is not None else 99.0, r["model"])


class Roles:
    def __init__(self, fetch, llm, clock=time.time):
        self.fetch, self.llm, self.clock = fetch, llm, clock
        self._ban, self._probe = {}, {}                 # model -> until-ts ; role -> last probe

    # ---- bans
    def banned_models(self):
        now = self.clock()
        self._ban = {m: t for m, t in self._ban.items() if t > now}
        return set(self._ban)

    def _rank(self, klasse):
        """healthy candidates of a class, minus the stub provider 't' and failed-probe models, in a STABLE order: the pool's /api/waehle order is
        exploratory (measured: the same call returns a different first model), so sort by p desc, latency asc, name (same rule as omni_picker)"""
        rang = self.fetch("/api/waehle", {"klasse": klasse}).get("rang", [])
        return sorted((r for r in rang if r.get("status") == "ok" and r.get("provider") != "t" and r.get("model")), key=order_key)

    def _role(self, rid):
        return next((r for r in ROLES if r[0] == rid), None)

    # ---- view
    def view(self):
        try:
            st = self.fetch("/api/status")
            keys = st.get("keys", [])
            pool = {"ok": True, "keys": len(keys), "keys_ok": sum(1 for k in keys if k.get("status") == "ok"), "models": st.get("modelle"), "probed": st.get("geprobt"),
                    "off": bool(st.get("aus")), "scanning": bool((st.get("lauf") or {}).get("laeuft"))}
        except Exception as e:                          # noqa: BLE001
            pool = {"ok": False, "error": type(e).__name__}
        banned, out = self.banned_models(), []
        now = self.clock()
        for rid, label, klasse, note in ROLES:
            try:
                cand = [r for r in self._rank(klasse) if r["model"] not in banned]
            except Exception:                           # noqa: BLE001
                cand = []
            cur = cand[0] if cand else None
            fmt = lambda r: {"provider": r["provider"], "model": r["model"], "p": r.get("p"), "lat": r.get("lat"), "n": r.get("n")}
            out.append({"id": rid, "label": label, "klasse": klasse, "note": note, "current": fmt(cur) if cur else None,
                        "alternatives": [fmt(r) for r in cand[1:6]], "probe": self._probe.get(rid),
                        "banned": [{"model": m, "left_s": int(t - now)} for m, t in sorted(self._ban.items()) if t > now]})
        return {"pool": pool, "roles": out, "ban_s": BAN_S}

    # ---- live proof
    def _call(self, model):
        t0 = self.clock()
        try:
            reply = str(self.llm(model, PROBE_SYSTEM, PROBE_PROMPT) or "")
            ok = "ok" in reply.lower()
            res = {"ok": ok, "model": model, "ms": int(max(0.0, self.clock() - t0) * 1000), "reply": reply.strip()[:40], "ts": self.clock()}
            if not ok:
                res["error"] = "unexpected_reply"
        except Exception as e:                          # noqa: BLE001
            res = {"ok": False, "model": model, "ms": int(max(0.0, self.clock() - t0) * 1000), "error": type(e).__name__ + ": " + str(e)[:80], "ts": self.clock()}
        return res

    def probe(self, rid):
        r = self._role(rid)
        if not r:
            return {"ok": False, "error": "unknown_role"}
        try:
            cand = [x for x in self._rank(r[2]) if x["model"] not in self.banned_models()]
        except Exception as e:                          # noqa: BLE001
            return {"ok": False, "error": "pool_down: " + type(e).__name__}
        if not cand:
            return {"ok": False, "error": "no_model"}
        res = self._call(cand[0]["model"])
        self._probe[rid] = res
        return res

    # ---- respawn
    def respawn(self, rid):
        r = self._role(rid)
        if not r:
            return {"ok": False, "error": "unknown_role"}
        try:
            banned = self.banned_models()
            cand = [x for x in self._rank(r[2]) if x["model"] not in banned]
        except Exception as e:                          # noqa: BLE001
            return {"ok": False, "error": "pool_down: " + type(e).__name__}
        if len(cand) < 2:
            return {"ok": False, "error": "no_alternative", "role": rid}
        old, tried = cand[0]["model"], []
        for nxt in cand[1:1 + MAX_ATTEMPTS]:
            res = self._call(nxt["model"])
            tried.append(res)
            if res["ok"]:
                self._ban[old] = self.clock() + BAN_S
                for t in tried[:-1]:
                    self._ban[t["model"]] = self.clock() + BAN_S
                self._probe[rid] = res
                return {"ok": True, "role": rid, "from": old, "to": nxt["model"], "probe": res}
        for t in tried:
            self._ban[t["model"]] = self.clock() + BAN_S
        self._probe[rid] = tried[-1]
        return {"ok": False, "error": "probes_failed", "role": rid, "tried": [t["model"] for t in tried]}

    def rescan(self):
        try:
            self.fetch("/api/lauf", {})
            return {"ok": True}
        except Exception as e:                          # noqa: BLE001
            return {"ok": False, "error": type(e).__name__}
