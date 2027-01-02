import { describe, expect, it } from "vitest";
import { nextMove, nextTarget, summaryRows } from "./summaryLogic";

describe("the Summary tab rows", () => {
  it("prefers the saved email over the register's and carries the checked date", () => {
    const rows = summaryRows({
      profile: { best_contact: { name: "LEE, Ann", role: "director", email: "ann@register.example", source: "register" }, mine: { email: "hello@bright.example", checks: { email: "verified", checked_at: "2026-11-03T10:00:00Z" } } },
      account: null,
    });
    expect(rows.email).toEqual({ value: "hello@bright.example", source: "Your file", checked: "3 Nov 2026" });
  });

  it("says Web or Found by us for a value we filled in", () => {
    const rows = summaryRows({ profile: null, account: { email: "a@b.co.uk", phone: "0113 496 0000", found: { filled: [{ field: "email", how: "web" }, { field: "phone", how: "check" }] }, verification: { phone: { verified: true }, checked_at: "2026-11-04T09:00:00Z" } } });
    expect(rows.email.source).toBe("Web");
    expect(rows.phone).toEqual({ value: "0113 496 0000", source: "Found by us", checked: "4 Nov 2026" });
  });

  it("falls back to the register's director when nobody is saved", () => {
    const rows = summaryRows({ profile: { best_contact: { name: "LEE, Ann", role: "director", email: "", source: "register" }, fit: { score: 72, reasons: ["x"] } }, account: null });
    expect(rows.who).toEqual({ name: "Ann Lee", role: "director", source: "Register" });
    expect(rows.email).toBeNull();
    expect(rows.fit.score).toBe(72);
  });

  it("uses the saved row's next step and points each step at a tab", () => {
    const rows = summaryRows({ profile: { next_action: { key: "find", label: "Find a contact" } }, account: { next_step: { key: "call", label: "Call Ann" } } });
    expect(rows.next.key).toBe("call");
    expect(nextTarget({ key: "find" }).tab).toBe("research");
    expect(nextTarget({ key: "skip" })).toBeNull();
  });
});

describe("the website row", () => {
  it("takes the saved website, else the one on the company page, and links to it", () => {
    expect(summaryRows({ account: { website: "acme.co.uk" } }).website).toMatchObject({ value: "acme.co.uk", href: "https://acme.co.uk" });
    const fromProfile = summaryRows({ profile: { contact: { website: { value: "https://taxivo.co.uk", source: "register" } } } }).website;
    expect(fromProfile.href).toBe("https://taxivo.co.uk");
    expect(summaryRows({ profile: { contact: { website: { value: "", source: "missing" } } } }).website).toBeNull();
  });
});

describe("the Summary names a saved value's source the way the Overview and the Find Leads row do", () => {
  it("uses the recorded source when there is one", () => {
    const rows = summaryRows({ profile: null, account: { phone: "0118 958 1956", email: "info@berkstaxonline.com", field_sources: { phone: "web", email: "scrape" } } });
    expect(rows.phone.source).toBe("Web search");
    expect(rows.email.source).toBe("Directory data");
  });
});

describe("a saved contact whose name needs checking", () => {
  it("shows the register's full name, or carries the note when the register cannot settle it", () => {
    const saved = { contact_name: "Nigel David" };
    expect(summaryRows({ account: { ...saved, contact_check: { code: "incomplete", suggest: "Nigel Meeking", text: "x" } } }).who).toEqual({ name: "Nigel Meeking", role: "", source: "Your file" });
    expect(summaryRows({ account: { ...saved, contact_check: { code: "email_mismatch", suggest: "", text: "x" } } }).who.check.text).toBe("x");
    const noSurname = { contact_name: "Nigel", registry_contact: { name: "Anna Holm", role: "director" }, contact_check: { code: "no_surname", suggest: "", text: "x" } };
    expect(summaryRows({ account: noSurname }).who).toMatchObject({ name: "Anna Holm", source: "Register", check: { code: "no_surname" } });
  });
});

describe("what the green box at the top of the drawer offers", () => {
  const email = { key: "email", label: "Add to a campaign", why: "There is an email we can write to." };
  const find = { key: "find", label: "Find a contact", why: "None yet." };
  it("saves a new company first, when it can be saved", () => {
    expect(nextMove({ next: email, saved: false, canSave: true })).toMatchObject({ act: "save", button: "Save" });
    expect(nextMove({ next: email, saved: false })).toMatchObject({ act: "", button: "" });
  });
  it("adds a saved one to a campaign, but never a second time", () => {
    expect(nextMove({ next: email, saved: true })).toMatchObject({ act: "add", button: "Add" });
    expect(nextMove({ next: email, saved: true, campaign: { id: "j", name: "Leeds" } })).toMatchObject({ act: "campaign", why: "It is in Leeds." });
  });
  it("opens the tab where the rest is done, and has no button when there is nothing to do", () => {
    expect(nextMove({ next: find, saved: true })).toMatchObject({ act: "tab", tab: "research", button: "Open" });
    expect(nextMove({ next: { key: "wait", label: "Wait for a reply", why: "x" }, saved: true })).toMatchObject({ act: "", button: "" });
    expect(nextMove({ next: { key: "none", label: "", why: "This one is finished." }, saved: false, canSave: true })).toMatchObject({ title: "This one is finished.", button: "" });
    expect(nextMove({ next: null, saved: true, loading: true }).title).toBe("Reading…");
  });
});
