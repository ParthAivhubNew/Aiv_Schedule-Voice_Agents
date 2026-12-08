import { describe, expect, it } from "vitest";
import { doneLine, reportLine, todayLine } from "./territoryLogic";

describe("the Today tab's words", () => {
  it("says how many of today's list were contacted", () => {
    expect(todayLine({ total: 10, contacted: 3 })).toBe("3 of 10 contacted today.");
    expect(todayLine({ total: 10, contacted: 10 })).toBe("All 10 contacted today. Well done.");
    expect(todayLine({ total: 0, contacted: 0 })).toBe("");
  });
  it("names what was done about a business today", () => {
    expect(doneLine({ contacted: true, contacted_kind: "call" })).toBe("Called today");
    expect(doneLine({ contacted: true, contacted_kind: "visit" })).toBe("Visited today");
    expect(doneLine({ contacted: false })).toBe("");
  });
  it("reports the last days for a manager", () => {
    expect(reportLine({ listed: 60, contacted: 24, rate: 0.4 })).toBe("Last 7 days: 24 of 60 listed businesses contacted (40%).");
    expect(reportLine({ listed: 0 })).toBe("");
  });
});
