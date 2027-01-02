import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const list = {
  built_in: "flow", default: "aim_a", can_edit: false, max: 20, max_personal: 10, providers: [{ id: "custom", label: "Another provider" }],
  models: [
    { id: "aim_a", label: "Careful", provider_label: "Provider A", model: "model-a", usable: true, personal: false, is_default: true },
    { id: "aim_me", label: "My key", provider_label: "Provider B", model: "model-b", usable: true, personal: true, is_default: false },
  ],
};
vi.mock("../api/apiClient", () => ({ api: { getAiModels: async () => list } }));
const { loadAiModels } = await import("../api/aiModelList");
const { OwnAiModels } = await import("./AiModels");
const { AiModelPicker } = await import("./AiModelPicker");
await loadAiModels(true);

describe("the AI model screens", () => {
  it("the picker lists the company's models and the person's own in one list, and ends with the way to their own models", () => {
    const html = renderToStaticMarkup(<AiModelPicker />);
    expect(html).toContain('<optgroup label="Provided by your company"><option value="flow">Built-in model</option><option value="aim_a" selected="">Careful (default)</option></optgroup>');
    expect(html).toContain('<optgroup label="My own models"><option value="aim_me">My key</option></optgroup>');
    expect(html).toContain("Add or manage my own models…");
  });

  it("a person's own screen shows only their models and lets anyone add one", () => {
    const html = renderToStaticMarkup(<OwnAiModels personal />);
    expect(html).toContain("My key");
    expect(html).not.toContain("Careful");
    expect(html).toContain("Use this model");
    expect(html).toContain("Add my own model");
  });

  it("the company screen shows the built-in and company models, and only an administrator can change them", () => {
    const html = renderToStaticMarkup(<OwnAiModels />);
    expect(html).toContain("Built-in model");
    expect(html).toContain("Careful");
    expect(html).not.toContain("My key");
    expect(html).toContain("Only an administrator can add or change");
    expect(html).not.toContain("Make default");
  });
});
