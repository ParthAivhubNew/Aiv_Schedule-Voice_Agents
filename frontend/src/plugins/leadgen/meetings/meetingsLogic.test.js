import { describe, expect, it } from "vitest";
import { addDays, axisFor, dayFill, daysFor, findClashes, fitting, freeRanges, freeTimes, mergeClose, monthWeeks, packLanes, shareText, takenOn } from "./meetingsLogic";

const day = (open, start = "09:00", end = "17:00") => ({ open, start, end });
const hours = { days: { Monday: day(true), Tuesday: day(true), Wednesday: day(true), Thursday: day(true), Friday: day(true, "09:00", "13:00"), Saturday: day(false), Sunday: day(false) }, lunch: { on: true, start: "12:00", end: "13:00" } };
const now = { date: "2026-12-29", time: "14:35" };
let n = 0;
const it_ = (kind, date, time, more = {}) => ({ app: kind === "meeting" ? "meeting" : "voice", kind, id: `x${n++}`, date, time, minutes: 30, title: "Ada Frost", detail: "Frost Ltd", owner_id: "sam", owner: "Sam", lead_id: "", lead_ids: [], blocks: true, ...more });
const kinds = (items, more = {}) => findClashes({ items, hours, now, format: "24h", ...more }).map((c) => `${c.kind}${c.level}`);
const WED = "2026-12-30";

describe("free times", () => {
  const free = (d, items = [], more = {}) => freeTimes(d, { hours, now, length: 30, step: 15, taken: takenOn(d, { items, person: "sam", ...more }) });
  it("leaves out lunch, the past, closed days and anything that overlaps", () => {
    expect(free(WED)).toHaveLength(14);
    expect(free("2026-12-29")).toEqual(["14:45", "15:15", "15:45", "16:15"]);
    expect(free("2027-01-02")).toEqual([]);
    expect(free("2026-12-28")).toEqual([]);
    expect(free(WED, [it_("meeting", WED, "10:15")]).slice(0, 5)).toEqual(["09:00", "09:30", "10:45", "11:15", "13:00"]);
  });
  it("counts the person's own and unowned meetings, not a colleague's or a cancelled fit", () => {
    expect(free(WED, [it_("meeting", WED, "09:00", { owner_id: "priya" }), it_("meeting", WED, "09:30", { blocks: false })])).toHaveLength(14);
    expect(free(WED, [it_("meeting", WED, "09:00", { owner_id: "" })])).toHaveLength(13);
    expect(free(WED, [], { busy: [{ date: WED, time: "09:00", minutes: 30 }] })).toHaveLength(13);
  });
  it("drops an offered time that runs into a meeting", () => {
    expect(fitting(["09:45", "10:00", "10:15", "10:30"], WED, { hours, length: 30, taken: [it_("meeting", WED, "10:00")] })).toEqual(["10:30"]);
    expect(fitting(["11:15", "11:30", "13:00", "16:15", "16:30"], WED, { hours, length: 45, taken: [] })).toEqual(["11:15", "13:00", "16:15"]);
  });
  it("joins times into ranges to share", () => {
    expect(freeRanges(["09:00", "09:30", "11:00"], 30)).toEqual([["09:00", "10:00"], ["11:00", "11:30"]]);
    expect(shareText([{ day: WED, times: ["09:00"] }], 30, "12h", "UK")).toBe("Here are some times that suit me (UK time):\nWednesday 30 December: 9:00 AM to 9:30 AM");
  });
});

