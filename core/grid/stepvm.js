// Machine God GRID: the engine's twin inside the EntityOS VM (layer 3). The engine step (grid/engine.js Engine.step) is ALSO computed in the VM guest, with its
// arithmetic as ClayCode BASE functions (kern.clay eg_*, shell in omnipool_kern.py op_grid_step), reached through the loopback bridge mgstep (127.0.0.1:8481).
// The JS engine stays the reference and the decider: every step is recomputed here and the VM's answer must match BIT FOR BIT (state + output). Equal -> frame.via "vm".
// Unequal, rejected, late, unreachable, off -> frame.via "js" and the JS result stands; 3 unequal answers in a row switch the twin off with a defect note;
// 3 failures in a row pause it for 5 minutes. Never throws into the caller, never changes a result.
//   mode (star_config "mg.step.mode"): off (no calls) | on.   kill: env MG_STEP_OFF=1 or star_config "mg.step.kill"=1.   base: env MG_STEP_BASE (loopback only, default http://127.0.0.1:8481)
import { confGet, confSet, metaGet, metaSet, safeJson } from "./udb.js";
import { isLoopback } from "./herz.js";
import { CELLS, Engine } from "./engine.js";

export const KEY_MODE = "mg.step.mode";
export const KEY_KILL = "mg.step.kill";
export const KEY_DEFECT = "mg.step.defect";
export const KEY_STATS = "mg_step_stats"; // meta: counters, numbers only
export const TIMEOUT_S = 1.5;
export const FAILS_UNTIL_PAUSE = 3;
export const DIFFS_UNTIL_OFF = 3;
export const PAUSE_S = 300;
export const baseOf = (env = process.env) => (env.MG_STEP_BASE || "http://127.0.0.1:8481").replace(/\/+$/, "");

export function mode(db, env = process.env) {
  if (env.MG_STEP_OFF === "1" || String(confGet(db, KEY_KILL, "0")) === "1") return "off";
  return String(confGet(db, KEY_MODE, "off")).trim().toLowerCase() === "on" ? "on" : "off";
}

const blank = () => ({ ok: 0, diff: 0, rejected: 0, err: 0, skipped: 0, fails_in_row: 0, diffs_in_row: 0, pause_until: 0, last_ms: 0, last: "" });
export const stats = (db) => ({ ...blank(), ...(safeJson(metaGet(db, KEY_STATS), {}) || {}) });
const save = (db, s) => metaSet(db, KEY_STATS, JSON.stringify(s));

/** deep equality of plain JSON data; numbers by ===, so -0 equals 0 exactly like after JSON.stringify (which is what unified.db stores) */
export function same(a, b) {
  if (typeof a === "number" || typeof b === "number") return typeof a === "number" && typeof b === "number" && a === b;
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return a === b;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  const kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => Object.hasOwn(b, k) && same(a[k], b[k]));
}

const finite = (v) => typeof v === "number" && Number.isFinite(v);
/** the guest takes finite numbers (null/missing = 0, like engine.js `?? 0`); anything else would make JS and guest disagree about what the input even means */
export const inputOk = (before, sig) =>
  before && typeof before.init === "boolean" && ["base", "sigma", "cells", "recency"].every((k) => before[k] && CELLS.every((c) => finite(before[k][c]))) && finite(before.steps) &&
  (sig === null || (typeof sig === "object" && Object.keys(sig).every((k) => sig[k] === null || sig[k] === undefined || finite(sig[k]))));

async function post(base, data, timeoutS, fetchFn) {
  if (!isLoopback(base)) throw new Error("loopback only");
  const res = await fetchFn(base + "/step", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data), signal: AbortSignal.timeout(Math.round(timeoutS * 1000)) });
  let j = null;
  try {
    j = await res.json();
  } catch {}
  return { status: res.status, j };
}

/**
 * Called by the GRID right after the JS step: `before` = engine state just before the step (plain copy), `sig` the signals, `after` = state after, `out` = the step's output.
 * -> { via: "vm" | "js", reason, ms }
 */
