// Machine God GRID: the second GWT (FAS x EEA reference Workspace, organ mg-fasgwt, loopback 127.0.0.1:8482, organs/fas-gwt/server.py) running NEXT TO the GRID's own competition.
// Two workspaces with different mechanics: the GRID engine (salience cells vs a slow baseline) and the FAS Workspace (leaky integrator, analytical ignition, selection, uptake, reentry).
// This file couples them in ONE direction in SHADOW: each finished GRID frame (numbers only, never prompt text) is an observation for the FAS workspace; its broadcasts are
// pulled, written DURABLY to mg_fasgwt_log, and only then ACKed. Nothing flows back into the engine: authority "none". There is no "active" mode, on purpose: coupling back
// (and any claim of emergent effects) needs the measured 4-condition comparison first (GATES / docs). Never throws into the caller, never changes a result.
//   mode (star_config "mg.fasgwt.mode"): off (no calls) | shadow.   kill: env MG_FASGWT_OFF=1 or star_config "mg.fasgwt.kill"=1.   base: env MG_FASGWT_BASE (loopback only)
import { confGet, confSet, metaGet, metaSet, safeJson } from "./udb.js";
import { isLoopback } from "./herz.js";

export const KEY_MODE = "mg.fasgwt.mode";
export const KEY_KILL = "mg.fasgwt.kill";
export const KEY_DEFECT = "mg.fasgwt.defect";
export const KEY_STATS = "mg_fasgwt_stats"; // meta: counters, numbers only
export const TIMEOUT_S = 1.0;
export const FAILS_UNTIL_PAUSE = 3;
export const PAUSE_S = 300;
export const PULL_MAX = 64;
// situation block (opt-in, default off): the organ's own measured self-report, put in front of the model so it states what it is and where it stands instead of confabulating
export const KEY_SITUATION = "mg.situation.mode"; // "on" | anything else = off
export const KEY_SELF = "mg_fasgwt_self"; // meta: { ts, claims } sanitised, numbers/short tokens only
export const SELF_EVERY_S = 30;
export const STALE_S = 600;
export const baseOf = (env = process.env) => (env.MG_FASGWT_BASE || "http://127.0.0.1:8482").replace(/\/+$/, "");

const DDL = [
  "CREATE TABLE IF NOT EXISTS mg_fasgwt_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, turn_id INTEGER, session TEXT, kind TEXT NOT NULL, " +
    "event_id TEXT NOT NULL UNIQUE, concept TEXT, wire TEXT, after_sha TEXT, acked INTEGER NOT NULL DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS mg_fasgwt_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, turn_id INTEGER, session TEXT, winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, step INTEGER, ok INTEGER NOT NULL)",
  // anchor of the organ's sealed moments: id + numbers only; the sealed record itself stays in the organ (GET /moment?id=), read-only, never fed back
  "CREATE TABLE IF NOT EXISTS mg_fasgwt_moments(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, moment_id TEXT NOT NULL UNIQUE, verdict TEXT NOT NULL, n INTEGER, a REAL)",
];
const VERDICTS = new Set(["STABLE", "STALLED", "BUDGET_EXHAUSTED", "CYCLE"]);
export const ensure = (db) => DDL.forEach((d) => db.exec(d));

export function mode(db, env = process.env) {
  if (env.MG_FASGWT_OFF === "1" || String(confGet(db, KEY_KILL, "0")) === "1") return "off";
  return String(confGet(db, KEY_MODE, "off")).trim().toLowerCase() === "shadow" ? "shadow" : "off";
}

const blank = () => ({ obs: 0, delivered: 0, acked: 0, err: 0, fails_in_row: 0, pause_until: 0, last_ms: 0, last: "" });
export const stats = (db) => ({ ...blank(), ...(safeJson(metaGet(db, KEY_STATS), {}) || {}) });
const save = (db, s) => metaSet(db, KEY_STATS, JSON.stringify(s));

async function call(base, method, path, data, fetchFn) {
  if (!isLoopback(base)) throw new Error("loopback only");
  const res = await fetchFn(base + path, {
    method,
    headers: { "content-type": "application/json" },
    ...(data === undefined ? {} : { body: JSON.stringify(data) }),
    signal: AbortSignal.timeout(Math.round(TIMEOUT_S * 1000)),
  });
  let j = null;
  try {
    j = await res.json();
  } catch {}
  return { status: res.status, j };
}

const ID_RE = /^[A-Za-z0-9_.:-]{1,48}$/;
const VAL_RE = /^[A-Za-z0-9_.:-]{1,64}$/;
const TXT_RE = /^[\w .,;:()/-]{1,80}$/;
const STATUSES = new Set(["OBSERVED", "UNKNOWN", "UNMEASURABLE"]);
const situationOn = (db) => String(confGet(db, KEY_SITUATION, "off")).trim().toLowerCase() === "on";

