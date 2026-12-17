"""koerper_zwilling/sim.py -- the simulation stations of the twin (stdlib only, no numpy).

Subsystem models, all fitted from the machine's own measurements (series.jsonl) and validated on later, unseen time:
  thermal   2-node lumped RC (package node T1, slow node T2), power proxy x = util * (f/fmax)^alpha
  freq      f/fmax = linear in [1, util, util^2, T1]
  memory    accounting identity: MemAvailable ~ MemTotal - (sum anon RSS + SUnreclaim + PageTables + KernelStack + Percpu + Shmem) + c
  latency   1 ms-sleep overshoot ~ linear in [1, load1/ncpu, psi_cpu]
  disk      root used bytes ~ linear trend in time
Every model is compared with a naive baseline (persistence or training mean). Honest outcome: skill = 1 - twin_mae/baseline_mae.
"""
import json
import math

# ------------------------------------------------------------------ tiny linear algebra
def ols(X, y, ridge=1e-9):
    """Least squares via normal equations + Gauss-Jordan. X rows are feature lists. -> coefficient list"""
    n = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (ridge if i == j else 0.0) for j in range(n)] + [sum(r[i] * t for r, t in zip(X, y))]
         for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(A[r][i]))
        A[i], A[p] = A[p], A[i]
        if abs(A[i][i]) < 1e-18:
            raise ValueError("singular system")
        for r in range(n):
            if r != i:
                f = A[r][i] / A[i][i]
                for c in range(i, n + 1):
                    A[r][c] -= f * A[i][c]
    return [A[i][n] / A[i][i] for i in range(n)]


def mae(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))


# ------------------------------------------------------------------ series -> signals
def load_series(path):
    rows = []
    for line in open(path):
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows


def pick_channels(rows):
    """Choose the two thermal nodes by role from channel names present (no machine names in code)."""
    keys = set()
    for r in rows:
        keys |= set(r["temps"])
    pkg = next((k for k in sorted(keys) if "package" in k.lower()), None) or next((k for k in sorted(keys) if "x86_pkg" in k.lower()), None)
    pkg = pkg or next((k for k in sorted(keys) if k.lower().split("/")[-1] in ("tctl", "tdie")), None)   # AMD k10temp labels (public kernel driver names)
    slow = next((k for k in sorted(keys) if "composite" in k.lower()), None)
    if slow is None:
        slow = next((k for k in sorted(keys) if k.startswith("zone/") and "pkg" not in k.lower()), None)
    return pkg, slow


def signals(rows, fmax_khz, ncpu):
    """Per-sample signals; util from /proc/stat deltas. Skips the first row."""
    pkg, slow = pick_channels(rows)
    out = []
    for a, b in zip(rows, rows[1:]):
        sa, sb = (a["cpu"] or {}).get("stat"), (b["cpu"] or {}).get("stat")
        fs = (b["cpu"] or {}).get("freq_khz") or []
        if not sa or not sb or not fs or pkg not in b["temps"] or slow not in b["temps"]:
            continue
        da = sb["all"] - sa["all"]
        if da <= 0:
            continue
        s = {"ts": b["ts"], "dt": b["ts"] - a["ts"], "util": (sb["busy"] - sa["busy"]) / da,
             "f": (sum(fs) / len(fs)) / fmax_khz, "T1": b["temps"][pkg], "T2": b["temps"][slow],
             "load_pc": b["cpu"]["load1"] / ncpu, "psi_cpu": (b["cpu"]["psi"] or {}).get("cpu") or 0.0,
             "lat": b.get("lat", {}).get("med_us"), "lat95": b.get("lat", {}).get("p95_us"),
             "mem": b["mem"], "procsum": b.get("procsum"), "root_used": b.get("root_used_b"), "burn": b.get("burn", 0)}
        out.append(s)
    return out, pkg, slow


# ------------------------------------------------------------------ thermal
def _x(s, alpha):
    return s["util"] * (max(s["f"], 1e-3) ** alpha)


def fit_thermal(sig, alphas=(1.0, 2.0, 3.0)):
    """dT1/dt = c0 + c1*T1 + c2*T2 + c3*x ; dT2/dt = d0 + d1*T1 + d2*T2. Pick alpha by one-step error."""
    best = None
    for al in alphas:
        X1, y1, X2, y2 = [], [], [], []
        for a, b in zip(sig, sig[1:]):
            dt = b["ts"] - a["ts"]
            if not 0.5 < dt < 60:
                continue
            X1.append([1, a["T1"], a["T2"], _x(a, al)])
            y1.append((b["T1"] - a["T1"]) / dt)
            X2.append([1, a["T1"], a["T2"]])
            y2.append((b["T2"] - a["T2"]) / dt)
        if len(X1) < 20:
            raise ValueError("too few samples for thermal fit: %d" % len(X1))
        c = ols(X1, y1)
        d = ols(X2, y2)
        err = mae([sum(f * w for f, w in zip(r, c)) for r in X1], y1)
        if best is None or err < best["err"]:
            best = {"alpha": al, "c": c, "d": d, "err": err, "n": len(X1)}
    return best


