#!/usr/bin/env python3
"""GRF self-model glue for Machine God (docs/GRF_SELF_MODEL.md): data -> self_model (VAE) -> valence (dF/dt -> tonic dopamine) -> narrative ->
meta_grid (confidence_self) -> mirror (z_user, D_KL) -> agenda (expected free energy, own goals into the GWT) -> opinion + interest (arXiv only).
Persistence (warm start, sha-checked state, mode 600) and the sleep phase live here. Everything reported is a FUNCTIONAL state; nothing here
claims or measures consciousness (it does not). Switches: MGD_GRF=off|shadow|on (default shadow), MGD_GRF_<PART>=off|shadow|on; KILL files in the state dir.
CLI: live | boot | sleep | status | bench."""
import argparse
import hashlib
import json
import math
import os
import random
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_grf_data as DA  # noqa: E402
import mgd_grf_selfmodel as SM  # noqa: E402

PARTS = ("self", "valence", "narrative", "agenda", "meta", "mirror", "persist", "opinion", "interest", "counterfactual", "world", "time")
CHAT = ["chat_n", "chat_on"]   # world-organ input channels from the chat return path
CLOCK = ["clock_dilation", "clock_late"]   # world-organ input channels from the pulse clock (time organ)
K = 4


def mode(part=None):
    master = os.environ.get("MGD_GRF", "").strip().lower() or "shadow"
    if master == "off":
        return "off"
    if part is None:
        return master if master in ("shadow", "on") else "shadow"
    v = os.environ.get("MGD_GRF_" + part.upper(), "").strip().lower()
    return v if v in ("off", "shadow", "on") else (master if master in ("shadow", "on") else "shadow")


def state_dir(arg=None):
    return arg or os.environ.get("MGD_GRF_STATE") or os.path.expanduser("~/.local/share/mgd-grf")


