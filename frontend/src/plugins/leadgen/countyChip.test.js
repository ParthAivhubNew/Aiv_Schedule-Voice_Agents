import { describe, expect, it } from "vitest";
import { countyOf, summaryChips } from "./filterSummary";
import { EMPTY_FORM } from "./find/findLogic";

describe("a county is one chip", () => {
  it("shows Oxfordshire as one chip that clears its postcode areas", () => {
    const form = { ...EMPTY_FORM, postcode: "OX" };
    const chips = summaryChips("location", form);
    expect(chips.map((c) => c.text)).toEqual(["Oxfordshire (by postcode area)"]);
    expect(chips[0].patch(form)).toEqual({ postcode: "" });
  });
  it("names a county of several areas, and leaves other postcodes as typed", () => {
    expect(countyOf("HP, MK")).toBe("Buckinghamshire (by postcode area)");
    expect(summaryChips("location", { ...EMPTY_FORM, postcode: "EC1, M1" }).map((c) => c.text)).toEqual(["EC1", "M1"]);
    expect(countyOf("LE")).toBe(""); // Leicestershire and Rutland share it: no guess
  });
});
