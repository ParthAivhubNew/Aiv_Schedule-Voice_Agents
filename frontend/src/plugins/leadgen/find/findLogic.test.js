import { describe, expect, it } from "vitest";
import { filtersToForm, formToFilters, moreLikeThis } from "./findLogic";

describe("moreLikeThis", () => {
  it("takes the main activity, size band and town from a plumber in Reading", () => {
    const f = moreLikeThis({ sic_text: "43220 - Plumbing, heat and air-conditioning installation | 43210 - Electrical installation", size_band: "micro", region: "Reading", postcode: "RG1 2AB" });
    expect(f).toEqual({ sic_codes: ["43220"], size_bands: ["micro"], towns: ["reading"] });
  });

  it("falls back to the postcode district when there is no town, and skips an unknown size", () => {
    const f = moreLikeThis({ industry: "56102 - Unlicensed restaurants and cafes", size_band: "unknown", region: "", postcode: "ox16 5aa" });
    expect(f).toEqual({ sic_codes: ["56102"], postcode_prefixes: ["OX16"] });
  });

  it("gives the search form something to show and send back", () => {
    const f = moreLikeThis({ sic_text: "43220 - Plumbing", size_band: "small", region: "Reading" });
    const form = filtersToForm(f);
    expect(form.sic).toBe("43220");
    expect(form.sizes).toEqual(["small"]);
    expect(form.town).toBe("Reading");
    expect(formToFilters(form)).toMatchObject({ sic_codes: ["43220"], size_bands: ["small"], towns: ["Reading"] });
  });

  it("returns nothing to search on for a company with no details", () => {
    expect(moreLikeThis({})).toEqual({});
  });
});
