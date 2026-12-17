// Machine God GRID: the heart (herz.js). bun test grid/herz.test.js
// 1) exact parity of the cleaning and measuring formulas with the Python reference (golden file made by gen_herz_golden.py from herz_client.py)
// 2) read() against a mock llama.cpp on loopback, 3) the database part, 4) the heart inside ask() (mock pool + mock heart)
import { afterAll, describe, expect, test } from "bun:test";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import * as F from "../fusion/fusion.js";
import * as C from "./core.js";
import * as H from "./herz.js";
import * as U from "./udb.js";

const golden = JSON.parse(fs.readFileSync(path.join(import.meta.dir, "herz_golden.json"), "utf8"));
const servers = [];
afterAll(() => servers.forEach((s) => s.stop(true)));
const tmp = () => fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "mg-herz-")));

// ---------- mock llama.cpp (loopback) ----------
const unit = (i) => Array.from({ length: H.DIM }, (_, k) => (k === i ? 1 : 0));
const hashVec = (s) => { // deterministic unit vector from the input text
  const h = crypto.createHash("sha256").update(s).digest();
  const v = Array.from({ length: H.DIM }, (_, k) => h[k % 32] - 127.5 + (k % 7));
  const n = Math.sqrt(v.reduce((a, x) => a + x * x, 0));
  return v.map((x) => x / n);
};
function llama(o = {}) {
  const seen = [];
  const s = Bun.serve({
    port: 0, hostname: "127.0.0.1",
    async fetch(req) {
      const u = new URL(req.url).pathname;
      const b = req.method === "POST" ? await req.json() : null;
      seen.push({ u, b });
      if (o.delay) await Bun.sleep(o.delay);
      if (o.status) return new Response("boom", { status: o.status });
      if (u === "/tokenize") return Response.json({ tokens: Array.from({ length: Math.ceil(Array.from(b.content).length / 2) }, (_, i) => i) });
      if (u === "/v1/chat/completions") {
        const content = o.logprobs === undefined ? [1, 2, 3, 4, 5].map((i) => ({ token: "TITELGEHEIM", logprob: -0.1 * i, top_logprobs: [{ logprob: -0.1 * i }, { logprob: -2 - i }, { logprob: -3 }] })) : o.logprobs;
        return Response.json({ choices: [{ message: { content: "TITELGEHEIM Titel" }, logprobs: content === null ? null : { content } }] });
      }
      if (u === "/v1/embeddings") return Response.json({ data: [{ embedding: o.vec ? o.vec(b.input) : hashVec(b.input) }] });
      return new Response("nope", { status: 404 });
    },
  });
  servers.push(s);
  return { base: `http://127.0.0.1:${s.port}`, seen, stop: () => s.stop(true) };
}

describe("parity with the Python reference (golden)", () => {
  test("clean(): all golden strings", () => {
    expect(golden.clean.length).toBeGreaterThan(40);
    for (const c of golden.clean) expect(H.clean(c.in)).toBe(c.out);
  });
  test("measure(): all golden sequences, bit for bit incl. round-half-even ties", () => {
    expect(golden.measure.length).toBeGreaterThan(300);
    for (const m of golden.measure) expect(H.measure(m.in)).toEqual(m.out);
  });
  test("round4 ties follow Python (half to even on the exact value)", () => {
    expect([0.03125, 0.09375, 0.15625, 0.5, 1.00005].map(H.round4)).toEqual([0.0312, 0.0938, 0.1562, 0.5, 1.0001]);
  });
});

