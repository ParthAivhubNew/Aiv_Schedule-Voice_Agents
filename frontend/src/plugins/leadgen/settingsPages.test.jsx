import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));

import { ProfileTabs } from "../../components/ProfileTabs";
import { BalanceCard, CostGrid, Estimator, Ledger, jobCredits } from "../../team/PlanCreditsParts";
import { ConnectorsView } from "./ConnectorsView";
import { MailboxCard, MailboxesView } from "./OutreachViews";
import { planNext, profileNext, sourcesNext, usersNext } from "./settingsNext";

const html = (el) => renderToStaticMarkup(el);
const noop = () => {};

describe("one next step on each Settings page", () => {
  it("Data sources: a source that failed comes before one that is out of date", () => {
    const list = [{ id: "a", name: "A", status: "stale", statusLabel: "Old" }, { id: "b", name: "B", status: "error", statusLabel: "Failed" }, { id: "c", name: "C", status: "connected" }];
    expect(sourcesNext(list)).toMatchObject({ id: "b", what: "Next: check B." });
    expect(sourcesNext([list[2]])).toBeNull();
  });
  it("Company profile: the first section not done, but not the one already open", () => {
    const states = { about: { done: true }, ideal: { done: false }, footer: null, lia: { done: false } };
    expect(profileNext(states, "about")).toMatchObject({ id: "ideal" });
    expect(profileNext(states, "ideal")).toBeNull();
    expect(profileNext({ about: null, ideal: null }, "about")).toBeNull(); // still loading
  });
  it("Plan: a failed payment, then low credits, and only what this account can do", () => {
    expect(planNext({ status: "past_due", canPay: true, wallet: { low: true }, canTopUp: true })).toMatchObject({ go: "card" });
    expect(planNext({ wallet: { empty: true }, canTopUp: true })).toMatchObject({ go: "topup" });
    expect(planNext({ wallet: { empty: true }, canTopUp: false })).toBeNull();
    expect(planNext({ wallet: {}, canTopUp: true })).toBeNull();
  });
  it("Users: a person with no role, then adding the first other person", () => {
    const me = { id: "1", name: "Me", is_admin: true };
    expect(usersNext([me, { id: "2", name: "Sam", roles: [] }], me)).toMatchObject({ go: "edit", what: "Next: give Sam a role." });
    expect(usersNext([me], me)).toMatchObject({ go: "add" });
    expect(usersNext([me, { id: "2", name: "Sam", roles: [{ id: "r" }] }], me)).toBeNull();
    expect(usersNext(null, me)).toBeNull();
  });
});

describe("the Settings pages keep what they had", () => {
  it("Data sources: every source in one table with its status, plus the filters", () => {
    const h = html(<ConnectorsView initialData={{ groups: [{ id: "g", label: "Official registers" }], kinds: [{ id: "k", label: "Company details" }], countsAt: "2026-12-01",
      connectors: [{ id: "a", name: "ICO", group: "g", status: "connected", statusLabel: "Connected", provides: ["k"] }, { id: "b", name: "Experian", group: "g", status: "coming_soon", statusLabel: "Not connected", askable: true, provides: ["k"] }] }} />);
    ["Official registers", "ICO", "Company details", "Details", "Ask for it", "Data they provide", "Search sources", "1 connected"].forEach((x) => expect(h).toContain(x));
  });
  it("Email accounts: one button for the state it is in, today's numbers and the domain settings", () => {
    const box = { id: "m", email: "sam@a.co.uk", status: "active", spf_verified: true, dkim_override: true, dkim_verified: false, dmarc_verified: true, mx_verified: true, today_campaign_sent: 1, campaign_quota: 40, today_warmup_sent: 0, warmup_quota: 5, today_replies: 0, today_bounced: 0, bounce_rate_7d: 0, setup: [{ key: "dkim", title: "DKIM", host: "x" }] };
    const h = html(<MailboxCard mailbox={box} run={noop} onViewSent={noop} />);
    ["Pause sending", "Sending without DKIM.", "Set up DKIM", "1 of 40", "Skipped", "sending pauses above 2%", "More for sam@a.co.uk"].forEach((x) => expect(h).toContain(x));
    expect(h).not.toContain("Settings to add for"); // the skipped step stays out of the way until asked for
    expect(html(<MailboxCard mailbox={{ ...box, status: "connected" }} run={noop} />)).toContain("Start warm-up");
    expect(html(<MailboxesView outreach={{ mailboxes: [], loading: false }} />)).toContain("Connect the email account you send from");
  });
  it("Company profile: each tab shows its state, and the open one says what it is for", () => {
    const h = html(<ProfileTabs intro="i" active="a" onChange={noop} next={<b>go</b>} sections={[{ id: "a", title: "About", purpose: "What AI may say", state: { done: true, label: "Done" } }, { id: "b", title: "Footer", purpose: "Your address", state: { done: false, label: "To do" } }]}>form</ProfileTabs>);
    ["1 of 2 done", "Done", "To do", "What AI may say.", "<b>go</b>", "form"].forEach((x) => expect(h).toContain(x));
    expect(h).not.toContain("Your address");
  });
  it("Plan: balance, prices with the estimate beside them, and the activity list", () => {
    const rates = { lead_email: { label: "Email found", credits: 5, unit: "email" }, check_email: { label: "Email check", credits: 2.5, unit: "company" } };
    expect(jobCredits([{ key: "lead_email", n: "3" }, { key: "check_email", n: 2 }, { key: "check_email", n: -4 }], rates)).toBe(20);
    const h = html(<CostGrid rates={rates} wallet="leadgen" plans={[{ id: "p", name: "Starter", credits: 100, priceUsdCents: 1000, currency: "gbp" }]}><Estimator rates={rates} balance={10} /></CostGrid>);
    ["Contact details", "Email found", "per email", "Money on Starter", "Estimate a job", "Add another"].forEach((x) => expect(h).toContain(x));
    expect(html(<BalanceCard w={{ label: "Leads", balance: 7, low: true, batches: [{ amount: 10, remaining: 7 }] }} buys="1 lead" onTopUp={noop} />)).toMatch(/7 credits left.*Top up.*Running low.*Of 10 added.*7 never expire/s);
    expect(html(<Ledger history={[{ id: 1, amount: -4, note: "Registry check", at: "2026-12-30T10:00:00" }]} />)).toContain("Registry check");
  });
});
