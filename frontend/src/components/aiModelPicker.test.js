import { describe, expect, it, vi } from "vitest";

vi.mock("../api/apiClient", () => ({ api: {} }));
const { modelGroups, shownModel } = await import("../api/aiModelList");

const list = {
  built_in: "flow", default: "aim_a",
  models: [
    { id: "aim_a", label: "Careful", usable: true, personal: false }, { id: "aim_b", label: "Fast", usable: true, personal: false },
    { id: "aim_off", label: "Broken", usable: false, personal: false }, { id: "aim_me", label: "My key", usable: true, personal: true },
  ],
};

describe("the AI model picker", () => {
  it("puts the built-in model and the company's models together, then the person's own, and marks the default", () => {
    expect(modelGroups(list)).toEqual([
      { title: "Provided by your company", choices: [{ id: "flow", label: "Built-in model" }, { id: "aim_a", label: "Careful (default)" }, { id: "aim_b", label: "Fast" }] },
      { title: "My own models", choices: [{ id: "aim_me", label: "My key" }] },
    ]);
  });

  it("shows only the built-in model, as the default, when nothing was added", () => {
    expect(modelGroups({ built_in: "flow", default: "flow", models: [] })).toEqual([{ title: "Provided by your company", choices: [{ id: "flow", label: "Built-in model (default)" }] }]);
  });

  it("shows the person's pick, and the default when there is no pick or the picked model is gone", () => {
    expect(shownModel(list, "aim_me")).toBe("aim_me");
    expect(shownModel(list, "flow")).toBe("flow");
    expect(shownModel(list, "")).toBe("aim_a");
    expect(shownModel(list, "aim_removed")).toBe("aim_a");
    expect(shownModel(list, "aim_off")).toBe("aim_a");
  });
});
