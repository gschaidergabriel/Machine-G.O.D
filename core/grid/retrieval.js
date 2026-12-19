// Machine God retrieval layer ("rt"): FTS5/BM25 candidate search + cheap rerank, compact answers, usage log, gold/eval set
// and a bounded self-improvement loop. Everything lives in rt_* tables of the SAME unified.db and is created lazily and
// idempotently (CREATE ... IF NOT EXISTS). durable_memory itself is never altered: only 3 sync triggers read it.
// Kill switch: env MG_RETRIEVAL=legacy or meta rt_enabled=0. Every public entry point throws on failure; udb.js then falls
// back to the legacy recall(), so retrieval can get slower or dumber than before, never broken.
// Rollback: rtUninstall (drops rt_* tables and triggers rt_ai/rt_ad/rt_au) or rollbackParams.
import { looksSecret, safeJson, tokenize } from "./udb.js";

export const RT_VERSION = 1;
export const DEFAULTS = { w_subject: 2.0, w_value: 1.0, w_kind: 0.5, w_exp: 0.7, w_cov: 0.5, w_rec: 0.15, rec_days: 90, cut: 0.35, seed_prior: 0.9, gist: 140, full_top: 600 };
// tunable by improve(): [min, max, step]
export const TUNE = { w_subject: [0.5, 4, 0.5], w_kind: [0, 2, 0.25], w_exp: [0, 2, 0.25], w_cov: [0, 1.5, 0.25], w_rec: [0, 0.5, 0.05], cut: [0.1, 0.7, 0.05], seed_prior: [0.6, 1, 0.05] };

const DDL = `
CREATE VIRTUAL TABLE IF NOT EXISTS rt_fts USING fts5(subject, value, kind, exp, memory_id UNINDEXED, tokenize='unicode61 remove_diacritics 2', prefix='2 3 4');
CREATE VIRTUAL TABLE IF NOT EXISTS rt_vocab USING fts5vocab(rt_fts, 'row');
CREATE TABLE IF NOT EXISTS rt_exp(memory_id TEXT PRIMARY KEY, text TEXT NOT NULL, src TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS rt_log(id INTEGER PRIMARY KEY, ts REAL, asker TEXT, q TEXT, k INTEGER, hits TEXT, n INTEGER, top REAL, us INTEGER, chars INTEGER, ver INTEGER);
CREATE INDEX IF NOT EXISTS rt_log_ts ON rt_log(ts);
CREATE TABLE IF NOT EXISTS rt_feedback(id INTEGER PRIMARY KEY, ts REAL, log_id INTEGER, memory_id TEXT, signal TEXT);
CREATE TABLE IF NOT EXISTS rt_alias(term TEXT, alt TEXT, n INTEGER, weight REAL, status TEXT, ts REAL, src TEXT, PRIMARY KEY(term, alt));
CREATE TABLE IF NOT EXISTS rt_gold(id INTEGER PRIMARY KEY, q TEXT, memory_id TEXT, split TEXT, src TEXT, UNIQUE(q, memory_id));
CREATE TABLE IF NOT EXISTS rt_eval(id INTEGER PRIMARY KEY, ts REAL, variant TEXT, accepted INTEGER, rows INTEGER, n INTEGER, mrr REAL, hit REAL, empty REAL, p50_us INTEGER, chars REAL, note TEXT);
CREATE TABLE IF NOT EXISTS rt_param_hist(ver INTEGER PRIMARY KEY, json TEXT NOT NULL, ts REAL, why TEXT);
CREATE TRIGGER IF NOT EXISTS rt_ai AFTER INSERT ON durable_memory BEGIN
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;
CREATE TRIGGER IF NOT EXISTS rt_ad AFTER DELETE ON durable_memory BEGIN DELETE FROM rt_fts WHERE rowid = old.rowid; END;
CREATE TRIGGER IF NOT EXISTS rt_au AFTER UPDATE OF subject, value, kind ON durable_memory BEGIN
  DELETE FROM rt_fts WHERE rowid = old.rowid;
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;`;
const FILL = `INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id)
  SELECT d.rowid, d.subject, d.value, d.kind, COALESCE(e.text, ''), d.memory_id FROM durable_memory d LEFT JOIN rt_exp e ON e.memory_id = d.memory_id`;

