import { describe, expect, it } from "vitest";
import { openingLine } from "./ResearchFindings";

describe("the AI caller's first line from research", () => {
  it("reads like the server's rule", () => {
    expect(openingLine("Acme Ltd", "Runs payroll for local firms. Founded 1999.")).toBe("I read that Acme Ltd runs payroll for local firms.");
    expect(openingLine("Acme Ltd", "Acme Ltd runs payroll. More.")).toBe("Acme Ltd runs payroll.");
    expect(openingLine("Acme Ltd", "")).toBe("");
  });
});

import { priceLine, siteWords } from "./ResearchFindings";

describe("research price and website words", () => {
  it("states each price from the price list", () => {
    const line = priceLine({ lead_summary: { credits: 2 }, lead_lookup: { credits: 5 }, google_deep_search: { credits: 5 } });
    expect(line).toContain("Free when it finds nothing");
    expect(line).toContain("2 credits for a summary only");
    expect(line).toContain("5 credits when it fills a missing detail");
  });
  it("reads website signals like the server", () => {
    expect(siteWords({ software: ["Xero"], hiring: true, mtd: false })).toEqual(["Uses Xero", "Hiring"]);
  });
});
