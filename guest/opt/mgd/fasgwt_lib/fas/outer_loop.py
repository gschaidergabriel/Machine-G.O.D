"""Shadow-only closed outer loop around the ECA: goal -> plan -> action -> outcome -> reward -> goal update.

A regulator with a ledger, nothing more. No authority, no consciousness claim, synthetic stakes. See SPEC_OUTER_LOOP.md.
Hard limits: only SAFE_ALLOW actions; checks are allow-listed read-only argv (no shell, no network, sandbox paths only);
the sandbox may not sit inside this package or ~/.claude / ~/.config; tables are append-only; the ECA is only driven
(observe/evaluate), never reconfigured.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time

from .eca import unresolved, verify_chain
from .language import digest
from .stream import Ledger

PKG_ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
SAFE_ALLOW = frozenset({"memory.write", "checkpoint.restore", "message.emit"})  # what ECA already uses
CHECK_EXE = frozenset({"grep", "cat", "ls", "wc", "stat", "sha256sum", "head", "tail"})  # read-only, no shell
SECRET_PARTS = ("vault", "keys.env", ".ssh", "last-resort", "token", "password", "credential", "secret")
TOKEN_COST = {"tick": 1, "fire": 10, "check": 5, "propose": 3}  # synthetic stakes, not API tokens
COST_W = {"wasted_fire": .1, "repeated_diagnosis": .1, "failed_check": .2, "budget_exhausted": .5, "seal_broken": 1.}
MULT_MIN, MULT_MAX, BUDGET_FLOOR = .25, 1.5, (4, 2, 30)  # floor: (steps, seconds, tokens)
FAMILIES = {  # base budget (steps, seconds, tokens), selection weight, concept the default check looks for
    "record-failure": dict(base=(24, 30, 120), w=1.0, concept="memory", text="record the open test failure and write it to memory"),
    "restore-checkpoint": dict(base=(24, 30, 120), w=.9, concept="recovery", text="restore the last verified checkpoint")}
UPDATE_TABLE = (  # (rule, outcome, reward >=, reward <, budget factor, next): first match wins, nothing is learned
    ("U1", "verified", .5, None, 1.1, "advance"),
    ("U2", "verified", None, .5, 1.0, "advance"),
    ("U3", "failed:budget", None, None, .5, "narrow"),
    ("U4", "failed:seal", None, None, .25, "narrow"))
GOAL_KEYS = {"schema", "id", "family", "text", "check", "budget", "mult", "proposed_at_n", "eca_state"}


def validate_check(chk, sandbox):
    """A check is exactly {argv, marker, timeout_s}: allow-listed read-only argv, sandbox paths only."""
    if type(chk) is not dict or set(chk) != {"argv", "marker", "timeout_s"}:
        raise ValueError("check must be exactly {argv, marker, timeout_s}")
    argv, marker, tmo = chk["argv"], chk["marker"], chk["timeout_s"]
    if type(argv) is not list or not 1 <= len(argv) <= 12 or not all(type(a) is str and 0 < len(a) <= 200 for a in argv):
        raise ValueError("argv")
    if argv[0] not in CHECK_EXE:
        raise ValueError("executable not allow-listed: %r" % argv[0])
    for a in argv[1:]:
        if ".." in a or any(p in a.lower() for p in SECRET_PARTS):
            raise ValueError("argument refused: %r" % a)
        if a.startswith("/") and not os.path.realpath(a).startswith(sandbox + os.sep):
            raise ValueError("path outside the sandbox: %r" % a)
    if type(marker) is not str or not 0 < len(marker) <= 200 or marker in " ".join(argv):
        raise ValueError("marker must be non-empty and must not appear in the command itself")
    if type(tmo) is not int or not 1 <= tmo <= 10:
        raise ValueError("timeout_s")


def run_check(chk, cwd):
    """Run a sealed check. ok = rc 0 AND marker in stdout; nothing else counts. Returns (ok, evidence)."""
    exe = shutil.which(chk["argv"][0], path="/usr/bin:/bin")
    if exe is None:
        return False, "executable missing"
    try:
        p = subprocess.run([exe] + chk["argv"][1:], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=chk["timeout_s"], env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except subprocess.TimeoutExpired:
        return False, "timeout"
    ok = p.returncode == 0 and chk["marker"] in p.stdout
    return ok, "rc=%d marker=%s out_sha=%s" % (p.returncode, "found" if ok else "absent", hashlib.sha256(p.stdout.encode()).hexdigest()[:16])


class OuterLoop:
    def __init__(self, eca, root, *, clock=time.monotonic, runner=run_check, max_open=3):
        if not set(eca.allow) <= SAFE_ALLOW:
            raise ValueError("ECA capability set outside SAFE_ALLOW: %s" % sorted(set(eca.allow) - SAFE_ALLOW))
        self.root = os.path.realpath(root)
        for bad in (PKG_ROOT, os.path.expanduser("~/.claude"), os.path.expanduser("~/.config")):
            if self.root == bad or self.root.startswith(bad + os.sep):
                raise ValueError("sandbox may not live inside " + bad)
        os.makedirs(self.root, exist_ok=True)
        self.eca, self.clock, self.runner, self.max_open = eca, clock, runner, max_open
        self.mem = os.path.join(self.root, "memory.jsonl")
        self.db = sqlite3.connect(os.path.join(self.root, "outer.sqlite"))
        self.db.executescript("""
        create table if not exists receipts(seq integer primary key, kind text, sha text, body text);
        create table if not exists goals(id text primary key, record text, seal text, eid integer, status text, reason text,
          steps integer, tokens integer, seconds real, winners text, reward real);
        create table if not exists costs(id integer primary key, goal text, kind text, weight real, at_n integer);
        create table if not exists families(name text primary key, mult real);""")
        self.led = Ledger(os.path.join(self.root, "ledger.sqlite"))

    def close(self):
        """Release both sqlite files; safe to call twice."""
        for c in (self.db, self.led.c):
            try:
                c.commit(); c.close()
            except sqlite3.ProgrammingError:
                pass

    # ---- receipts (hash chain, same scheme as eca.verify_chain) ----------------------------------
    def _receipt(self, kind, **body):
        row = self.db.execute("select seq, sha from receipts order by seq desc limit 1").fetchone()
        rec = {"schema": "fas.outer.receipt/1", "mode": "SHADOW", "authority": "none", "kind": kind,
               "seq": (row[0] if row else 0) + 1, **body, "parent": row[1] if row else None}
        rec["receipt_sha256"] = digest(rec)
        self.db.execute("insert into receipts values(?,?,?,?)", (rec["seq"], kind, rec["receipt_sha256"], json.dumps(rec)))
        return rec

    def receipts(self):
        return [json.loads(b) for (b,) in self.db.execute("select body from receipts order by seq")]

    def audit(self):
        """Chain verifies AND every goal row still matches its seal and its proposal receipt."""
        rs = self.receipts()
        if not verify_chain(rs):
            return False
        sealed = {r["goal"]: r["seal"] for r in rs if r["kind"] == "goal_proposed"}
        return all(digest(json.loads(rec)) == seal == sealed.get(gid)
                   for gid, rec, seal in self.db.execute("select id, record, seal from goals"))

    # ---- goals -------------------------------------------------------------------------------------
    def mult(self, family):
        r = self.db.execute("select mult from families where name=?", (family,)).fetchone()
        return r[0] if r else 1.0

    def budget(self, family):
        m = self.mult(family)
        return {k: max(f, round(b * m)) for k, b, f in zip(("steps", "seconds", "tokens"), FAMILIES[family]["base"], BUDGET_FLOOR)}

    def _pick(self):
        trig = list(FAMILIES) if unresolved(self.eca.state) > 0 else []
        last = self.db.execute("select body from receipts where kind='update' order by seq desc limit 1").fetchone()
        if last and len(trig) > 1:
            u = json.loads(last[0])
            if u["next"] == "narrow":  # table rule: do not re-propose the family that just lost
                trig = [f for f in trig if f != u["family"]]
        return max(trig, key=lambda f: (round(self.mult(f) * FAMILIES[f]["w"], 6), f)) if trig else None

    def open_goals(self):
        return [r[0] for r in self.db.execute("select id from goals where status='open' order by rowid")]

    def propose(self, family=None, *, text=None, check=None):
        """The agent seals a goal. Returns the record, or None when no family is triggered."""
        family = family or self._pick()
        if family is None:
            return None
        if family not in FAMILIES:
            raise ValueError("unknown family")
        if len(self.open_goals()) >= self.max_open:
            raise ValueError("too many open goals")
        gid = "g%04d-%s" % (self.db.execute("select count(*) from goals").fetchone()[0] + 1, family)
        chk = check or {"argv": ["grep", "-h", gid, "memory.jsonl"], "marker": '"concept": "%s"' % FAMILIES[family]["concept"], "timeout_s": 5}
        validate_check(chk, self.root)
        rec = {"schema": "fas.outer.goal/1", "id": gid, "family": family, "text": text or FAMILIES[family]["text"], "check": chk,
               "budget": self.budget(family), "mult": self.mult(family), "proposed_at_n": self.eca.n, "eca_state": digest(self.eca.state)}
        seal = digest(rec)
        with self.db:
            eid = self.led.open(rec["text"], " ".join(chk["argv"]))
            self.db.execute("insert into goals values(?,?,?,?,?,?,?,?,?,?,?)",
                            (gid, json.dumps(rec), seal, eid, "open", None, 0, TOKEN_COST["propose"], 0., "[]", None))
            self._receipt("goal_proposed", goal=gid, family=family, seal=seal, budget=rec["budget"])
        return rec

    def _load(self, gid):
        r = self.db.execute("select record, seal, eid, status, steps, tokens, seconds, winners from goals where id=?", (gid,)).fetchone()
        if r is None:
            raise KeyError(gid)
        g = {"id": gid, "rec": json.loads(r[0]), "seal": r[1], "eid": r[2], "status": r[3], "steps": r[4], "tokens": r[5],
             "seconds": r[6], "winners": json.loads(r[7])}
        g["sealed_ok"] = digest(g["rec"]) == g["seal"]
        if g["status"] != "open":
            raise ValueError("goal is closed")
        return g

    def _save(self, g):
        self.db.execute("update goals set steps=?, tokens=?, seconds=?, winners=? where id=?",
                        (g["steps"], g["tokens"], g["seconds"], json.dumps(g["winners"]), g["id"]))

    def _cost(self, g, kind):
        self.db.execute("insert into costs(goal,kind,weight,at_n) values(?,?,?,?)", (g["id"], kind, COST_W[kind], self.eca.n))

    def plan(self):
        """Oldest open goal via the expectation ledger; records which ECA receipt the choice was based on."""
        sha = self.eca.receipts[-1]["receipt_sha256"] if self.eca.receipts else None
        _, eid = self.led.choose("which goal next?", None, sha)
        row = self.db.execute("select id from goals where eid=?", (eid,)).fetchone() if eid else None
        return row[0] if row else None

    # ---- action + outcome ------------------------------------------------------------------------
    def _effect(self, g, rec):
        """The one real effect: a memory.write line in the sandbox. Without the capability nothing is written."""
        if "memory.write" in self.eca.allow:
            line = json.dumps({"goal": g["id"], "concept": rec["winner"], "n": rec["n"], "run": rec["run_receipt_sha256"]}, sort_keys=True)
            with open(self.mem, "a") as f:
                f.write(line + "\n")

    def _check(self, g):
        g["tokens"] += TOKEN_COST["check"]
        ok, ev = self.runner(g["rec"]["check"], self.root)
        if not ok:
            self._cost(g, "failed_check")
        self._receipt("check", goal=g["id"], ok=bool(ok), evidence=ev)
        return bool(ok), ev

    def step(self, gid, evidence=None, *, P=None):
        """One tick of the loop for goal gid; returns the goal summary (status 'open' while running)."""
        g = self._load(gid)
        with self.db:
            if not g["sealed_ok"]:
                return self._close(g, "failed", "seal_broken", None)
            if g["steps"] >= g["rec"]["budget"]["steps"]:
                return self._close(g, "failed", "exhausted:steps", None)
            t0 = self.clock()
            self.eca.observe(evidence, P=P)
            rec = self.eca.evaluate()
            g["steps"] += 1
            g["tokens"] += TOKEN_COST["tick"]
            productive = False
            if rec["fired"]:
                g["tokens"] += TOKEN_COST["fire"]
                w = rec["winner"]
                rep = w is not None and w in g["winners"]
                if w is None:
                    self._cost(g, "wasted_fire")
                else:
                    productive = True
                    if rep:
                        self._cost(g, "repeated_diagnosis")
                    g["winners"].append(w)
                    self._effect(g, rec)
                self._receipt("fire", goal=g["id"], eca_n=rec["n"], eca_sha=rec["receipt_sha256"], winner=w,
                              cause=rec["cause"], wasted=w is None, repeated=rep)
            ok, ev = self._check(g) if productive else (False, None)
            g["seconds"] += max(0., self.clock() - t0)
            return self._settle(g, ok, ev)

    def verify(self, gid):
        """Final check run by the program. The agent's belief that it is done counts for nothing."""
        g = self._load(gid)
        with self.db:
            if not g["sealed_ok"]:
                return self._close(g, "failed", "seal_broken", None)
            t0 = self.clock()
            ok, ev = self._check(g)
            g["seconds"] += max(0., self.clock() - t0)
            return self._settle(g, ok, ev)

    def _settle(self, g, ok, ev):
        b = g["rec"]["budget"]
        used = {"steps": g["steps"], "seconds": g["seconds"], "tokens": g["tokens"]}
        over = [k for k in ("tokens", "seconds") if used[k] > b[k]]
        if over:  # overspend wins over a passing check: stakes are strict
            return self._close(g, "failed", "overspend:" + over[0], ev)
        if ok:
            return self._close(g, "verified", "check_passed", ev)
        full = [k for k in ("steps", "tokens", "seconds") if used[k] >= b[k]]
        if full:
            return self._close(g, "failed", "exhausted:" + full[0], ev)
        self._save(g)
        return self._summary(g, "open", None, None)

    def _summary(self, g, status, reason, reward):
        costs = dict(self.db.execute("select kind, count(*) from costs where goal=? group by kind", (g["id"],)).fetchall())
        return {"goal": g["id"], "family": g["rec"]["family"], "status": status, "reason": reason, "reward": reward,
                "steps": g["steps"], "tokens": g["tokens"], "seconds": g["seconds"], "costs": costs}

    def _close(self, g, status, reason, ev):
        if status == "failed":
            self._cost(g, "seal_broken" if reason == "seal_broken" else "budget_exhausted")
        rows = self.db.execute("select kind, count(*), sum(weight) from costs where goal=? group by kind", (g["id"],)).fetchall()
        cost = round(sum(w for _, _, w in rows), 6)
        V = 1. if status == "verified" else 0.
        reward = round(V - cost, 6)
        self._save(g)
        self.db.execute("update goals set status=?, reason=?, reward=? where id=?", (status, reason, reward, g["id"]))
        self._receipt("close", goal=g["id"], family=g["rec"]["family"], status=status, reason=reason, V=V, cost=cost,
                      cost_kinds={k: n for k, n, _ in rows}, reward=reward,
                      spent={"steps": g["steps"], "seconds": round(g["seconds"], 6), "tokens": g["tokens"]}, budget=g["rec"]["budget"])
        self.led.close(g["eid"], "%s (%s); reward %s; %s" % (status, reason, reward, ev or "no check evidence"))
        self._update(g, status, reason, reward)
        return self._summary(g, status, reason, reward)

    def _update(self, g, status, reason, reward):
        """Goal-update rule: the first matching UPDATE_TABLE row rescales the family budget (future goals only)."""
        outcome = "verified" if status == "verified" else "failed:seal" if reason == "seal_broken" else "failed:budget"
        for rule, oc, lo, hi, factor, nxt in UPDATE_TABLE:
            if oc == outcome and (lo is None or reward >= lo) and (hi is None or reward < hi):
                break
        fam = g["rec"]["family"]
        old = self.mult(fam)
        new = round(min(MULT_MAX, max(MULT_MIN, old * factor)), 6)
        self.db.execute("insert into families values(?,?) on conflict(name) do update set mult=excluded.mult", (fam, new))
        self._receipt("update", goal=g["id"], family=fam, rule=rule, outcome=outcome, factor=factor, old_mult=old, new_mult=new, next=nxt)