const metaGet = (db, key) => db.query("SELECT value FROM meta WHERE key=?").get(key)?.value ?? null;
const metaSet = (db, key, v) => db.query("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value").run(key, String(v));

// ---------- install / uninstall ----------
const ready = new WeakSet();
export function retrievalEnabled(db, env = process.env) {
  if (env.MG_RETRIEVAL === "legacy") return false;
  try {
    return metaGet(db, "rt_enabled") !== "0";
  } catch {
    return false;
  }
}
/** Create the rt_* layer if missing. Returns true when usable; false (never throws) when FTS5 or write access is missing. */
export function ensureRetrieval(db) {
  if (ready.has(db)) return true;
  try {
    if (String(metaGet(db, "rt_version")) !== String(RT_VERSION)) {
      db.exec("BEGIN IMMEDIATE");
      try {
        db.exec(DDL);
        if (!db.query("SELECT 1 FROM rt_fts LIMIT 1").get()) db.exec(FILL);
        metaSet(db, "rt_version", RT_VERSION);
        db.exec("COMMIT");
      } catch (e) {
        try { db.exec("ROLLBACK"); } catch {}
        throw e;
      }
    }
    ready.add(db);
    return true;
  } catch {
    return false;
  }
}
export function rtUninstall(db) {
  for (const t of ["rt_ai", "rt_ad", "rt_au"]) db.exec(`DROP TRIGGER IF EXISTS ${t}`);
  for (const t of ["rt_vocab", "rt_fts", "rt_exp", "rt_log", "rt_feedback", "rt_alias", "rt_gold", "rt_eval", "rt_param_hist"]) db.exec(`DROP TABLE IF EXISTS ${t}`);
  db.query("DELETE FROM meta WHERE key LIKE 'rt\\_%' ESCAPE '\\'").run();
  ready.delete(db);
}

// ---------- parameters (versioned, rollbackable) ----------
const pcache = new WeakMap();
export function paramVersion(db) {
  return Number(metaGet(db, "rt_param_ver") || 0);
}
export function params(db) {
  const ver = paramVersion(db);
  const c = pcache.get(db);
  if (c && c.ver === ver) return c.p;
  const row = ver ? db.query("SELECT json FROM rt_param_hist WHERE ver=?").get(ver) : null;
  const p = { ...DEFAULTS, ...(row ? safeJson(row.json, {}) : {}) };
  pcache.set(db, { ver, p });
  return p;
}
function pushParams(db, p, why) {
  const ver = (db.query("SELECT MAX(ver) m FROM rt_param_hist").get().m || 0) + 1;
  db.query("INSERT INTO rt_param_hist(ver, json, ts, why) VALUES (?, ?, ?, ?)").run(ver, JSON.stringify(p), Date.now() / 1000, why);
  metaSet(db, "rt_param_ver", ver);
  pcache.delete(db);
  return ver;
}
/** Go back one parameter version (0 = built-in defaults). */
export function rollbackParams(db) {
  const cur = paramVersion(db);
  const prev = cur > 0 ? db.query("SELECT MAX(ver) m FROM rt_param_hist WHERE ver < ?").get(cur).m || 0 : 0;
  metaSet(db, "rt_param_ver", prev);
  pcache.delete(db);
  return prev;
}

