#!/usr/bin/env python3
"""mgd_gwt_router: every guest system posts typed signals into the GWT; the router decides WHO gets WHAT, HOW, WHEN and WHY (spec: docs/GWT_ROUTER.md).
All state is one KV key 'router' in the store's unified.db. Plumbing drops (unchanged/rate/baseline/...) are RAM counters, decisions on accepted signals go to a bounded ledger."""
import hashlib, re, time
import mgd_gwt as G

MIN_OBS, FLOOR, CEIL, GAIN = 8, 0.05, 0.95, 0.4
LEDGER_MAX, QUEUE_MAX, INBOX_MAX, LAST_MAX, TEXT_MAX, LINE_CHARS, OUTCOME_MAX = 200, 200, 100, 600, 160, 260, 500
ICH_STALE_S, ICH_MAX = 3600, 3.0   # the self's mirror (KV 'ich', host/mgd_ich.py) counts for an hour; a signal weighs at most 3x
ICH_STOP = {"eine", "nicht", "sonst", "jetzt", "diese", "meine", "gerade", "sich", "einer", "einem", "noch", "kein", "keine"}

KINDS = {  # kind -> policy: producing system, class/lane, base significance, ttl s, min interval s
    "immune.unit_down": dict(system="immune", cls="event", lane="veto", base=0.9, ttl=600, min_interval=20),
    "omni.backend": dict(system="omnipool", cls="state", lane="state", base=0.8, ttl=300, min_interval=10),
    "connector.changed": dict(system="connectors", cls="state", lane="state", base=0.4, ttl=600, min_interval=5),
    "epq.mood": dict(system="epq", cls="candidate", lane="percept", base=0.5, ttl=900, min_interval=60),
    "retina.percept": dict(system="retina", cls="candidate", lane="percept", base=0.6, ttl=120, min_interval=5),
    "vorstufe.package": dict(system="vorstufe", cls="candidate", lane="thought", base=0.6, ttl=600, min_interval=10),   # the thinking pre-stage's pre-filtered package (router carries the short summary; the dense block travels via the Auswertung)
    "cdaemon.workspace": dict(system="cdaemon", cls="candidate", lane="percept", base=0.5, ttl=600, min_interval=30),   # consciousness daemon (functional): where attention sits now
    "cdaemon.reflection": dict(system="cdaemon", cls="candidate", lane="thought", base=0.6, ttl=900, min_interval=60),  # its idle reflection (one model call through the omnipool)
    "okulus.urteil": dict(system="okulus", cls="candidate", lane="percept", base=0.6, ttl=900, min_interval=60),         # Okulus: seeing/hearing, already judged (same: summary here, dense line in the Auswertung)
    "kanal.zustand": dict(system="kanaele", cls="state", lane="state", base=0.4, ttl=600, min_interval=30),             # mail / WhatsApp / phone: state CLASSES only (connected, counters in buckets, age class, stranger flag), never content (mgd_kanaele, docs/umzug/kanaele.md)
    "kanal.ausfall": dict(system="kanaele", cls="event", lane="veto", base=0.85, ttl=900, min_interval=20),             # a channel connection is gone (or back): the only channel signal that may interrupt the main layer
    "okulus.inhalt": dict(system="okulus", cls="candidate", lane="percept", base=0.55, ttl=3600, min_interval=5),         # Okulus content track: the VERDICT on one message (who-class/what/urgency/suggestion), never its raw text; severity stays < .8 (mgd_inhalt, docs/umzug/inhalte.md)
    "acc.conflict": dict(system="acc", cls="candidate", lane="percept", base=0.5, ttl=300, min_interval=60),             # anterior cingulate (mgd_acc): the strongest conflicts between what the entity believes about itself and what it observes; competes for the prompt by relevance
    "amygdala.alarm": dict(system="amygdala", cls="event", lane="veto", base=0.9, ttl=600, min_interval=10),            # the fast appraisal (mgd_amygdala): the CONDENSED alarm that replaces the originals it absorbed; severity >= .8 interrupts the main layer
    "hook.result": dict(system="hooks", cls="candidate", lane="percept", base=0.4, ttl=300, min_interval=10),             # FAS-GWT (shadow) input: a hook / tool run failed or passed (numbers and state classes only, never output text)
    "kamera.zustand": dict(system="kamera", cls="candidate", lane="percept", base=0.4, ttl=300, min_interval=30),         # camera state class (text/numbers only, never an image)
    "selbst.zustand": dict(system="selbst", cls="candidate", lane="percept", base=0.5, ttl=900, min_interval=60),         # self model (mgd_fasgwt_selfmodel): host/guest differences of the one entity
    "amygdala.prio": dict(system="amygdala", cls="candidate", lane="percept", base=0.6, ttl=300, min_interval=10),      # its warning level: competes for the prompt like any candidate (the condensed form of what it absorbed)
    "grf.agenda": dict(system="grf", cls="candidate", lane="thought", base=0.5, ttl=1800, min_interval=0),      # GRF agenda organ: its own goal (expected free energy), posted without a user prompt; its own budget caps the rate
    "grf.opinion": dict(system="grf", cls="candidate", lane="thought", base=0.5, ttl=3600, min_interval=0),     # GRF opinion organ: a formed or revised position (functional, no inner-life claim)
}
CONSUMERS = {  # who: claude is decided per turn (inject); the others pull from a bounded inbox
    "claude": dict(mode="inject", kinds=None, min_sig=0.35, interrupt_sev=0.8),
    "gui": dict(mode="pull", kinds=None, min_sig=0.0),
    "immune": dict(mode="pull", kinds=("omni.backend",), min_sig=0.4),
    "epq": dict(mode="pull", kinds=("immune.unit_down", "omni.backend"), min_sig=0.6),
    "okulus": dict(mode="pull", kinds=None, min_sig=0.0),   # Okulus reads what the GWT carries (its "GRID" ears), never its own posts
}
CONSUMERS["amygdala"] = dict(mode="pull", kinds=tuple(k for k in KINDS if not k.startswith(("amygdala.", "acc."))) + ("vorraum.vorbereitung",), min_sig=0.0)   # the amygdala reads what every other system posts (never its own kinds: no loop)
_SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+|(?i:api[_-]?key|token|password|secret)\s*[=:]\s*\S+|[A-Za-z0-9+/_-]{32,}")


