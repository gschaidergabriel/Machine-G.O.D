// Machine God GRID: the heart. A 0.8B reader (Qwen3.5-0.8B "omega-organ-r4", Q8_0) served by llama.cpp on loopback only (port 8199, organ unit mg-herz).
// This file is a 1:1 port of the reference reader herz_client.py + herz.py (GRID10, Andreas 2026-11-05: "the 0.8B is fixed in as the heart of the whole").
// One request = one reading: a title task (temperature 0, 16 tokens, logprobs) yields surprise/entropy/spread, an embedding yields novelty/shift.
// The heart's own text is NEVER returned or stored; only numbers and a hash of the cleaned prompt are kept. Never throws into the caller.
//   mode (star_config "mg.herz.mode"): off (no calls) | shadow (calls + log, engine cells stay 0) | active (log, and G1..G5 get the numbers)
//   kill: env MG_HERZ_OFF=1 or star_config "mg.herz.kill"=1 -> off.   base URL: env MG_HERZ_BASE (loopback only, default http://127.0.0.1:8199)
import crypto from "node:crypto";
import { confGet, confSet } from "./udb.js";

export const SYSTEM_TITLE = "Schreibe zu der Nachricht einen kurzen Titel mit hoechstens sechs Woertern. Nur der Titel."; // exactly the reference's prompt (German), do not translate
export const MODEL_FILE = "Qwen3.5-0.8B-omega-organ-r4.Q8_0.gguf";
export const MODEL_ID = "omega-organ-r4-q8/leser-v1";
export const GGUF_SHA = "ed390ddfdc44";
export const MAX_CHARS = 500;
export const MAX_TOKENS = 200; // the server answers HTTP 500 from 512 tokens; embedding costs ~7.5 ms/token, 200 keeps the 3.5 s budget
export const MIN_TITLE_TOKENS = 2;
export const TOTAL_BUDGET_S = 3.5;
export const T_EMBED_S = 2.0;
export const T_TITLE_S = 2.5;
export const T_TOKENIZE_S = 0.5;
export const LOGIT_BIAS = { 248068: -100, 248069: -100 }; // block <think> / </think>: otherwise 4 of 5 German inputs loop forever (measured by grid-08b)
export const DIM = 1024;
export const WINDOW = 200;
export const NOVELTY_MIN = 5;
export const FAILS_UNTIL_PAUSE = 3;
export const PAUSE_S = 300;
export const KEY_MODE = "mg.herz.mode";
export const KEY_KILL = "mg.herz.kill";
export const KEY_DEFECT = "mg.herz.defect";
export const KEY_PRIMED = "mg_herz_primed"; // meta: which engine cells already got their first real reading (baseline primed, no false jump)
export const CELLS = ["G1", "G2", "G3", "G4", "G5"];
// normalisation of the heart's numbers to 0..1: the reader's own plausibility limits (surprise <= 12, entropy <= ln5, spread <= 6, cosine distance <= 2)
export const SCALE = { G1: 12, G2: 1.61, G3: 6, G4: 2, G5: 2 };

// ---------- cleaning (second layer of the reference: own coarse patterns; the first layer geheimnis_muster is not on this server, grid guard() + looksSecret come first) ----------
const FOLD = { i: "\u0130\u0131", k: "\u212a", s: "\u017f" }; // the only non-ASCII characters Python's (?i:) folds onto the keyword letters (enumerated over all of Unicode)
const ci = (s) => s.replace(/[a-z]/g, (c) => `[${c}${c.toUpperCase()}${FOLD[c] || ""}]`); // Python (?i:...) -> explicit classes, same match set
// Python's \s / \S / str.strip() whitespace set (adds \x1c-\x1f and \x85, has no \ufeff) written out so JS matches it exactly
const WS = "\\t-\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
export const pyStrip = (s) => s.replace(new RegExp(`^[${WS}]+|[${WS}]+$`, "g"), "");
const SECRET_RE = new RegExp(
  "(sk-[A-Za-z0-9_\\-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{12,}|xox[abprs]-[A-Za-z0-9\\-]{10,}|AIza[0-9A-Za-z_\\-]{20,}" +
    "|eyJ[A-Za-z0-9_\\-]{10,}\\.[A-Za-z0-9_\\-]{10,}\\.[A-Za-z0-9_\\-]{5,}|-----BEGIN [A-Z ]*PRIVATE KEY-----" +
    `|(?:${ci("passwor")}[DdTt]|${ci("passwd")}|${ci("secret")}|${ci("token")}|${ci("api")}[_-]?${ci("key")}|${ci("apikey")})[${WS}]*[=:][${WS}]*[^${WS}]+` +
    "|[A-Za-z0-9+/_\\-]{40,})",
  "g",
);
const MACHINE_RE = new RegExp(`^[${WS}]*(<agent-message|<channel|<system-reminder|<task-notification|\\[Cross-session)`);
// Python slices by code point, JS by UTF-16 unit: go through code points so astral characters count like in the reference
const cpLen = (t) => Array.from(t).length;
const cpSlice = (t, n) => Array.from(t).slice(0, n).join("");

