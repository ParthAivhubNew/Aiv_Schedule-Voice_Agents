import { describe, it, expect } from "vitest";
import { listTotals, inListFilter, statusOf, progressOf, lastColumn, searchList, filterCounts, bulkTargets, sendingNow, funnel } from "./campaignListLogic";

const a = { id: "a", status: "running", results: { sent: 400, replied: 20, people: 100, in_progress: 40, by_status: { booked: 5 }, waiting_for_approval: 0 } };
const b = { id: "b", status: "draft", results: { sent: 0, replied: 0, people: 0, waiting_for_approval: 5, by_status: {} } };
const c = { id: "c", status: "completed", archived: true, results: { sent: 99, replied: 9, by_status: { booked: 9 } } };

describe("campaign list", () => {
  it("adds up the campaigns it is given, which the page passes already filtered", () => {
    expect(listTotals([a, b])).toEqual({ sent: 400, opened: 0, replied: 20, booked: 5, approval: 5, replyRate: 5, openRate: 0 });
    expect(listTotals([a, b, c].filter((j) => inListFilter(j, "all")))).toEqual({ sent: 400, opened: 0, replied: 20, booked: 5, approval: 5, replyRate: 5, openRate: 0 }); // archived are not in "All"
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

describe("the list's search, tabs, bulk buttons and cards", () => {
  const run = { id: "r", name: "Leeds dental intro", status: "running", tasks_open: 2, results: { in_progress: 6, waiting_for_approval: 1, sent: 10, opened: 4, replied: 2, by_status: { booked: 1 } } };
  const pau = { id: "p", name: "New UK firms", status: "paused", results: { in_progress: 3 } };
  const dra = { id: "d", name: "Email, then call", status: "draft", results: {} };
  it("finds every typed word in the name, in any order", () => {
    expect(searchList([run, pau, dra], "dental LEEDS").map((j) => j.id)).toEqual(["r"]);
    expect(searchList([run, pau], "  ")).toHaveLength(2);
  });
  it("counts each tab", () => { expect(filterCounts([run, pau, dra, c])).toMatchObject({ all: 3, running: 2, draft: 1, archived: 1 }); });
  it("pauses only running ones and resumes only paused ones", () => {
    const t = bulkTargets([run, pau, dra]);
    expect(t.pause.map((j) => j.id)).toEqual(["r"]);
    expect(t.resume.map((j) => j.id)).toEqual(["p"]);
  });
  it("adds up what is sending now, without a time the list does not have", () => {
    expect(sendingNow([run, pau, dra])).toEqual({ running: 1, inProgress: 6, approval: 1, tasks: 2, firstApproval: "r" });
  });
  it("makes funnel bars as shares of what was sent and drops opens when nobody counts them", () => {
    const t = listTotals([run]);
    expect(funnel(t).map((b) => [b.key, b.pct])).toEqual([["sent", 100], ["opened", 40], ["replied", 20], ["booked", 10]]);
    expect(funnel(t, false).map((b) => b.key)).toEqual(["sent", "replied", "booked"]);
    expect(funnel(listTotals([])).every((b) => b.pct === 0)).toBe(true);
  });
});