describe("read() against a mock llama.cpp", () => {
  test("ok: exact request shape, cleaned prompt, numbers, vector, hash", async () => {
    const m = llama();
    const r = await H.read("Wie wird das Wetter morgen in Wien? Mein token=abc123 bleibt geheim.", { env: { MG_HERZ_BASE: m.base } });
    expect(r.status).toBe("ok");
    expect(r.reason).toBe("");
    expect(r.token_n).toBe(5);
    expect(r.surprise).toBeCloseTo(0.3, 4);
    expect(r.vec).toHaveLength(H.DIM);
    const title = m.seen.find((x) => x.u === "/v1/chat/completions").b;
    expect(title).toMatchObject({ max_tokens: 16, temperature: 0, logprobs: true, top_logprobs: 5, cache_prompt: true, logit_bias: { 248068: -100, 248069: -100 }, chat_template_kwargs: { enable_thinking: false } });
    expect(title.messages[0]).toEqual({ role: "system", content: H.SYSTEM_TITLE });
    const sent = title.messages[1].content;
    expect(sent).not.toContain("abc123");
    expect(sent).toContain("[x]");
    expect(m.seen.find((x) => x.u === "/v1/embeddings").b.input).toBe(sent);
    expect(r.prompt_hash).toBe(crypto.createHash("sha256").update(sent).digest("hex").slice(0, 16));
    expect(JSON.stringify(r)).not.toContain("TITELGEHEIM"); // the heart's own text never comes back
  });
  test("short text: nothing asked", async () => {
    const m = llama();
    const r = await H.read("hi", { env: { MG_HERZ_BASE: m.base } });
    expect([r.status, r.reason, m.seen.length]).toEqual(["empty", "empty", 0]);
  });
  test("very long text is cut to <= 200 tokens before it reaches the model", async () => {
    const m = llama();
    await H.read("abcdefghij ".repeat(100), { env: { MG_HERZ_BASE: m.base } });
    const sent = m.seen.find((x) => x.u === "/v1/chat/completions").b.messages[1].content;
    expect(Math.ceil(Array.from(sent).length / 2)).toBeLessThanOrEqual(H.MAX_TOKENS);
  });
  test("implausible or missing logprobs -> error/invalid, no vector asked", async () => {
    for (const logprobs of [[{ logprob: -0.1, top_logprobs: [] }], [], null]) {
      const m = llama({ logprobs });
      const r = await H.read("Erzaehl mir etwas ueber Bienen bitte", { env: { MG_HERZ_BASE: m.base } });
      expect([r.status, r.reason]).toEqual(["error", "invalid"]);
      expect(r.vec).toBeNull();
      expect(m.seen.some((x) => x.u === "/v1/embeddings")).toBe(false);
    }
  });
  test("failures are classified: connection, timeout, http 500, loopback-only", async () => {
    const dead = llama();
    dead.stop();
    expect((await H.read("Erzaehl mir etwas ueber Bienen", { env: { MG_HERZ_BASE: dead.base } })).reason).toBe("connection");
    const slow = llama({ delay: 900 });
    const t = await H.read("Erzaehl mir etwas ueber Bienen", { env: { MG_HERZ_BASE: slow.base }, budgetS: 0.6 });
    expect([t.status, t.reason]).toEqual(["error", "timeout"]);
    const boom = llama({ status: 500 });
    expect((await H.read("Erzaehl mir etwas ueber Bienen", { env: { MG_HERZ_BASE: boom.base } })).reason).toBe("invalid");
    let called = 0;
    const r = await H.read("Erzaehl mir etwas ueber Bienen", { env: { MG_HERZ_BASE: "http://203.0.113.5:8199" }, fetchFn: () => { called++; throw new Error("must not be called"); } });
    expect([r.status, called]).toEqual(["error", 0]);
  });
  test("a bad embedding leaves the reading ok without a vector", async () => {
    const m = llama({ vec: () => Array.from({ length: 10 }, () => 0.1) });
    const r = await H.read("Erzaehl mir etwas ueber Bienen", { env: { MG_HERZ_BASE: m.base } });
    expect([r.status, r.vec]).toEqual(["ok", null]);
  });
});

