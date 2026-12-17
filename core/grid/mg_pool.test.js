// Machine God server: the GRID wants something -> the Omnipool delivers the matching API as an organ (patches G2-G4). bun test grid/mg_pool.test.js
import { afterAll, describe, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import * as F from "../fusion/fusion.js";
import * as C from "./core.js";
import * as K from "./capabilities.js";

const POOLKEY = "op-machine_god_grid-0123456789abcdef01234567";
const servers = [];
afterAll(() => servers.forEach((s) => s.stop(true)));
const tmp = () => fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "mg-pool-")));

/** Mock Omnipool on loopback: checks the app key, records the requested model, answers with the route header the real pool sets. */
function pool({ status = 200, reply = "pool answer", route = "nvidia/some-model" } = {}) {
  const seen = [];
  const s = Bun.serve({
    port: 0, hostname: "127.0.0.1",
    async fetch(req) {
      const b = await req.json();
      seen.push({ url: new URL(req.url).pathname, auth: req.headers.get("authorization"), model: b.model, prompt: b.messages[0].content });
      if (status !== 200) return Response.json({ error: { message: `upstream failed, key was ${POOLKEY}` } }, { status });
      return Response.json({ choices: [{ message: { content: reply } }] }, { headers: { "x-omnipool-route": route } });
    },
  });
  servers.push(s);
  return { base: `http://127.0.0.1:${s.port}`, seen };
}

function mk(p, { withKey = true } = {}) {
  const d = tmp();
  const keyFile = path.join(d, "pool.key");
  if (withKey) fs.writeFileSync(keyFile, POOLKEY + "\n", { mode: 0o600 });
  const env = { MG_CONFIG_DIR: d, MG_DATA_DIR: d, HOME: d, PATH: process.env.PATH, MG_POOL_KEY_FILE: keyFile, MG_FUSION_BASE_OMNIPOOL: p.base, ...(process.env.MG_GRID_SCHEMA ? { MG_GRID_SCHEMA: process.env.MG_GRID_SCHEMA } : {}) };
  F.connect(d, "omnipool", {});
  return { d, env };
}

describe("GRID wish -> pool class", () => {
  test("explicit table, nothing hidden", () => {
    expect(F.POOL_CLASS_OF_TASK).toEqual({ code: "code", code_exec: "code", long_context: "long" });
    for (const [tasks, model] of [[[], "omnipool-auto"], [["general"], "omnipool-auto"], [["code"], "omnipool-code"], [["code_exec"], "omnipool-code"],
      [["long_context"], "omnipool-long"], [["long_context", "code"], "omnipool-code"], [["web_search"], "omnipool-auto"], [undefined, "omnipool-auto"]]) {
      expect(F.poolModelFor(tasks)).toBe(model);
    }
  });
  test("omnipool is a known AI with honest capabilities", () => {
    expect(F.PROVIDER_IDS).toContain("omnipool");
    const caps = K.loadCapabilities(null).ais.omnipool;
    expect(caps.capabilities).toEqual({ web_search: false, images: false, code_exec: false, long_context: true, local_private: false, connectors: false });
  });
});

describe("ask() through the pool", () => {
  test("a code wish reaches the code class, the route comes back and is stored", async () => {
    const p = pool({ route: "nvidia/poolside-laguna" });
    const { env } = mk(p);
    const g = C.openGrid({ env });
    try {
      const r = await g.ask("Please fix this bug:\n```js\nfunction f( {\n```");
      expect(r.ok).toBe(true);
      expect(r.ai).toBe("omnipool");
      expect(r.answer).toBe("pool answer");
      expect(p.seen).toHaveLength(1);
      expect(p.seen[0]).toMatchObject({ url: "/v1/chat/completions", auth: `Bearer ${POOLKEY}`, model: "omnipool-code" });
      expect(r.pool).toEqual({ model: "omnipool-code", route: "nvidia/poolside-laguna" });
      const prov = JSON.parse(g.db.query("SELECT provenance FROM turns WHERE role='assistant' ORDER BY ts DESC, rowid DESC LIMIT 1").get().provenance);
      expect(prov.ai).toBe("omnipool");
      expect(prov.pool).toEqual({ model: "omnipool-code", route: "nvidia/poolside-laguna" });
    } finally {
      g.close();
    }
  });
  test("a plain wish and a very long wish", async () => {
    const p = pool();
    const { env } = mk(p);
    const g = C.openGrid({ env });
    try {
      await g.ask("Tell me something about bees.");
      await g.ask("Summarise: " + "lorem ipsum ".repeat(2500));
      expect(p.seen.map((x) => x.model)).toEqual(["omnipool-auto", "omnipool-long"]);
    } finally {
      g.close();
    }
  });
  test("the pool cannot do what it does not have: private -> refused, web search -> recorded as missing", async () => {
    const p = pool();
    const { env } = mk(p);
    const g = C.openGrid({ env });
    try {
      await expect(g.ask("This is confidential, keep it local: summarise my notes")).rejects.toThrow(/private|local/i);
      const route = g.route("What is the latest news today about the weather?");
      expect(route.ranked[0].id).toBe("omnipool");
      expect(route.ranked[0].missing).toContain("web_search");
      expect(p.seen).toHaveLength(0);
    } finally {
      g.close();
    }
  });
  test("pool error: the app key never shows up in the error, the database or the answer", async () => {
    const p = pool({ status: 502 });
    const { env } = mk(p);
    const g = C.openGrid({ env });
    try {
      let msg = "";
      try {
        await g.ask("Tell me about owls.");
      } catch (e) {
        msg = String(e.message);
      }
      expect(msg).toContain("no AI answered");
      expect(msg).not.toContain(POOLKEY);
      const file = g.db.filename;
      for (const f of [file, file + "-wal"]) if (fs.existsSync(f)) expect(fs.readFileSync(f).includes(POOLKEY)).toBe(false);
    } finally {
      g.close();
    }
  });
  test("no key file -> clear refusal, nothing sent", async () => {
    const p = pool();
    const { env } = mk(p, { withKey: false });
    const g = C.openGrid({ env });
    try {
      await expect(g.ask("Hello there, tell me a fact.")).rejects.toThrow(/no app key/);
      expect(p.seen).toHaveLength(0);
    } finally {
      g.close();
    }
  });
});
