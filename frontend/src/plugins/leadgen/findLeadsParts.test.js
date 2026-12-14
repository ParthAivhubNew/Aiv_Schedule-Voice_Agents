import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { HowComplete, plainSector, PROFILE, profileOf, Reach } from "./FindLeadsParts";

describe("how a result is described in the table", () => {
  it("drops the SIC code in front of a sector", () => {
    expect(plainSector("47110 - Retail sale in non-specialised stores")).toBe("Retail sale in non-specialised stores");
    expect(plainSector("Retail")).toBe("Retail");
    expect(plainSector("")).toBe("");
  });

  it("names the three groups of results and what each one holds", () => {
    expect(Object.keys(PROFILE)).toEqual(["full", "partial", "basic"]);
    expect(PROFILE.basic.note).toMatch(/0 or 1 of these on file/i);
  });
});

describe("a contact our registry holds but this organisation has not opened", () => {
  it("shows Held, not a button", () => {
    const html = renderToStaticMarkup(React.createElement(Reach, { value: "", kind: "phone", closed: true, onOpen: () => {} }));
    expect(html).toContain("Held");
    expect(html).not.toContain("<button");
    expect(html).not.toMatch(/free/i);
  });
});

describe("nameAsKeywordTown", () => {
  it("reads a trade and a town typed as a company name", async () => {
    const { nameAsKeywordTown } = await import("./companyLogic");
    expect(nameAsKeywordTown("accountants reading")).toEqual({ keyword: "accountants", sole: false, town: "Reading", postcode: "" });
    expect(nameAsKeywordTown("Plumbers in high wycombe")).toEqual({ keyword: "plumbers", sole: false, town: "High Wycombe", postcode: "" });
    expect(nameAsKeywordTown("Tesco")).toBe(null);
  });
  it("reads sole traders as the kind of business and districts as postcodes (D-1)", async () => {
    const { nameAsKeywordTown, keywordTownForm, keywordTownLabel } = await import("./companyLogic");
    const town = nameAsKeywordTown("sole traders in Brighton");
    expect(town).toEqual({ keyword: "", sole: true, town: "Brighton", postcode: "" });
    expect(keywordTownLabel(town)).toBe("sole traders in Brighton");
    expect(keywordTownForm({ name: "sole traders in Brighton" }, town)).toMatchObject({ name: "", sector: "", town: "Brighton", legalForm: "sole" });
    const codes = nameAsKeywordTown("sole traders in BN1, BN2 and BN3");
    expect(codes).toMatchObject({ sole: true, town: "", postcode: "BN1, BN2, BN3" });
    expect(keywordTownLabel(codes)).toBe("sole traders in BN1, BN2, BN3");
    expect(nameAsKeywordTown("sole traders in postcode BN1")).toMatchObject({ sole: true, postcode: "BN1" });
  });
});

describe("How complete (tester 1.2)", () => {
  const insight = { profile: "basic", complete: { website: false, phone: false, email: false, description: false, directors: true, research: false } };
  it("works the tier out from the six parts the server sent, so badge and list agree", () => {
    expect(profileOf(insight)).toBe("basic");
    expect(profileOf({ complete: { website: true, phone: true, email: false, description: false, directors: true, research: false } })).toBe("partial");
    expect(profileOf({ complete: { website: true, phone: true, email: true, description: false, directors: true, research: false } })).toBe("full");
    expect(profileOf({ profile: "partial" })).toBe("partial"); // no parts sent: the stored tier
  });
  it("says what is on file, what the tiers mean, and that Google's details don't count", () => {
    const html = renderToStaticMarkup(React.createElement(HowComplete, { co: insight }));
    expect(html).toContain("1 of the 6 things we look for is on file.");
    expect(html).toContain('aria-label="Directors: on file"');
    expect(html).toContain('aria-label="Phone: missing"');
    expect(html).toContain("Full means 4 or more of these are on file, Partial 2 or 3, Basic 0 or 1.");
    expect(html).toContain("Details shown live from Google aren&#x27;t kept");
    expect(PROFILE.basic.note).toContain("0 or 1");
  });
});

describe("a phone or email Enrich found several of and couldn't decide on", () => {
  it("says how many wait to be chosen from instead of showing the first or a bare dash", () => {
    const html = renderToStaticMarkup(React.createElement(Reach, { value: "", kind: "phone", picks: 5, onChoose: () => {}, quiet: true, first: true, onGet: () => {} }));
    expect(html).toMatch(/5 found · choose/);
    expect(html).not.toMatch(/0191/);
  });

  it("shows the saved value once there is one", () => {
    const html = renderToStaticMarkup(React.createElement(Reach, { value: "01782 642470", kind: "phone", picks: 0, onChoose: () => {} }));
    expect(html).toMatch(/01782 642470/);
    expect(html).not.toMatch(/found · choose/);
  });
});