function fresh() {
  const d = tmp();
  const env = { MG_CONFIG_DIR: d, MG_DATA_DIR: d, HOME: d, PATH: process.env.PATH, ...(process.env.MG_GRID_SCHEMA ? { MG_GRID_SCHEMA: process.env.MG_GRID_SCHEMA } : {}) };
  const db = U.openDb({ env });
  return { d, env, db };
}
const okReading = (o = {}) => ({ status: "ok", reason: "", ms: 12, surprise: 2.4, entropy: 0.8, spread: 1.2, token_n: 5, vec: unit(0), prompt_hash: "abcd", mode: "active", novelty: null, shift: null, ...o });
const failReading = (reason = "connection") => ({ status: "error", reason, ms: 3, surprise: null, entropy: null, spread: null, token_n: null, vec: null, prompt_hash: "", mode: "shadow", novelty: null, shift: null });

describe("database part", () => {
  test("mode: off by default, shadow/active from star_config, kill switches win", () => {
    const { env, db } = fresh();
    expect(H.mode(db, env)).toBe("off");
    U.confSet(db, H.KEY_MODE, "active");
    expect(H.mode(db, env)).toBe("active");
    expect(H.mode(db, { ...env, MG_HERZ_OFF: "1" })).toBe("off");
    U.confSet(db, H.KEY_KILL, "1");
    expect(H.mode(db, env)).toBe("off");
    U.confSet(db, H.KEY_KILL, "0");
    U.confSet(db, H.KEY_MODE, "nonsense");
    expect(H.mode(db, env)).toBe("off");
    db.close();
  });
  test("mode off: before() asks nothing and creates nothing", async () => {
    const { env, db } = fresh();
    let called = 0;
    expect(await H.before(db, env, "Erzaehl mir etwas", "cli", { reader: async () => { called++; } })).toBeNull();
    expect(called).toBe(0);
    expect(db.query("SELECT name FROM sqlite_master WHERE name='herz_reading'").get()).toBeNull();
    db.close();
  });
  test("3 real failures in a row -> 5 minute pause (no calls), one defect note, cleared by the next ok", async () => {
    const { env, db } = fresh();
    U.confSet(db, H.KEY_MODE, "shadow");
    let called = 0;
    const reader = async () => { called++; return failReading(); };
    const t0 = 1_000_000;
    for (let i = 0; i < 3; i++) H.after(db, { turnId: `t${i}`, session: "s", reading: await H.before(db, env, "Erzaehl mir etwas", "s", { reader, now: t0 + i }), now: t0 + i });
    expect(called).toBe(3);
    expect(U.confGet(db, H.KEY_DEFECT, "")).toMatch(/connection x3$/);
    const p = await H.before(db, env, "Erzaehl mir etwas", "s", { reader, now: t0 + 10 });
    expect([p.status, p.reason, called]).toEqual(["error", "paused", 3]);
    H.after(db, { turnId: "t3", session: "s", reading: p, now: t0 + 10 });
    expect(H.pauseActive(db, t0 + 10)).toBe(true); // paused rows do not count as real attempts, and do not extend the pause
    expect(H.pauseActive(db, t0 + 2 + H.PAUSE_S + 1)).toBe(false);
    const again = await H.before(db, env, "Erzaehl mir etwas", "s", { reader: async () => okReading({ mode: "shadow" }), now: t0 + 400 });
    H.after(db, { turnId: "t4", session: "s", reading: again, now: t0 + 400 });
    expect(U.confGet(db, H.KEY_DEFECT, "x")).toBe("");
    db.close();
  });
  test("scalars: novelty needs 5 stored vectors, shift only looks at the same session", () => {
    const { db } = fresh();
    H.ensure(db);
    const put = (i, session, vec) => H.after(db, { turnId: `t${i}`, session, reading: okReading({ vec }), now: 10 + i });
    expect(H.scalars(db, "a", unit(0))).toEqual({ novelty: null, shift: null });
    put(0, "a", unit(1));
    put(1, "b", unit(2));
    put(2, "b", unit(3));
    put(3, "b", unit(4));
    expect(H.scalars(db, "a", unit(0))).toEqual({ novelty: null, shift: 1 }); // 4 vectors only; previous vector of session a is orthogonal
    put(4, "b", unit(0));
    const s = H.scalars(db, "a", unit(0));
    expect(s.novelty).toBe(0); // identical vector stored
    expect(s.shift).toBe(1);
    expect(H.scalars(db, "zzz", unit(7)).shift).toBeNull(); // no earlier vector of that session
    expect(H.scalars(db, "a", [1, 2, 3])).toEqual({ novelty: null, shift: null });
    db.close();
  });
  test("feed(): nothing in shadow/off, normalised in active, neutral without a number, first real value primes the baseline", () => {
    const eng = { base: { G1: 0, G2: 0, G3: 0, G4: 0, G5: 0 } };
    let sig = { G1: 0, G2: 0, G3: 0, G4: 0, G5: 0 };
    let r = H.feed(eng, sig, okReading({ mode: "shadow" }));
    expect([r.fed, sig.G1, eng.base.G1]).toEqual([false, 0, 0]);
    r = H.feed(eng, sig, null);
    expect([r.fed, sig.G1]).toEqual([false, 0]);
    r = H.feed(eng, sig, okReading({ novelty: 0.5, shift: null }));
    expect(r.fed).toBe(true);
    expect(sig.G1).toBeCloseTo(2.4 / 12, 12);
    expect(sig.G2).toBeCloseTo(0.8 / 1.61, 12);
    expect(sig.G3).toBeCloseTo(1.2 / 6, 12);
    expect(sig.G4).toBeCloseTo(0.25, 12);
    expect(sig.G5).toBe(0); // no shift measured -> the engine's own baseline (0): no change
    expect(eng.base.G1).toBeCloseTo(2.4 / 12, 12); // primed: baseline = first value, so no jump from 0
    expect(r.primed).toEqual({ G1: true, G2: true, G3: true, G4: true });
    sig = { G1: 0, G2: 0, G3: 0, G4: 0, G5: 0 };
    r = H.feed(eng, sig, failReading(), r.primed);
    expect([r.fed, sig.G1]).toEqual([false, eng.base.G1]); // a failed turn is neutral, not a drop to 0
    sig = { G1: 0, G2: 0, G3: 0, G4: 0, G5: 0 };
    H.feed(eng, sig, okReading({ surprise: 99, entropy: 99, spread: 99, novelty: 9, shift: 9 }), r.primed);
    expect([sig.G1, sig.G2, sig.G3, sig.G4, sig.G5]).toEqual([1, 1, 1, 1, 1]); // clamped to 0..1
  });
});

