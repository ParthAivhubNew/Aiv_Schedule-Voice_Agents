import { describe, expect, it } from "vitest";
import { EMPTY_FORM, filtersToForm, formToFilters } from "./find/findLogic";
import { summaryChips } from "./filterSummary";

describe("urban/rural and deprivation filters", () => {
  it("go to the server as area_kind and imd_deciles", () => {
    const out = formToFilters({ ...EMPTY_FORM, areaKind: "rural", imdBands: ["1-2", "9-10"] });
    expect(out.area_kind).toBe("rural");
    expect(out.imd_deciles).toEqual([1, 2, 9, 10]);
  });

  it("are left out when not chosen, or when every band is chosen", () => {
    const all = formToFilters({ ...EMPTY_FORM, imdBands: ["1-2", "3-4", "5-6", "7-8", "9-10"] });
    expect(all.imd_deciles).toBeUndefined();
    expect(formToFilters(EMPTY_FORM).area_kind).toBeUndefined();
  });

  it("come back into the panel from a saved search", () => {
    const form = filtersToForm({ area_kind: "urban", imd_deciles: [3, 4] });
    expect(form.areaKind).toBe("urban");
    expect(form.imdBands).toEqual(["3-4"]);
    expect(form.keep.area_kind).toBeUndefined();
  });

  it("show as location chips that can be removed", () => {
    const chips = summaryChips("location", { ...EMPTY_FORM, areaKind: "urban", imdBands: ["1-2"] });
    expect(chips.map((c) => c.text)).toEqual(["Urban areas", "Deprivation: Most deprived 20%"]);
    expect(chips[0].patch({})).toEqual({ areaKind: "" });
  });
});
