// Machine God GRID: the engine twin in the EntityOS VM (stepvm.js). bun test grid/stepvm.test.js
// 1) the golden steps (made from the real Engine.step, checked bit for bit inside the VM guest by mg-vm test) still match THIS engine.js: drift guard
// 2) verify(): equal / different / rejected / unreachable / off / bad input / kill switch, with a fake VM that is the JS engine itself
// 3) the twin inside ask(): frame.twin, counters, and the stored engine state is the JS result in every case
import { afterAll, describe, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import * as F from "../fusion/fusion.js";
import * as C from "./core.js";
import { Engine } from "./engine.js";
import * as U from "./udb.js";
import * as V from "./stepvm.js";

const golden = JSON.parse(fs.readFileSync(path.join(import.meta.dir, "step_golden.json"), "utf8"));
const servers = [];
afterAll(() => servers.forEach((s) => s.stop(true)));
const tmp = () => fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "mg-step-")));
const plain = (o) => JSON.parse(JSON.stringify(o));

/** a fake guest: the JS engine behind the bridge's HTTP shape. tweak(res) may damage the answer, fail(n) may break the n-th call. */
function fakeVm({ tweak = null, status = 200, error = null, throws = false } = {}) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    if (throws) throw Object.assign(new Error("connect refused"), { name: "TypeError" });
    if (status !== 200) return new Response(JSON.stringify({ ok: false, error: error || "guest" }), { status });
    const { state, signals } = calls.at(-1).body;
    const e = Engine.fromJSON(state);
    const out = e.step(signals === null ? null : { ...Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`G${i + 1}`, 0])), ...signals });
    const res = { ok: true, state: plain(e.toJSON()), out: plain(out), kern: "test" };
    if (tweak) tweak(res);
    return new Response(JSON.stringify(res), { status: 200 });
  };
  fn.calls = calls;
  return fn;
}
function mkdb(mode = "on", extraEnv = {}) {
  const d = tmp();
  const env = { MG_DATA_DIR: d, MG_CONFIG_DIR: d, HOME: d, PATH: process.env.PATH, ...extraEnv, ...(process.env.MG_GRID_SCHEMA ? { MG_GRID_SCHEMA: process.env.MG_GRID_SCHEMA } : {}) };
  const db = U.openDb({ env, create: true });
  if (mode) U.confSet(db, V.KEY_MODE, mode);
  return { db, env };
}
const step1 = () => {
  const e = new Engine();
  e.step({ G7: 1, G9: 0.5 });
  const before = plain(e.toJSON());
  const sig = { G1: 0, G2: 0, G3: 0, G4: 0, G5: 0, G6: 1, G7: 1, G8: 0.2, G9: 0.9, G10: 0.01 };
  const out = plain(e.step(sig));
  return { before, sig, after: plain(e.toJSON()), out };
};

describe("drift guard: golden steps vs this engine.js", () => {
  test(`${golden.length} golden steps from the real Engine.step reproduce exactly`, () => {
    let bad = 0;
    for (const g of golden) {
      const e = Engine.fromJSON(g.state);
      const o = e.step(g.signals);
      if (!V.same(plain(e.toJSON()), g.after) || !V.same(plain(o), g.out)) bad++;
    }
    expect(bad).toBe(0);
    expect(golden.some((g) => g.signals === null)).toBe(true);
    expect(golden.some((g) => g.state.init === false)).toBe(true);
    expect(golden.some((g) => g.out.winner)).toBe(true);
  });
});

describe("same()", () => {
  test("numbers by ===, -0 equals 0, shapes must match", () => {
    expect(V.same({ a: [1, 2, { b: 0 }] }, { a: [1, 2, { b: -0 }] })).toBe(true);
    expect(V.same({ a: 1 }, { a: 1, b: 2 })).toBe(false);
    expect(V.same({ a: 1 }, { a: 1 + 1e-15 })).toBe(false);
    expect(V.same([1], { 0: 1 })).toBe(false);
    expect(V.same(null, 0)).toBe(false);
    expect(V.same("x", "x")).toBe(true);
  });
});