// ---------- the heart inside ask() ----------
const POOLKEY = "op-machine_god_grid-0123456789abcdef01234567";
function pool() {
  const s = Bun.serve({ port: 0, hostname: "127.0.0.1", async fetch() { return Response.json({ choices: [{ message: { content: "pool answer" } }] }, { headers: { "x-omnipool-route": "nvidia/m" } }); } });
  servers.push(s);
  return `http://127.0.0.1:${s.port}`;
}
function grid(heartBase, mode, extra = {}) {
  const d = tmp();
  const keyFile = path.join(d, "pool.key");
  fs.writeFileSync(keyFile, POOLKEY + "\n", { mode: 0o600 });
  const env = { MG_CONFIG_DIR: d, MG_DATA_DIR: d, HOME: d, PATH: process.env.PATH, MG_POOL_KEY_FILE: keyFile, MG_FUSION_BASE_OMNIPOOL: pool(), MG_HERZ_BASE: heartBase, ...extra, ...(process.env.MG_GRID_SCHEMA ? { MG_GRID_SCHEMA: process.env.MG_GRID_SCHEMA } : {}) };
  F.connect(d, "omnipool", {});
  const g = C.openGrid({ env });
  if (mode) U.confSet(g.db, H.KEY_MODE, mode);
  return g;
}
const rows = (g) => g.db.query("SELECT * FROM herz_reading ORDER BY id").all();
const baseOf = (g) => U.safeJson(U.metaGet(g.db, "mg_engine"), {}).base;

