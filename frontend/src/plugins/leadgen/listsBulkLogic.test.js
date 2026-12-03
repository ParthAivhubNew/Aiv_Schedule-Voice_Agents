import { describe, expect, it } from "vitest";
import { bulkSummary, listsWord, mergedName, splitLocked } from "./listsBulkLogic";

const row = (id, ids, emails = []) => ({ id, name: id, ids, withEmail: emails.map((i) => ({ id: i })) });

describe("bulkSummary", () => {
  it("counts a company in two lists once", () => {
    const s = bulkSummary([row("a", ["1", "2", "3"], ["1"]), row("b", ["3", "4"], ["1", "4"])]);
    expect(s).toMatchObject({ lists: 2, companies: 4, withEmail: 2 });
    expect(s.ids.sort()).toEqual(["1", "2", "3", "4"]);
  });
  it("is empty for no lists", () => {
    expect(bulkSummary([])).toMatchObject({ lists: 0, companies: 0, withEmail: 0 });
  });
});

describe("splitLocked", () => {
  it("separates lists holding a company being checked", () => {
    const { free, held } = splitLocked([row("a", ["1"]), row("b", ["2", "9"])], new Set(["9"]));
    expect(free.map((r) => r.id)).toEqual(["a"]);
    expect(held.map((r) => r.id)).toEqual(["b"]);
  });
});

describe("mergedName", () => {
  it("joins short names", () => {
    expect(mergedName(["Leeds dentists", "Brighton cafes"])).toBe("Leeds dentists + Brighton cafes");
  });
  it("shortens a long run and keeps it under the limit", () => {
    const out = mergedName(Array.from({ length: 12 }, (_, i) => `Region number ${i}`));
    expect(out.length).toBeLessThanOrEqual(80);
    expect(out).toMatch(/\+ \d+ more$/);
  });
  it("has a fallback", () => {
    expect(mergedName([])).toBe("Merged list");
  });
});

describe("listsWord", () => {
  it("pluralises", () => {
    expect(listsWord(1)).toBe("1 list");
    expect(listsWord(3)).toBe("3 lists");
  });
});
