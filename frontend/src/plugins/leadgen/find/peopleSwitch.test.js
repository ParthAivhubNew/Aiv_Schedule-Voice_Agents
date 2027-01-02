import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const src = readFileSync(new URL("./FindLeadsSearch.jsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");

describe("switching from Companies to People", () => {
  it("looks for people even while the companies are still loading", () => {
    const body = src.slice(src.indexOf("const changeTab ="), src.indexOf("// Total / Net new / Saved"));
    expect(body).toContain("searchPeople(null, form, 0)");
    expect(body).not.toContain("!searched");
  });
  it("never lets a company search answer on the People tab", () => {
    expect(src).toContain('if (tabRef.current === "people" && !shape) { searchPeople(');
  });
  it("shows the loading rows, not an empty card, until the people arrive", () => {
    expect(src).toContain('tab === "people" ? !people.length');
  });
});
