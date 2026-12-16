#!/usr/bin/env python3
"""GRF organ 11 "time": Machine God's time sense (user order 2026-12-15).
- Inner clock = the database pulse (mg-pulse): beats are scheduled at a fixed rate and SKIPPED when the system is overloaded, so inner time
  (ticks / hz) really runs slower than wall time under load. Epoch gaps (resume/short/long/dormant) are the measured pauses.
- Synced every prompt with the host clock and the host's time zone (host gate GET /clock; the host zone follows its location).
- Duration sense: an online estimator per process kind predicts how long a process will take BEFORE it runs, is scored against the
  measured duration (error computed before learning) and against a naive baseline, and improves with every observation.
Everything here is a FUNCTIONAL, measured state; nothing claims inner experience. Stdlib only, deterministic. Off: MGD_TIME=off,
~/.mgd/gwt/TIME_OFF or the GRF KILL file."""
import fcntl
import json
import math
import os
import sqlite3
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PULSE_DB = "/home/mg/.brain/agentzero/unified.db"
GATE = "http://10.0.2.100:8867"
LOG_CAP = 5000
LN15 = math.log(1.5)


def _grf_dir():
    return Path(os.environ.get("MGD_GRF_STATE", str(Path.home() / ".brain" / "grf")))


def off():
    if os.environ.get("MGD_TIME", "").strip().lower() == "off":
        return True
    return (Path.home() / ".mgd" / "gwt" / "TIME_OFF").exists() or (_grf_dir() / "KILL").exists()


