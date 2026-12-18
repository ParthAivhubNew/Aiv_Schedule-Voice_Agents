import { describe, expect, it } from "vitest";
import { openingLine } from "./ResearchFindings";

describe("the AI caller's first line from research", () => {
  it("reads like the server's rule", () => {
    expect(openingLine("Acme Ltd", "Runs payroll for local firms. Founded 1999.")).toBe("I read that Acme Ltd runs payroll for local firms.");
    expect(openingLine("Acme Ltd", "Acme Ltd runs payroll. More.")).toBe("Acme Ltd runs payroll.");
    expect(openingLine("Acme Ltd", "")).toBe("");
  });
});