describe("verify()", () => {
  test("off: no call, reason off, nothing counted", async () => {
    const { db, env } = mkdb(null);
    const s = step1();
    const f = fakeVm();
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ via: "js", reason: "off" });
    expect(f.calls).toHaveLength(0);
    expect(V.stats(db).ok).toBe(0);
    db.close();
  });
  test("on + equal answer: via vm, counted, request is only {state, signals} to loopback /step", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const f = fakeVm();
    const r = await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f });
    expect(r).toMatchObject({ via: "vm", reason: "" });
    expect(V.stats(db)).toMatchObject({ ok: 1, diff: 0, last: "ok" });
    expect(f.calls[0].url).toBe("http://127.0.0.1:8481/step");
    expect(Object.keys(f.calls[0].body).sort()).toEqual(["signals", "state"]);
    db.close();
  });
  test("a one-ulp difference is a DIFF: the JS result stands; 3 in a row switch the twin off with a defect note", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const f = fakeVm({ tweak: (r) => { r.state.base.G9 += 1e-16 * 4; r.state.base.G9 = r.state.base.G9 === s.after.base.G9 ? r.state.base.G9 + 2e-16 : r.state.base.G9; } });
    for (let i = 1; i <= 3; i++) {
      expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ via: "js", reason: "diff" });
      expect(V.stats(db).diffs_in_row).toBe(i);
    }
    expect(V.mode(db, env)).toBe("off");
    expect(U.confGet(db, V.KEY_DEFECT, "")).toContain("disagreed 3x");
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ reason: "off" });
    db.close();
  });
  test("an equal answer in between resets the diff streak", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const bad = fakeVm({ tweak: (r) => { r.out.thresh += 1; } });
    const good = fakeVm();
    await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: bad });
    await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: bad });
    expect(V.stats(db).diffs_in_row).toBe(2);
    await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: good });
    expect(V.stats(db)).toMatchObject({ diffs_in_row: 0, diff: 2, ok: 1 });
    expect(V.mode(db, env)).toBe("on");
    db.close();
  });
  test("the guest refuses (422 invalid): rejected, no breaker", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const f = fakeVm({ status: 422, error: "invalid" });
    for (let i = 0; i < 5; i++) expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ via: "js", reason: "rejected" });
    expect(f.calls).toHaveLength(5);
    expect(V.stats(db)).toMatchObject({ rejected: 5, err: 0, pause_until: 0 });
    db.close();
  });
  test("unreachable x3 -> pause 5 min, no calls while paused, calls again after", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const f = fakeVm({ throws: true });
    const t = 1_000_000;
    for (let i = 0; i < 3; i++) expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f, now: t })).toMatchObject({ via: "js", reason: "unreachable" });
    expect(f.calls).toHaveLength(3);
    expect(V.stats(db).pause_until).toBe(t + V.PAUSE_S);
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f, now: t + 10 })).toMatchObject({ reason: "paused" });
    expect(f.calls).toHaveLength(3);
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: fakeVm(), now: t + V.PAUSE_S + 1 })).toMatchObject({ via: "vm" });
    db.close();
  });
  test("HTTP 502 / 503 from the bridge count as failures, not as diffs", async () => {
    const { db, env } = mkdb();
    const s = step1();
    await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: fakeVm({ status: 502, error: "transport" }) });
    await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: fakeVm({ status: 503, error: "pause" }) });
    expect(V.stats(db)).toMatchObject({ err: 2, diff: 0, fails_in_row: 2 });
    db.close();
  });
  test("input the guest could not read the same way (NaN/Infinity/strings, corrupt state) is never sent", async () => {
    const { db, env } = mkdb();
    const s = step1();
    const f = fakeVm();
    for (const sig of [{ ...s.sig, G3: NaN }, { ...s.sig, G3: Infinity }, { ...s.sig, G3: "0.5" }]) expect(await V.verify(db, env, s.before, sig, s.after, s.out, { fetchFn: f })).toMatchObject({ via: "js", reason: "input" });
    const bad = plain(s.before);
    bad.sigma.G2 = null;
    expect(await V.verify(db, env, bad, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ reason: "input" });
    expect(f.calls).toHaveLength(0);
    expect(V.stats(db).skipped).toBe(4);
    db.close();
  });
  test("a null tick (autonomous decay) is verified like a step", async () => {
    const { db, env } = mkdb();
    const e = new Engine();
    e.step({ G7: 1 });
    e.step({ G7: 1, G9: 1 });
    const before = plain(e.toJSON());
    const out = plain(e.step(null));
    expect(await V.verify(db, env, before, null, plain(e.toJSON()), out, { fetchFn: fakeVm() })).toMatchObject({ via: "vm" });
    db.close();
  });
  test("loopback only: a foreign base is refused before any request", async () => {
    const { db, env } = mkdb("on", { MG_STEP_BASE: "http://203.0.113.5:8481" });
    const s = step1();
    const f = fakeVm();
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: f })).toMatchObject({ via: "js", reason: "unreachable" });
    expect(f.calls).toHaveLength(0);
    db.close();
  });
  test("kill switch: env MG_STEP_OFF=1 and star_config mg.step.kill=1 beat mode on", async () => {
    const a = mkdb("on", { MG_STEP_OFF: "1" });
    expect(V.mode(a.db, a.env)).toBe("off");
    a.db.close();
    const b = mkdb("on");
    U.confSet(b.db, V.KEY_KILL, "1");
    expect(V.mode(b.db, b.env)).toBe("off");
    b.db.close();
  });
  test("never throws, even when the stats row is garbage or the DB is closed", async () => {
    const { db, env } = mkdb();
    U.metaSet(db, V.KEY_STATS, "{{not json");
    const s = step1();
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: fakeVm() })).toMatchObject({ via: "vm" });
    db.close();
    expect(await V.verify(db, env, s.before, s.sig, s.after, s.out, { fetchFn: fakeVm() })).toMatchObject({ via: "js" });
  });
});