export async function verify(db, env, before, sig, after, out, { fetchFn = fetch, now = Date.now() / 1000 } = {}) {
  const t0 = Date.now();
  try {
    if (mode(db, env) !== "on") return { via: "js", reason: "off", ms: 0 };
    const s = stats(db);
    if (s.pause_until > now) return { via: "js", reason: "paused", ms: 0 };
    if (!inputOk(before, sig)) {
      s.skipped++;
      save(db, s);
      return { via: "js", reason: "input", ms: 0 };
    }
    let r;
    try {
      r = await post(baseOf(env), { state: before, signals: sig }, TIMEOUT_S, fetchFn);
    } catch (e) {
      r = { status: 0, j: null, e: String(e?.name || "error").slice(0, 30) };
    }
    const ms = Date.now() - t0;
    s.last_ms = ms;
    const j = r.j;
    if (r.status === 422 && j?.error === "invalid") { // the guest lives and refuses this input (e.g. a corrupt stored state): no breaker, the JS result stands
      s.rejected++;
      s.last = "rejected";
      save(db, s);
      return { via: "js", reason: "rejected", ms };
    }
    if (r.status !== 200 || !j || j.ok !== true || typeof j.state !== "object" || typeof j.out !== "object") {
      s.err++;
      s.fails_in_row++;
      s.last = `${r.e || "http " + r.status}${j?.error ? " " + String(j.error).slice(0, 20) : ""}`;
      if (s.fails_in_row >= FAILS_UNTIL_PAUSE) {
        s.pause_until = now + PAUSE_S;
        s.fails_in_row = 0;
      }
      save(db, s);
      return { via: "js", reason: "unreachable", ms };
    }
    s.fails_in_row = 0;
    if (same(j.state, after) && same(j.out, out)) {
      s.ok++;
      s.diffs_in_row = 0;
      s.last = "ok";
      save(db, s);
      return { via: "vm", reason: "", ms };
    }
    s.diff++;
    s.diffs_in_row++;
    s.last = "DIFF";
    if (s.diffs_in_row >= DIFFS_UNTIL_OFF) {
      confSet(db, KEY_MODE, "off");
      confSet(db, KEY_DEFECT, `${new Date(now * 1000).toISOString().slice(0, 19)}Z the VM twin disagreed ${s.diffs_in_row}x in a row, switched off`);
    }
    save(db, s);
    return { via: "js", reason: "diff", ms };
  } catch {
    return { via: "js", reason: "error", ms: Date.now() - t0 };
  }
}

/** operator self-test: a fixed sequence through a local Engine and through the bridge, compared step by step. numbers only. */
export async function selfcheck(env = process.env, { fetchFn = fetch } = {}) {
  const e = new Engine();
  const seq = [null, { G6: 0, G7: 1, G9: 0.7 }, { G6: 1, G7: 1, G9: 0.1, G10: 0.05 }, { G1: 0.5, G2: 0.3, G7: 1 }, null, { G1: 0.9, G5: 0.8, G7: 1, G8: 0.4 }, { G7: 1 }, { G4: 1, G7: 1, G9: 1 }];
  let equal = 0;
  const notes = [];
  for (const sig of seq) {
    const before = JSON.parse(JSON.stringify(e.toJSON()));
    const out = e.step(sig === null ? null : { ...Object.fromEntries(CELLS.map((c) => [c, 0])), ...sig });
    const after = JSON.parse(JSON.stringify(e.toJSON()));
    let r;
    try {
      r = await post(baseOf(env), { state: before, signals: sig === null ? null : { ...Object.fromEntries(CELLS.map((c) => [c, 0])), ...sig } }, TIMEOUT_S * 3, fetchFn);
    } catch (x) {
      r = { status: 0, j: null, e: String(x?.name || "error") };
    }
    if (r.status === 200 && r.j?.ok === true && same(r.j.state, after) && same(r.j.out, JSON.parse(JSON.stringify(out)))) equal++;
    else notes.push(r.e || `http ${r.status}${r.j?.error ? " " + r.j.error : ""}`);
  }
  return { steps: seq.length, equal, notes: notes.slice(0, 3) };
}

export function status(db, env = process.env) {
  return { mode: mode(db, env), base: baseOf(env), defect: String(confGet(db, KEY_DEFECT, "") || ""), stats: stats(db) };
}
