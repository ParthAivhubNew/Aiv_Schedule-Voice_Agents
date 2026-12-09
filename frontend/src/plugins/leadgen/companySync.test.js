import { describe, expect, it } from "vitest";
import { mergeChanged } from "../../api/companySync";

describe("a change announced for one company", () => {
  it("gives the revealed values to its row and leaves other rows alone", () => {
    const row = { id: "b1", name: "A", phone: "", closed: { phone: true }, saved: true };
    const out = mergeChanged(row, { ids: ["b1"], company: { phone: "020 7946 0000", closed: {} }, source: "revealMany" });
    expect(out.phone).toBe("020 7946 0000");
    expect(out.closed).toEqual({});
    expect(out.saved).toBe(true);
    expect(out.searched).toBeUndefined();
    expect(mergeChanged({ id: "b2" }, { ids: ["b1"], company: { phone: "x" } })).toEqual({ id: "b2" });
  });
  it("marks a lookup that found nothing as checked, but not a reveal", () => {
    expect(mergeChanged({ id: "b1" }, { ids: ["b1"], source: "findCompanyWebsite" }).searched.checked).toBe(true);
    expect(mergeChanged({ id: "b1" }, { ids: ["b1"], source: "revealContact" }).searched).toBeUndefined();
  });
});