describe("selfcheck()", () => {
  test("8 fixed steps through a faithful fake VM are all equal; a damaged one is not", async () => {
    expect(await V.selfcheck({}, { fetchFn: fakeVm() })).toMatchObject({ steps: 8, equal: 8 });
    const r = await V.selfcheck({}, { fetchFn: fakeVm({ tweak: (x) => { x.out.max_score += 1; } }) });
    expect(r.equal).toBeLessThan(8);
    expect((await V.selfcheck({}, { fetchFn: fakeVm({ throws: true }) })).equal).toBe(0);
  });
});

// ---------- the twin inside ask() ----------
const POOLKEY = "op-machine_god_grid-0123456789abcdef01234567";
function pool() {
  const s = Bun.serve({ port: 0, hostname: "127.0.0.1", async fetch() { return Response.json({ choices: [{ message: { content: "pool answer" } }] }, { headers: { "x-omnipool-route": "nvidia/m" } }); } });
  servers.push(s);
  return `http://127.0.0.1:${s.port}`;
}
function grid(mode, stepFetch) {
  const d = tmp();
  const keyFile = path.join(d, "pool.key");
  fs.writeFileSync(keyFile, POOLKEY + "\n", { mode: 0o600 });
  const env = { MG_CONFIG_DIR: d, MG_DATA_DIR: d, HOME: d, PATH: process.env.PATH, MG_POOL_KEY_FILE: keyFile, MG_FUSION_BASE_OMNIPOOL: pool(), ...(process.env.MG_GRID_SCHEMA ? { MG_GRID_SCHEMA: process.env.MG_GRID_SCHEMA } : {}) };
  F.connect(d, "omnipool", {});
  const g = C.openGrid({ env, ...(stepFetch ? { stepFetch } : {}) });
  if (mode) U.confSet(g.db, V.KEY_MODE, mode);
  return g;
}
const engineState = (g) => U.safeJson(U.metaGet(g.db, "mg_engine"), null);
const frameOf = (g, r) => U.safeJson(g.db.query("SELECT provenance FROM turns WHERE turn_id=?").get(r.turns.request).provenance, {}).frame;

describe("the twin inside ask()", () => {
  test("on + faithful VM: frame.twin = vm for every request, counters match, the VM was asked once per request with the state of THAT moment", async () => {
    const f = fakeVm();
    const g = grid("on", f);
    try {
      const r1 = await g.ask("Erzaehl mir etwas ueber Bienen.");
      const r2 = await g.ask("Und jetzt etwas ueber Wespen und ihre Nester.");
      expect(frameOf(g, r1).twin).toBe("vm");
      expect(frameOf(g, r2).twin).toBe("vm");
      expect(f.calls).toHaveLength(2);
      expect(f.calls[0].body.state.init).toBe(false);
      expect(f.calls[1].body.state.init).toBe(true);
      expect(f.calls[1].body.state.steps).toBe(1);
      expect(V.stats(g.db)).toMatchObject({ ok: 2, diff: 0 });
      expect(V.status(g.db, g.env).mode).toBe("on");
    } finally {
      g.close();
    }
  });
  test("a lying VM never changes the stored engine state: it equals the run without any twin", async () => {
    const liar = fakeVm({ tweak: (r) => { r.state.cells.G6 += 0.5; } });
    const a = grid("on", liar);
    const b = grid(null, null);
    try {
      for (const q of ["Erzaehl mir etwas ueber Bienen.", "Und jetzt etwas ueber Wespen und ihre Nester.", "git commit und traceback in python"]) {
        const ra = await a.ask(q);
        await b.ask(q);
        expect(frameOf(a, ra).twin).toBe("js");
      }
      expect(engineState(a)).toEqual(engineState(b));
      expect(V.stats(a.db).diff).toBe(3);
      expect(V.mode(a.db, a.env)).toBe("off"); // 3 in a row
    } finally {
      a.close();
      b.close();
    }
  });
  test("off (default): frame has no twin key, no call is made", async () => {
    const f = fakeVm();
    const g = grid(null, f);
    try {
      const r = await g.ask("Erzaehl mir etwas ueber Bienen.");
      expect("twin" in frameOf(g, r)).toBe(false);
      expect(f.calls).toHaveLength(0);
    } finally {
      g.close();
    }
  });
  test("unreachable VM: the request still succeeds, frame.twin = js", async () => {
    const g = grid("on", fakeVm({ throws: true }));
    try {
      const r = await g.ask("Erzaehl mir etwas ueber Bienen.");
      expect(r.ok).toBe(true);
      expect(frameOf(g, r).twin).toBe("js");
      expect(V.stats(g.db).err).toBe(1);
    } finally {
      g.close();
    }
  });
});