export function clean(text, { redact = null } = {}) {
  let t = typeof text === "string" ? text : "";
  if (redact) {
    try {
      t = redact(t);
    } catch {}
  }
  t = t.replace(SECRET_RE, "[x]");
  if (MACHINE_RE.test(t)) t = cpSlice(t, 200); // machine blocks (agent messages, system notes) only short
  return cpSlice(t, MAX_CHARS);
}

// ---------- measuring (formulas 1:1 as in entitaet.py messen(), reader variant: numbers only) ----------
/** round half to even on the exact binary value, like Python's round(x, 4) */
export function round4(x) {
  const s = Math.abs(x).toFixed(30);
  const dot = s.indexOf(".");
  const tail = s.slice(dot + 5);
  if (/^50*$/.test(tail)) {
    const down = Number(s.slice(0, dot + 5)); // exact tie: take the even neighbour
    const lastDigit = Number(s[dot + 4]);
    const r = lastDigit % 2 === 0 ? down : down + 1e-4;
    return x < 0 ? -Number(r.toFixed(4)) : Number(r.toFixed(4));
  }
  return Number(x.toFixed(4));
}

export function measure(logprobSeq) {
  try {
    const sur = [];
    const ent = [];
    for (const e of logprobSeq || []) {
      if (e == null || e.logprob == null) continue;
      sur.push(-Number(e.logprob));
      const sp = (e.top_logprobs || []).filter((t) => t && t.logprob != null).map((t) => Number(t.logprob));
      if (sp.length >= 2) {
        const p = sp.map((x) => Math.exp(x));
        const s = p.reduce((a, b) => a + b, 0);
        if (s > 0) ent.push(-p.reduce((a, q) => (q > 0 ? a + (q / s) * Math.log(q / s) : a), 0));
      }
    }
    if (!sur.length) return {};
    const m = sur.reduce((a, b) => a + b, 0) / sur.length;
    const v = sur.length > 1 ? sur.reduce((a, x) => a + (x - m) * (x - m), 0) / (sur.length - 1) : 0;
    return {
      surprise: round4(m),
      entropy: ent.length ? round4(ent.reduce((a, b) => a + b, 0) / ent.length) : 0,
      spread: round4(Math.sqrt(v)),
      token_n: sur.length,
    };
  } catch {
    return {};
  }
}

// ---------- transport (loopback only, never throws out of the public functions) ----------
class HttpError extends Error {}
export const isLoopback = (base) => {
  try {
    const h = new URL(base).hostname;
    return h === "127.0.0.1" || h === "localhost" || h === "[::1]" || h === "::1";
  } catch {
    return false;
  }
};
export const baseOf = (env = process.env) => (env.MG_HERZ_BASE || "http://127.0.0.1:8199").replace(/\/+$/, "");

async function http(base, path, data, timeoutS, fetchFn = fetch) {
  if (!isLoopback(base)) throw new Error("loopback only");
  const res = await fetchFn(base + path, {
    method: data === undefined ? "GET" : "POST",
    ...(data === undefined ? {} : { headers: { "content-type": "application/json" }, body: JSON.stringify(data) }),
    signal: AbortSignal.timeout(Math.max(1, Math.round(timeoutS * 1000))),
  });
  if (!res.ok) throw new HttpError(`HTTP ${res.status}`);
  return res.json();
}

/** error -> reason in {connection, timeout, invalid} (reference: grund_aus) */
export function reasonOf(e) {
  if (e instanceof HttpError) return "invalid";
  const n = e?.name || "";
  if (n === "TimeoutError" || n === "AbortError" || /timed? ?out/i.test(String(e?.message || ""))) return "timeout";
  if (e instanceof SyntaxError) return "invalid";
  if (e instanceof TypeError || e?.code) return "connection";
  return "invalid";
}
const errText = (e) => `${e?.name || "Error"}: ${String(e?.message || e)}`.slice(0, 100);