def thermal_step(T1, T2, x, dt, p):
    c, d = p["c"], p["d"]
    n1 = T1 + dt * (c[0] + c[1] * T1 + c[2] * T2 + c[3] * x)
    n2 = T2 + dt * (d[0] + d[1] * T1 + d[2] * T2)
    return n1, n2


def thermal_rollout(sig, k0, horizon_s, p, mode="true_input"):
    """From sample k0 simulate until horizon_s. mode: true_input (measured load known) | persist (last load held)."""
    T1, T2 = sig[k0]["T1"], sig[k0]["T2"]
    t = sig[k0]["ts"]
    j = k0
    while j + 1 < len(sig) and sig[j + 1]["ts"] - sig[k0]["ts"] <= horizon_s + 1e-6:
        dt = sig[j + 1]["ts"] - sig[j]["ts"]
        xin = _x(sig[j], p["alpha"]) if mode == "true_input" else _x(sig[k0], p["alpha"])
        # clamp the state to the physical range so an unstable fit cannot run away silently
        T1, T2 = thermal_step(T1, T2, xin, dt, p)
        T1, T2 = min(130.0, max(-20.0, T1)), min(130.0, max(-20.0, T2))
        j += 1
    return j, T1, T2


def steady_state(p, x):
    """Closed-form fixed point of the fitted linear model for constant x (solved with exact rationals elsewhere)."""
    c, d = p["c"], p["d"]
    # c0 + c1*T1 + c2*T2 + c3*x = 0 ; d0 + d1*T1 + d2*T2 = 0
    a11, a12, b1 = c[1], c[2], -(c[0] + c[3] * x)
    a21, a22, b2 = d[1], d[2], -d[0]
    det = a11 * a22 - a12 * a21
    if abs(det) < 1e-18:
        return None
    return ((b1 * a22 - a12 * b2) / det, (a11 * b2 - b1 * a21) / det)


def eval_thermal(sig_test, p, horizons=(30, 120)):
    res = {}
    for H in horizons:
        for mode in ("true_input", "persist"):
            tw, bl, tw2, bl2 = [], [], [], []
            for k in range(0, len(sig_test) - 1, 2):
                j, T1, T2 = thermal_rollout(sig_test, k, H, p, mode)
                if sig_test[j]["ts"] - sig_test[k]["ts"] < H * 0.8:
                    continue
                tw.append(T1)
                bl.append(sig_test[k]["T1"])
                tw2.append(T2)
                res.setdefault((H, mode, "truth"), [])
                res[(H, mode, "truth")].append((sig_test[j]["T1"], sig_test[j]["T2"], sig_test[k]["T1"], sig_test[k]["T2"], T1, T2))
    out = []
    for (H, mode, _), rows in res.items():
        t1 = [r[0] for r in rows]
        t2 = [r[1] for r in rows]
        out.append({"subsystem": "thermal_pkg", "metric": "T1 H=%ds %s" % (H, mode), "n": len(rows),
                    "twin_mae": mae([r[4] for r in rows], t1), "baseline_mae": mae([r[2] for r in rows], t1), "unit": "degC",
                    "signal_sd": _sd(t1)})
        out.append({"subsystem": "thermal_slow_node", "metric": "T2 H=%ds %s" % (H, mode), "n": len(rows),
                    "twin_mae": mae([r[5] for r in rows], t2), "baseline_mae": mae([r[3] for r in rows], t2), "unit": "degC",
                    "signal_sd": _sd(t2)})
    return out


def _sd(v):
    if len(v) < 2:
        return 0.0
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


# ------------------------------------------------------------------ frequency
def fit_freq(sig):
    X = [[1, s["util"], s["util"] ** 2, s["T1"] / 100.0] for s in sig]
    return {"w": ols(X, [s["f"] for s in sig]), "n": len(X)}


def eval_freq(sig_test, sig_train, p):
    pr = [sum(a * b for a, b in zip([1, s["util"], s["util"] ** 2, s["T1"] / 100.0], p["w"])) for s in sig_test]
    mean_f = sum(s["f"] for s in sig_train) / len(sig_train)
    truth = [s["f"] for s in sig_test]
    return {"subsystem": "cpu_freq", "metric": "mean f/fmax from util,T (nowcast)", "n": len(truth), "twin_mae": mae(pr, truth),
            "baseline_mae": mae([mean_f] * len(truth), truth), "unit": "fraction of fmax", "signal_sd": _sd(truth)}


