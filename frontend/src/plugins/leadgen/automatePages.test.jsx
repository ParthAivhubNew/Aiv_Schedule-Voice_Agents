import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: {}, apiRequest: () => new Promise(() => {}) }));
vi.mock("../../hub/GlobalAssistant", () => ({ GlobalAssistant: () => null })); // it loads the map, which needs a browser

import { FormsOverview } from "./InboundForms";
import { CallQuestions, ConnectSite, RecentVisits } from "./SiteVisitors";
import { formsNext, meetingsAhead, meetingsNext, territoryNext, visitorsNext } from "./pageNext";
import { LoggedFilter } from "./territory/TerritoryView";
import { workflowNext } from "../../workflows/workflowModel";
import { Examples } from "../../workflows/WorkflowsPage";

const html = (el) => renderToStaticMarkup(el);
const noop = () => {};
const form = (id, more) => ({ id, name: `Form ${id}`, status: "published", dirty: false, submissions: 4, pending: 0, fields: [{}], updated_at: "2026-12-29T10:00:00Z", public_key: id, ...more });

describe("one next step on each page", () => {
  it("Meetings: open some days, then share the link while nothing is booked", () => {
    expect(meetingsNext({ openDays: 0, ahead: 0, canEdit: true })).toMatchObject({ go: "times" });
    expect(meetingsNext({ openDays: 0, ahead: 0, canEdit: false })).toBeNull();
    expect(meetingsNext({ openDays: 5, ahead: 0, canEdit: true })).toMatchObject({ go: "link" });
    expect(meetingsNext({ openDays: 5, ahead: 2, canEdit: true })).toBeNull();
  });
  it("Forms: answers being checked, unpublished edits, a draft, then a form nobody answered", () => {
    const waiting = form("w", { pending: 2 }); const edited = form("e", { dirty: true }); const draft = form("d", { status: "draft" }); const quiet = form("q", { submissions: 0 });
    expect(formsNext([quiet, draft, edited, waiting])).toMatchObject({ go: "answers", id: "w" });
    expect(formsNext([quiet, draft, edited])).toMatchObject({ go: "open", id: "e" });
    expect(formsNext([quiet, draft])).toMatchObject({ go: "open", id: "d" });
    expect(formsNext([quiet])).toMatchObject({ go: "copy", id: "q" });
    expect(formsNext([form("a")])).toBeNull();
  });
  it("Website visitors: a named visitor first, then the code when nothing is counted", () => {
    const site = { domains: ["a.co.uk"], snippet: "<script>" };
    expect(visitorsNext({ domains: [] }, { known: [], page_views: 0 })).toBeNull();
    expect(visitorsNext(site, { known: [], page_views: 0 })).toMatchObject({ go: "copy" });
    expect(visitorsNext(site, { known: [{ lead_id: "l1", company: "Kerb", views: 1 }], page_views: 3 })).toMatchObject({ go: "lead", id: "l1" });
    expect(visitorsNext(site, { known: [], page_views: 3 })).toBeNull();
  });
  it("My territory: the first business not contacted today", () => {
    expect(territoryNext({ rows: [{ id: "1", name: "A", contacted: true }, { id: "2", name: "B" }] })).toMatchObject({ id: "2", what: "Next: contact B." });
    expect(territoryNext({ rows: [{ id: "1", name: "A", contacted: true }] })).toBeNull();
    expect(territoryNext(null)).toBeNull();
  });
  it("Workflows: one that failed, then switching the first one on", () => {
    const w = (id, enabled, stats = {}) => ({ id, name: id, enabled, stats });
    expect(workflowNext([w("a", true), w("b", true, { failed: 1 })])).toMatchObject({ id: "b" });
    expect(workflowNext([w("a", false)])).toMatchObject({ id: "a", what: "Next: switch on a." });
    expect(workflowNext([w("a", true), w("b", false)])).toBeNull();
    expect(workflowNext([])).toBeNull();
  });
});

describe("the pages keep what they had", () => {
  it("Forms: numbers, filters, search, columns and row actions", () => {
    const h = html(<FormsOverview forms={[form("a", { pending: 1 }), form("b", { status: "draft" })]} create={noop} open={noop} reload={noop} />);
    ["See answers", "Being checked", "1 draft", "Search forms", "Create form", "Copy link", "More for Form a", "Last changed", "Tick every form shown"].forEach((x) => expect(h).toContain(x));
    expect(html(<FormsOverview forms={[]} create={noop} open={noop} reload={noop} />)).toContain("Turn website enquiries into leads");
  });
  it("Website visitors: sites, code, named visitors and questions", () => {
    const site = html(<ConnectSite tracker={{ domains: ["a.co.uk"], snippet: "code-here" }} domains="a.co.uk" setDomains={noop} onSave={noop} onCopy={noop} />);
    ["Save sites", "Copy code", "code-here", "No IP address is kept"].forEach((x) => expect(site).toContain(x));
    const seen = html(<RecentVisits visits={{ page_views: 9, anonymous_visitors: 3, known: [{ lead_id: "l", company: "Kerb", email: "a@kerb.uk", views: 2, pages: ["/prices"], last_at: "2026-12-29T10:00:00Z" }] }} onOpenLead={noop} />);
    ["Page views", "Visitors without a name", "Kerb", "/prices", "Open lead"].forEach((x) => expect(seen).toContain(x));
    expect(html(<CallQuestions asked={{ calls: 1, days: 90, topics: [], questions: [{ question: "How much?", topic: "Pricing", calls: 1 }] }} />)).toContain("How much?");
  });
  it("Meetings: only meetings still to come, soonest first, without cancelled ones", () => {
    const m = (id, date, status = "booked") => ({ id, date, time: "10:00", status });
    expect(meetingsAhead([m("late", "2027-01-05"), m("old", "2026-12-01"), m("off", "2027-01-02", "cancelled"), m("soon", "2027-01-03")], Date.parse("2026-12-30T09:00")).map((x) => x.id)).toEqual(["soon", "late"]);
  });
  it("My territory: every logged filter with its count", () => {
    const h = html(<LoggedFilter counts={{ visited: 1200, noted: 3 }} active="noted" onPick={noop} />);
    ["Visited (1,200)", "Has notes (3)"].forEach((x) => expect(h).toContain(x));
  });
  it("Workflows: four examples, and a way to the rest", () => {
    const h = html(<Examples list={["a", "b", "c", "d", "e"].map((id) => ({ id, name: `Example ${id}` }))} onUse={noop} onAll={noop} />);
    expect(h).toContain("Example d");
    expect(h).not.toContain("Example e");
    expect(h).toContain("See all 5 examples");
  });
});
