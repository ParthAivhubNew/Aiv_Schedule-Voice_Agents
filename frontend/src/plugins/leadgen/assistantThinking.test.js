import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

describe("While the AI is searching, the list behind shows no wrong results (D-8)", () => {
  it("the assistant says when its search starts, and gives the list back when no new list came", () => {
    const s = read("./AssistantPanel.jsx");
    expect(s).toContain('if (ev.type === "tool" && (ev.name === "search_companies" || ev.name === "size_market") && !searching.current) { searching.current = true; onSearch?.(null, { thinking: true }); }');
    expect(s).toContain("if (searching.current) { searching.current = false; if (!res?.found?.filters) onSearch?.(null, { thinking: false }); }");
    expect(s).toMatch(/const stop = \(\) => \{[^\n]*onSearch\?\.\(null, \{ thinking: false \}\)/);
    expect(s.indexOf("const searching = useRef(false)")).toBeLessThan(s.indexOf("if (!render && !page) return null;"));
  });
  it("the page shows loading rows with no Draft banner until the AI's list arrives", () => {
    const f = read("./find/FindLeadsSearch.jsx");
    expect(f).toContain("if (incoming.meta?.thinking) { openingActive.current = false; lastSummary.current = \"\"; runId.current += 1; setDraft(null); setCompanies([]); setTotal(0);");
    expect(f).toContain("setDraft(null); // D-8: the opening list is not the AI's draft");
    expect(read("./find/ResultsCard.jsx")).toContain('{draft && !area && tab === "companies" && searched && !busy ? (');
  });
});