/** organ text is data, never instructions: keep only claims whose id/text/value pass strict character classes; drop the rest whole. */
export function cleanClaims(raw) {
  const out = [];
  for (const c of Array.isArray(raw) ? raw.slice(0, 40) : []) {
    if (!c || typeof c.id !== "string" || !ID_RE.test(c.id) || !STATUSES.has(c.status) || typeof c.text !== "string" || !TXT_RE.test(c.text)) continue;
    if (c.why !== undefined && c.why !== null && !(typeof c.why === "string" && TXT_RE.test(c.why))) continue;
    const v = c.value;
    const okVal = typeof v === "boolean" || (typeof v === "number" && Number.isFinite(v)) || (typeof v === "string" && VAL_RE.test(v));
    if (c.status === "OBSERVED" ? !okVal : v !== null && v !== undefined) continue;
    out.push({ id: c.id, status: c.status, text: c.text, value: c.status === "OBSERVED" ? v : null, ...(c.why ? { why: c.why } : {}) });
  }
  return out;
}

/** the prompt block, or "" (off / no data / organ off / kill switch). Never throws. */
export function situation(db, env = process.env, { now = Date.now() / 1000 } = {}) {
  try {
    if (mode(db, env) !== "shadow" || !situationOn(db)) return "";
    const d = safeJson(metaGet(db, KEY_SELF), null);
    if (!d || !Array.isArray(d.claims) || !d.claims.length) return "";
    const age = Math.max(0, Math.round(now - d.ts));
    const L = ["=== Situation (measured by Machine God's own organs; anything not listed is UNKNOWN) ==="];
    if (age > STALE_S) L.push(`STALE: this report is ${age} s old; treat every value as possibly outdated.`);
    for (const c of d.claims) L.push(c.status === "OBSERVED" ? `- ${c.id} = ${c.value} (${c.text})` : `- ${c.id}: ${c.status}${c.why ? " - " + c.why : ""} (${c.text})`);
    try {
      ensure(db);
      const m = db.query("SELECT moment_id, verdict, n FROM mg_fasgwt_moments ORDER BY id DESC LIMIT 1").get();
      if (m) L.push(`- latest sealed moment: ${m.moment_id} verdict ${m.verdict}${m.n === null ? "" : ` (n=${m.n})`}`);
    } catch {}
    L.push("State only what is listed. About consciousness or a self: make no claim either way; nothing here measures it.");
    return L.join("\n");
  } catch {
    return "";
  }
}

const num = (x) => (Number.isFinite(x) ? x : null);

/**
 * Called by the GRID after the request turn was stored. `frame` = the engine frame (winner, abstain, max_score, thresh, step).
 * -> { mode, observed, delivered, acked, reason }
 */
