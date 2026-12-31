import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/apiClient", () => ({ api: { getBillingOverview: () => Promise.resolve(null), getOnboarding: () => Promise.resolve(null), getToday: () => Promise.resolve(null) } }));

import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { TodoCard, appStatus } from "./AppHome";
import { HomeSteps } from "./HomeSteps";
import { firstSteps, homeHeading, homeMode, homeTodo, nextFirstStep, quickStart } from "./homeNext";

const plan = { name: "Starter" };
const from = { priceUsdCents: 19999, currency: "gbp" };

// Plan 13, step 5: Home says what's happening, and an app you haven't added is an offer, not a problem.
describe("what Home says about an app", () => {
  it("an app you have shows its credits, or its plan", () => {
    expect(appStatus({ plan, wallet: { balance: 550 } }, "credits")).toEqual({ text: "550 credits left", tone: "ink" });
    expect(appStatus({ plan, wallet: { balance: 20, low: true } }, "credits").tone).toBe("amber");
    expect(appStatus({ plan, wallet: { balance: 0 } }, "credits").text).toBe("Starter");
  });

  it("running out is amber with a way on, never red", () => {
    expect(appStatus({ plan, wallet: { balance: 0, empty: true } }, "credits")).toEqual({ text: "Out of credits: top up to carry on", tone: "amber" });
  });

  it("an app you haven't added never says Out of credits", () => {
    const s = appStatus({ wallet: { balance: 0, empty: true }, from, vat: " + VAT" }, "credits");
    expect(s.text).not.toMatch(/Out of credits/);
    expect(s.text).toMatch(/^From .*\/month \+ VAT$/);
    expect(s.tone).toBe("muted");
    expect(appStatus({ wallet: { balance: 50 }, from }, "credits")).toEqual({ text: "50 credits left to try it", tone: "muted" });
    expect(appStatus({ wallet: { balance: 0, empty: true } }, "credits").text).toBe("Not added yet");
    expect(appStatus({}, "credits")).toBeNull();
  });

  it("Home shows the first steps or one line of them, not the Settings checklist, and no second help footer", () => {
    const src = readFileSync(new URL("./AppHome.jsx", import.meta.url), "utf8");
    expect(src).toContain("<HomeSteps");
    expect(src).toContain("<NextStep");
    expect(src).not.toContain("<OnboardingChecklist");
    expect(src).not.toContain("Need help or looking for product guides?");
    expect(src).not.toContain("Manage plan");
    expect(src).not.toMatch(/C\.red/);
  });
});

import { homeActivity } from "./homeActivity";

describe("Home's live numbers", () => {
  const today = { replies_waiting: 3, approvals_waiting: 0, meetings_this_week: 2, calls_7d: 14, posts_to_approve: 1, posts_scheduled: 5, tasks_overdue: 1, tasks_today: 2,
    links: { replies: "#/leadgen/mail", posts_to_approve: "#/scheduler/plan", meetings: "#/voice/schedule", calls: "#/voice/logs" } };

  it("shows every number the server sent, each with the page it opens", () => {
    const a = homeActivity(today);
    expect(a.items.map((t) => t.key)).toEqual(["replies_waiting", "approvals_waiting", "posts_to_approve", "meetings_this_week", "calls_7d", "posts_scheduled", "tasks"]);
    expect(a.items[0]).toMatchObject({ value: "3", label: "replies waiting", href: "#/leadgen/mail", app: "leadgen" });
    expect(a.items[6].label).toBe("tasks due, 1 late");
    expect(a.byApp.voice.map((t) => t.label)).toEqual(["meetings this week", "calls in the last 7 days"]);
    expect(a.byApp.scheduler.map((t) => t.label)).toEqual(["post to approve", "posts lined up"]);
  });

  it("leaves out what the server didn't send", () => {
    const a = homeActivity({ posts_to_approve: 0, posts_scheduled: 0, links: {} });
    expect(Object.keys(a.byApp)).toEqual(["scheduler"]);
    expect(homeActivity(null).items).toEqual([]);
  });
});