export async function tokenCount(text, { base, fetchFn, timeoutS = T_TOKENIZE_S }) {
  const j = await http(base, "/tokenize", { content: text }, timeoutS, fetchFn);
  return j.tokens.length;
}

/** clean + cut to <= MAX_TOKENS tokens (the server answers HTTP 500 from 512). Throws on server errors (the caller sums up). */
export async function shorten(text, ctx, opts = {}) {
  let t = clean(text, opts);
  for (let i = 0; i < 4; i++) {
    const n = await tokenCount(t, ctx);
    if (n <= MAX_TOKENS || cpLen(t) <= 8) return t;
    t = cpSlice(t, Math.max(8, Math.floor(((cpLen(t) * MAX_TOKENS) / n) * 0.9)));
  }
  return cpSlice(t, 8);
}

export async function embedding(text, { base, fetchFn, timeoutS = T_EMBED_S }) {
  const t0 = performance.now();
  const out = { ok: 0, ms: 0, vec: null, error: "", reason: "" };
  try {
    const j = await http(base, "/v1/embeddings", { input: text }, timeoutS, fetchFn);
    const v = j.data[0].embedding;
    const n2 = Math.sqrt(v.reduce((a, x) => a + x * x, 0));
    if (v.length === DIM && n2 > 0.99 && n2 < 1.01 && v.every((x) => Number.isFinite(x))) {
      out.vec = v.map(Number);
      out.ok = 1;
    } else {
      out.error = `implausible (length ${v.length}, L2 ${n2.toFixed(3)})`;
      out.reason = "invalid";
    }
  } catch (e) {
    out.error = errText(e);
    out.reason = reasonOf(e);
  }
  out.ms = Math.floor(performance.now() - t0);
  return out;
}

export async function titleReading(text, { base, fetchFn, timeoutS = T_TITLE_S }, opts = {}) {
  const t0 = performance.now();
  const out = { ok: 0, latency_ms: 0, error: "", reason: "" };
  try {
    const body = {
      messages: [{ role: "system", content: SYSTEM_TITLE }, { role: "user", content: clean(text, opts) || "leer" }],
      max_tokens: 16, temperature: 0, logprobs: true, top_logprobs: 5, cache_prompt: true,
      logit_bias: LOGIT_BIAS, chat_template_kwargs: { enable_thinking: false },
    };
    const r = await http(base, "/v1/chat/completions", body, timeoutS, fetchFn);
    const m = measure(r?.choices?.[0]?.logprobs?.content);
    out.latency_ms = Math.floor(performance.now() - t0);
    const sane = m.token_n >= MIN_TITLE_TOKENS && m.surprise >= 0 && m.surprise <= 12 && m.entropy >= 0 && m.entropy <= 1.61 + 1e-6 && m.spread >= 0 && m.spread <= 6;
    if (m.token_n !== undefined && sane) {
      Object.assign(out, m);
      out.ok = 1;
    } else {
      out.error = m.token_n !== undefined ? "implausible" : "no logprobs";
      out.reason = "invalid";
      Object.assign(out, m);
    }
  } catch (e) {
    out.latency_ms = Math.floor(performance.now() - t0);
    out.error = errText(e);
    out.reason = reasonOf(e);
  }
  return out;
}

/** One heart reading: clean + shorten, title reading first (feeds the axes), then the embedding with the rest of the budget. Always resolves.
 *  -> { status: ok|error|empty, reason, ms, surprise, entropy, spread, token_n, vec, prompt_hash, error } */
export async function read(text, { env = process.env, fetchFn = fetch, budgetS = TOTAL_BUDGET_S, redact = null } = {}) {
  const t0 = performance.now();
  const left = () => budgetS - (performance.now() - t0) / 1000;
  const out = { status: "error", reason: "", ms: 0, surprise: null, entropy: null, spread: null, token_n: null, vec: null, prompt_hash: "", error: "" };
  const ctx = { base: baseOf(env), fetchFn };
  try {
    const raw = typeof text === "string" ? text : "";
    if (cpLen(pyStrip(raw)) < 3) {
      out.status = "empty";
      out.reason = "empty";
      return out;
    }
    let t;
    try {
      t = await shorten(raw, { ...ctx, timeoutS: Math.min(T_TOKENIZE_S, budgetS) }, { redact });
    } catch (e) {
      out.reason = reasonOf(e);
      out.error = errText(e);
      return out;
    }
    out.prompt_hash = crypto.createHash("sha256").update(t, "utf8").digest("hex").slice(0, 16);
    if (left() < 0.3) {
      out.reason = "timeout";
      return out;
    }
    const e2 = await titleReading(t, { ...ctx, timeoutS: Math.min(T_TITLE_S, left()) }, { redact: null });
    if (e2.ok) Object.assign(out, { status: "ok", reason: "", surprise: e2.surprise, entropy: e2.entropy, spread: e2.spread, token_n: e2.token_n });
    else {
      out.reason = e2.reason || "invalid";
      out.error = e2.error;
      return out;
    }
    if (left() >= 0.3) out.vec = (await embedding(t, { ...ctx, timeoutS: Math.min(T_EMBED_S, left()) })).vec;
  } catch (e) {
    Object.assign(out, { status: "error", reason: "invalid", error: errText(e) });
  } finally {
    out.ms = Math.floor(performance.now() - t0);
  }
  return out;
}

