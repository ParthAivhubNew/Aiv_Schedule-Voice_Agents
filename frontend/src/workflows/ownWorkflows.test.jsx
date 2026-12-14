import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/apiClient", () => ({ api: {}, apiRequest: () => new Promise(() => {}) }));

import { WorkflowEditor } from "./WorkflowEditor";
import { problem, summary, whenText } from "./workflowModel";

const EV = "territory.logged";
const meta = {
  own: true, max: 10, events: { [EV]: "A visit, call, letter or note was logged in My territory" },
  event_info: { [EV]: { label: "A visit, call, letter or note was logged in My territory", plugin: "leads", lead: false, hint: "When you log a visit, call, letter or note",
    outcomes: ["no_answer", "not_now", "interested"], kinds: ["visit", "call", "letter", "note"] } },
  actions: { notify: "Notify me", territory_follow_up: "Plan a follow-up on the business", territory_note: "Add a note to the business" },
  action_info: {}, stages: [], condition_fields: {}, templates: [],
  territory_outcomes: { no_answer: "No answer", not_now: "Spoke: not now", interested: "Interested" },
};
const flow = { name: "Not now", enabled: true, event: EV, when: { kind: "visit", outcome: "not_now" }, conditions: [],
  do: [{ type: "action", action: "territory_follow_up", value: "", days: 14 }], limits: { reenroll: "every", days: 7, per_day: 100 } };

describe("an advisor's own workflows", () => {
  it("says the kind and the result in the advisor's words", () => {
    expect(whenText(flow, meta)).toBe("visit: Spoke: not now");
    expect(summary(flow, meta)).toContain("When you log a visit, call, letter or note: visit: Spoke: not now");
    expect(whenText({ ...flow, when: { kind: "letter" } }, meta)).toBe("letter");
  });

  it("needs nothing typed for a follow-up, but a note needs its text", () => {
    expect(problem(flow, meta)).toBe("");
    expect(problem({ ...flow, do: [{ type: "action", action: "territory_note", value: "" }] }, meta)).toMatch(/fill it in/);
  });

  it("offers the kind and result pickers and no filters", () => {
    const h = renderToStaticMarkup(<WorkflowEditor meta={meta} initial={flow} canEdit onCancel={() => {}} onSave={async () => {}} />);
    expect(h).toContain("Only for");
    expect(h).toContain("Spoke: not now");
    expect(h).toContain("Runs only for what you log yourself");
    expect(h).not.toContain("Add a filter");
    expect(h).not.toContain("Only people who can edit company settings");
  });
});