def _sha(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load_state(sd):
    p = os.path.join(sd, "grf_state.json")
    if not os.path.exists(p):
        return None, "absent"
    try:
        with open(p) as f:
            d = json.load(f)
        if d.get("sha") != _sha(d["payload"]):
            return None, "sha_mismatch"
        return d["payload"], "ok"
    except (OSError, ValueError, KeyError, TypeError) as e:
        return None, "corrupt:%s" % type(e).__name__


def save_state(sd, payload):
    os.makedirs(sd, mode=0o700, exist_ok=True)
    p = os.path.join(sd, "grf_state.json")
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"sha": _sha(payload), "payload": payload}, f, separators=(",", ":"))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def append_jsonl(path, rec):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def _median(xs):
    s = sorted(xs)
    return s[len(s) // 2] if s else None


class GRF:
    def __init__(self):
        import mgd_grf_agenda as AG, mgd_grf_meta as ME, mgd_grf_mirror as MI, mgd_grf_narrative as NA, mgd_grf_valence as VA
        self.std_x, self.std_u = DA.Std(len(DA.X)), DA.Std(len(DA.USER))
        self.sm, self.val, self.nar = SM.SelfModel(len(DA.X), k=K), VA.Valence(k=K), NA.Narrative(k=K)
        self.time_on = mode("time") != "off"
        self.world = None
        if mode("world") != "off":
            import mgd_grf_world as WO
            names = DA.X + DA.USER + CHAT + (CLOCK if self.time_on else [])
            self.world = WO.World(len(names), names=names)
        self.meta = ME.MetaGrid(ME.ORGANS + (("world",) if self.world else ()) + (("time",) if self.time_on else ()))
        self.mir, self.ag = MI.Mirror(k=K, du=len(DA.USER)), AG.Agenda(k=K)
        self.op = self.it = None
        if mode("opinion") != "off":
            import mgd_grf_opinion as OP
            self.op = OP.Opinions()
        if mode("interest") != "off":
            import mgd_grf_interest as IN
            self.it = IN.Interests()
        self.prev = {"agenda_result": 0.0, "confidence_self": 0.5, "recon_hist": [], "z_goal": [0.0] * K, "steps": 0}

    def snapshot(self):
        s = {"std_x": self.std_x.snapshot(), "std_u": self.std_u.snapshot(), "sm": self.sm.snapshot(), "val": self.val.snapshot(),
             "nar": self.nar.snapshot(), "meta": self.meta.snapshot(), "mir": self.mir.snapshot(), "ag": self.ag.snapshot(), "prev": self.prev}
        if self.op:
            s["op"] = self.op.snapshot()
        if self.it:
            s["it"] = self.it.snapshot()
        if self.world:
            s["world"] = self.world.snapshot()
        return s

    def restore(self, s):
        self.std_x.restore(s["std_x"]); self.std_u.restore(s["std_u"]); self.sm.restore(s["sm"]); self.val.restore(s["val"])
        self.nar.restore(s["nar"]); self.meta.restore(s["meta"]); self.mir.restore(s["mir"]); self.ag.restore(s["ag"])
        self.prev.update(s["prev"])
        if self.op and "op" in s:
            self.op.restore(s["op"])
        if self.it and "it" in s:
            self.it.restore(s["it"])
        if self.world and "world" in s:   # old snapshots without a world keep the fresh model
            self.world.restore(s["world"])

    def vector(self, c, t=None, emb=None, learn_std=True):
        f, flags = DA.features(c, t, extra={"agenda_result": self.prev["agenda_result"], "confidence_self": self.prev["confidence_self"]}, emb=emb)
        x, u = [f[k] for k in DA.X], [f[k] for k in DA.USER]
        if learn_std:
            self.std_x.update(x); self.std_u.update(u)
        return f, flags, self.std_x.z(x), self.std_u.z(u)

    def step(self, c, cw=None, sd=None, t=None, emb=None, probes=None, post=None, llm=None, fetch=None, act=True):
        now = time.time() if t is None else t
        f, flags, xz, uz = self.vector(c, t, emb)
        P = {}
        W = None
        pulse, tsum = {}, None
        if self.time_on:
            try:
                import mgd_grf_time as TM
                pulse = TM.read_pulse(now=now)
                tsum = TM.TimeSense(sd).summary()
            except Exception:
                pulse, tsum = {}, None
        if self.world:
            nch = float(flags.get("chat_events") or 0) if isinstance(flags.get("chat_events"), (int, float)) else 0.0
            u = list(xz) + list(uz) + [math.log1p(nch), 1.0 if nch > 0 else 0.0]
            if self.time_on:
                u += [pulse.get("dilation") or 1.0, math.log1p(pulse.get("late_1h") or 0)]
            W = self.world.step(u, now)
        s = self.sm.step(xz)
        P["self_model"] = s
        z, hist = s["z_self"], self.prev["recon_hist"]
        med = _median(hist)
        sm_ok = None if med is None else s["recon_loss"] <= med
        if sm_ok:   # goal = the latent region where the self-model predicts itself well (low surprise)
            self.prev["z_goal"] = [g + 0.05 * (a - g) for g, a in zip(self.prev["z_goal"], z)]
        self.prev["recon_hist"] = (hist + [s["recon_loss"]])[-64:]
        zg = self.prev["z_goal"]
        nself = len(DA.SELF)
        r_extra, ps = 0.0, self.prev.get("S_w")
        if W and W["S_w"] is not None and ps is not None:
            r_extra = max(-0.5, min(0.5, ps - W["S_w"])) * 0.5   # less world surprise than last step = reward
        r_threat = -0.5 * flags.get("chat_threat", 0.0)
        v = self.val.step(s["F"], z, xz[nself:nself + 4], zg, r_extra=r_extra + r_threat)
        v["r_threat"] = r_threat
        v["r_world"] = r_extra
        v["wrote_db"] = False
        if mode("valence") == "on" and cw is not None:
            v["wrote_db"] = bool(self.val.write_tonic(cw, v["tonic_da"], now))
            cw.commit()  # release the write lock before the GWT post / other writers
        P["valence"] = v
        n = self.nar.step(z)
        P["narrative"] = n
        outcomes = {"router": (f["grid_agree"] > 0.5) if f["grid_n"] > 0 else None,
                    "valence": None if v.get("r_pred_prev") is None or v["r"] == 0 else ((v["r_pred_prev"] >= 0) == (v["r"] >= 0)),
                    "narrative": None if self.prev["steps"] < 2 else (not n["miss"]), "self_model": sm_ok}
        if W:
            outcomes["world"] = W["hit"] if W["n"] > 2 else None
        if self.time_on:
            last = (tsum or {}).get("last") or {}
            fresh = last.get("ts") is not None and last.get("ts") != self.prev.get("time_obs_ts") and last.get("abs_log_err") is not None
            outcomes["time"] = (last["abs_log_err"] <= math.log(1.5)) if fresh else None
            if fresh:
                self.prev["time_obs_ts"] = last["ts"]
            P["time"] = {"n": (tsum or {}).get("n", 0), "skill": (tsum or {}).get("skill"), "median_factor": (tsum or {}).get("median_factor"),
                         "dilation": pulse.get("dilation"), "gap_class": pulse.get("gap_class")}
        m = self.meta.step(n.get("regime", "steady"), outcomes)
        P["meta_grid"] = m
        P["mirror"] = self.mir.step(uz, z, s["z_var"])
        if W:
            self.world.log_episodes(now, v["r"], n.get("regime"), sd)
            P["world"] = {"w": W["w"], "S_w": W["S_w"], "skill": W["skill"], "hit": W["hit"], "err": W["err"], "persist_err": W["persist_err"],
                          "entities": self.world.entity_summary(3)}
            if W["S_w"] is not None:
                self.prev["S_w"] = W["S_w"]
        boost = m.get("explore_boost", 2.0 if m["explore"] else 1.0)
        if W and W["S_w"] is not None:
            boost *= 1.0 + min(1.0, max(0.0, W["S_w"] - 1.0))   # explore where the world model fails
        P["explore_boost"] = boost
        if act and mode("agenda") != "off" and probes is not None:
            postf = post if (mode("agenda") == "on" and post) else (lambda g: False)
            a = self.ag.step(z, zg, m["confidence_self"], boost, probes, postf, sd, now)
            if a.get("result") is not None:
                self.prev["agenda_result"] = float(a["result"])
            P["agenda"] = a
        facts = {"z_self": z, "surprise_self": s["recon_loss"], "tonic_da": v["tonic_da"], "regime": n.get("regime"), "narrative": n.get("text"),
                 "confidence_self": m["confidence_self"], "kl_self_user": P["mirror"]["kl"], "steps": self.prev["steps"] + 1}
        if W:
            facts.update({"world": P["world"]["entities"], "world_skill": W["skill"], "world_S_w": W["S_w"]})
        facts.update({"narrative_regime": n.get("regime"), "narrative_miss": bool(n.get("miss")), "narrative_text": n.get("text", "")})
        if act and llm and ((self.it and fetch and mode("interest") != "off") or (self.op and mode("opinion") != "off")):
            shadow = None  # shadow mode writes opinions/readings to a private DB in the state dir, never to the brain DB

            def conn_for(part):
                nonlocal shadow
                if mode(part) == "on" and cw is not None:
                    return cw
                if shadow is None:
                    shadow = sqlite3.connect(os.path.join(sd, "grf_shadow.db"))
                return shadow
            if self.it and fetch and mode("interest") != "off":
                P["interest"] = it = self.it.step(conn_for("interest"), llm, fetch, _opinions(conn_for("opinion")), facts, sd, now)
                facts.update({"arxiv_summary": it.get("summary", ""), "new_evidence_ids": it.get("new_ids", [])})
            if self.op and mode("opinion") != "off":
                hint = [t for t, _ in (P.get("interest", {}).get("topics") or [])][:3]
                P["opinion"] = self.op.step(conn_for("opinion"), llm, facts, hint, sd, now)
            if shadow is not None:
                shadow.commit(); shadow.close()
        self.prev["confidence_self"] = m["confidence_self"]
        self.prev["steps"] += 1
        return {"ts": round(now, 3), "parts": P, "flags": flags}


def _opinions(conn):
    """Current opinions as {subject: {sicherheit, haltung}} for the interest organ (low certainty -> candidate topic)."""
    try:
        rows = conn.execute("select gegenstand, sicherheit, haltung from f2_meinung").fetchall()
    except sqlite3.Error:
        return {}
    return {g: {"sicherheit": float(si or 0.0), "haltung": h or ""} for g, si, h in rows}


# ---- injected effects (the only I/O besides the DBs)
def probes_for(c, g):
    def newest_age(table):
        if not DA.has(c, table):
            return -1.0
        ts = c.execute("select max(ts) from %s" % table).fetchone()[0]
        return math.log1p(max(0.0, time.time() - ts)) if ts else -1.0

    def errors():
        if not DA.has(c, "aktion_log"):
            return -1.0
        r = c.execute("select count(*), sum(case when ok=0 then 1 else 0 end) from aktion_log where ts>? and ok is not null", (time.time() - 900,)).fetchone()
        return (r[1] or 0) / r[0] if r[0] else 0.0

    def replay_small():
        rep = g.sm.sleep_replay(g.sm.ring[-64:], epochs=1, budget_s=1.0)
        return float(rep.get("loss_after", 0.0))
    return {"probe_grid_freshness": lambda: newest_age("f3_grid_v2_log"), "probe_retina_age": lambda: newest_age("f2_retina_obs"),
            "probe_action_errors": errors, "replay_small": replay_small, "noop": lambda: 0.0}


def gwt_post(db_path):  # db_path = state dir (fallback store)
    """Post an agenda goal into the guest's global workspace via the GWT signal router (kind grf.agenda). No user prompt involved."""
    def post(goal):
        try:
            import mgd_gwt
            import mgd_gwt_router
            st = mgd_gwt.Store(os.environ.get("MGD_GWT_DB") or os.path.join(db_path, "gwt_shadow.db"))  # guest units set MGD_GWT_DB = the mgd-gui store
            r = mgd_gwt_router.Router(st)
            txt = "GRF agenda goal #%s: %s (EFE %.3f, confidence_self %.2f)" % (goal.get("n"), goal.get("action"), goal.get("efe", 0.0), goal.get("confidence", 0.0))
            res = r.post("grf", "grf.agenda", "goal", txt, severity=0.6, value=txt)
            return bool(res.get("accepted"))
        except Exception as e:  # never raise into the step
            sys.stderr.write("grf gwt_post: %s %s\n" % (type(e).__name__, str(e)[:120]))
            return False
    return post


POOL_HOSTS = ("127.0.0.1", "localhost", "10.0.2.100", "10.0.2.2")


def pool_llm():
    base = (os.environ.get("MGD_GRF_POOL") or os.environ.get("OMNIPOOL_URL") or "http://127.0.0.1:8799").rstrip("/")
    if urllib.parse.urlparse(base).hostname not in POOL_HOSTS:  # the pool key never leaves loopback / the VM gateway
        return lambda *a, **k: None
    kf = os.environ.get("MGD_GRF_POOL_KEY_FILE") or os.path.expanduser("~/.config/frank_vault/omnipool.key")
    model = os.environ.get("MGD_GRF_MODEL", "omnipool-auto")

    def call(system, prompt, max_tokens=600):
        try:
            with open(kf) as f:
                key = f.read().strip()
        except OSError:
            return None
        body = json.dumps({"model": model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}).encode()
        rq = urllib.request.Request(base + "/v1/chat/completions", data=body, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=int(os.environ.get("MGD_GRF_POOL_TIMEOUT", "90"))) as r:
                return (json.load(r)["choices"][0]["message"]["content"] or "").strip() or None
        except Exception:
            return None
    return call


def arxiv_fetch():
    """arXiv ONLY, through the host gate (which itself only talks to export.arxiv.org)."""
    base = os.environ.get("MGD_ARXIV_GATE", "http://127.0.0.1:8867").rstrip("/")

    def fetch(q, n=5):
        url = base + "/arxiv?" + urllib.parse.urlencode({"q": q, "n": int(n)})
        try:
            with urllib.request.urlopen(url, timeout=150) as r:  # gate may fall back to the slower arXiv search page
                d = json.load(r)
            return d if isinstance(d, list) else []
        except Exception:
            return None
    return fetch


# ---- commands
def _open(args):
    c = DA.connect(args.db)
    cw = DA.connect(args.write_db, write=True) if getattr(args, "write_db", None) else None
    return c, cw


def _warm(sd):
    g = GRF()
    if mode("persist") == "off":
        return g, False, "persist_off"
    payload, why = load_state(sd)
    if payload is None:
        return g, False, why
    try:
        g.restore(payload)
        return g, True, "ok"
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        return GRF(), False, "restore_failed:%s" % type(e).__name__


def _persist(g, sd):
    if mode("persist") != "off":
        save_state(sd, g.snapshot())


def cmd_live(args, sd):
    """one live step; serialised by a lock so the salience interrupt (hook) and the timer never step at the same time"""
    import fcntl
    os.makedirs(sd, mode=0o700, exist_ok=True)
    with open(os.path.join(sd, "live.lock"), "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return _cmd_live(args, sd)


def _cmd_live(args, sd):
    g, warm, why = _warm(sd)
    c, cw = _open(args)
    restored = [round(v, 6) for v in g.sm.z_self] if warm else None
    # Snapshot before step for counterfactual
    import copy
    pre_snapshot = copy.deepcopy(g.snapshot())   # step() mutates the live objects the snapshot points to
    t_step = time.time()
    rec = g.step(c, cw, sd, probes=probes_for(c, g), post=gwt_post(sd) if args.write_db else None,
                 llm=pool_llm() if not args.no_llm else None, fetch=arxiv_fetch() if not args.no_llm else None)
    if g.time_on:   # the duration sense also learns how long its own GRF step takes
        try:
            import mgd_grf_time as TM
            pt = (rec.get("parts") or {}).get("time") or {}
            TM.TimeSense(sd).observe("grf_step", TM.feats(0, None, pt.get("dilation")), time.time() - t_step, time.time())
        except Exception:
            pass
    rec["warm_start"], rec["warm_reason"], rec["restored_z_self"] = warm, why, restored
    # Counterfactual sweep
    if mode("counterfactual") != "off":
        try:
            import mgd_grf_counterfactual as CF
            rec.setdefault("parts", {})["counterfactual"] = {"sweep": CF.standard_sweep(pre_snapshot, c)}
        except Exception as e:
            rec.setdefault("parts", {})["counterfactual"] = {"error": type(e).__name__}
    _persist(g, sd)
    append_jsonl(os.path.join(sd, "grf_log.jsonl"), rec)
    if cw is not None:
        cw.commit()
    print(json.dumps(rec, separators=(",", ":")))


def history_vectors(g, c, days=7, step_s=3600.0, now=None):
    now = time.time() if now is None else now
    emb = DA.emb_features(c)
    out, t = [], now - days * 86400
    while t <= now:
        f, _ = DA.features(c, t, emb=emb)
        x = [f[k] for k in DA.X]
        g.std_x.update(x)
        out.append(g.std_x.z(x))
        t += step_s
    return out


def cmd_sleep(args, sd, g=None, warm=None):
    os.makedirs(sd, mode=0o700, exist_ok=True)
    if g is None:
        g, warm, _ = _warm(sd)
    os.nice(19) if os.nice(0) < 19 else None
    c = DA.connect(args.db)
    vec = g.sm.ring + history_vectors(g, c)
    random.Random(g.sm.n).shuffle(vec)
    rep = g.sm.sleep_replay(vec, epochs=3, budget_s=float(args.seconds or os.environ.get("MGD_GRF_BOOT_S", "30")))
    _persist(g, sd)
    out = {"ts": round(time.time(), 3), "sleep": rep, "warm_start": bool(warm)}
    append_jsonl(os.path.join(sd, "grf_log.jsonl"), out)
    return out


def cmd_boot(args, sd):
    g, warm, why = _warm(sd)
    out = cmd_sleep(args, sd, g, warm)
    out["warm_reason"] = why
    print(json.dumps(out, separators=(",", ":")))


def cmd_status(args, sd):
    payload, why = load_state(sd)
    if payload is None:
        print(json.dumps({"state": why}))
        return
    sm = payload["sm"]
    print(json.dumps({"state": why, "steps": payload["prev"]["steps"], "z_self": sm["z_self"], "z_var": sm["z_var"], "n": sm["n"],
                      "tonic_da": payload["val"].get("tonic"), "confidence_self": payload["prev"]["confidence_self"]}))


# ---- pre-registered bench (docs/GRF_SELF_MODEL.md, section Bench)
def _lstsq(X, y, ridge=1e-6):
    p = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (ridge if i == j else 0.0) for j in range(p)] for i in range(p)]
    b = [sum(r[i] * t for r, t in zip(X, y)) for i in range(p)]
    for i in range(p):  # Gaussian elimination with partial pivoting
        piv = max(range(i, p), key=lambda r: abs(A[r][i]))
        A[i], A[piv], b[i], b[piv] = A[piv], A[i], b[piv], b[i]
        for r in range(i + 1, p):
            fct = A[r][i] / A[i][i] if A[i][i] else 0.0
            for cc in range(i, p):
                A[r][cc] -= fct * A[i][cc]
            b[r] -= fct * b[i]
    w = [0.0] * p
    for i in range(p - 1, -1, -1):
        w[i] = (b[i] - sum(A[i][cc] * w[cc] for cc in range(i + 1, p))) / A[i][i] if A[i][i] else 0.0
    return w


