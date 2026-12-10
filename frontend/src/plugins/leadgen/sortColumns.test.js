import { describe, expect, it } from "vitest";
import { ageOf, columnOrder, DEFAULT_COLUMNS } from "./FindLeadsParts";
import { sortOptions } from "./fitLogic";

describe("sort and columns (N-6)", () => {
  it("offers the new sorts, distance only with a place", () => {
    const keys = (o) => o.map(([k]) => k);
    expect(keys(sortOptions(false))).toEqual(expect.arrayContaining(["newest", "age", "name", "employees"]));
    expect(keys(sortOptions(false))).not.toContain("distance");
    expect(keys(sortOptions(false, true))).toContain("distance");
  });
  it("keeps a saved column order and puts new columns in", () => {
    expect(columnOrder(null)).toEqual(DEFAULT_COLUMNS);
    const mine = columnOrder(["phone", "email", "gone"]);
    expect(mine.slice(0, 2)).toEqual(["phone", "email"]);
    expect([...mine].sort()).toEqual([...DEFAULT_COLUMNS].sort());
  });
  it("works out an age", () => {
    expect(ageOf("")).toBe("–");
    expect(ageOf(`${new Date().getFullYear() - 5}-03-01`)).toBe("5 yrs");
  });
});
