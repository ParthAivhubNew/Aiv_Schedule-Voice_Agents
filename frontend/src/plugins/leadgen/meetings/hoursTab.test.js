import { describe, expect, it } from "vitest";
import { DAYS } from "../../voice/calling/WorkingHoursTab";
import { hoursOk, moveEnd, weekHours } from "./HoursTab";

const week = (lunch) => ({ days: Object.fromEntries(DAYS.map((d, i) => [d, { open: i < 5, start: "09:00", end: "17:00" }])), lunch });

describe("setting the hours", () => {
  it("moves in 15-minute steps and never past the other end", () => {
    const day = { open: true, start: "09:00", end: "10:00" };
    expect(moveEnd(day, "start", 8 * 60 + 40).start).toBe("08:45");
    expect(moveEnd(day, "start", 20 * 60).start).toBe("09:30");
    expect(moveEnd(day, "end", 0).end).toBe("09:30");
    expect(moveEnd(day, "end", 1440).end).toBe("23:45");
  });
  it("adds up the week without lunch, and refuses a lunch that ends before it starts", () => {
    expect(weekHours(week({ on: true, start: "12:00", end: "13:00" }))).toBe(35);
    expect(weekHours(week({ on: false, start: "12:00", end: "13:00" }))).toBe(40);
    expect(hoursOk(week({ on: true, start: "13:00", end: "12:00" }))).toBe(false);
  });
});
