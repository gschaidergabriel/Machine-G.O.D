// Acceptance for grid/retrieval.js. Real assertions: every failed check prints FAIL and the process exits 1.
// Functional steps run on a throw-away DB. Scale steps (SCALE_DIRS="10000:/path/s10000,100000:/path/s100000") run on COPIES of given DB dirs.
// usage: bun grid/retrieval.check.mjs      |      SCALE_DIRS=10000:/x,100000:/y bun grid/retrieval.check.mjs
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { openDb, addMemory, recallLegacy as recall, forget } from "./udb.js";
import * as rt from "./retrieval.js";

let fails = 0, passes = 0;
const check = (name, cond, detail = "") => {
  if (cond) { passes++; console.log(`ok   ${name}${detail ? "  " + detail : ""}`); }
  else { fails++; console.log(`FAIL ${name}${detail ? "  " + detail : ""}`); }
};
const tmp = (p) => fs.mkdtempSync(path.join(os.tmpdir(), p));
const envFor = (dir) => ({ ...process.env, MG_DATA_DIR: dir });

// ---------- functional ----------
const dir = tmp("rtcheck-");
const db = openDb({ env: envFor(dir) });
const before = db.query("SELECT COUNT(*) n FROM durable_memory").get().n;
const longText = "Der Kolibri Sturmvogel trägt lange Texte. " + "Füllwort ".repeat(150) + "Schlussmarke zebrafink.";
const corpus = [
  ["note", "Retrieval", "Der Retrieval Index nutzt FTS5 mit BM25 Gewichten für schnelle Treffer"],
  ["note", "Gedächtnis", "Das Gedächtnis von Machine God liegt in der unified.db und wird geteilt"],
  ["gedanke", "Fehler", "Bei Fehlern ruhig bleiben und in kleinen prüfbaren Schritten weiterarbeiten"],
  ["note", "Wetter", "Heute regnet es in Siem Reap und der Monsun kommt früher"],
  ["note", "Langtext", longText],
  ["note", "Dublette A", "Gabriel hat Machine God gebaut und pflegt das Gedächtnis täglich mit Sorgfalt"],
  ["note", "Dublette B", "Gabriel hat Machine God gebaut und pflegt das Gedächtnis täglich mit Sorgfalt!"],
  ["gedanke", "Neugier", "Neugier und Zuversicht helfen beim Lernen aus Fehlern"],
];
for (const [kind, subject, value] of corpus) addMemory(db, { kind, subject, value });
const rows1 = db.query("SELECT COUNT(*) n FROM durable_memory").get().n;

check("1 ensureRetrieval ok", rt.ensureRetrieval(db) === true);
check("1 idempotent", rt.ensureRetrieval(db) === true && db.query("SELECT value v FROM meta WHERE key='rt_version'").get().v === String(rt.RT_VERSION));
check("1 index covers every row", db.query("SELECT COUNT(*) n FROM rt_fts").get().n === rows1, `rows=${rows1}`);
check("1 all corpus rows stored", rows1 === before + corpus.length, `before=${before} after=${rows1}`);

const top = (q, o = {}) => rt.search(db, q, o);
const h1 = top("Retrieval Index BM25");
check("2 finds the target at rank 1", h1[0]?.subject === "Retrieval", JSON.stringify(h1.map((x) => x.subject)));
const h2 = top("retrieva");
check("3 prefix query finds partial term", h2.some((x) => x.subject === "Retrieval"));
const h4 = top("Gedachtnis unified");
check("3 diacritics folded (Gedachtnis ~ Gedächtnis)", h4.some((x) => x.subject === "Gedächtnis"), JSON.stringify(h4.map((x) => x.subject)));
check("4 honest empty on nonsense", top("qzxwv plorbk ftmgn").length === 0);
check("4 empty-ish query does not crash", Array.isArray(top("   ")));

// compaction
const hl = top("Kolibri Sturmvogel", { k: 5 });
const lt = hl.find((x) => x.subject === "Langtext");
check("5 long hit found", !!lt);
check("5 top hit compacted <= full_top+1 and flagged", !!lt && lt.value.length <= rt.DEFAULTS.full_top + 1 && lt.truncated === true, `len=${lt?.value.length}`);
const multi = top("Fehler Gedächtnis Neugier Machine God", { k: 5 });
check("5 non-top hits <= gist+1", multi.length > 1 && multi.slice(1).every((x) => x.value.length <= rt.DEFAULTS.gist + 1), JSON.stringify(multi.map((x) => x.value.length)));
const full = lt ? rt.getMemory(db, lt.id) : null;
check("5 drill-down returns full text", !!full && full.value.length > rt.DEFAULTS.full_top && full.value.endsWith("zebrafink."));
check("5 ambiguous prefix returns null", rt.getMemory(db, "m_") === null);

