import { describe, expect, it } from "vitest";
import { NO_MAP_FILTER, legendFor, mapFilterOn, mapFilterWords, mapFiltered, mapKeeps, pinHtml, pinKind } from "./mapPins";

describe("map pins", () => {
  it("picks the icon from the company's own words", () => {
    expect(pinKind({ name: "Bright Smile Dental Practice" }).kind).toBe("health");
    expect(pinKind({ name: "ERP ACCOUNTANCY LTD" }).kind).toBe("accounting");
    expect(pinKind({ name: "Acme Ltd", industry: "Coffee shop" }).kind).toBe("food");
    expect(pinKind({ name: "Acme Ltd", sic_text: "Plumbing, heat and air-conditioning installation" }).kind).toBe("construction");
  });

  it("falls back to what the user searched for, then to a plain business pin", () => {
    expect(pinKind({ name: "Acme Ltd" }, "dentist").kind).toBe("health");
    expect(pinKind({ name: "Acme Ltd" }).kind).toBe("other");
    expect(pinKind({ name: "Acme Ltd" }, "").icon).toBe("🏢");
  });

  it("does not read a kind into a word that only contains one", () => {
    expect(pinKind({ name: "Mitchell Holdings" }).kind).toBe("other"); // "it" and "mot" are not words here
    expect(pinKind({ name: "Barnard Bartlett" }).kind).toBe("other");
  });

  it("marks favourites and saved companies", () => {
    const kind = pinKind({ name: "X Cafe" });
    expect(pinHtml(kind, { favourite: true })).toContain("★");
    expect(pinHtml(kind, { saved: true })).toContain("✓");
    expect(pinHtml(kind)).not.toContain("★");
  });

  it("counts the kinds on the map, most common first", () => {
    const legend = legendFor([{ name: "A Cafe" }, { name: "B Cafe" }, { name: "C Accountants" }]);
    expect(legend.map((l) => [l.kind, l.count])).toEqual([["food", 2], ["accounting", 1]]);
  });

  describe("the map's filter, which the table follows", () => {
    const rows = [
      { id: 1, name: "Bright Smile Dental", phone: "01273 000000" },
      { id: 2, name: "Acme Ltd", website: "acme.co.uk" },
      { id: 3, name: "Seaside Care Home", phone: "01273 111111", website: "care.co.uk" },
      { id: 4, name: "Plain Ltd" },
    ];
    const ids = (list) => list.map((c) => c.id);

    it("keeps every company while nothing is switched off", () => {
      expect(mapFilterOn(NO_MAP_FILTER)).toBe(false);
      expect(mapFiltered(rows, NO_MAP_FILTER)).toBe(rows);
      expect(mapFilterWords(NO_MAP_FILTER, rows)).toBe("");
    });

    it("hides switched-off kinds and keeps only those with a phone or website when asked", () => {
      const onlyHealth = { ...NO_MAP_FILTER, hidden: ["other"] };
      expect(ids(mapFiltered(rows, onlyHealth))).toEqual([1, 3]);
      expect(ids(mapFiltered(rows, { ...NO_MAP_FILTER, needPhone: true }))).toEqual([1, 3]);
      expect(ids(mapFiltered(rows, { ...NO_MAP_FILTER, needSite: true }))).toEqual([2, 3]);
      expect(ids(mapFiltered(rows, { hidden: ["other"], needPhone: true, needSite: true }))).toEqual([3]);
      expect(mapKeeps(rows[3], onlyHealth)).toBe(false);
    });

    it("says the filter in words", () => {
      expect(mapFilterWords({ hidden: ["other"], needPhone: true, needSite: false }, rows)).toBe("Health and care · with a phone");
      expect(mapFilterWords({ ...NO_MAP_FILTER, needSite: true }, rows)).toBe("with a website");
      expect(mapFilterWords({ ...NO_MAP_FILTER, hidden: ["other", "health"] }, rows)).toBe("no kinds of business");
    });
  });
});
