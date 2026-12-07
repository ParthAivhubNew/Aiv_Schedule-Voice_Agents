import { describe, expect, it } from "vitest";
import { blankAction, blankWorkflow, blockAt, chipText, insertAt, moveAt, problem, quoteLine, removeAt, setupIssues, summary, updateAt, whereItIs } from "./workflowModel";

const meta = {
  event_info: { "call.completed": { label: "A call finished", hint: "When a call ends", lead: true, outcomes: ["no_answer"] }, "post.published": { label: "A post went live", hint: "When a post goes live", lead: false, outcomes: [] } },
  actions: { set_stage: "Move the lead to a stage", follow_up: "Plan a follow-up for the lead", webhook: "Send the details to my own web address (webhook)", notify: "Send me a notification" },
  condition_fields: { stage: { label: "Stage", ops: ["is", "is_not"], values: ["new", "won"] } },
};
const ok = (over = {}) => ({ ...blankWorkflow(), name: "Callback", do: [{ type: "action", action: "set_stage", value: "won" }], ...over });

describe("problem", () => {
  it("says what is missing, in the order the person fills it in", () => {
    expect(problem(blankWorkflow(), meta)).toBe("Give the workflow a name.");
    expect(problem(ok({ do: [blankAction()] }), meta)).toBe("step 1: fill it in.");
    expect(problem(ok({ conditions: [{ field: "stage", op: "is", value: "" }] }), meta)).toBe("Finish the filter, or remove it.");
    expect(problem(ok({ do: [{ type: "action", action: "set_stage", value: "" }] }), meta)).toBe("step 1: choose a stage.");
    expect(problem(ok({ do: [{ type: "action", action: "webhook", value: "ftp://x" }] }), meta)).toBe("step 1: the web address must start with https://.");
    expect(problem(ok({ do: [{ type: "wait", hours: 0 }] }), meta)).toBe("step 1: wait between 1 hour and 30 days.");
  });

  it("looks inside an if, and names the path", () => {
    const flow = { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [{ type: "action", action: "follow_up", value: "" }], else: [] };
    expect(problem(ok({ do: [flow] }), meta)).toBe("step 1, yes: step 1: fill it in.");
    expect(problem(ok({ do: [{ ...flow, then: [], else: [] }] }), meta)).toBe("step 1: add something to do under the if.");
  });

  it("accepts a finished workflow", () => {
    expect(problem(ok(), meta)).toBe("");
    expect(problem(ok({ do: [{ type: "action", action: "webhook", value: "https://hooks.example.com/in" }, { type: "wait", hours: 48 }, { type: "stop" }] }), meta)).toBe("");
  });
});

describe("summary", () => {
  it("reads as one line: when, the result, then each block", () => {
    const w = ok({ when: { outcome: "no_answer" }, do: [{ type: "action", action: "follow_up", value: "x", days: 2 }, { type: "wait", hours: 48 }, { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [], else: [] }] });
    expect(summary(w, meta)).toBe("When a call ends: no answer → Plan a follow-up for the lead, then Wait 2 days, then If stage is new");
  });
});

describe("list steps", () => {
  const listFlow = (action, value = "") => ok({ event: "list.imported", do: [{ type: "action", action, value }] });
  const listMeta = { ...meta, event_info: { ...meta.event_info, "list.imported": { label: "A list received new companies", hint: "When a list is saved or imported", lead: false, outcomes: [] } } };

  it("lets a check, enrich or ready notice use the list behind the event, so the list name may stay empty", () => {
    for (const a of ["check_list", "enrich_list", "ask_campaign"]) expect(problem(listFlow(a), listMeta)).toBe("");
  });

  it("says where a run on a list is, and nothing for other runs", () => {
    expect(whereItIs({ event: "list.imported", status: "approval" })).toBe("Waiting for your approval.");
    expect(whereItIs({ event: "check.completed", status: "waiting" })).toContain("Waiting for the check to finish");
    expect(whereItIs({ event: "list.imported", status: "done" })).toBe("");
    expect(whereItIs({ event: "call.completed", status: "waiting" })).toBe("");
  });

  it("reads the price in one line", () => {
    expect(quoteLine({ list: "Leeds cafes", companies: 3, credits: 100, balance: 5000, cap: 1000, cap_left: 900 })).toBe("“Leeds cafes”: 3 companies, up to 100 credits. You have 5000; 900 of today's 1000 for automated steps is left.");
    expect(quoteLine(null)).toBe("");
  });
});

describe("chipText", () => {
  it("shows what both paths of an if do", () => {
    const b = { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [{ type: "action", action: "notify", value: "x" }], else: [{ type: "action", action: "set_stage", value: "won" }] };
    expect(chipText(b, meta)).toBe("If stage is new: Send me a notification, otherwise Move the lead to a stage");
  });
});

describe("builder paths", () => {
  const act = (v) => ({ type: "action", action: "set_stage", value: v });
  const flow = () => [act("a"), { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [act("b"), act("c")], else: [] }, act("d")];

  it("finds a step by its path", () => {
    expect(blockAt(flow(), "0").value).toBe("a");
    expect(blockAt(flow(), "1/then/1").value).toBe("c");
    expect(blockAt(flow(), "1/else/0")).toBeNull();
    expect(blockAt(flow(), "9")).toBeNull();
  });

  it("inserts, updates and removes inside a path without touching the original", () => {
    const f = flow();
    const ins = insertAt(f, "1/else", 0, act("e"));
    expect(blockAt(ins, "1/else/0").value).toBe("e");
    expect(f[1].else).toHaveLength(0);
    expect(blockAt(updateAt(f, "1/then/0", (b) => ({ ...b, value: "z" })), "1/then/0").value).toBe("z");
    expect(blockAt(removeAt(f, "1/then/0"), "1/then/0").value).toBe("c");
    expect(removeAt(f, "0")).toHaveLength(2);
  });

  it("moves a step and says where it went; stays put at the ends", () => {
    const f = flow();
    const down = moveAt(f, "1/then/0", 1);
    expect(down.id).toBe("1/then/1");
    expect(blockAt(down.blocks, "1/then/1").value).toBe("b");
    expect(moveAt(f, "0", -1)).toEqual({ blocks: f, id: "0" });
  });

  it("names where each unfinished step is", () => {
    const f = [act(""), { type: "if", cond: { field: "stage", op: "is", value: "new" }, then: [act("")], else: [] }, { type: "wait", hours: 0 }];
    expect(setupIssues(ok({ do: f }), meta).map(([id]) => id)).toEqual(["0", "1/then/0", "2"]);
    expect(setupIssues(ok({ do: [{ type: "if", cond: { field: "stage", op: "is", value: "" }, then: [], else: [] }] }), meta)[0]).toEqual(["0", "Finish the if."]);
    expect(setupIssues(ok(), meta)).toEqual([]);
  });
});