// dedupe
const dup = top("Gabriel Machine God gebaut Gedächtnis täglich", { k: 5 }).filter((x) => x.subject.startsWith("Dublette"));
check("6 near-duplicates collapsed", dup.length === 1, `n=${dup.length}`);

// kinds filter
const kf = top("Fehler", { k: 5, kinds: ["gedanke"] });
check("7 kind filter respected", kf.length > 0 && kf.every((x) => x.kind === "gedanke"));

// triggers
const add = addMemory(db, { kind: "note", subject: "Neu", value: "Quokka Eintrag nach der Installation hinzugefügt" });
check("8 insert trigger indexes new row", top("Quokka").some((x) => x.id === add.id));
forget(db, add.id);
check("8 delete trigger removes it", !top("Quokka").some((x) => x.id === add.id));
db.query("UPDATE durable_memory SET value='Aardwolf ersetzt den alten Inhalt' WHERE subject='Wetter'").run();
check("8 update trigger reindexes", top("Aardwolf").some((x) => x.subject === "Wetter") && !top("Monsun").some((x) => x.subject === "Wetter"));

// log + secrets
const nLog0 = db.query("SELECT COUNT(*) n FROM rt_log").get().n;
rt.recallFast(db, "Fehler Schritte", { asker: "check" });
rt.recallFast(db, "mein key sk" + "-abcdefghijklmnopqrstuvwxyz0123456789ABCD", { asker: "check" });
const nLog1 = db.query("SELECT COUNT(*) n FROM rt_log").get().n;
check("9 recall is logged, secret-looking query is not", nLog1 === nLog0 + 1, `${nLog0}->${nLog1}`);
check("9 no secret text in log", !db.query("SELECT 1 FROM rt_log WHERE q LIKE '%sk-abcdef%'").get());

// feedback
const lid = db.query("SELECT MAX(id) m FROM rt_log WHERE n > 0").get().m;
const hit = lid ? JSON.parse(db.query("SELECT hits FROM rt_log WHERE id=?").get(lid).hits)[0] : null;
check("9 a logged recall with hits exists", !!hit);
if (hit) {
  rt.getMemory(db, hit);
  check("9 drill-down after recall becomes gold + feedback", !!db.query("SELECT 1 FROM rt_gold WHERE memory_id=? AND src='feedback'").get(hit) && !!db.query("SELECT 1 FROM rt_feedback WHERE memory_id=?").get(hit));
}

// improve: bounded, logged, honest
const imp = rt.improve(db, { force: true, minGold: 4 });
check("10 improve ran", imp.ran === true, JSON.stringify(imp.steps));
check("10 improve wrote eval rows (baselines logged)", db.query("SELECT COUNT(*) n FROM rt_eval").get().n >= 2);
const pv0 = rt.paramVersion(db);
const parsAcc = db.query("SELECT COUNT(*) n FROM rt_eval WHERE variant LIKE 'param:%' AND accepted=1").get().n;
check("10 param version exists only with an accepted trial", pv0 === 0 ? true : parsAcc > 0, `ver=${pv0} accepted=${parsAcc}`);
check("10 improve is throttled (second call without force is a no-op)", rt.improve(db).ran === false);
const prevV = rt.rollbackParams(db);
check("10 rollbackParams goes back", rt.paramVersion(db) === prevV && prevV <= pv0);
const target = db.query("SELECT memory_id FROM durable_memory WHERE subject='Neugier'").get().memory_id;
check("10 expansion indexed", rt.setExpansion(db, target, "wer bist du eigenschaften charakter") && top("charakter").some((x) => x.id === target));

// 13 token saving on long rows (same query, legacy vs fast) - the property the scale data cannot show
for (let i = 0; i < 6; i++) addMemory(db, { kind: "note", subject: `Zypresse ${i}`, value: `Zypresse Notiz ${i}: ` + `Absatz${i} Mittelmeer Baum Schatten `.repeat(18) });
const cF = JSON.stringify(rt.search(db, "Zypresse Notiz Mittelmeer", { k: 5 })).length;
const cLg = JSON.stringify(recall(db, "Zypresse Notiz Mittelmeer", { k: 5 })).length;
check("13 chars <= 50% of legacy on long rows", cF <= 0.5 * cLg, `${cF} vs ${cLg}`);
check("13 same query still returns hits", rt.search(db, "Zypresse Notiz Mittelmeer", { k: 5 }).length > 0);

