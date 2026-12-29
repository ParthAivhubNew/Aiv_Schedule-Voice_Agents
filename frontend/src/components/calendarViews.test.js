import { describe, expect, it } from "vitest";
import { viewDays, viewStep, viewTitle } from "./CalendarViews";
import { shortNumber } from "./Figures";

const WED = "2026-12-30";

describe("calendar views", () => {
  it("shows the right days, across a new year and either first day of the week", () => {
    expect(viewDays("day", WED)).toEqual([WED]);
    expect(viewDays("work", WED, "sunday")).toEqual(["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"]);
    expect(viewDays("week", WED, "monday")[6]).toBe("2027-01-03");
    expect(viewDays("week", WED, "sunday")[0]).toBe("2026-12-27");
  });
  it("moves by a day, a week or a month, never skipping a short month", () => {
    expect([viewStep("day", WED, 1), viewStep("work", WED, 1), viewStep("month", "2026-01-31", 1)]).toEqual(["2026-12-31", "2027-01-06", "2026-02-01"]);
  });
  it("names what is on screen", () => {
    expect(viewTitle("month", WED)).toBe("December 2026");
    expect(viewTitle("week", WED, "monday")).toMatch(/^28 Dec . 3 Jan 2027$/);
  });
  it("falls back to today when a date box is cleared", () => {
    expect(viewDays("week", "", "monday")).toHaveLength(7);
  });
});

describe("one size for every number", () => {
  it("keeps numbers short", () => {
    expect([0, 1284, 12431, 999960, 2500000, "1,200", null].map(shortNumber)).toEqual(["0", "1,284", "12.4k", "1M", "2.5M", "1,200", "–"]);
  });
});
