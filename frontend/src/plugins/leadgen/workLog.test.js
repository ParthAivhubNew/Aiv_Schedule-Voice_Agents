import { describe, expect, it } from "vitest";
import { actView, applyLogEvent, emptyLog, logOf, logSummary, planRows } from "./workLogData";
import { restoreChat, savedMessage } from "./assistantUi";

const run = (events) => events.reduce(applyLogEvent, emptyLog());

const EVENTS = [
  { type: "status", text: "Thinking" },
  { type: "narrate", text: "I'll find accountants, then save them." },
  { type: "plan", items: [{ id: "a1", label: "Searching the register" }, { id: "a2", label: "Preparing the list" }] },
  { type: "tool", id: "a1", name: "search_companies", text: "Searching the register", arg: "accountants, Manchester" },
  { type: "step", act: "a1", step: { label: "Checked the search", detail: "Manchester, 10 miles" } },
  { type: "step", act: "a1", step: { label: "Searched the company register", detail: "248 found", open: { kind: "results" } } },
  { type: "act_done", id: "a1", ok: true, ms: 2100 },
  { type: "tool", id: "a2", name: "add_to_list", text: "Preparing the list", arg: "Leeds" },
];

describe("the chat's work log", () => {
  it("builds rows in order while the AI works, with the checklist following along", () => {
    const log = run(EVENTS);
    expect(log.items.map((x) => x.kind)).toEqual(["say", "act", "act"]);
    expect(planRows(log).map((r) => r.state)).toEqual(["done", "now"]);
    const first = actView(log.items[1]);
    expect(first.title).toBe("Searched the company register");
    expect(first.result).toBe("248 found");
    expect(first.extra.map((s) => s.label)).toEqual(["Checked the search"]);
    expect(first.open).toEqual({ kind: "results" });
    expect(actView(log.items[2])).toMatchObject({ title: "Preparing the list", stopped: true, open: null });
  });

  it("marks a failed action, keeps what to retry, and gives no Show me for it", () => {
    const log = run([...EVENTS, { type: "step", act: "a2", step: { label: "Could not finish: add to list", detail: "Something went wrong.", failed: true } },
      { type: "act_done", id: "a2", ok: false, ms: 300, retry: { name: "add_to_list", args: { list_name: "Leeds" } } }]);
    const v = actView(log.items[2]);
    expect(v.failed).toBe(true);
    expect(v.open).toBe(null);
    expect(log.items[2].retry).toEqual({ name: "add_to_list", args: { list_name: "Leeds" } });
    expect(logSummary(log, 7200)).toEqual({ time: "7s", steps: 2, failed: 1, note: "1 needs you" });
    expect(planRows(log).map((r) => r.state)).toEqual(["done", "failed"]);
  });

  it("still shows a row for a step from a server that sends no action ids", () => {
    const log = run([{ type: "step", step: { label: "Read your credits", detail: "500 left" } }]);
    expect(log.items).toHaveLength(1);
    expect(actView(log.items[0])).toMatchObject({ title: "Read your credits", result: "500 left", failed: false });
  });

  it("reads older answers that only kept steps", () => {
    const log = logOf({ steps: [{ label: "Read your posts", detail: "12 posts", ms: 40 }, { label: "Could not finish", failed: true }] });
    expect(log.items.map((a) => actView(a).failed)).toEqual([false, true]);
    expect(logSummary(log, 0).time).toBe("");
  });

  it("keeps the log and the retry label when a chat is saved and reopened", () => {
    const log = run(EVENTS).items;
    const saved = [savedMessage({ id: "u1", role: "user", text: "accountants", display: "Try again: Saved a list" }),
      savedMessage({ id: "a1", role: "assistant", text: "Done", log, plan: [{ id: "a1", label: "x" }], tookMs: 5000 })];
    const back = restoreChat({ chat: saved }).messages;
    expect(back[0]).toMatchObject({ text: "accountants", display: "Try again: Saved a list" });
    expect(back[1].log).toHaveLength(3);
    expect(back[1].tookMs).toBe(5000);
  });
});
