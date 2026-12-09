import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { FilterPanel } from "./find/FilterPanel";
import { EMPTY_FORM } from "./find/findLogic";
import { COUNTY_NAMES, countyNamed, countyPostcode, currentCounty } from "./filterSummary";

const panel = (form) => renderToStaticMarkup(
  <FilterPanel open tab="companies" form={form} groups={{ location: true }} words="" activeIn={() => 0} chipsFor={() => []} field={{}} label={{}} check={() => null}
    setField={() => {}} setForm={() => {}} setGroup={() => {}} clearGroup={() => {}} setExcluded={() => {}} setSicLabels={() => {}} setWords={() => {}} sicLabels={{}} />);

describe("County / region", () => {
  it("looks a county up by name, in any case, and gives its postcode areas", () => {
    expect(countyNamed("Oxfordshire")).toBe("oxfordshire");
    expect(countyPostcode("oxfordshire")).toBe("OX");
    expect(countyPostcode("Buckinghamshire")).toBe("HP, MK");
    expect(countyNamed("Oxford")).toBe("");
    expect(currentCounty("OX")).toBe("Oxfordshire");
    expect(COUNTY_NAMES).toContain("East Sussex");
  });
  it("shows the field with the county names to pick from", () => {
    const html = panel({ ...EMPTY_FORM });
    expect(html).toContain("County / region");
    expect(html).toContain('<option value="Oxfordshire"');
  });
  it("fills the field from the postcode areas of a county", () => {
    expect(panel({ ...EMPTY_FORM, postcode: "OX" })).toContain('value="Oxfordshire"');
  });
  it("warns when a county is typed into Town, and offers the county", () => {
    const html = panel({ ...EMPTY_FORM, town: "Oxfordshire" });
    expect(html).toContain("This looks like a county");
    expect(html).toContain("Did you mean Oxfordshire (county)?");
    expect(html).toContain("Use the county");
    expect(panel({ ...EMPTY_FORM, town: "Oxford" })).not.toContain("looks like a county");
  });
});
