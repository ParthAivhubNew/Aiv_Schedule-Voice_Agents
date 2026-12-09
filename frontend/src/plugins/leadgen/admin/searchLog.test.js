import { describe, expect, it } from "vitest";
import { filterWords, resultWords } from "./searchLogLogic";

describe("search log wording", () => {
  it("says how many were found, or that nothing ran", () => {
    expect(resultWords({ total: 12851 })).toBe("12,851 found");
    expect(resultWords({ refused: true })).toMatch(/Not run/);
  });
  it("lists the filters that were used", () => {
    expect(filterWords({ filters: { sic_codes: ["43220"], postcode_prefixes: ["OX"], status: "Active" } })).toBe("SIC: 43220 · Postcode: OX · Status: Active");
  });
});