describe("the heart inside ask()", () => {
  test("active: one reading per request, logged with the request's turn id, numbers feed G1..G5, nothing of the heart's text anywhere", async () => {
    const m = llama();
    const g = grid(m.base, "active");
    try {
      const r = await g.ask("Erzaehl mir etwas ueber Bienen und Honig bitte.");
      expect(r.ok).toBe(true);
      expect(r.frame.heart).toMatchObject({ status: "ok", mode: "active", token_n: 5 });
      const [row, ...rest] = rows(g);
      expect(rest).toHaveLength(0);
      expect(row).toMatchObject({ turn_id: r.turns.request, session: "cli", status: "ok", mode: "active", fed: 1, token_n: 5 });
      expect(row.vec.length).toBe(4 * H.DIM);
      expect(row.model_id).toBe(`${H.MODEL_ID}:${H.GGUF_SHA}`);
      expect(baseOf(g).G1).toBeCloseTo(row.surprise / 12, 9); // first real value primed the baseline
      expect(U.safeJson(U.metaGet(g.db, H.KEY_PRIMED), {})).toMatchObject({ G1: true, G2: true, G3: true });
      const prov = g.db.query("SELECT provenance FROM turns WHERE turn_id=?").get(r.turns.request).provenance;
      expect(prov).not.toContain("vec");
      await g.ask("Und noch eine zweite Frage zu Imkern und Waben.");
      expect(rows(g)).toHaveLength(2);
      expect(rows(g)[1].shift).not.toBeNull(); // same session -> shift is available from the 2nd request on
      const f = g.db.filename;
      for (const x of [f, f + "-wal"]) if (fs.existsSync(x)) expect(fs.readFileSync(x).includes("TITELGEHEIM")).toBe(false);
    } finally {
      g.close();
    }
  });
  test("shadow: reading logged, engine cells G1..G5 stay 0", async () => {
    const g = grid(llama().base, "shadow");
    try {
      const r = await g.ask("Erzaehl mir etwas ueber Bienen und Honig bitte.");
      expect(r.frame.heart.status).toBe("shadow");
      expect(rows(g)[0]).toMatchObject({ status: "ok", mode: "shadow", fed: 0 });
      expect(["G1", "G2", "G3", "G4", "G5"].map((c) => baseOf(g)[c])).toEqual([0, 0, 0, 0, 0]);
    } finally {
      g.close();
    }
  });
  test("off (default) and the kill switch: the heart is not asked, the frame is the old one", async () => {
    const m = llama();
    const g = grid(m.base, null);
    const g2 = grid(m.base, "active", { MG_HERZ_OFF: "1" });
    try {
      for (const x of [g, g2]) {
        const r = await x.ask("Erzaehl mir etwas ueber Bienen und Honig bitte.");
        expect(r.ok).toBe(true);
        expect(r.frame.heart).toBeUndefined();
      }
      expect(m.seen).toHaveLength(0);
    } finally {
      g.close();
      g2.close();
    }
  });
  test("a dead heart never breaks the request: logged as HEARTLESS, neutral for the engine", async () => {
    const m = llama();
    m.stop();
    const g = grid(m.base, "active");
    try {
      const r = await g.ask("Erzaehl mir etwas ueber Bienen und Honig bitte.");
      expect(r.ok).toBe(true);
      expect(r.answer).toBe("pool answer");
      expect(r.frame.heart.status).toBe("HEARTLESS (connection)");
      expect(rows(g)[0]).toMatchObject({ status: "error", reason: "connection", fed: 0 });
      expect(baseOf(g).G1).toBe(0);
    } finally {
      g.close();
    }
  });
  test("whoami reports the heart", async () => {
    const g = grid(llama().base, "shadow");
    try {
      await g.ask("Erzaehl mir etwas ueber Bienen und Honig bitte.");
      expect(g.whoami().heart).toMatchObject({ mode: "shadow", model: `${H.MODEL_ID}:${H.GGUF_SHA}`, last: { status: "ok" } });
    } finally {
      g.close();
    }
  });
});
