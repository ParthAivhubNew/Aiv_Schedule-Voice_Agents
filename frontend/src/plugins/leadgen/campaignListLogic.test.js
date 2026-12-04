import { describe, it, expect } from "vitest";
import { listTotals, inListFilter, statusOf, progressOf, lastColumn } from "./campaignListLogic";

const a = { id: "a", status: "running", results: { sent: 400, replied: 20, people: 100, in_progress: 40, by_status: { booked: 5 }, waiting_for_approval: 0 } };
const b = { id: "b", status: "draft", results: { sent: 0, replied: 0, people: 0, waiting_for_approval: 5, by_status: {} } };
const c = { id: "c", status: "completed", archived: true, results: { sent: 99, replied: 9, by_status: { booked: 9 } } };

describe("campaign list", () => {
  it("adds up the campaigns it is given, which the page passes already filtered", () => {
    expect(listTotals([a, b])).toEqual({ sent: 400, replied: 20, booked: 5, approval: 5, replyRate: 5 });
    expect(listTotals([a, b, c].filter((j) => inListFilter(j, "all")))).toEqual({ sent: 400, replied: 20, booked: 5, approval: 5, replyRate: 5 }); // archived are not in "All"
    expect(listTotals([c].filter((j) => inListFilter(j, "archived"))).sent).toBe(99);
  });
  it("filters", () => {
    expect(inListFilter(a, "all") && inListFilter(a, "running") && !inListFilter(a, "draft")).toBe(true);
    expect(inListFilter(c, "archived")).toBe(true); expect(inListFilter(c, "all")).toBe(false);
  });
  it("keeps the state and adds the emails waiting", () => { expect(statusOf(b).word).toBe("Draft — 5 waiting for approval"); expect(statusOf({ ...a, results: { ...a.results, waiting_for_approval: 5 } }).word).toBe("Running — 5 waiting for approval"); expect(statusOf(a).word).toBe("Running"); });
  it("never says Finished or 100% done for a campaign that sent nothing", () => {
    const none = { id: "n", status: "completed", results: { sent: 0, people: 0, in_progress: 0, by_status: {} } };
    const stopped = { id: "s", status: "completed", results: { sent: 0, people: 12, in_progress: 0, by_status: {} } };
    expect(statusOf(none).word).toBe("Ended · nobody to send to");
    expect(statusOf(stopped).word).toBe("Stopped · nothing sent");
    expect(progressOf(stopped)).toEqual({ pct: 0, text: "No emails were sent" });
    expect(lastColumn(stopped)).toBe("Nothing sent");
    expect(statusOf({ ...stopped, results: { ...stopped.results, sent: 3 } }).word).toBe("Finished");
    expect(progressOf({ ...stopped, results: { ...stopped.results, sent: 3 } }).text).toBe("100% done");
  });
  it("works out progress and the last column", () => {
    expect(progressOf(a)).toEqual({ pct: 60, text: "60% done" });
    expect(progressOf(b).text).toBe("No one in it yet");
    expect(lastColumn(b)).toBe("5 emails to approve"); expect(lastColumn(a)).toBe("40 in progress");
  });
});

describe("drafts", () => {
  it("say Not started, whatever the counts hold", () => {
    const j = { status: "draft", results: { people: 7, in_progress: 7 } };
    expect(progressOf(j)).toEqual({ pct: 0, text: "Not started" });
    expect(lastColumn(j)).toBe("Not started");
  });
});
