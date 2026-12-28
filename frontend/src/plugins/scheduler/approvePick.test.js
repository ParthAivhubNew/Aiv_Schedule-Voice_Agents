import { describe, expect, it } from "vitest";
import { approvalGroups, dotWindow, newTimes } from "./approvePick";

const posts = [
  { id: "a", status: "draft", channel: "x" }, { id: "b", status: "draft", channel: "x", past: true }, { id: "c", status: "missed", channel: "x", past: true },
  { id: "d", status: "scheduled", channel: "x" }, { id: "e", status: "posted", channel: "x", past: true }, { id: "f", status: "draft", channel: "x", busy: true },
  { id: "g", status: "rejected", channel: "x", past: true },
];

describe("the carousel filters", () => {
  it("keeps posts in time apart from missed ones", () => {
    const g = approvalGroups(posts, { isPast: (p) => !!p.past, isBusy: (p) => !!p.busy });
    expect(g.waiting.map((p) => p.id)).toEqual(["a"]);
    expect(g.missed.map((p) => p.id)).toEqual(["b", "c"]);
    expect(g.rejected.map((p) => p.id)).toEqual(["g"]);
  });

  it("spreads missed posts one a day per network, across a year end", () => {
    const out = newTimes([{ id: "1", channel: "x" }, { id: "2", channel: "x" }, { id: "3", channel: "linkedin" }], "2026-12-31", "09:00");
    expect(out.map((o) => o.date)).toEqual(["2026-12-31", "2027-01-01", "2026-12-31"]);
  });
});

describe("the dots", () => {
  it("shows five at most, with small ones where there is more", () => {
    expect(dotWindow(13, 8).map((d) => d.i)).toEqual([6, 7, 8, 9, 10]);
    expect(dotWindow(13, 8).filter((d) => d.small).map((d) => d.i)).toEqual([6, 10]);
    expect(dotWindow(13, 12).map((d) => [d.i, d.small])).toEqual([[8, true], [9, false], [10, false], [11, false], [12, false]]);
    expect(dotWindow(3, 0)).toHaveLength(3);
  });
});