// ---------- search ----------
const fold = (s) => s.normalize("NFD").replace(/\p{M}/gu, "");
const stemOf = (t) => (t.length > 5 ? t.slice(0, -2) : t);
const quote = (s) => '"' + s.replace(/"/g, '""') + '"';
const WORD = /[\p{L}\p{N}_]{2,}/gu;

function packRow(r, score, prov) {
  return { id: r.memory_id, kind: r.kind, subject: r.subject, value: r.value, ts: r.ts, by: prov.by, ai: prov.ai, source: prov.source, score: Math.round(score * 1000) / 1000 };
}
function compact(h, i, p) {
  const lim = i === 0 ? p.full_top : p.gist;
  // gist shape for non-top hits: ts kept (callers format it), provenance by/ai/source dropped; getMemory(id) returns the full row
  if (i > 0) h = { id: h.id, kind: h.kind, subject: h.subject, value: h.value, ts: Math.round(h.ts), score: h.score };
  if (h.value.length <= lim) return h;
  const cut = h.value.slice(0, lim);
  const sp = cut.lastIndexOf(" ");
  return { ...h, value: (sp > lim * 0.6 ? cut.slice(0, sp) : cut) + "…", truncated: true };
}

/** Ranked, compacted hits. opts: k, kinds, full (no compaction), alias (false = ignore learned aliases), extraAlias [{term,alt,weight}], p (params). */
export function search(db, query, { k = 5, kinds = null, full = false, alias = true, extraAlias = null, p = params(db) } = {}) {
  const toks = tokenize(query).slice(0, 12);
  const kindSql = kinds?.length ? ` AND d.kind IN (${kinds.map(() => "?").join(",")})` : "";
  const kindArgs = kinds?.length ? kinds : [];
  if (!toks.length) {
    return db.query(`SELECT * FROM durable_memory d WHERE 1=1${kindSql} ORDER BY ts DESC LIMIT ?`).all(...kindArgs, k).map((r) => packRow(r, 0, safeJson(r.provenance, {})));
  }
  const N = Math.max(1, db.query("SELECT MAX(rowid) m FROM durable_memory").get().m || 1);
  const idf = (df) => Math.log(1 + (N - df + 0.5) / (df + 0.5));
  const dfStmt = db.query("SELECT doc FROM rt_vocab WHERE term=?");
  const dfOf = (t) => dfStmt.get(fold(t))?.doc ?? 0;
  let terms = toks.map((t) => ({ t, stem: stemOf(t), w: idf(dfOf(t)) })).sort((a, b) => b.w - a.w).slice(0, 6);
  if (alias) {
    const act = db.query("SELECT alt, weight FROM rt_alias WHERE term=? AND status='active'");
    const more = [];
    for (const x of terms) {
      for (const a of act.all(x.t)) more.push({ t: a.alt, stem: stemOf(a.alt), al: 1, w: idf(dfOf(a.alt)) * a.weight });
      for (const a of extraAlias || []) if (a.term === x.t) more.push({ t: a.alt, stem: stemOf(a.alt), al: 1, w: idf(dfOf(a.alt)) * (a.weight ?? 0.7) });
    }
    terms = terms.concat(more);
  }
  const wsum = terms.reduce((s, x) => s + x.w, 0) || 1;
  const run = (match) =>
    db.query(
      `SELECT d.memory_id, d.kind, d.subject, d.value, d.ts, d.provenance, bm25(rt_fts, ?, ?, ?, ?, 0) AS b
       FROM rt_fts JOIN durable_memory d ON d.memory_id = rt_fts.memory_id
       WHERE rt_fts MATCH ?${kindSql} ORDER BY b LIMIT ?`,
    ).all(p.w_subject, p.w_value, p.w_kind, p.w_exp, match, ...kindArgs, Math.max(24, k * 5));
  // AND first (intersecting posting lists is far cheaper than scoring every OR match); OR only when AND yields < k candidates
  const base = terms.filter((x) => !x.al && x.stem.length >= 2).map((x) => quote(x.stem) + "*");
  let cand = base.length > 1 ? run(base.join(" AND ")) : [];
  if (cand.length < k) cand = run(terms.filter((x) => x.stem.length >= 2).map((x) => quote(x.stem) + "*").join(" OR "));
  if (!cand.length) { // loose fallback: shorter prefixes catch inflections and typos; honest empty result if still nothing
    const loose = terms.filter((x) => x.t.length >= 5).map((x) => quote(x.t.slice(0, 4)) + "*");
    if (loose.length) cand = run(loose.join(" OR "));
  }
  if (!cand.length) return [];
  const bmax = Math.max(...cand.map((r) => -r.b)) || 1;
  const now = Date.now() / 1000;
  const phrase = String(query).replace(/\s+/g, " ").trim().toLowerCase();
  const scored = cand.map((r) => {
    const text = `${r.subject} ${r.value}`.toLowerCase();
    const words = text.match(WORD) || [];
    let cov = 0;
    for (const x of terms) if (words.some((w) => w === x.t || (x.stem.length >= 3 && w.startsWith(x.stem)))) cov += x.w;
    const prov = safeJson(r.provenance, {});
    let s = -r.b / bmax + p.w_cov * (cov / wsum) + p.w_rec * Math.exp(-Math.max(0, now - r.ts) / 86400 / p.rec_days);
    if (phrase.length > 6 && text.includes(phrase)) s += 0.3;
    if (prov.seed) s *= p.seed_prior;
    return { s, r, prov };
  }).sort((a, b) => b.s - a.s || b.r.ts - a.r.ts);
  const out = [];
  const seen = [];
  for (const { s, r, prov } of scored) {
    if (out.length >= k) break;
    if (out.length && s < p.cut * scored[0].s) break; // adaptive cutoff: only what is close to the best hit
    const ws = new Set(r.value.toLowerCase().match(WORD) || []);
    if (seen.some((o) => { let i = 0; for (const w of ws) if (o.has(w)) i++; return i / (ws.size + o.size - i || 1) > 0.9; })) continue;
    seen.push(ws);
    out.push(packRow(r, s, prov));
  }
  return full ? out : out.map((h, i) => compact(h, i, p));
}

// ---------- recall with logging, drill-down ----------
const rtLogPrune = new WeakMap();
export function recallFast(db, query, opts = {}) {
  const { asker = null, log = true } = opts;
  const t = performance.now();
  const hits = search(db, query, opts);
  const us = Math.round((performance.now() - t) * 1000);
  if (log && query && query.length <= 500 && !looksSecret(query)) {
    try {
      db.query("INSERT INTO rt_log(ts, asker, q, k, hits, n, top, us, chars, ver) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)").run(
        Date.now() / 1000, asker, query, opts.k ?? 5, JSON.stringify(hits.map((h) => h.id)), hits.length, hits[0]?.score ?? 0, us, JSON.stringify(hits).length, paramVersion(db));
      const c = (rtLogPrune.get(db) || 0) + 1;
      rtLogPrune.set(db, c);
      if (c % 500 === 0) db.query("DELETE FROM rt_log WHERE id < (SELECT MAX(id) - 20000 FROM rt_log)").run();
    } catch {}
  }
  return hits;
}
/** Full memory by id (or unique prefix). A drill-down within 10 min after a recall counts as implicit positive feedback and becomes gold. */
export function getMemory(db, idOrPrefix) {
  const esc = String(idOrPrefix).replace(/[\\%_]/g, (m) => "\\" + m);
  const rows = db.query("SELECT * FROM durable_memory WHERE memory_id LIKE ? ESCAPE '\\' LIMIT 2").all(`${esc}%`);
  if (rows.length !== 1) return null;
  const r = rows[0];
  try {
    const l = db.query("SELECT id, q FROM rt_log WHERE ts > ? AND hits LIKE ? ORDER BY id DESC LIMIT 1").get(Date.now() / 1000 - 600, `%"${r.memory_id}"%`);
    if (l) {
      db.query("INSERT INTO rt_feedback(ts, log_id, memory_id, signal) VALUES (?, ?, ?, 'drill')").run(Date.now() / 1000, l.id, r.memory_id);
      addGold(db, l.q, r.memory_id, "feedback");
    }
  } catch {}
  return r;
}

// ---------- gold / eval ----------
const splitOf = (q) => (parseInt(String(Bun.hash(String(q))).slice(-3), 10) % 5 === 0 ? "hold" : "train"); // ~20 % never used for tuning
export function addGold(db, q, memoryId, src = "user") {
  db.query("INSERT OR IGNORE INTO rt_gold(q, memory_id, split, src) VALUES (?, ?, ?, ?)").run(q, memoryId, splitOf(q), src);
}
/** Self-supervised gold: a content-word fragment of a memory must find that memory. Measures ranking/scale, NOT paraphrase recall. */
export function genGold(db, n = 40) {
  const rows = db.query("SELECT memory_id, value FROM durable_memory ORDER BY RANDOM() LIMIT ?").all(n);
  let added = 0;
  for (const r of rows) {
    const w = tokenize(r.value);
    if (w.length < 4) continue;
    const i = Math.floor(Math.random() * (w.length - 3));
    addGold(db, w.slice(i, i + 3).join(" "), r.memory_id, "self-fragment");
    added++;
  }
  return added;
}
export function evaluate(db, { split = null, k = 5, p = params(db), alias = true, extraAlias = null, max = 200 } = {}) {
  const rows = db.query(`SELECT q, memory_id FROM rt_gold${split ? " WHERE split=?" : ""} ORDER BY id DESC LIMIT 2000`).all(...(split ? [split] : []));
  const by = new Map();
  for (const r of rows) (by.get(r.q) || by.set(r.q, new Set()).get(r.q)).add(r.memory_id);
  let n = 0, rr = 0, hit = 0, empty = 0, chars = 0;
  const us = [];
  for (const [q, rel] of [...by].slice(0, max)) {
    const t = performance.now();
    const h = search(db, q, { k, p, alias, extraAlias });
    us.push((performance.now() - t) * 1000);
    n++;
    chars += JSON.stringify(h).length;
    if (!h.length) empty++;
    const i = h.findIndex((x) => rel.has(x.id));
    if (i >= 0) { rr += 1 / (i + 1); hit++; }
  }
  us.sort((a, b) => a - b);
  return { n, mrr: n ? rr / n : 0, hit: n ? hit / n : 0, empty: n ? empty / n : 0, p50_us: Math.round(us[Math.floor(us.length / 2)] || 0), chars: n ? chars / n : 0 };
}
const logEval = (db, variant, accepted, m, note) =>
  db.query("INSERT INTO rt_eval(ts, variant, accepted, rows, n, mrr, hit, empty, p50_us, chars, note) VALUES (?, ?, ?, (SELECT MAX(rowid) FROM durable_memory), ?, ?, ?, ?, ?, ?, ?)").run(
    Date.now() / 1000, variant, accepted ? 1 : 0, m.n, m.mrr, m.hit, m.empty, m.p50_us, m.chars, note || null);

// ---------- self-improvement ----------
/** Optional doc2query hook: the caller (e.g. a free model) supplies likely questions per memory; stored in rt_exp and indexed. */
export function setExpansion(db, memoryId, text, src = "expander") {
  db.query("INSERT INTO rt_exp(memory_id, text, src, ts) VALUES (?, ?, ?, ?) ON CONFLICT(memory_id) DO UPDATE SET text=excluded.text, src=excluded.src, ts=excluded.ts").run(memoryId, text, src, Date.now() / 1000);
  const r = db.query("SELECT rowid, subject, value, kind FROM durable_memory WHERE memory_id=?").get(memoryId);
  if (!r) return false;
  db.query("DELETE FROM rt_fts WHERE rowid=?").run(r.rowid);
  db.query("INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (?, ?, ?, ?, ?, ?)").run(r.rowid, r.subject, r.value, r.kind, text, memoryId);
  return true;
}

function mineAliases(db) {
  const cur = Number(metaGet(db, "rt_mine_cursor") || 0);
  const rows = db.query("SELECT id, asker, q, n, top, ts FROM rt_log WHERE id > ? ORDER BY asker, ts").all(cur);
  const count = new Map();
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1], b = rows[i];
    if (a.asker !== b.asker || b.ts - a.ts > 180 || a.q === b.q || !(a.n === 0 || a.top < 0.5) || b.n === 0) continue;
    const ta = tokenize(a.q), tb = tokenize(b.q);
    const A = ta.filter((t) => !tb.includes(t)), B = tb.filter((t) => !ta.includes(t));
    if (!A.length || !B.length || A.length > 3 || B.length > 3) continue;
    for (const x of A) for (const y of B) count.set(`${x}\u0000${y}`, (count.get(`${x}\u0000${y}`) || 0) + 1);
  }
  const up = db.query("INSERT INTO rt_alias(term, alt, n, weight, status, ts, src) VALUES (?, ?, ?, 0.7, 'candidate', ?, 'reformulation') ON CONFLICT(term, alt) DO UPDATE SET n = n + excluded.n, ts = excluded.ts");
  for (const [key, c] of count) { const [x, y] = key.split("\u0000"); up.run(x, y, c, Date.now() / 1000); }
  if (rows.length) metaSet(db, "rt_mine_cursor", Math.max(...rows.map((r) => r.id)));
  return count.size;
}

