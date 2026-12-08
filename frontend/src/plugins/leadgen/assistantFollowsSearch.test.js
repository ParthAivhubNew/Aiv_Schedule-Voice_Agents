import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

describe("A search asked in the assistant moves the Find Leads list", () => {
  it("hands each new search to the page, not only on Open the full list", () => {
    const s = read("./AssistantPanel.jsx");
    expect(s).toContain("onShowResults, onSearch, onGo");
    expect(s).toContain("if (res.found?.filters && res.found.total) onSearch?.(res.found.filters, { asked: res.found.asked || 0, total: res.found.total });");
  });
  it("is applied by the docked panel only while Find Leads is the tab on screen", () => {
    const s = read("./LeadGenerationPlugin.jsx");
    expect(s.split("onSearch=").length - 1).toBe(1);
    expect(s).toContain('onSearch={(filters, meta) => { if (lastView.current === "find_leads") setIncoming({ id: Date.now(), filters, meta }); }}');
  });
});
