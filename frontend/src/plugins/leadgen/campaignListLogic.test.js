import { describe, it, expect } from "vitest";
import { listTotals, inListFilter, statusOf, progressOf, lastColumn } from "./campaignListLogic";

const a = { id: "a", status: "running", results: { sent: 400, replied: 20, people: 100, in_progress: 40, by_status: { booked: 5 }, waiting_for_approval: 0 } };
const b = { id: "b", status: "draft", results: { sent: 0, replied: 0, people: 0, waiting_for_approval: 5, by_status: {} } };
const c = { id: "c", status: "completed", archived: true, results: { sent: 99, replied: 9, by_status: { booked: 9 } } };

describe("campaign list", () => {
  it("adds the tiles up and leaves archived campaigns out", () => expect(listTotals([a, b, c])).toEqual({ sent: 400, replied: 20, booked: 5, approval: 5, replyRate: 5 }));
  it("filters", () => {
    expect(inListFilter(a, "all") && inListFilter(a, "running") && !inListFilter(a, "draft")).toBe(true);
    expect(inListFilter(c, "archived")).toBe(true); expect(inListFilter(c, "all")).toBe(false);
  });
  it("says Needs approval before anything else", () => { expect(statusOf(b).word).toBe("Needs approval"); expect(statusOf(a).word).toBe("Sending"); });
  it("works out progress and the last column", () => {
    expect(progressOf(a)).toEqual({ pct: 60, text: "60% done" });
    expect(progressOf(b).text).toBe("No one in it yet");
    expect(lastColumn(b)).toBe("5 emails to approve"); expect(lastColumn(a)).toBe("40 in progress");
  });
});