/** One bounded improvement pass. Only rt_* tables change; every trial is written to rt_eval (accepted or not). */
export function improve(db, { force = false, budgetMs = 400, minGold = 8, minAliasN = 2 } = {}) {
  const out = { ran: false, steps: [] };
  const t0 = performance.now();
  const over = () => performance.now() - t0 > budgetMs;
  const now = Date.now() / 1000;
  if (!force && now - Number(metaGet(db, "rt_improve_ts") || 0) < 6 * 3600) return out;
  metaSet(db, "rt_improve_ts", now); // claim first: parallel processes skip
  out.ran = true;
  const rows = db.query("SELECT COUNT(*) n FROM durable_memory").get().n;
  if (db.query("SELECT COUNT(*) n FROM rt_fts").get().n !== rows) { db.exec("DELETE FROM rt_fts"); db.exec(FILL); out.steps.push("rebuilt-index"); }
  const last = Number(metaGet(db, "rt_rows_at_optimize") || 0);
  if (rows > last * 1.1 + 50) {
    db.exec("INSERT INTO rt_fts(rt_fts) VALUES ('optimize')");
    db.exec("PRAGMA optimize");
    if (rows > last * 2) db.exec("ANALYZE");
    metaSet(db, "rt_rows_at_optimize", rows);
    out.steps.push("optimized");
  }
  if (db.query("SELECT COUNT(*) n FROM rt_gold").get().n < minGold) out.steps.push(`self-gold+${genGold(db, 40)}`);
  const mined = mineAliases(db);
  if (mined) out.steps.push(`mined:${mined}`);
  const train = evaluate(db, { split: "train" });
  const hold = evaluate(db, { split: "hold" });
  logEval(db, "baseline-train", true, train, `v${paramVersion(db)}`);
  logEval(db, "baseline-hold", true, hold, `v${paramVersion(db)}`);
  // aliases: activate a candidate only if the gold set does not get worse (more empty or lower mrr)
  for (const c of db.query("SELECT term, alt, n FROM rt_alias WHERE status='candidate' AND n >= ?").all(minAliasN)) {
    if (over()) { out.steps.push("budget"); break; }
    const base = evaluate(db, {});
    const trial = evaluate(db, { extraAlias: [{ term: c.term, alt: c.alt, weight: 0.7 }] });
    const ok = trial.mrr >= base.mrr - 1e-9 && trial.empty <= base.empty + 1e-9;
    logEval(db, `alias:${c.term}->${c.alt}`, ok, trial, `base mrr ${base.mrr.toFixed(3)}`);
    db.query("UPDATE rt_alias SET status=?, ts=? WHERE term=? AND alt=?").run(ok ? "active" : "rejected", now, c.term, c.alt);
    if (ok) out.steps.push(`alias+${c.term}->${c.alt}`);
  }
  // parameters: one coordinate pass, accept only on measurable gain on train, no loss on hold-out, no >30 % slowdown
  if (train.n >= minGold) {
    let best = { ...params(db) };
    let bt = evaluate(db, { split: "train", p: best }), bh = evaluate(db, { split: "hold", p: best });
    let changed = false;
    for (const [name, [lo, hi, step]] of Object.entries(TUNE)) {
      for (const dir of [1, -1]) {
        if (over()) break;
        const v = Math.min(hi, Math.max(lo, +(best[name] + dir * step).toFixed(4)));
        if (v === best[name]) continue;
        const cand = { ...best, [name]: v };
        const t = evaluate(db, { split: "train", p: cand });
        const h = evaluate(db, { split: "hold", p: cand });
        const ok = t.mrr > bt.mrr + 0.01 && (h.n < 3 || h.mrr >= bh.mrr - 1e-9) && t.p50_us <= Math.max(bt.p50_us * 1.3, bt.p50_us + 200);
        logEval(db, `param:${name}=${v}`, ok, t, `train ${bt.mrr.toFixed(3)} -> ${t.mrr.toFixed(3)}`);
        if (ok) { best = cand; bt = t; bh = h; changed = true; break; }
      }
    }
    if (changed) out.steps.push(`params->v${pushParams(db, best, "improve")}`);
  } else out.steps.push(`params:skipped(gold ${train.n}<${minGold})`);
  out.ms = Math.round(performance.now() - t0);
  return out;
}
/** Cheap trigger for short-lived processes: run improve() at most every 6 h, only when enough new recalls exist. */
export function maybeImprove(db) {
  try {
    const cur = Number(metaGet(db, "rt_improve_logid") || 0);
    const mx = db.query("SELECT COALESCE(MAX(id), 0) m FROM rt_log").get().m;
    if (mx - cur < 50) return null;
    const r = improve(db);
    if (r.ran) metaSet(db, "rt_improve_logid", mx);
    return r;
  } catch {
    return null;
  }
}