def compare(target_now, target_next, signal, seed=11, boots=1000):
    """AR(1) baseline (fit on first 60 %) vs AR(1)+signal; MAE on last 40 %; bootstrap CI of MAE(base)-MAE(model)."""
    rows = [(a, b, s) for a, b, s in zip(target_now, target_next, signal) if None not in (a, b, s)]
    n = len(rows)
    cut = int(0.6 * n)
    tr, te = rows[:cut], rows[cut:]
    if len(tr) < 10 or len(te) < 10:
        return {"verdict": "NULL", "n": len(te), "reason": "too few windows"}
    wb = _lstsq([[1.0, a] for a, _, _ in tr], [b for _, b, _ in tr])
    wm = _lstsq([[1.0, a, s] for a, _, s in tr], [b for _, b, _ in tr])
    eb = [abs(b - (wb[0] + wb[1] * a)) for a, b, _ in te]
    em = [abs(b - (wm[0] + wm[1] * a + wm[2] * s)) for a, b, s in te]
    diff = [x - y for x, y in zip(eb, em)]
    r = random.Random(seed)
    means = sorted(sum(diff[r.randrange(len(diff))] for _ in diff) / len(diff) for _ in range(boots))
    lo, hi = means[int(0.025 * boots)], means[int(0.975 * boots) - 1]
    verdict = "PASS" if lo > 0 else "HARM" if hi < 0 else "NULL"
    return {"verdict": verdict, "n": len(te), "mae_base": round(sum(eb) / len(eb), 6), "mae_model": round(sum(em) / len(em), 6), "ci95": [round(lo, 6), round(hi, 6)]}