describe("what needs you today", () => {
  const actions = { plugins: { voice: true }, items: [{ kind: "callback", lead_id: "a/1", title: "Call back: Harbour Lane", detail: "Planned for Wed" }, { kind: "meeting_outcome", meeting_id: "m", lead_id: "", title: "Record how it went" }, { kind: "warm", lead_id: "", title: "no link" }] };
  const today = { replies_waiting: 1, approvals_waiting: 2, posts_to_approve: 1, tasks_overdue: 1, tasks_today: 2, links: { replies: "#/leadgen/mail" } };

  it("lists the most pressing first, each with one button and somewhere to go", () => {
    const rows = homeTodo({ today, actions, empty: [{ id: "voice", name: "Voice", plans: "#/voice/subscription" }] });
    expect(rows.map((r) => r.what)).toEqual(["Top up Voice", "Reply to 1 email", "Call back: Harbour Lane", "Record how it went", "Do 3 campaign tasks", "Approve 2 emails", "Approve 1 post"]);
    expect(rows.every((r) => r.button && r.href.startsWith("#/"))).toBe(true);
    expect(rows[2].href).toBe("#/leadgen/lead/a%2F1");
    expect(rows[3].href).toBe("#/voice/schedule");
    expect(rows[4].why).toBe("1 is late.");
    expect(homeTodo({ today: null, actions: null })).toEqual([]);
    const h = renderToStaticMarkup(<TodoCard todo={rows} onGo={() => {}} />);
    expect(h.match(/ui-btn--primary/g)).toHaveLength(1); // only the first is green
  });

  it("only says you're caught up when the server answered", () => {
    expect(homeHeading([1, 2, 3])).toEqual({ title: "Three things need you today", line: "Start at the top." });
    expect(homeHeading([1]).title).toBe("One thing needs you today");
    expect(homeHeading([], { known: true }).title).toBe("You're all caught up");
    expect(homeHeading([], { known: false, hasApps: true }).title).toBe("Pick up where you left off");
    expect(homeHeading([]).title).toBe("Pick an app to get started");
  });

  it("offers shortcuts only into apps the company has", () => {
    expect(quickStart(["scheduler"]).map((q) => q.label)).toEqual(["Plan a post"]);
    expect(quickStart(["leadgen", "voice"]).map((q) => q.label)).toEqual(["Find leads", "Import a file", "New campaign", "Add a deal", "Call someone"]);
  });
});

describe("the first steps on Home", () => {
  const step = (key, done = false) => ({ key, label: key, done, go: `#/${key}` });
  const data = { steps: [step("company", true), step("plan", true), step("team"), step("search"), step("mailbox")] };

  it("inviting the team never holds up the rest", () => {
    expect(nextFirstStep(data.steps).key).toBe("search");
    expect(nextFirstStep([step("company", true), step("team")]).key).toBe("team");
    expect(nextFirstStep([step("company", true)])).toBeNull();
  });

  it("fill Home until they are done or skipped, but never hide what needs you today", () => {
    expect(homeMode({ onboarding: data })).toBe("steps");
    expect(homeMode({ onboarding: data, skipped: true })).toBe("today");
    expect(homeMode({ onboarding: data, todo: [{}] })).toBe("today");
    expect(homeMode({ onboarding: { steps: [step("team")] } })).toBe("today");
    expect(homeMode({ onboarding: null })).toBe("today"); // not an admin
  });

  it("show every step the server sends, in groups, with one green button", () => {
    const s = firstSteps({ steps: [...data.steps, step("new_one")] });
    expect(s).toMatchObject({ title: "Get your first campaign out", line: "2 steps done, 4 to go. Do the green one next.", percent: 33 });
    expect(s.groups.map((g) => [g.title, g.rows.length])).toEqual([["Set up", 3], ["Find and email", 2], ["More", 1]]);
    const h = renderToStaticMarkup(<HomeSteps data={data} onGo={() => {}} onSkip={() => {}} />);
    expect(h.match(/ui-btn--primary/g)).toHaveLength(1);
    ["Skip to Today", "2 of 5 steps done", "When you want more", "Import your own contacts"].forEach((x) => expect(h).toContain(x));
    expect(firstSteps({ steps: [step("company"), step("hours"), step("call")] }).title).toBe("Make your first call");
  });
});
