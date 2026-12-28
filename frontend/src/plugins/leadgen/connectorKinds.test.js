import { describe, expect, it } from "vitest";
import { byGroup, countLine, filterConnectors, kindLabels, savedShareText, summary, toneOf, withCounts } from "./connectorsLogic";

// The Connectors screen only arranges what the server sent (GET /leadgen/connectors): these helpers never decide a status.
const LIST = [
  { id: "ds_companies_house", name: "Companies House (UK)", group: "registers", status: "paused", provides: ["company", "people"], records: 71797, leads: 12 },
  { id: "ds_cqc", name: "CQC care directory", group: "registers", status: "error", provides: ["sole", "phone"], records: 987, leads: 0 },
  { id: "email_finders", name: "E-mail finder (verified)", group: "services", status: "connected", provides: ["email"], uses30d: 40, desc: "Finds a work e-mail" },
  { id: "experian", name: "Experian", group: "data", status: "coming_soon", provides: ["credit"] },
];

describe("connectors", () => {
  it("filters by group, kind of data and words", () => {
    expect(filterConnectors(LIST, { group: "registers" }).map((c) => c.id)).toEqual(["ds_companies_house", "ds_cqc"]);
    expect(filterConnectors(LIST, { kind: "sole" }).map((c) => c.id)).toEqual(["ds_cqc"]);
    expect(filterConnectors(LIST, { query: "work e-mail" }).map((c) => c.id)).toEqual(["email_finders"]);
    expect(filterConnectors(LIST, { kind: "made_up" })).toEqual([]);
  });
  it("groups in the server's order and drops empty groups", () => {
    const groups = [{ id: "registers", label: "Official registers" }, { id: "keys", label: "Provider keys" }, { id: "data", label: "Business data" }];
    expect(byGroup(LIST, groups).map((g) => [g.id, g.items.length])).toEqual([["registers", 2], ["data", 1]]);
  });
  it("says only the counts the server knows", () => {
    expect(countLine(LIST[0])).toBe("71,797 records · 12 of your saved companies");
    expect(countLine(LIST[0], { total: 1109 })).toBe("71,797 records · 12 of your 1,109 saved companies");
    expect(countLine(LIST[1])).toBe("987 records");
    expect(countLine(LIST[2])).toBe("40 look-ups in 30 days");
    expect(countLine(LIST[3])).toBe("");
  });
  it("puts a slow count in place once the server has it, and stops waiting either way", () => {
    const data = { groups: [], connectors: [{ id: "ds_companies_house_people", records: null, recordsPending: true }, LIST[1]] };
    const got = withCounts(data, { ds_companies_house_people: 1735643 });
    expect(got.connectors[0]).toEqual({ id: "ds_companies_house_people", records: 1735643, recordsPending: false });
    expect(got.connectors[1]).toBe(LIST[1]);
    expect(countLine(got.connectors[0])).toBe("1,735,643 records");
    expect(withCounts(data, {}).connectors[0]).toEqual({ id: "ds_companies_house_people", records: null, recordsPending: false });
    expect(withCounts(null, {})).toBe(null);
  });
  it("explains what the saved-companies share means (tester 1.1)", () => {
    const saved = { total: 1109, unmatched: 783, unmatchedImported: 780 };
    const text = savedShareText({ group: "registers", leads: 268 }, saved);
    expect(text).toBe("268 of your 1,109 saved companies are matched to their entry on this register, so the details it holds (company number, status, address, "
      + "industry and more) show for them. The other 841 aren't matched to it. 783 of your saved companies aren't matched to any register entry yet, most of them from your file imports.");
    expect(savedShareText({ group: "yours", leads: 1018 }, saved)).toBe("1,018 of your 1,109 saved companies came in this way.");
    expect(savedShareText({ group: "registers", leads: 5 }, null)).toBe("");
  });
  it("counts what works, what needs a look and what isn't built", () => {
    expect(summary(LIST)).toEqual({ connected: 1, attention: 2, soon: 1, other: 0 });
    expect([toneOf("connected"), toneOf("paused"), toneOf("error"), toneOf("coming_soon"), toneOf("anything")]).toEqual(["good", "warn", "bad", "muted", "muted"]);
    const more = [...LIST, { id: "ds_food_hygiene", status: "stale" }, { id: "key_tavily", status: "no_credit" }];
    expect(summary(more)).toEqual({ connected: 1, attention: 4, soon: 1, other: 0 });
    expect([toneOf("stale"), toneOf("no_credit")]).toEqual(["warn", "bad"]);
    expect(kindLabels(LIST[0], [{ id: "company", label: "Company details" }])).toEqual(["Company details", "people"]);
  });
});
