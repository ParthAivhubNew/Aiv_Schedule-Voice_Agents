import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ListPicker } from "./ListPicker";
import { PeopleTable } from "./FindLeadsParts";
import { campaignQuestion, freeListName, orderedLists, trimPeople } from "./listPickerLogic";
import { summaryRows } from "./summaryLogic";

vi.mock("./Notes", () => ({ NotesButton: () => null, LatestNote: () => null, NotesTab: () => null, useNotes: () => ({ notes: [] }) }));

const lists = [{ id: "a", name: "Old", ids: ["1"], updated_at: "2026-12-01" }, { id: "b", name: "New", ids: ["1", "2"], updated_at: "2026-12-20" }, { id: "c", name: "Mine", ids: [], updated_at: "2026-11-01" }];
const co = (id, more = {}) => ({ id, name: `Co ${id}`, profile: "full", ...more });
const person = (id, company, more = {}) => ({ id, name: id, first_name: id, last_name: "Lee", role: "Director", company, ...more });

describe("the list a campaign is for", () => {
  it("shows the one chosen list and where it came from, not every list", () => {
    const html = renderToStaticMarkup(<ListPicker lists={lists} value="b" onChange={() => {}} from="just made from Find Leads" />);
    expect(html).toContain("New");
    expect(html).toContain("just made from Find Leads");
    expect(html).toContain("Change");
    expect(html).not.toContain("Old");
  });
  it("puts the chosen list first, then the latest", () => {
    expect(orderedLists(lists, "c").map((l) => l.id)).toEqual(["c", "b", "a"]);
    expect(orderedLists(lists, "", "ol").map((l) => l.id)).toEqual(["a"]);
  });
  it("never reuses a name, so a campaign can't pick up an older list's companies", () => {
    expect(freeListName("new", lists)).toBe("new (2)");
    expect(freeListName("Fresh", lists)).toBe("Fresh");
  });
});

describe("starting a campaign from ticked rows", () => {
  it("says who has only the company email", () => {
    const q = campaignQuestion({ people: true, rows: [{ email: "ann@x.co" }, { email: "info@x.co" }, { email: "" }], personal: ["ann@x.co", "", ""] });
    expect(q.title).toBe("Start a campaign with 3 people");
    expect(q.body).toContain("1 of 3 have a personal email");
    expect(q.body).toContain("1 has only the company email");
    expect(q.body).toContain("1 has no email");
  });
  it("names a list of one after the company", () => {
    expect(campaignQuestion({ rows: [{ name: "Acme", email: "a@b.c" }] }).name).toBe("Acme");
  });
});

describe("the People tab", () => {
  it("shows three people per company until it is opened", () => {
    const all = ["a", "b", "c", "d", "e"].map((x) => person(x, co("1"))).concat(person("z", co("2")));
    expect(trimPeople(all, new Set()).shown).toHaveLength(4);
    expect(trimPeople(all, new Set()).more).toEqual({ 1: 2 });
    expect(trimPeople(all, new Set(["1"])).shown).toHaveLength(6);
  });
  const draw = (p, more = {}) => renderToStaticMarkup(<PeopleTable rows={[p]} more={more} onMore={() => {}} isSaved={() => false} onSave={() => {}} />);
  it("labels the company email, offers the personal one, and has no Full badge", () => {
    const html = draw(person("ann", co("1", { email: "info@x.co" })), { 1: 8 });
    expect(html).toContain("Company email: info@x.co");
    expect(html).toContain("Find personal email");
    expect(html).not.toContain(">Full<");
    expect(html).toContain("Show 8 more at Co 1");
  });
  it("shows an email already paid for instead of the button", () => {
    const html = draw(person("ann", co("1", { email: "info@x.co" }), { work_email: "ann@x.co" }));
    expect(html).toContain("ann@x.co");
    expect(html).not.toContain("Find personal email");
  });
  it("marks the summary's email as the company's when it is", () => {
    const profile = { best_contact: { name: "Ann Lee", email: "" }, contact: { email: { value: "info@x.co", source: "x" } } };
    expect(summaryRows({ profile }).email.company).toBe(true);
    expect(summaryRows({ profile: { ...profile, best_contact: { name: "Ann Lee", email: "ann@x.co" } } }).email.company).toBeUndefined();
  });
});
