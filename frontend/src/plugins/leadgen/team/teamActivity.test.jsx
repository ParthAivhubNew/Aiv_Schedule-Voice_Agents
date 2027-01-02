import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../../api/apiClient", () => ({ api: {}, apiRequest: () => new Promise(() => {}) }));

import { TeamActivityBody } from "./TeamActivity";
import { COLUMNS, EMPTY_DATES, csvName, headline, hiddenColumns, lastActiveText, periodQuery, queryString, teamNext } from "./teamLogic";

const html = (el) => renderToStaticMarkup(el);
const esc = (s) => s.replace(/'/g, "&#x27;");
const noop = () => {};
const words = { champion: { label: "★ Champion this week", help: "Top" }, support: { label: "May need support", help: "Quiet" }, on_track: { label: "On track", help: "" } };
const row = (id, name, more = {}) => ({ id, name, districts: ["BN1"], last_signed_in: "2026-12-02T09:00:00", contacted: 0, visits: 0, calls: 0, letters: 0,
  email_permissions: 0, interested: 0, joined: 0, follow_ups_overdue: 0, flagged_calls: 0, badges: ["on_track"], ...more });
const data = {
  scope: "manager", banner: "View only. You can see each advisor's activity and list, but can't log, contact or change anything for them. Every view is recorded.",
  period: { key: "this_week", words: "this week", from: "2026-11-30", to: "2026-12-06" }, advisors: 2, badges: words, can_export: true, message: "",
  totals: { contacted: 7, visits: 5, calls: 2, letters: 1, email_permissions: 3, interested: 1, joined: 0, follow_ups_overdue: 2, flagged_calls: 1 },
  rows: [row("a", "Ann", { contacted: 5, visits: 4, flagged_calls: 1, badges: ["champion"] }), row("b", "Bob", { contacted: 2, badges: ["support"] })],
};
const body = (more = {}) => html(<TeamActivityBody data={data} error="" loading={false} period="this_week" from="" to="" onPeriod={noop} onFrom={noop} onTo={noop} onDownload={noop} now={new Date(2026, 11, 2, 12)} {...more} />);

describe("Team activity page", () => {
  it("shows the view-only banner, the headline, totals, one line per advisor and the badges", () => {
    const h = body();
    expect(h).toContain(esc(data.banner));
    expect(h).toContain("Your team · 2 advisors · this week");
    for (const c of COLUMNS) expect(h).toContain(c.label);
    expect(h).toContain(">Ann<");
    expect(h).toContain(">Bob<");
    expect(h).toContain("★ Champion this week");
    expect(h).toContain("May need support");
    expect(h).toContain("Download CSV");
    expect(h).toContain('aria-checked="true"');
  });
  it("has no banner for an admin and no download without export rights", () => {
    const h = body({ data: { ...data, scope: "admin", banner: "", can_export: false } });
    expect(h).not.toContain("View only.");
    expect(h).toContain("Everyone with a territory");
    expect(h).not.toContain("Download CSV");
  });
  it("says so when there are no advisors", () => {
    const h = body({ data: { ...data, advisors: 0, rows: [], message: "No advisors are assigned to you yet." } });
    expect(h).toContain("No advisors are assigned to you yet.");
    expect(h).not.toContain("Download CSV");
  });
  it("asks for both dates on Your dates", () => {
    const h = body({ period: "custom", from: "2026-11-01" });
    expect(h).toContain('type="date"');
    expect(h).toContain(EMPTY_DATES);
  });
  it("shows loading and errors", () => {
    expect(body({ data: null, loading: true })).toContain("Loading team activity");
    expect(body({ data: null, error: "Team activity is for administrators and regional managers." })).toContain('role="alert"');
  });
  it("has no action buttons for an advisor's businesses", () => {
    const h = body();
    for (const word of ["Log", "Visit</button>", "Call</button>", "Mark do not contact"]) expect(h).not.toContain(word);
  });
});

describe("Team activity's next step", () => {
  const totals = (more) => ({ ...data, totals: { ...data.totals, flagged_calls: 0, follow_ups_overdue: 0, ...more } });
  it("is calls to check, then overdue follow-ups, then someone who may need support", () => {
    expect(teamNext(data)).toMatchObject({ card: "flagged_calls", what: "Next: check 1 call." });
    expect(teamNext(totals({ follow_ups_overdue: 2 }))).toMatchObject({ card: "follow_ups_overdue", what: "Next: ask about 2 overdue follow-ups." });
    expect(teamNext(totals())).toMatchObject({ badge: "support", what: "Next: talk to Bob." });
    expect(teamNext({ ...totals(), scope: "self" })).toBeNull();
    expect(teamNext({ ...totals(), rows: [data.rows[0]] })).toBeNull();
    expect(teamNext(null)).toBeNull();
    expect(body()).toContain("Next: check 1 call.");
  });
  it("starts with fewer columns, but never hides the one a number was picked for", () => {
    expect(hiddenColumns("")).toContain("Letters");
    expect(hiddenColumns("letters")).not.toContain("Letters");
  });
  it("offers an area to give only to someone who can give one", () => {
    const none = { ...data, rows: [row("c", "Cy", { districts: [] })] };
    expect(body({ data: none })).toContain("No territory");
    expect(body({ data: none, onGiveArea: noop })).toContain("Give an area");
  });
});

describe("Team activity helpers", () => {
  it("builds the period query", () => {
    expect(periodQuery("this_week")).toEqual({ period: "this_week" });
    expect(periodQuery("custom", "2026-11-01", "")).toBeNull();
    expect(queryString(periodQuery("custom", "2026-11-01", "2026-11-30"))).toBe("period=custom&from=2026-11-01&to=2026-11-30");
  });
  it("words last active in days", () => {
    const now = new Date(2026, 11, 2, 12);
    expect(lastActiveText(null, now)).toBe("Never");
    expect(lastActiveText(new Date(2026, 11, 2, 8).toISOString(), now)).toBe("Today");
    expect(lastActiveText(new Date(2026, 11, 1, 8).toISOString(), now)).toBe("Yesterday");
    expect(lastActiveText(new Date(2026, 10, 25, 8).toISOString(), now)).toBe("7 days ago");
  });
  it("names the file and the headline", () => {
    expect(csvName(data)).toBe("team-activity-2026-11-30-to-2026-12-06.csv");
    expect(headline({ ...data, advisors: 1 })).toBe("Your team · 1 advisor · this week");
  });
});

describe("where a regional manager lands", () => {
  const src = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
  it("the Leads app keeps someone who is only a regional manager on Team activity, with no other menu items or assistant", () => {
    const s = src("../LeadGenerationPlugin.jsx");
    expect(s).toContain('if (managerOnly) return "team";');
    expect(s).toContain('managerOnly ? allNavItems.filter((item) => item.id === "team") : allNavItems');
    expect(s).toContain('if (managerOnly && view !== "team") setView("team");');
    expect(s).toContain("!managerOnly && view !== \"assistant\" ? <AssistantButton");
  });
  it("the app opens Leads on Team activity for them instead of Home", () => {
    expect(src("../../../App.jsx")).toContain('replaceHash("#/leadgen/team");');
  });
});

describe("My activity (Improvement 2.3): an advisor's own figures", () => {
  const own = { ...data, scope: "self", banner: "", advisors: 1, badges: {}, rows: [row("a", "Ann", { contacted: 5, visits: 4, badges: [] })],
    totals: { ...data.totals, contacted: 5, visits: 4 } };
  it("says You, shows the totals and no team table, badges or advisor search", () => {
    const h = body({ data: own });
    expect(headline(own)).toBe("You · this week");
    expect(h).toContain("You · this week");
    expect(h).toContain('aria-label="Your totals"');
    expect(h).not.toContain("<table");
    expect(h).not.toContain("Search advisors");
    expect(h).not.toContain("Champion");
  });
});
