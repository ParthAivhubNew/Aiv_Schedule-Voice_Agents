import { describe, expect, it } from "vitest";
import { contactSourceLabel, filtersToForm, formToFilters, moreLikeThis } from "./findLogic";
import { sameCompany } from "./useContactActions";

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

describe("where a company's phone, email or website came from, in words", () => {
  it("names each source plainly, with the register when one is recorded", () => {
    expect(contactSourceLabel("web")).toBe("Web search");
    expect(contactSourceLabel("scrape")).toBe("Directory data");
    expect(contactSourceLabel("import")).toBe("Your file");
    expect(contactSourceLabel("register:cqc")).toBe("Official register (CQC)");
    expect(contactSourceLabel("")).toBe("");
    expect(contactSourceLabel("something_new")).toBe("");
  });
});

describe("which saved company a row on screen is", () => {
  const row = { id: "biz_reg", name: "SHIMMIN PLUMBING LIMITED", website: "https://shimminplumbing.co.uk" };
  it("is the one tied to the row's record, never another record's company with the same name or website", () => {
    expect(sameCompany({ business_record_id: "biz_reg", name: "x" }, row)).toBe(true);
    expect(sameCompany({ business_record_id: "biz_web_copy", name: "SHIMMIN PLUMBING LIMITED", domain: "shimminplumbing.co.uk" }, row)).toBe(false);
  });
  it("matches a saved company tied to no record by its website, then its name", () => {
    expect(sameCompany({ business_record_id: null, name: "Other", domain: "shimminplumbing.co.uk" }, row)).toBe(true);
    expect(sameCompany({ business_record_id: null, name: "shimmin plumbing limited", domain: "" }, row)).toBe(true);
    expect(sameCompany({ business_record_id: null, name: "Someone Else", domain: "" }, row)).toBe(false);
  });
});