// ---------- database part (additive: one own table, own star_config keys; nothing is ever deleted) ----------
const DDL = [
  "CREATE TABLE IF NOT EXISTS herz_reading(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, turn_id TEXT, session TEXT, " +
    "status TEXT NOT NULL CHECK(status IN ('ok','error','empty')), reason TEXT, mode TEXT, model_id TEXT, ms INTEGER, " +
    "surprise REAL, entropy REAL, spread REAL, token_n INTEGER, novelty REAL, shift REAL, fed INTEGER NOT NULL DEFAULT 0, vec BLOB, prompt_hash TEXT)",
  "CREATE INDEX IF NOT EXISTS herz_reading_turn ON herz_reading(turn_id)",
  "CREATE INDEX IF NOT EXISTS herz_reading_session ON herz_reading(session, id)",
];
export const ensure = (db) => DDL.forEach((d) => db.exec(d));

export function mode(db, env = process.env) {
  if (env.MG_HERZ_OFF === "1" || String(confGet(db, KEY_KILL, "0")) === "1") return "off";
  const m = String(confGet(db, KEY_MODE, "off")).trim().toLowerCase();
  return m === "shadow" || m === "active" ? m : "off";
}

/** true if the last >= 3 REAL attempts failed and the newest of them is younger than PAUSE_S */
export function pauseActive(db, now = Date.now() / 1000) {
  let nReal = 0;
  let newest = null;
  for (const r of db.query("SELECT status, reason, ts FROM herz_reading ORDER BY id DESC LIMIT 12").all()) {
    if (r.status === "error") {
      if (r.reason !== "paused") {
        nReal++;
        if (newest === null) newest = r.ts;
      }
      continue;
    }
    if (r.status === "empty") continue;
    break;
  }
  return nReal >= FAILS_UNTIL_PAUSE && newest !== null && now - newest < PAUSE_S;
}

const toBlob = (vec) => Buffer.from(new Float32Array(vec).buffer);
const fromBlob = (b) => new Float32Array(new Uint8Array(b).buffer);
const dot = (a, b) => {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
};
const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);

/** (novelty, shift) from the embedding, null where not computable. novelty = 1 - max cosine to the last WINDOW stored vectors (from NOVELTY_MIN stored on),
 *  shift = 1 - cosine to the previous vector of the SAME session. The raw vector never leaves this module. */
export function scalars(db, session, vec) {
  if (!vec || vec.length !== DIM) return { novelty: null, shift: null };
  let novelty = null;
  let shift = null;
  try {
    const rows = db.query("SELECT session, vec FROM herz_reading WHERE vec IS NOT NULL ORDER BY id DESC LIMIT ?").all(WINDOW);
    if (rows.length >= NOVELTY_MIN) {
      let best = -1;
      for (const r of rows) if (r.vec.length === 4 * DIM) best = Math.max(best, dot(vec, fromBlob(r.vec)));
      if (best > -1) novelty = clamp(1 - best, 0, 2);
    }
    for (const r of rows) {
      if (r.session === session && r.vec.length === 4 * DIM) {
        shift = clamp(1 - dot(vec, fromBlob(r.vec)), 0, 2);
        break;
      }
    }
  } catch {}
  return { novelty, shift };
}

/** BEFORE the engine step (outside any transaction): ask the heart. null if mode is off; otherwise the reading plus mode and scalars. Never throws. */
export async function before(db, env, prompt, session, { fetchFn = fetch, now = Date.now() / 1000, reader = read, redact = null } = {}) {
  try {
    const m = mode(db, env);
    if (m === "off") return null;
    ensure(db);
    let r;
    if (pauseActive(db, now)) r = { status: "error", reason: "paused", ms: 0, surprise: null, entropy: null, spread: null, token_n: null, vec: null, prompt_hash: "", error: "protective pause after 3 failures in a row" };
    else r = await reader(prompt, { env, fetchFn, redact });
    return { ...r, mode: m, ...scalars(db, session, r.vec) };
  } catch (e) {
    return { status: "error", reason: "invalid", ms: 0, surprise: null, entropy: null, spread: null, token_n: null, vec: null, prompt_hash: "", error: errText(e), mode: "shadow", novelty: null, shift: null };
  }
}

