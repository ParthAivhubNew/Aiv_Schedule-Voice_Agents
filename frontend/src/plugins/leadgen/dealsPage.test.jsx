import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: {} }));

import { AddDeal, DealBoard } from "./DealsView";
import { crmItems, dealNext, isLate, reportStats, wonFrom } from "./dealsLogic";

const now = new Date(2026, 11, 30, 9);
const deal = (id, stage, close_date = null, more = {}) => ({ id, lead_id: `l-${id}`, company: `Firm ${id}`, value: 1500, stage, close_date, source: "manual", ...more });
const stages = [{ id: "interested", label: "Interested" }, { id: "meeting", label: "Meeting booked" }, { id: "won", label: "Won" }, { id: "lost", label: "Lost" }];
const noop = () => {};

describe("the Deals page's next step", () => {
  it("is save a company, then add a deal, then settle the oldest late one", () => {
    expect(dealNext([], 0, now)).toMatchObject({ go: "find" });
    expect(dealNext([], 3, now)).toMatchObject({ go: "add" });
    expect(dealNext([deal("a", "interested", "2027-01-05")], 3, now)).toBeNull();
    const next = dealNext([deal("a", "interested", "2026-12-20"), deal("b", "meeting", "2026-12-01"), deal("c", "won", "2026-11-01")], 3, now);
    expect(next).toMatchObject({ go: "open", leadId: "l-b", what: "Next: check Firm b." });
    expect(next.why).toContain("1 more deal is past the date too");
  });
  it("a deal is late only after its day, and only while it is open", () => {
    expect(isLate(deal("a", "interested", "2026-12-30"), now)).toBe(false);
    expect(isLate(deal("a", "interested", "2026-12-29"), now)).toBe(true);
    expect(isLate(deal("a", "lost", "2026-12-29"), now)).toBe(false);
  });
});

describe("the Deals page", () => {
  it("says None yet when nothing is won, and where wins came from", () => {
    const report = { open_value: 4200, won_value: 0, won: 0, win_rate: null, avg_days_to_win: null, days: 90, won_by_source: [] };
    expect(reportStats(report).map((x) => x.value)).toEqual(["£4,200", "£0", "None yet", "None yet"]);
    expect(wonFrom(report)).toBe("");
    expect(wonFrom({ won_by_source: [{ source: "meeting", value: 900 }] })).toBe("Won from: meetings £900");
  });
  it("has every stage as a column, with the company, value, date and stage on each deal", () => {
    const h = renderToStaticMarkup(<DealBoard deals={[deal("a", "interested", "2026-12-20", { source: "meeting" })]} stages={stages} now={now} onMove={noop} />);
    ["Meeting booked", "Firm a", "£1,500", "from a meeting", "Was due", "20 Dec 2026", 'aria-label="Stage of Firm a"', "Nothing here yet."].forEach((w) => expect(h).toContain(w));
  });
  it("adds a deal with a company, a value and a date", () => {
    const h = renderToStaticMarkup(<AddDeal accounts={[{ id: "1", name: "Kerb Ltd" }]} draft={{ lead_id: "", value: "", close_date: "" }} setDraft={noop} onSave={noop} onCancel={noop} />);
    ["Kerb Ltd", "Value (£)", "Expected close", 'type="date"', "Save deal", "Cancel"].forEach((w) => expect(h).toContain(w));
  });
  it("keeps connect, send and disconnect in the Send to CRM menu", () => {
    const names = (p) => crmItems([{ provider: "hubspot", name: "HubSpot", ...p }], noop).map((x) => x.label);
    expect(names({ configured: false })).toEqual(["HubSpot: not available yet"]);
    expect(names({ configured: true })).toEqual(["Connect HubSpot"]);
    expect(names({ configured: true, connected: true })).toEqual(["Send to HubSpot now", "Disconnect HubSpot"]);
  });
});
