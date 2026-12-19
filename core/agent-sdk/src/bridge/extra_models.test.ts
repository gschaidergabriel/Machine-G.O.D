import assert from "node:assert/strict";
import test from "node:test";
import { mapAvailableModels } from "./model_metadata.js";
import type { ModelInfo } from "@anthropic-ai/claude-agent-sdk";

const cli = [{ value: "opus", displayName: "Opus" }] as unknown as ModelInfo[];

test("mapAvailableModels merges extra models, deduplicates, and sets omnipool flags", () => {
  const result = mapAvailableModels(cli, " omnipool-auto, omnipool-code,,opus,omnipool-auto ");
  const ids = result.map((m) => m.id);
  assert.deepEqual(ids, ["opus", "omnipool-auto", "omnipool-code"]);

  const omnipoolAuto = result.find((m) => m.id === "omnipool-auto");
  assert.ok(omnipoolAuto, "omnipool-auto should exist");
  assert.equal(omnipoolAuto.supports_effort, false);
  assert.deepEqual(omnipoolAuto.supported_effort_levels, []);

  const omnipoolCode = result.find((m) => m.id === "omnipool-code");
  assert.ok(omnipoolCode, "omnipool-code should exist");
  assert.equal(omnipoolCode.supports_effort, false);
  assert.deepEqual(omnipoolCode.supported_effort_levels, []);
});

test("mapAvailableModels handles empty and whitespace-only extra strings identically", () => {
  const resultEmpty = mapAvailableModels(cli, "");
  const resultWhitespace = mapAvailableModels(cli, " , ");
  assert.deepEqual(resultEmpty, resultWhitespace);
  assert.equal(mapAvailableModels(undefined, "").length, 0);
});