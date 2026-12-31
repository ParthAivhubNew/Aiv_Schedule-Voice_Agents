import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: { answerCheckPick: vi.fn(async () => ({})), chooseContact: vi.fn(async () => ({})) } }));
import { api } from "../../api/apiClient";
import { fromEnrich, noneAreRight, saveContactPick, waitingFor } from "./contactPicks";
import { ContactCard } from "./CompanyPageParts";
import { contactRows } from "./companyLogic";
import { PickOptions } from "./PickOptions";
import { SummaryTab } from "./SummaryParts";
import { ResearchTab } from "./accounts/ResearchFindings";
import { nextTarget } from "./summaryLogic";

const phones = ["01753 111111", "01753 222222", "01753 333333", "01753 444444"].map((value) => ({ value, account_id: "acc1", sources: ["https://endole.co.uk/x"], reasons: [] }));
const emails = [{ value: "info@hispec.co.uk", account_id: "acc1", sources: [], reasons: ["Its domain doesn't match the company's name"] }];
const missing = { value: "", source: "missing", label: "Not known yet" };

beforeEach(() => vi.clearAllMocks());

describe("choosing from what Enrich found", () => {
  it("saves an Enrich answer free, and a lookup's match through the priced route", async () => {
    await saveContactPick("biz1", "phone", phones[1]);
    expect(api.answerCheckPick).toHaveBeenCalledWith("acc1", { field: "phone", value: "01753 222222" });
    expect(api.chooseContact).not.toHaveBeenCalled();
    await saveContactPick("biz1", "phone", { value: "01753 9" });
    expect(api.chooseContact).toHaveBeenCalledWith("biz1", { kind: "phone", value: "01753 9", person: "" });
    await noneAreRight("phone", phones);
    expect(api.answerCheckPick).toHaveBeenLastCalledWith("acc1", { field: "phone", none: true });
    expect([fromEnrich(phones), fromEnrich([{ value: "x" }]), fromEnrich([])]).toEqual([true, false, false]);
  });

  it("lists every option in the side panel, never 'Not found yet' for that detail", () => {
    const html = renderToStaticMarkup(<SummaryTab profile={{ pending: { phone: phones, email: emails }, next_action: { key: "choose", label: "Choose the right phone or email", why: "Pick" } }} account={{ id: "acc1" }} companyId="biz1" onGoTab={() => {}} />);
    phones.forEach((p) => expect(html).toContain(p.value));
    expect(html).toContain("info@hispec.co.uk");
    expect(html).toContain("doesn&#x27;t match the company");
    expect(html).toContain("endole.co.uk");
    expect(html.match(/Not found yet/g)).toHaveLength(1); // only the website
    expect(html).not.toContain("Open: Choose");
    expect(nextTarget({ key: "choose" })).toBeNull();
  });

  it("lists them on the full page instead of offering a paid search", () => {
    const contact = { website: missing, phone: missing, email: missing };
    const html = renderToStaticMarkup(<ContactCard c={{ id: "biz1", contact, links: {}, pending: { phone: phones, email: emails } }} contacts={contactRows(contact)} points={null} busy="" waiting={{}} netBusy="" msg={{ text: "" }} onFind={() => {}} />);
    phones.forEach((p) => expect(html).toContain(p.value));
    expect(html).not.toMatch(/Look for this company(&#x27;|')s (phone|email)/);
    expect(html).toMatch(/Look for this company(&#x27;|')s website/);
  });

  it("shows all four in the pop-up, in words about numbers", () => {
    vi.stubGlobal("document", { querySelector: () => null });
    const html = renderToStaticMarkup(<PickOptions kind="phone" company="Hi-Spec" options={phones} enrich onPick={() => {}} onClose={() => {}} />);
    vi.unstubAllGlobals();
    phones.forEach((p) => expect(html).toContain(p.value));
    expect(html).toContain("Use this number");
    expect(html).toContain("Choosing is free");
  });

  it("reads the saved company's own check when it has no company record", () => {
    const account = { id: "a9", verification: { fixes: [{ kind: "pick", field: "email", options: [{ value: "a@b.co" }], applied: false }] } };
    expect(waitingFor("email", { account })).toEqual([{ value: "a@b.co", account_id: "a9" }]);
    expect(waitingFor("email", { account, profile: { pending: {} } })).toEqual([]);
  });
});

describe("research that was never checked against the company", () => {
  const account = { id: "a1", name: "HI-SPEC FACILITIES SERVICES LTD", researched_at: "2026-12-29T10:00:00Z", research: { overview: "Tavily is the real-time search engine.", talk: { points: ["Old point"] } } };
  const store = { improving: {}, researching: {} };
  it("is not shown", () => {
    const html = renderToStaticMarkup(<ResearchTab store={store} account={account} />);
    expect(html).not.toMatch(/Tavily|Old point|AI caller opens with/);
    expect(html).toContain("Research again to replace it");
  });
  it("is shown once proven", () => {
    const html = renderToStaticMarkup(<ResearchTab store={store} account={{ ...account, research: { overview: "Cleans offices in Slough.", proven: true } }} />);
    expect(html).toContain("Cleans offices in Slough.");
  });
});
