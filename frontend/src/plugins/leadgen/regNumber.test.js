import { describe, expect, it } from "vitest";
import { regNumberLabel } from "./regNumber";

describe("regNumberLabel", () => {
  it("says which register a number belongs to", () => {
    expect(regNumberLabel("01234567")).toBe("No. 01234567");
    expect(regNumberLabel("ICO-ZB663855")).toBe("ICO reg. ZB663855");
    expect(regNumberLabel("NHS-G81001")).toBe("NHS code G81001");
    expect(regNumberLabel("CC-1234567")).toBe("Charity no. 1234567");
    expect(regNumberLabel("")).toBe("");
    expect(regNumberLabel(null)).toBe("");
  });
});