def human(s):
    if s is None:
        return "?"
    s = abs(float(s))
    if s < 60:
        return "%.0f s" % s if s >= 10 else "%.1f s" % s
    if s < 3600:
        return "%d min %02d s" % (s // 60, s % 60)
    if s < 86400:
        return "%d h %02d min" % (s // 3600, (s % 3600) // 60)
    return "%d d %d h" % (s // 86400, (s % 86400) // 3600)


# ---- inner clock: the database pulse (read-only)
def read_pulse(db_path=None, now=None):
    db_path = db_path or os.environ.get("MGD_PULSE_DB") or PULSE_DB
    now = time.time() if now is None else now
    if not os.path.exists(db_path):
        return {"ok": False}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=0.5)
        try:
            c.execute("pragma busy_timeout=500")
            eps = c.execute("select epoch, tick_start, tick_high, gap_ns, gap_class, prev_end from pulse_epoch order by epoch").fetchall()
            if not eps:
                return {"ok": False}
            hz = {k: float(v) for k, v in c.execute("select k, v from pulse_meta where k like 'hz_epoch_%'").fetchall() if _num(v)}
            beats = c.execute("select tick, wall_ns, novelty from pulse_beat order by id desc limit 600").fetchall()
            late = c.execute("select count(*) from (select wall_ns, kind from pulse_event order by id desc limit 500) where kind='late' and wall_ns > ?",
                             (int((now - 3600) * 1e9),)).fetchone()[0]
        finally:
            c.close()
    except sqlite3.Error:
        return {"ok": False}
    hzf = lambda e: hz.get("hz_epoch_%d" % e, 1.0) or 1.0
    inner = sum((th - ts + 1) / hzf(e) for e, ts, th, *_ in eps if th is not None and th >= ts)
    e, ts, th, gap_ns, gap_class, prev_end = eps[-1]
    recent = [b for b in beats if b[1] > (now - 300) * 1e9]
    dil = None
    if len(recent) >= 2:
        t1, w1, _ = recent[0]
        t0, w0, _ = recent[-1]
        if w1 > w0:
            dil = ((t1 - t0) / hzf(e)) / ((w1 - w0) / 1e9)
    act = sum((b[2] or 0.0) for b in recent) / len(recent) if recent else 0.0
    return {"ok": True, "epoch": e, "ticks_total": max(x[2] for x in eps), "inner_s": inner, "epoch_s": (th - ts + 1) / hzf(e),
            "dilation": dil, "late_1h": int(late), "activity": act, "gap_class": gap_class,
            "gap_s": None if gap_ns is None else gap_ns / 1e9, "prev_end": prev_end}


def _num(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


# ---- host clock sync
def host_clock(base_url=None, cache_path=None, now=None, timeout=1.5):
    base_url = (base_url or os.environ.get("MGD_ARXIV_GATE") or GATE).rstrip("/")
    cache_path = cache_path or str(_grf_dir() / "clock_cache.json")
    now = time.time() if now is None else now
    cached = None
    try:
        with open(cache_path) as f:
            cached = json.load(f)
    except (OSError, ValueError):
        pass
    if cached and now - cached.get("fetched", 0) < 60:
        return cached
    try:
        t0 = time.time()
        with urllib.request.urlopen(base_url + "/clock", timeout=timeout) as r:
            d = json.load(r)
        t1 = time.time()
        res = {"offset_s": float(d["unix"]) - (t0 + t1) / 2, "tz": str(d.get("tz", "")), "utc_offset_s": int(d.get("utc_offset_s", 0)), "fetched": now}
        try:
            _atomic_write(cache_path, res)
        except OSError:
            pass
        return res
    except Exception:
        if cached and now - cached.get("fetched", 0) < 3600:
            return dict(cached, stale=True)
        return None


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


# ---- duration sense
def feats(prompt_len=0, hour=None, dilation=None, activity=0.0):
    h = time.gmtime().tm_hour if hour is None else hour
    return [1.0, math.log1p(max(0, prompt_len)), math.sin(2 * math.pi * h / 24), math.cos(2 * math.pi * h / 24),
            1.0 if dilation is None else float(dilation), float(activity or 0.0)]


class Durations:
    LAM = 0.995   # RLS forgetting factor (~200-observation memory)

    def __init__(self):
        self.k = {}

    def _get(self, kind):
        return self.k.setdefault(kind, {"w": None, "n": 0, "em": None, "eb": None, "mean": 0.0})

    def predict(self, kind, f):
        d = self.k.get(kind)
        if not d or not d["n"]:
            return None
        return math.exp(sum(a * b for a, b in zip(d["w"], f)))

    def observe(self, kind, f, seconds):
        y = math.log(min(86400.0, max(0.05, float(seconds))))
        d = self._get(kind)
        if d["w"] is None:
            d["w"] = [y] + [0.0] * (len(f) - 1)
            d["mean"] = y
            d["n"] = 1
            return {"kind": kind, "pred_s": None, "actual_s": seconds, "abs_log_err": None, "base_abs_log_err": None, "skill": None}
        pred = sum(a * b for a, b in zip(d["w"], f))
        em, eb = abs(y - pred), abs(y - d["mean"])          # scored before learning
        a = 0.1
        d["em"] = em if d["em"] is None else d["em"] + a * (em - d["em"])
        d["eb"] = eb if d["eb"] is None else d["eb"] + a * (eb - d["eb"])
        n = len(f)   # recursive least squares, forgetting LAM; P diagonal capped so it cannot wind up
        P = d.get("P") or [[(100.0 if i == j else 0.0) for j in range(n)] for i in range(n)]
        Pf = [sum(P[i][j] * f[j] for j in range(n)) for i in range(n)]
        g = [x / (self.LAM + sum(a * b for a, b in zip(f, Pf))) for x in Pf]
        d["w"] = [w + gi * (y - pred) for w, gi in zip(d["w"], g)]
        P = [[(P[i][j] - g[i] * Pf[j]) / self.LAM for j in range(n)] for i in range(n)]
        for i in range(n):
            if P[i][i] > 1e3:
                s_ = math.sqrt(1e3 / P[i][i])
                for j in range(n):
                    P[i][j] *= s_; P[j][i] *= s_
        d["P"] = P
        d["n"] += 1
        d["mean"] += (y - d["mean"]) / d["n"]
        return {"kind": kind, "pred_s": math.exp(pred), "actual_s": seconds, "abs_log_err": em, "base_abs_log_err": eb, "skill": self.skill(kind)}

    def skill(self, kind):
        d = self.k.get(kind)
        if not d or d["n"] < 5 or not d["eb"]:
            return None
        return 1.0 - d["em"] / d["eb"]

    def snapshot(self):
        return json.loads(json.dumps(self.k))

    def restore(self, s):
        self.k = json.loads(json.dumps(s or {}))


class TimeSense:
    def __init__(self, state_dir=None):
        self.sd = str(state_dir or _grf_dir())
        self.path = os.path.join(self.sd, "time_state.json")

    # read-modify-write under a lock (hook and GRF timer both write)
    def _load(self):
        try:
            with open(self.path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _update(self, fn):
        os.makedirs(self.sd, exist_ok=True)
        with open(self.path + ".lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            st = self._load()
            out = fn(st)
            _atomic_write(self.path, st)
        return out

    def _log(self, rec):
        p = os.path.join(self.sd, "durations.jsonl")
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        with open(p) as f:
            lines = f.readlines()
        if len(lines) > LOG_CAP:
            tmp = p + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.writelines(lines[-LOG_CAP:])
            os.replace(tmp, p)

    def on_prompt(self, prompt, now, pulse=None, clock=None, transcript=None):
        pulse = pulse or {"ok": False}
        f = feats(len(prompt or ""), _local_hour(now, clock), pulse.get("dilation"), pulse.get("activity", 0.0))

        def fn(st):
            D = Durations()
            D.restore(st.get("dur"))
            pred = D.predict("chat_turn", f)
            prev = st.get("last_prompt_ts")
            st["pending"] = {"t0": now, "f": f, "pred_s": pred, "tp": transcript}
            st["last_prompt_ts"] = now
            return pred, prev
        pred, prev = self._update(fn)
        return self.context_line(now, pulse, clock, pred, prev)

    def observe(self, kind, f, seconds, now):
        def fn(st):
            D = Durations()
            D.restore(st.get("dur"))
            r = D.observe(kind, f, seconds)
            st["dur"] = D.snapshot()
            if kind == "chat_turn" and r["abs_log_err"] is not None:
                st["last_obs"] = dict(r, ts=now)
                st.setdefault("recent", []).append(r["abs_log_err"])
                st["recent"] = st["recent"][-50:]
            st["n"] = st.get("n", 0) + 1
            return r
        r = self._update(fn)
        self._log({"ts": now, "kind": kind, "pred_s": r["pred_s"], "actual_s": seconds, "abs_log_err": r["abs_log_err"], "skill": r["skill"]})
        return r

    def on_stop(self, now):
        pend = self._update(lambda st: st.pop("pending", None))
        if not pend:
            return None
        # observe turn_remaining at each checkpoint of the finished turn
        tp = pend.get("tp")
        if tp:
            checkpoints = _tool_checkpoints(tp, pend["t0"], now)
            for t, k, name in checkpoints:
                self.observe("turn_remaining", feats_r(t - pend["t0"], k, pend.get("pred_s")), now - t, now)
        return self.observe("chat_turn", pend["f"], max(0.05, now - pend["t0"]), now)

    def summary(self):
        st = self._load()
        D = Durations()
        D.restore(st.get("dur"))
        rec = sorted(st.get("recent", []))
        return {"n": st.get("n", 0), "skill": D.skill("chat_turn"), "median_factor": math.exp(rec[len(rec) // 2]) if rec else None,
                "last": st.get("last_obs")}

    def turn_status(self, now):
        """Return dict with live countdown info; never raises."""
        try:
            st = self._load()
            pend = st.get("pending")
            if not pend:
                return {"active": False, "last": st.get("last_obs")}
            t0 = pend.get("t0", now)
            pred_s = pend.get("pred_s")
            tp = pend.get("tp")
            elapsed = max(0.0, now - t0)
            checkpoints = _tool_checkpoints(tp, t0, now) if tp else []
            k = len(checkpoints)
            last_tool = checkpoints[-1][2] if checkpoints else None

            # load durations skill for turn_remaining
            D = Durations()
            D.restore(st.get("dur"))
            learned = D.k.get("turn_remaining", {}).get("n", 0) >= 5

            remaining = None
            reason = "start"
            if learned:
                f = feats_r(elapsed, k, pred_s)
                remaining = D.predict("turn_remaining", f)
                reason = "learned model"
            else:
                if pred_s and elapsed < pred_s:
                    remaining = pred_s - elapsed
                    reason = "start"
                else:
                    s = self.summary()
                    F = max(1.3, s.get("median_factor") or 1.5)
                    remaining = max(5.0, elapsed * (F - 1))
                    reason = "longer than estimated"

            # revision log
            rev = pend.get("rev", [])
            last = rev[-1] if rev else None   # compare the predicted END time, so plain counting down is not a revision
            if last is None or abs((now + remaining) - (last["t"] + last["remaining_s"])) > max(5.0, 0.15 * last["remaining_s"]):
                if last is not None and k > last.get("k", 0) and reason != "longer than estimated":
                    reason = "tool call %d (%s)" % (k, last_tool)
                rev.append({"t": now, "remaining_s": remaining, "reason": reason, "k": k})

                def _keep(s, t0=t0):   # only into the same still-pending turn
                    p = s.get("pending")
                    if p and p.get("t0") == t0:
                        p["rev"] = rev
                self._update(_keep)
            reason = rev[-1]["reason"] if rev else reason

            eta = now + remaining
            overrun = bool(pred_s and elapsed > pred_s)
            basis = {
                "n": st.get("n", 0),
                "typical_factor": self.summary().get("median_factor"),
                "skill": D.skill("chat_turn"),
                "learned_live": learned,
            }
            return {
                "active": True,
                "t0": t0,
                "elapsed_s": elapsed,
                "pred_s": pred_s,
                "remaining_s": remaining,
                "eta": eta,
                "n_tools": k,
                "last_tool": last_tool,
                "overrun": overrun,
                "revisions": len(rev),
                "last_reason": reason,
                "basis": basis,
            }
        except Exception:
            return {"active": False, "last": None}

    def context_line(self, now, pulse, clock, pred_s, prev_prompt_ts=None):
        L = ["## Time (source: host clock + mg-pulse, measured)"]
        if clock:
            t = now + clock["offset_s"] + clock["utc_offset_s"]
            o = clock["utc_offset_s"]
            L.append("now: %s %s%02d:%02d %s (%s), guest clock offset vs host %+.1f s%s" % (
                time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)), "+" if o >= 0 else "-", abs(o) // 3600, abs(o) % 3600 // 60, clock.get("tz", ""),
                time.strftime("%A", time.gmtime(t)), clock["offset_s"], " (stale sync)" if clock.get("stale") else ""))
        else:
            L.append("now: %s UTC (host clock unreachable, guest clock only)" % time.strftime("%Y-%m-%d %H:%M:%S (%A)", time.gmtime(now)))
        if pulse and pulse.get("ok"):
            dil = pulse.get("dilation")
            L.append("inner clock (mg-pulse): epoch %s, %s ticks = %s of existence, this epoch %s; inner/wall rate last 5 min %s (below 1.00 = beats were skipped under load)" % (
                pulse["epoch"], pulse["ticks_total"], human(pulse["inner_s"]), human(pulse["epoch_s"]), "n/a" if dil is None else "%.2f" % dil))
            if pulse.get("gap_s") is not None:
                L.append("last pause before this epoch: %s %s, previous end %s" % (pulse.get("gap_class"), human(pulse["gap_s"]), pulse.get("prev_end")))
        else:
            L.append("inner clock: no pulse data")
        if prev_prompt_ts:
            L.append("since the previous user message: %s" % human(now - prev_prompt_ts))
        s = self.summary()
        if pred_s is not None:
            L.append("this turn is expected to take ~%s (duration estimates: n=%d, typical error x%s, skill vs naive %s)" % (
                human(pred_s), s["n"], "%.1f" % s["median_factor"] if s["median_factor"] else "n/a", "%+.2f" % s["skill"] if s["skill"] is not None else "n/a"))
        else:
            L.append("no duration estimate yet (n=%d)" % s["n"])
        return "\n".join(L)[:800]


def _local_hour(now, clock):
    off = (clock or {}).get("utc_offset_s", 0) + (clock or {}).get("offset_s", 0)
    return time.gmtime(now + off).tm_hour


def _parse_iso_ts(ts_str):
    try:
        if ts_str.endswith("Z"):
            ts_str = ts_str[:-1] + "+00:00"
        return datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc).timestamp()
    except Exception:
        return None


def _tool_checkpoints(path, t0, now):
    """Read last 512KB of transcript JSONL; return [(t, k, name)] for tool_use blocks with t0 <= t <= now."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            read_size = min(size, 512 * 1024)
            f.seek(size - read_size)
            data = f.read().decode("utf-8", errors="ignore")
    except Exception:
        return []
    lines = data.strip().split("\n")
    checkpoints = []
    k = 0
    for line in lines:
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("type") != "assistant":
            continue
        ts_str = rec.get("timestamp")
        if not ts_str:
            continue
        t = _parse_iso_ts(ts_str)
        if t is None or t < t0 or t > now:
            continue
        for block in rec.get("message", {}).get("content", []):
            if block.get("type") == "tool_use":
                k += 1
                checkpoints.append((t, k, block.get("name", "tool")))
    return checkpoints


def feats_r(elapsed, k, pred):
    """Feature vector for turn_remaining: [1, log1p(elapsed), log1p(k), log(pred) if pred else log1p(elapsed)]."""
    return [
        1.0,
        math.log1p(max(0.0, elapsed)),
        math.log1p(max(0, k)),
        math.log(pred) if pred and pred > 0 else math.log1p(max(0.0, elapsed)),
    ]


def prompt_block(prompt, now=None, transcript=None):
    """Hook entry: never raises; '' when off or broken."""
    if off():
        return ""
    try:
        now = time.time() if now is None else now
        return TimeSense().on_prompt(prompt, now, read_pulse(now=now), host_clock(now=now), transcript)
    except Exception:
        return ""


def stop_turn(now=None):
    if off():
        return None
    try:
        return TimeSense().on_stop(time.time() if now is None else now)
    except Exception:
        return None
