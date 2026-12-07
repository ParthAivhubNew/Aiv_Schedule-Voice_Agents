import { describe, expect, it } from "vitest";
import { quoteLine } from "./agentRuns";

describe("quoteLine", () => {
  it("says the list, the companies, the most it can cost and the room left today", () => {
    const q = { list: "Leeds cafes", companies: 3, credits: 100, balance: 5000, cap: 1000, cap_left: 900 };
    expect(quoteLine(q)).toBe("“Leeds cafes”: 3 companies, up to 100 credits. You have 5000; 900 of today's 1000 for automated steps is left.");
  });

  it("uses the singular for one company and says nothing without a quote", () => {
    expect(quoteLine({ companies: 1, credits: 2, balance: 9, cap: 10, cap_left: 10 })).toContain("1 company, up to 2 credits");
    expect(quoteLine(null)).toBe("");
  });
});
