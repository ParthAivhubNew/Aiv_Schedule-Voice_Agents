import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");

// 2026-12-02: a drawn area waited for its count before showing anything, and a wide one was refused outright. Now the first companies
// are read straight away, the count arrives beside them, and a very full area says how many it holds and how to narrow it.
describe("a drawn map area", () => {
  it("starts reading the first companies before the count comes back", () => {
    const hook = read("./useMapArea.js");
    const reading = hook.indexOf("showFromArea(shape, AREA_FIRST, null, f, drop);");
    const counting = hook.indexOf("await api.areaCount(");
    expect(reading).toBeGreaterThan(0);
    expect(reading).toBeLessThan(counting);
    expect(hook).toContain("if (r.candidates && !r.widened) {"); // the right companies are already coming in: the count only adds "of up to N"
    expect(hook).toContain("if (err.status === 422) {"); // a shape that can't be searched stops the reading; a slow count doesn't
  });

  it("says when an area holds more companies than can be counted, and how to narrow it", () => {
    const card = read("./ResultsCard.jsx");
    expect(card).toContain("This area holds more than {(areaStep.candidates || 0).toLocaleString()} companies. Add a filter, such as an industry, or draw a smaller area to narrow it.");
    expect(card).toContain("companies so far, while the area is counted.");
  });
});