describe("clashes", () => {
  it("flags one person in two places, not two people at once", () => {
    expect(kinds([it_("meeting", WED, "10:00"), it_("meeting", WED, "10:15")])).toEqual(["double2"]);
    expect(kinds([it_("meeting", WED, "10:00"), it_("meeting", WED, "10:15", { owner_id: "priya" })])).toEqual([]);
    expect(kinds([it_("meeting", WED, "10:00"), it_("meeting", WED, "10:15", { owner_id: "" })])).toEqual(["double1"]);
    expect(kinds([it_("meeting", WED, "10:00"), it_("meeting", WED, "10:30")])).toEqual([]);
    const [c] = findClashes({ items: [it_("meeting", WED, "10:00"), it_("meeting", WED, "10:15")], hours, now, me: "sam" });
    expect([c.title, c.from, c.to]).toEqual(["You are double booked", 615, 630]);
  });
  it("flags a call back during a meeting only when its owner is known", () => {
    const back = (o) => it_("callback", WED, "10:15", { minutes: 15, detail: "Call back", owner_id: o });
    expect(kinds([it_("meeting", WED, "10:00"), back("sam")])).toEqual(["callmeet2"]);
    expect(kinds([it_("meeting", WED, "10:00"), back("")])).toEqual([]);
  });
  it("flags closed days, times outside the hours and lunch", () => {
    expect(kinds([it_("meeting", "2027-01-02", "11:00")])).toEqual(["closed2"]);
    expect(kinds([it_("meeting", "2027-01-01", "15:00")])).toEqual(["hours2"]);
    expect(kinds([it_("meeting", WED, "12:15")])).toEqual(["lunch1"]);
  });
  it("flags three in a row, late call backs, posts, results, tasks and same-day emails", () => {
    expect(kinds(["09:00", "09:30", "10:00"].map((t) => it_("meeting", WED, t)))).toEqual(["run1"]);
    expect(kinds([it_("callback", now.date, "13:30", { detail: "Call back", late: true })])).toEqual(["missed2"]);
    expect(kinds([it_("post", now.date, "10:00", { failed: true }), it_("post", now.date, "17:00", { waiting: true })])).toEqual(["failed2", "approve1"]);
    expect(kinds([it_("meeting", "2026-12-28", "10:00", { needs_result: true }), it_("meeting", "2026-12-01", "10:00", { needs_result: true })])).toEqual(["result1"]);
    expect(kinds([it_("journey_task", now.date, "", { late: true }), it_("journey_task", now.date, "", { late: true })])).toEqual(["late1"]);
    expect(kinds([it_("meeting", WED, "10:00", { lead_id: "k" }), it_("campaign_emails", WED, "15:00", { lead_ids: ["k"] })])).toEqual(["same1"]);
    expect(kinds([it_("scheduled_call", WED, "10:00"), it_("meeting", WED, "10:00"), it_("post", WED, "10:00")])).toEqual([]);
  });
  it("stays quiet once marked as fine, and comes back when the meeting moves", () => {
    const a = it_("meeting", WED, "12:15");
    const [c] = findClashes({ items: [a], hours, now });
    expect(kinds([a], { fine: { [c.key]: 1 } })).toEqual([]);
    expect(kinds([{ ...a, time: "12:30" }], { fine: { [c.key]: 1 } })).toEqual(["lunch1"]);
  });
});

describe("the calendar's shape", () => {
  it("follows the company's first day of the week", () => {
    expect(daysFor(1, WED, "monday")[0]).toBe("2026-12-28");
    expect(daysFor(1, WED, "sunday")[0]).toBe("2026-12-27");
    expect(daysFor(0, WED)).toHaveLength(31);
    expect(daysFor(2, WED, "sunday")).toEqual(["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"]);
    expect(monthWeeks("2026-12", "monday")).toHaveLength(5);
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  });
  it("widens for early and late items, and fills the ring", () => {
    expect(axisFor([WED], [], hours, 1)).toEqual([480, 1080]);
    expect(axisFor([WED], [it_("post", WED, "07:00", { minutes: 0 }), it_("post", WED, "20:00", { minutes: 0 })], hours, 1)).toEqual([360, 1260 + 60]);
    expect(dayFill(WED, hours, [])).toBe(0);
    expect(dayFill(WED, hours, [it_("meeting", WED, "09:00", { minutes: 240 })])).toBe(0.5);
  });
  it("never lays one label over another, and joins close meetings", () => {
    const items = ["10:00", "10:00", "10:15", "15:00"].map((t) => it_("meeting", WED, t));
    const { rows, placed } = packLanes(items, { width: 700, from: 480, to: 1080, label: (i) => `${i.time} ${i.title}` });
    expect(rows).toBe(3);
    placed.forEach((a) => placed.forEach((b) => { if (a !== b && a.row === b.row) expect(a.left + a.width <= b.left || b.left + b.width <= a.left).toBe(true); }));
    expect(mergeClose(items, { width: 700, from: 480, to: 1080 }).map((g) => g.items.length)).toEqual([3, 1]);
  });
});