// kill switch + uninstall
check("11 env kill switch", rt.retrievalEnabled(db, { MG_RETRIEVAL: "legacy" }) === false && rt.retrievalEnabled(db, {}) === true);
db.query("INSERT INTO meta(key,value) VALUES('rt_enabled','0') ON CONFLICT(key) DO UPDATE SET value='0'").run();
check("11 meta kill switch", rt.retrievalEnabled(db, {}) === false);
db.query("DELETE FROM meta WHERE key='rt_enabled'").run();
const rowsBeforeUn = db.query("SELECT COUNT(*) n FROM durable_memory").get().n;
rt.rtUninstall(db);
check("11 uninstall leaves no rt_* objects", db.query("SELECT COUNT(*) n FROM sqlite_master WHERE name LIKE 'rt\\_%' ESCAPE '\\'").get().n === 0);
check("11 uninstall keeps durable_memory", db.query("SELECT COUNT(*) n FROM durable_memory").get().n === rowsBeforeUn);
check("11 legacy recall still works after uninstall", recall(db, "Retrieval Index").length > 0);
check("11 reinstall works", rt.ensureRetrieval(db) && top("Retrieval").length > 0);
db.close();
fs.rmSync(dir, { recursive: true, force: true });

// ---------- scale (optional) ----------
const THRESH = { 10000: 9, 100000: 40 }; // p50 ms ceilings from spec
for (const spec of (process.env.SCALE_DIRS || "").split(",").filter(Boolean)) {
  const [nStr, src] = spec.split(":");
  const d = tmp("rtscale-");
  for (const f of ["unified.db", "unified.db-wal", "unified.db-shm"]) if (fs.existsSync(path.join(src, f))) fs.copyFileSync(path.join(src, f), path.join(d, f));
  const sdb = openDb({ env: envFor(d), create: false });
  const rows = sdb.query("SELECT COUNT(*) n FROM durable_memory").get().n;
  const t0 = performance.now();
  check(`12 build index @${rows}`, rt.ensureRetrieval(sdb), `${Math.round(performance.now() - t0)} ms`);
  // queries: 3-word fragments of random rows (self-supervised) - measures latency/size/ranking, NOT paraphrase recall
  const pick = sdb.query("SELECT memory_id, value FROM durable_memory ORDER BY RANDOM() LIMIT 40").all();
  const qs = pick.map((r) => { const w = r.value.toLowerCase().match(/[\p{L}\p{N}]{4,}/gu) || []; return w.length >= 3 ? { q: w.slice(0, 3).join(" "), id: r.memory_id } : null; }).filter(Boolean);
  const lat = [], latL = [];
  let cN = 0, cL = 0, agree = 0, found = 0, foundL = 0;
  for (const { q, id } of qs) {
    for (let i = 0; i < 2; i++) { rt.search(sdb, q); recall(sdb, q); }
    let t = performance.now(); const a = rt.search(sdb, q, { k: 5 }); lat.push(performance.now() - t);
    t = performance.now(); const b = recall(sdb, q, { k: 5 }); latL.push(performance.now() - t);
    cN += JSON.stringify(a).length; cL += JSON.stringify(b).length;
    if (a[0] && b[0] && a[0].id === b[0].id) agree++;
    if (a.some((x) => x.id === id)) found++;
    if (b.some((x) => x.id === id)) foundL++;
  }
  const p50 = (x) => x.sort((p, q) => p - q)[Math.floor(x.length / 2)];
  const n = qs.length;
  console.log(`     scale ${rows} rows, ${n} queries: fast p50 ${p50(lat).toFixed(2)} ms vs legacy p50 ${p50(latL).toFixed(2)} ms; chars ${Math.round(cN / n)} vs ${Math.round(cL / n)}; source row in top5 fast ${(100 * found / n).toFixed(0)}% vs legacy ${(100 * foundL / n).toFixed(0)}%; top1 agree ${(100 * agree / n).toFixed(0)}%`);
  const lim = THRESH[nStr];
  if (lim) check(`12 p50 @${nStr} <= ${lim} ms`, p50(lat) <= lim, `${p50(lat).toFixed(2)} ms`);
  const avgLen = sdb.query("SELECT AVG(LENGTH(value)) a FROM durable_memory").get().a;
  if (avgLen > 2 * rt.DEFAULTS.gist) check(`12 chars <= 50% of legacy @${nStr}`, cN <= 0.5 * cL, `${Math.round(cN / n)} vs ${Math.round(cL / n)}`);
  else console.log(`     n/a chars check @${nStr}: avg row ${Math.round(avgLen)} chars <= 2x gist, compaction cannot apply (see functional step 5/13)`);
  check(`12 not worse than legacy at finding the source row @${nStr}`, found >= foundL, `${found} vs ${foundL} of ${n}`);
  check(`12 fragment recall in top5 >= 90% @${nStr}`, found / n >= 0.9, `${(100 * found / n).toFixed(0)}%`);
  sdb.close();
  fs.rmSync(d, { recursive: true, force: true });
}

console.log(`\n${passes} ok, ${fails} failed`);
process.exit(fails ? 1 : 0);
