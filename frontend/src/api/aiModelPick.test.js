import { beforeEach, describe, expect, it } from "vitest";
import { aiModelHeader, getAiModelPick, onAiModelPick, setAiModelPick } from "./aiModelPick";

const kept = new Map();
globalThis.localStorage = { getItem: (k) => (kept.has(k) ? kept.get(k) : null), setItem: (k, v) => kept.set(k, String(v)), removeItem: (k) => kept.delete(k), clear: () => kept.clear() };

describe("the AI model a person picked", () => {
  beforeEach(() => localStorage.clear());

  it("sends nothing until a model is picked, then names it on every request", () => {
    expect(aiModelHeader()).toEqual({});
    setAiModelPick("aim_abc123");
    expect(aiModelHeader()).toEqual({ "X-AI-Model": "aim_abc123" });
    setAiModelPick("");
    expect(aiModelHeader()).toEqual({});
  });

  it("ignores a stored value that is not a model id", () => {
    localStorage.setItem("ai_model_pick", "bad value\nwith a line break");
    expect(getAiModelPick()).toBe("");
  });

  it("tells every open picker when the pick changes", () => {
    const seen = [];
    const off = onAiModelPick((id) => seen.push(id));
    setAiModelPick("flow");
    off();
    setAiModelPick("aim_x");
    expect(seen).toEqual(["flow"]);
  });
});
