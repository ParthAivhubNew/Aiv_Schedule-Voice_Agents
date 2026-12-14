import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const s = readFileSync(new URL("./AssistantPanel.jsx", import.meta.url), "utf8");

describe("New chat (D-7)", () => {
  it("never opens a browser pop-up", () => {
    expect(s).not.toContain("window.confirm");
  });
  it("keeps its state hook above the panel's early return (a hook below it crashed Leads)", () => {
    expect(s.indexOf("useState(null); // D-7")).toBeLessThan(s.indexOf("if (!render && !page) return null;"));
  });
  it("starts clean and offers the last filters back in the panel", () => {
    expect(s).toContain("filters.current = {}; turn.current = {}");
    expect(s).toContain("setKeepOffer(had); onSearch?.({}, { reset: true });");
    expect(s).toContain(">Start clean</button>");
    expect(s).toContain("onClick={keepFilters}>Keep filters</button>");
    expect(s).toContain("filters.current = f; onSearch?.(f, {});");
  });
});