/** Fill signals G1..G5 from a reading (mode active, status ok only). A cell without a valid number gets the engine's own baseline (no change, no false jump);
 *  a cell's very first real value primes its baseline instead of jumping from 0. Mutates `sig` and `eng.base`; returns { fed, primed }. */
export function feed(eng, sig, reading, primed = {}) {
  const vals = reading && reading.mode === "active" && reading.status === "ok"
    ? { G1: reading.surprise / SCALE.G1, G2: reading.entropy / SCALE.G2, G3: reading.spread / SCALE.G3, G4: reading.novelty == null ? null : reading.novelty / SCALE.G4, G5: reading.shift == null ? null : reading.shift / SCALE.G5 }
    : null;
  const nextPrimed = { ...primed };
  for (const c of CELLS) {
    const v = vals && vals[c] != null && Number.isFinite(vals[c]) ? clamp(vals[c], 0, 1) : null;
    if (v === null) sig[c] = eng.base[c]; // no measurement this turn: neutral
    else {
      if (!nextPrimed[c]) {
        eng.base[c] = v; // first real value of this cell becomes its baseline
        nextPrimed[c] = true;
      }
      sig[c] = v;
    }
  }
  return { fed: vals !== null, primed: nextPrimed };
}

/** AFTER the turn: log the reading (one row, always) and keep the defect note. Own small transaction; must never break the turn (caller catches). */
export function after(db, { turnId, session, reading, fed = false, now = Date.now() / 1000 }) {
  if (!reading) return;
  ensure(db);
  const r = reading;
  const status = r.status === "ok" || r.status === "empty" ? r.status : "error";
  db.query(
    "INSERT INTO herz_reading(ts, turn_id, session, status, reason, mode, model_id, ms, surprise, entropy, spread, token_n, novelty, shift, fed, vec, prompt_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
  ).run(now, turnId ?? null, String(session || "").slice(0, 60), status, r.reason || "", r.mode || "", `${MODEL_ID}:${GGUF_SHA}`, Math.floor(r.ms || 0),
    r.surprise ?? null, r.entropy ?? null, r.spread ?? null, r.token_n ?? null, r.novelty ?? null, r.shift ?? null, fed ? 1 : 0,
    r.vec && r.vec.length === DIM ? toBlob(r.vec) : null, r.prompt_hash || "");
  defectNote(db, status, r.reason || "", now);
}

function defectNote(db, status, reason, now) {
  if (status === "ok") {
    if (String(confGet(db, KEY_DEFECT, "") || "")) confSet(db, KEY_DEFECT, "");
    return;
  }
  if (status !== "error") return;
  let n = 0;
  let last = reason;
  for (const r of db.query("SELECT status, reason FROM herz_reading ORDER BY id DESC LIMIT 50").all()) {
    if (r.status === "error") {
      n++;
      if (r.reason !== "paused") last = r.reason;
      continue;
    }
    if (r.status === "empty") continue;
    break;
  }
  if (n >= FAILS_UNTIL_PAUSE) confSet(db, KEY_DEFECT, `${new Date(now * 1000).toISOString().slice(0, 19)}Z ${last || "unknown"} x${n}`);
}

/** numbers only, for the frame stored with the turn */
export function summary(reading, fed) {
  if (!reading) return null;
  const s = reading.status === "ok" ? (fed ? "ok" : "shadow") : reading.status === "empty" ? "empty" : `HEARTLESS (${reading.reason || "?"})`;
  return {
    status: s, mode: reading.mode, ms: reading.ms,
    ...(reading.status === "ok" ? { surprise: reading.surprise, entropy: reading.entropy, spread: reading.spread, token_n: reading.token_n, novelty: reading.novelty, shift: reading.shift } : {}),
  };
}

export function status(db, env = process.env) {
  let last = null;
  try {
    ensure(db);
    last = db.query("SELECT ts, status, reason, mode, ms FROM herz_reading ORDER BY id DESC LIMIT 1").get() || null;
  } catch {}
  return { mode: mode(db, env), base: baseOf(env), model: `${MODEL_ID}:${GGUF_SHA}`, defect: String(confGet(db, KEY_DEFECT, "") || ""), last };
}