def cmd_bench(args, sd):
    os.nice(19) if os.nice(0) < 19 else None
    c = DA.connect(args.db)
    g = GRF()
    emb = DA.emb_features(c)
    now = time.time()
    t = now - args.days * 86400
    T1, T2, sur, conf, ton = [], [], [], [], []
    while t <= now:   # strictly causal: each step sees only data <= t
        rec = g.step(c, None, None, t=t, emb=emb, act=False)
        f, _ = DA.features(c, t, emb=emb)
        T1.append(1.0 - f["act_ok"] if f["act_n"] > 0 else None)
        T2.append(f["grid_abstain"] if f["grid_n"] > 0 else None)
        sur.append(rec["parts"]["self_model"]["recon_loss"]); conf.append(rec["parts"]["meta_grid"]["confidence_self"]); ton.append(rec["parts"]["valence"]["tonic_da"])
        t += 3600.0
    dton = [None] + [b - a for a, b in zip(ton, ton[1:])]
    res = {"H1": compare(T1[:-1], T1[1:], sur[:-1]), "H2": compare(T2[:-1], T2[1:], conf[:-1]), "H3": compare(T1[:-1], T1[1:], dton[:-1]),
           "meta": {"days": args.days, "windows": len(T1), "t1_windows": sum(1 for v in T1 if v is not None), "t2_windows": sum(1 for v in T2 if v is not None),
                    "baseline": "AR(1) fitted on first 60%", "claims": "functional prediction test only; no consciousness claim"}}
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({h: res[h]["verdict"] for h in ("H1", "H2", "H3")}))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mgd_grf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("live", "boot", "sleep", "status", "bench"):
        p = sub.add_parser(name)
        p.add_argument("--state")
        if name != "status":
            p.add_argument("--db", required=True)
        if name in ("live", "boot"):
            p.add_argument("--write-db")
        if name == "live":
            p.add_argument("--no-llm", action="store_true")
        if name in ("boot", "sleep"):
            p.add_argument("--seconds", type=float)
        if name == "bench":
            p.add_argument("--out", required=True)
            p.add_argument("--days", type=int, default=14)
    args = ap.parse_args(argv)
    if mode() == "off":
        print("GRF_OFF")
        return 0
    sd = state_dir(args.state)
    if os.path.exists(os.path.join(sd, "KILL")) and args.cmd != "status":
        print(json.dumps({"killed": True, "state": sd}))
        return 0
    {"live": cmd_live, "boot": cmd_boot, "sleep": lambda a, s: print(json.dumps(cmd_sleep(a, s))), "status": cmd_status, "bench": cmd_bench}[args.cmd](args, sd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