def _clean(text):
    return _SECRET.sub("[redacted]", str(text or "")).replace("\n", " ")[:TEXT_MAX]


def _render(it, style="full"):
    if style == "terse":
        return "[%s %s] %s" % (it["kind"].split(".", 1)[-1], it["key"], it["text"])
    return "[%s:%s %s] %s" % (it["system"], it["kind"].split(".", 1)[-1], it["key"], it["text"])


class Router:
    def __init__(self, store, clock=time.time):
        self.store, self.clock, self.drops = store, clock, {}
        have = {p["producer"] for p in store.registry.publishers}
        for kind, k in KINDS.items():
            if k["cls"] == "candidate":
                if k["system"] not in have:
                    store.registry.publishers.append(G._pub(k["system"], k["lane"], k["system"], kind))
                    have.add(k["system"])
            else:
                err = store.registry.register_kind(kind, k["lane"], k["cls"], [k["system"]])
                if err:
                    raise ValueError(err)

    # ---- state
    def _load(self):
        st = self.store._get("router") or {}
        for k, v in (("seq", 0), ("last", {}), ("queue", []), ("inbox", {}), ("stats", {}), ("ledger", []), ("turn", []), ("outcomes", [])):
            st.setdefault(k, v)
        return st

    def tuning(self):
        """knobs the GWT immune system may move (store KV 'tuning'): claude_min_sig, claude_interrupt_sev, budget_chars, text_max, render, base{kind}, vocab{kind}"""
        return self.store._get("tuning") or {}

    def _save(self, st):
        self.store._put("router", st)

    # ---- the self: host/mgd_ich.py mirrors Machine God's compact first-person state into KV 'ich' every tick (wichtig, spannungen, ts)
    def ich(self):
        """the self's compact state; {} without a self or when its mirror is older than ICH_STALE_S (the router then behaves as before)"""
        st = self.store._get("ich") or {}
        try:
            return st if isinstance(st, dict) and self.clock() - float(st.get("ts", 0)) < ICH_STALE_S else {}
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def ich_gewicht(ich, text):
        """>= 1.0: a signal that touches what matters to the self (its wichtig things, its open tensions) weighs more in the competition for
        Claude's attention; 1.0 for an empty self, so nothing changes without one"""
        g, t = 1.0, str(text or "").lower()
        for ding, w in (ich.get("wichtig") or {}).items():
            try:
                wert = float(w.get("wert", 0.0) if isinstance(w, dict) else w)
            except (TypeError, ValueError):
                continue
            if wert >= 0.5 and str(ding).lower() in t:
                g += min(1.0, wert / 10.0)
        for sp in ich.get("spannungen") or []:
            toks = [x for x in re.findall(r"[a-zäöüß]{4,}", str((sp or {}).get("was", "")).lower()) if x not in ICH_STOP]
            if toks and sum(1 for x in toks if x in t) >= max(1, len(toks) // 2):
                g += 0.5
        return round(min(g, ICH_MAX), 3)

    def _log(self, st, it, consumer, decision, reason):
        st["ledger"] = (st["ledger"] + [{"t": self.clock(), "id": it["id"], "consumer": consumer, "decision": decision, "reason": reason, "sig": it["sig"]}])[-LEDGER_MAX:]

    def _drop(self, reason):
        self.drops[reason] = self.drops.get(reason, 0) + 1
        return {"accepted": False, "reason": reason, "sig": 0.0, "seq": 0}

    # ---- calibration
    def _trust(self, st, consumer, kind):
        s = st["stats"].get("%s|%s" % (consumer, kind))
        return None if not s or s["u"] + s["x"] < MIN_OBS else (1 + s["u"]) / (2 + s["u"] + s["x"])

    def eff_min(self, consumer, kind, st=None):
        base = self.tuning().get("claude_min_sig", CONSUMERS[consumer]["min_sig"]) if consumer == "claude" else CONSUMERS[consumer]["min_sig"]
        t = self._trust(st or self._load(), consumer, kind)
        return base if t is None or base == 0 else min(CEIL, max(FLOOR, base + GAIN * (0.5 - t)))

    def calibration(self):
        st, out = self._load(), {}
        for kind in KINDS:
            s = st["stats"].get("claude|" + kind, {"u": 0, "x": 0})
            t = self._trust(st, "claude", kind)
            out["claude|" + kind] = {"used": s["u"], "unused": s["x"], "trust": t, "eff_min": self.eff_min("claude", kind, st), "base_min": CONSUMERS["claude"]["min_sig"]}
        return out

    # ---- post
    def post(self, system, kind, key, text, severity=0.0, value=None):
        with self.store._lock:
            st = self._load()
            res = self._post(st, system, kind, key, text, severity, value)
            if res.pop("_dirty", False):
                self._save(st)
            return res

    def _post(self, st, system, kind, key, text, severity, value):
        if self.store.mode() == "off":
            return self._drop("off")
        k = KINDS.get(kind)
        if not k:
            return self._drop("unknown_kind")
        if k["system"] != system:
            return self._drop("wrong_producer")
        try:
            sev = min(1.0, max(0.0, float(severity)))
        except (TypeError, ValueError):
            sev = 0.0
        tune = self.tuning()
        text, now, lk = _clean(text)[:min(TEXT_MAX, int(tune.get("text_max", TEXT_MAX)))], self.clock(), "%s|%s" % (kind, key)
        h = hashlib.sha1(str(value if value is not None else text).encode()).hexdigest()[:12]
        last = st["last"].get(lk)
        if last and last["h"] == h:
            return self._drop("unchanged")
        if not last and sev < 0.5:   # first look at a quiet key: no news, only a baseline to compare the next change with
            st["last"][lk] = {"h": h, "t": now}
            res = self._drop("baseline")
            return dict(res, _dirty=True)
        if last and now - last["t"] < k["min_interval"]:
            return self._drop("rate")
        st["last"][lk] = {"h": h, "t": now}
        if len(st["last"]) > LAST_MAX:
            st["last"] = dict(sorted(st["last"].items(), key=lambda kv: kv[1]["t"])[-LAST_MAX:])
        st["seq"] += 1
        it = {"seq": st["seq"], "id": "sig:%s:%s" % (kind, key), "system": system, "kind": kind, "key": key, "text": text, "sev": sev,
              "sig": round(tune.get("base", {}).get(kind, k["base"]) * (0.4 + 0.6 * sev), 4), "lane": k["lane"], "t": now, "ttl": k["ttl"], "claude": None, "rej": ""}
        for old in st["queue"]:
            if old["id"] == it["id"] and old["claude"] is None:
                old["claude"] = "dropped"
                self._log(st, old, "claude", "dropped", "superseded")
        st["queue"] = (st["queue"] + [it])[-QUEUE_MAX:]
        for name, c in CONSUMERS.items():
            if c["mode"] != "pull" or (c["kinds"] and kind not in c["kinds"]):
                continue
            if it["sig"] < self.eff_min(name, kind, st):
                self._log(st, it, name, "dropped", "below_sig")
            else:
                st["inbox"][name] = (st["inbox"].get(name, []) + [dict(it)])[-INBOX_MAX:]
                self._log(st, it, name, "delivered", "subscribed")
        return {"accepted": True, "reason": "ok", "sig": it["sig"], "seq": it["seq"], "_dirty": True}

    # ---- pull side
    def inbox(self, consumer, since=0, limit=50):
        c = CONSUMERS.get(consumer)
        if not c or c["mode"] != "pull":
            raise KeyError(consumer)
        with self.store._lock:
            items = [i for i in self._load()["inbox"].get(consumer, []) if i["seq"] > since][:limit]
        return {"items": items, "cursor": items[-1]["seq"] if items else since}

    def absorb(self, ids, by="amygdala"):
        """a condensing system (the amygdala) says: these pending items are now inside ITS signal. They are not delivered to the main layer separately; the ledger says so. Returns how many were still undecided."""
        n, want = 0, set(ids or [])
        if not want:
            return 0
        with self.store._lock:
            st = self._load()
            for it in st["queue"]:
                if it["id"] in want and it["claude"] is None:
                    it["claude"] = "dropped"
                    self._log(st, it, "claude", "dropped", "absorbed:" + str(by)[:20])
                    n += 1
            if n:
                self._save(st)
        return n

    def why(self, n=50):
        with self.store._lock:
            return self._load()["ledger"][-n:]

    # ---- the turn (claude)
    def _resolve(self, st, it, decision, reason, out):
        it["claude"] = decision
        self._log(st, it, "claude", decision, reason)
        if decision == "dropped":
            out["dropped"].append({"id": it["id"], "consumer": "claude", "reason": reason})

    def cycle(self, prompt, cands, budget_tokens=None, budget_chars=None):
        mode = self.store.mode()
        out = {"mode": mode, "injected": False, "line": "", "selected": [], "excluded": {}, "scored": [], "interrupts": [], "dropped": []}
        if mode == "off":
            return out
        tune = self.tuning()
        budget, claude = budget_chars or int(tune.get("budget_chars", LINE_CHARS)), dict(CONSUMERS["claude"], interrupt_sev=tune.get("claude_interrupt_sev", CONSUMERS["claude"]["interrupt_sev"]))
        style, vocab = tune.get("render", "full"), tune.get("vocab", {})
        with self.store._lock:
            st, now = self._load(), self.clock()
            comp, alarms, ich = [], [], self.ich()
            for it in [i for i in st["queue"] if i["claude"] is None]:
                it["ich_g"] = self.ich_gewicht(ich, it["text"]) if ich else 1.0
                if now - it["t"] > it["ttl"]:
                    self._resolve(st, it, "dropped", "stale" + (":" + it["rej"] if it["rej"] else ""), out)
                elif it["sig"] * it["ich_g"] < self.eff_min("claude", it["kind"], st):
                    self._resolve(st, it, "dropped", "below_sig", out)
                elif G.lane_competes(it["lane"]):
                    comp.append(it)
                elif it["sev"] >= claude["interrupt_sev"]:
                    alarms.append(it)
                else:
                    self._resolve(st, it, "dropped", "not_interrupt", out)
            out["ich"] = {"aktiv": bool(ich), "gewichtet": [i["id"] for i in comp + alarms if i.get("ich_g", 1.0) > 1.0]}
            pool = list(cands) + [{"id": i["id"], "source": i["system"], "producer": i["system"], "payload": " ".join([i["text"]] + list(vocab.get(i["kind"], []))), "lane": i["lane"]} for i in comp]
            res = self.store.cycle(prompt, pool, budget_tokens)
            out["excluded"], out["scored"] = res["excluded"], res["scored"]
            rej = {s["cand"]["id"]: s.get("reject", "") for s in res["scored"]}
            byid = {i["id"]: i for i in comp}
            for it in comp:
                it["rej"] = rej.get(it["id"], "") if it["id"] not in {c["id"] for c in res["selected"]} else ""
            ordered = [(a, _render(a, style)) for a in sorted(alarms, key=lambda i: -i["sig"] * i.get("ich_g", 1.0))]
            ordered += [(byid.get(c["id"]), _render(byid[c["id"]], style) if c["id"] in byid else "[%s] %s" % (c["id"], c.get("payload", "")[:G.PAYLOAD_MAX].replace("\n", " "))) for c in res["selected"]]
            parts, used, turn, kept = [], len("GWT: "), [], []
            for it, txt in ordered:
                if used + len(txt) + (3 if parts else 0) > budget:
                    if it:
                        self._resolve(st, it, "dropped", "budget", out)
                    continue
                parts.append(txt)
                used += len(txt) + (3 if len(parts) > 1 else 0)
                if it:
                    self._resolve(st, it, "delivered" if mode == "active" else "shadow", "turn", out)
                    turn.append({"id": it["id"], "kind": it["kind"], "payload": it["text"], "source": it["system"], "sig": it["sig"]})
                    kept.append({"id": it["id"], "source": it["system"], "producer": it["system"], "payload": it["text"]})
                    if it in alarms:
                        out["interrupts"].append(it["id"])
            alarm_ids = [t["id"] for t in turn if t["id"] in out["interrupts"]]
            if alarm_ids:
                self.store.record_broadcast(alarm_ids)
            out["selected"] = kept + [c for c in res["selected"] if c["id"] not in byid]
            out["line"], out["injected"] = ("GWT: " + " | ".join(parts), True) if parts and mode == "active" else ("", False)
            if turn or st["turn"] or any(i["claude"] for i in st["queue"]):
                st["turn"] = turn
                self._save(st)
        return out

    def pending_cands(self):
        with self.store._lock:
            return [{"id": t["id"], "source": t["source"], "payload": t["payload"]} for t in self._load()["turn"]]

    def outcome(self, res, only_kinds=None):
        """teaching signal of the turn (cited/uncited ids from Store.learn_turn) -> used/unused per (claude, kind); only signals delivered this turn count"""
        with self.store._lock:
            st = self._load()
            turn, n, sigs, now = {t["id"]: t["kind"] for t in st["turn"]}, 0, {t["id"]: t.get("sig") for t in st["turn"]}, self.clock()
            for ids, used in ((res.get("cited", []), "u"), (res.get("uncited", []), "x")):
                for i in ids:
                    kind = turn.get(i) or (i.split(":")[1] if not turn and i.startswith("sig:") and i.count(":") >= 2 else None)
                    if not kind or (only_kinds and kind not in only_kinds):
                        continue
                    st["stats"].setdefault("claude|" + kind, {"u": 0, "x": 0})[used] += 1
                    if i in sigs:   # the replay of the GWT immune system needs (kind, sig, used) of what was really delivered
                        st["outcomes"] = (st["outcomes"] + [{"t": now, "kind": kind, "sig": sigs[i], "used": 1 if used == "u" else 0}])[-OUTCOME_MAX:]
                    n += 1
            if n or turn:
                st["turn"] = []
                self._save(st)
        return n

    def outcomes(self, n=OUTCOME_MAX):
        with self.store._lock:
            return self._load()["outcomes"][-n:]

    def status(self):
        st = self._load()
        return {"kinds": sorted(KINDS), "consumers": {k: v["mode"] for k, v in CONSUMERS.items()}, "queue": len(st["queue"]),
                "pending": sum(1 for i in st["queue"] if i["claude"] is None), "ledger": len(st["ledger"]), "drops_since_boot": dict(self.drops)}


def collect(omni_ok=None, immune=None, connectors=None):
    """pure: system state -> typed signals (EPQ and Retina post through the endpoint instead)"""
    out = []
    if omni_ok is not None:
        out.append(dict(system="omnipool", kind="omni.backend", key="backend", value="up" if omni_ok else "down", severity=0.2 if omni_ok else 0.8,
                        text="omnipool backend up" if omni_ok else "omnipool backend down: model calls will fail"))
    for name, state in sorted(((immune or {}).get("dienste") or {}).items()):
        sev = {"gruen": 0.0, "orange": 0.6, "rot": 0.9}.get(state)
        if sev is not None:
            out.append(dict(system="immune", kind="immune.unit_down", key=name, value=state, severity=sev,
                            text="%s is %s" % (name, {"gruen": "healthy", "orange": "restarting", "rot": "down"}[state])))
    for name, c in sorted((connectors or {}).items()):
        on = bool(c.get("on"))
        out.append(dict(system="connectors", kind="connector.changed", key=name, value="on" if on else "off", severity=0.2, text="connector %s switched %s" % (name, "on" if on else "off")))
    return out