# ------------------------------------------------------------------ memory accounting
def mem_pred_used_kb(s):
    m, ps = s["mem"], s["procsum"]
    if not ps or any(m.get(k) is None for k in ("SUnreclaim", "PageTables", "KernelStack", "Percpu", "Shmem")):
        return None
    return ps["anon_kb"] + m["SUnreclaim"] + m["PageTables"] + m["KernelStack"] + m["Percpu"] + m["Shmem"]


def fit_mem(sig):
    pts = [(mem_pred_used_kb(s), s["mem"]["MemTotal"] - s["mem"]["MemAvailable"]) for s in sig if mem_pred_used_kb(s) is not None]
    if len(pts) < 5:
        raise ValueError("too few memory points: %d" % len(pts))
    off = sum(b - a for a, b in pts) / len(pts)      # one constant: what the identity does not see
    return {"offset_kb": off, "n": len(pts)}


def eval_mem(sig_test, sig_train, p):
    pts = [(mem_pred_used_kb(s) + p["offset_kb"], s["mem"]["MemTotal"] - s["mem"]["MemAvailable"], s["mem"]["MemTotal"]) for s in sig_test
           if mem_pred_used_kb(s) is not None]
    tr = [s["mem"]["MemTotal"] - s["mem"]["MemAvailable"] for s in sig_train]
    base = sum(tr) / len(tr)
    truth = [b / 1024.0 for _, b, _ in pts]
    return {"subsystem": "memory", "metric": "used MB from per-process accounting identity", "n": len(pts),
            "twin_mae": mae([a / 1024.0 for a, _, _ in pts], truth), "baseline_mae": mae([base / 1024.0] * len(pts), truth),
            "unit": "MB", "signal_sd": _sd(truth)}


# ------------------------------------------------------------------ scheduler latency
def fit_lat(sig):
    s2 = [s for s in sig if s["lat"] is not None]
    X = [[1, s["load_pc"], s["psi_cpu"] / 100.0] for s in s2]
    return {"w": ols(X, [s["lat"] for s in s2]), "n": len(X)}


def eval_lat(sig_test, sig_train, p):
    t2 = [s for s in sig_test if s["lat"] is not None]
    tr = [s["lat"] for s in sig_train if s["lat"] is not None]
    mean_l = sum(tr) / len(tr)
    pr = [sum(a * b for a, b in zip([1, s["load_pc"], s["psi_cpu"] / 100.0], p["w"])) for s in t2]
    truth = [s["lat"] for s in t2]
    return {"subsystem": "sched_latency", "metric": "median 1ms-sleep overshoot from load,PSI", "n": len(truth),
            "twin_mae": mae(pr, truth), "baseline_mae": mae([mean_l] * len(truth), truth), "unit": "us", "signal_sd": _sd(truth)}


# ------------------------------------------------------------------ disk trend
def fit_disk(sig):
    pts = [(s["ts"], s["root_used"]) for s in sig if s["root_used"] is not None]
    if len(pts) < 5:
        raise ValueError("too few disk points")
    t0 = pts[0][0]
    X = [[1, (t - t0) / 3600.0] for t, _ in pts]
    return {"t0": t0, "w": ols(X, [u / 1e9 for _, u in pts]), "n": len(pts)}


def eval_disk(sig_test, sig_train, p):
    pts = [(s["ts"], s["root_used"] / 1e9) for s in sig_test if s["root_used"] is not None]
    pr = [p["w"][0] + p["w"][1] * (t - p["t0"]) / 3600.0 for t, _ in pts]
    last = sig_train[-1]["root_used"] / 1e9
    truth = [u for _, u in pts]
    return {"subsystem": "disk_used", "metric": "root used GB, linear trend", "n": len(pts), "twin_mae": mae(pr, truth),
            "baseline_mae": mae([last] * len(pts), truth), "unit": "GB", "signal_sd": _sd(truth)}


# ------------------------------------------------------------------ driver
def fit_all(sig):
    out = {"thermal": fit_thermal(sig), "freq": fit_freq(sig), "latency": fit_lat(sig)}
    for name, fn in (("memory", fit_mem), ("disk", fit_disk)):
        try:
            out[name] = fn(sig)
        except ValueError as e:
            out[name] = {"error": str(e)}
    return out


def eval_all(sig_test, sig_train, params):
    res = eval_thermal(sig_test, params["thermal"])
    res.append(eval_freq(sig_test, sig_train, params["freq"]))
    res.append(eval_lat(sig_test, sig_train, params["latency"]))
    for name, fn in (("memory", eval_mem), ("disk", eval_disk)):
        if "error" not in params[name]:
            res.append(fn(sig_test, sig_train, params[name]))
    for r in res:
        r["skill"] = None if r["baseline_mae"] == 0 else 1.0 - r["twin_mae"] / r["baseline_mae"]
    return res
