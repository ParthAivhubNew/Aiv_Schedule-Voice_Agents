import { describe, expect, it } from "vitest";
import { daysUntil, dueWords, duplicateText, extraPoints } from "./companyPageLogic";

const contacts = [{ kind: "website", value: "http://www.sea.example/" }, { kind: "phone", value: "01632 960059" }, { kind: "email", value: "", closed: true }];

describe("the full company page", () => {
  it("lists only values the contact card does not already show", () => {
    const x = extraPoints({ points: [
      { id: 1, kind: "website", value: "https://sea.example", source: "record" },
      { id: 2, kind: "website", value: "https://sea-support.example", source: "register" },
      { id: 3, kind: "phone", value: "+44 1632 960059", source: "web" },
      { id: 4, kind: "email", hidden: true, value: "" },
      { id: 5, kind: "linkedin", value: "https://linkedin.com/company/sea", source: "linkedin" },
      { id: 6, kind: "youtube", value: "youtube.com/sea", source: "apollo" },
    ] }, contacts, { linkedin: "https://www.linkedin.com/company/sea/" });
    expect(x.website.map((p) => p.id)).toEqual([2]);
    expect(x.phone).toEqual([]);
    expect(x.email).toEqual([]);
    expect(x.other.map((p) => [p.title, p.from])).toEqual([["YouTube", "deep web search"]]);
  });
  it("names the possible duplicate once, with everything it shares", () => {
    const r = { id: "b", name: "SEA GROUP LIMITED", postcode: "BN2 0AA" };
    expect(duplicateText({ shared_with: [{ kind: "phone", records: [r] }, { kind: "email", records: [r] }] })).toBe("SEA GROUP LIMITED (BN2 0AA) has the same phone number and email.");
    expect(duplicateText(null)).toBe("");
  });
  it("counts the days to a filing date", () => {
    expect(daysUntil("31 Jan 2027", new Date(2026, 11, 29, 15))).toBe(33);
    expect(daysUntil("", new Date())).toBe(null);
    expect([dueWords(0), dueWords(1), dueWords(33), dueWords(-2)]).toEqual(["Today", "Tomorrow", "In 33 days", "Date has passed"]);
  });
});