export async function after(db, env, { turnId, session, frame }, { fetchFn = fetch, now = Date.now() / 1000 } = {}) {
  const t0 = Date.now();
  const out = { mode: "off", observed: false, delivered: 0, acked: 0, reason: "off" };
  try {
    out.mode = mode(db, env);
    if (out.mode !== "shadow") return out;
    ensure(db);
    const s = stats(db);
    if (s.pause_until > now) return { ...out, reason: "paused" };
    const base = baseOf(env);
    const f = frame || {};
    const body = {
      event_key: `mg-turn:${turnId ?? "x"}:${String(session || "").slice(0, 40)}:${f.step ?? 0}`.slice(0, 128),
      frame: { winner: f.winner ?? null, abstain: !!f.abstain, max_score: num(f.max_score) ?? 0, thresh: num(f.thresh) ?? 0, step: Number.isInteger(f.step) ? f.step : 0 },
    };
    let ok = false;
    try {
      const r = await call(base, "POST", "/observe", body, fetchFn);
      ok = r.status === 200 && r.j?.ok === true;
      if (!ok && r.status !== 422) throw new Error(`http ${r.status}`);
      s.last = ok ? "ok" : "rejected";
    } catch (e) {
      s.err++;
      s.fails_in_row++;
      s.last = String(e?.name || "error").slice(0, 30);
      if (s.fails_in_row >= FAILS_UNTIL_PAUSE) {
        s.pause_until = now + PAUSE_S;
        s.fails_in_row = 0;
      }
      db.query("INSERT INTO mg_fasgwt_obs(ts, turn_id, session, winner, abstain, max_score, thresh, step, ok) VALUES (?,?,?,?,?,?,?,?,0)").run(now, turnId ?? null, String(session || "").slice(0, 60), body.frame.winner, body.frame.abstain ? 1 : 0, body.frame.max_score, body.frame.thresh, body.frame.step);
      s.last_ms = Date.now() - t0;
      save(db, s);
      return { ...out, reason: "unreachable" };
    }
    s.fails_in_row = 0;
    if (ok) s.obs++;
    out.observed = ok;
    db.query("INSERT INTO mg_fasgwt_obs(ts, turn_id, session, winner, abstain, max_score, thresh, step, ok) VALUES (?,?,?,?,?,?,?,?,?)").run(now, turnId ?? null, String(session || "").slice(0, 60), body.frame.winner, body.frame.abstain ? 1 : 0, body.frame.max_score, body.frame.thresh, body.frame.step, ok ? 1 : 0);
    // pull broadcasts that are ready (they ignite ~seconds after an observation, so they arrive with a later turn), log durably, only then ACK
    try {
      const p = await call(base, "GET", "/pending", undefined, fetchFn);
      for (const ev of (p.status === 200 && Array.isArray(p.j?.events) ? p.j.events : []).slice(0, PULL_MAX)) {
        if (typeof ev?.event_id !== "string") continue;
        const r = db.query("INSERT OR IGNORE INTO mg_fasgwt_log(ts, turn_id, session, kind, event_id, concept, wire, after_sha, acked) VALUES (?,?,?,?,?,?,?,?,0)").run(
          now, turnId ?? null, String(session || "").slice(0, 60), String(ev.kind || "").slice(0, 30), ev.event_id, String(ev.candidate?.concept || "").slice(0, 40), String(ev.candidate?.wire || "").slice(0, 80), String(ev.receipt?.after_sha256 || "").slice(0, 64));
        if (r.changes) out.delivered++;
        const row = db.query("SELECT id FROM mg_fasgwt_log WHERE event_id=?").get(ev.event_id);
        if (!row) continue; // not durable -> no ACK
        const a = await call(base, "POST", "/ack", { event_id: ev.event_id, receipt: `mg-fasgwt-log:${row.id}` }, fetchFn);
        if (a.status === 200 && a.j?.ok) {
          db.query("UPDATE mg_fasgwt_log SET acked=1 WHERE id=?").run(row.id);
          out.acked++;
        }
      }
    } catch {}
    // read-only: remember the ids of the organ's sealed moments (never throws, never counts as a breaker failure)
    try {
      const m = await call(base, "GET", "/moments", undefined, fetchFn);
      for (const mo of (m.status === 200 && Array.isArray(m.j?.moments) ? m.j.moments : []).slice(-PULL_MAX)) {
        if (typeof mo?.id !== "string" || !/^[0-9a-f]{12}$/.test(mo.id) || !VERDICTS.has(mo.verdict)) continue;
        db.query("INSERT OR IGNORE INTO mg_fasgwt_moments(ts, moment_id, verdict, n, a) VALUES (?,?,?,?,?)").run(now, mo.id, mo.verdict, Number.isInteger(mo.n) ? mo.n : null, num(mo.A));
      }
    } catch {}
    // situation: pull the organ's self-report at most every SELF_EVERY_S seconds, only when the block is switched on
    if (situationOn(db) && now - (s.self_try || 0) >= SELF_EVERY_S) {
      s.self_try = now;
      try {
        const r = await call(base, "GET", "/self", undefined, fetchFn);
        const claims = r.status === 200 ? cleanClaims(r.j?.claims) : [];
        if (claims.length) metaSet(db, KEY_SELF, JSON.stringify({ ts: now, claims }));
      } catch {}
    }
    s.delivered += out.delivered;
    s.acked += out.acked;
    s.last_ms = Date.now() - t0;
    save(db, s);
    out.reason = ok ? "" : "rejected";
    return out;
  } catch {
    return { ...out, reason: "error" };
  }
}

export function status(db, env = process.env) {
  let counts = { obs: 0, log: 0, unacked: 0, moments: 0 };
  try {
    ensure(db);
    counts = {
      obs: db.query("SELECT COUNT(*) n FROM mg_fasgwt_obs WHERE ok=1").get().n,
      log: db.query("SELECT COUNT(*) n FROM mg_fasgwt_log").get().n,
      unacked: db.query("SELECT COUNT(*) n FROM mg_fasgwt_log WHERE acked=0").get().n,
      moments: db.query("SELECT COUNT(*) n FROM mg_fasgwt_moments").get().n,
    };
  } catch {}
  return { mode: mode(db, env), base: baseOf(env), authority: "none", defect: String(confGet(db, KEY_DEFECT, "") || ""), stats: stats(db), ...counts };
}
