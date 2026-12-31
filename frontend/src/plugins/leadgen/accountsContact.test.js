import { describe, expect, it } from "vitest";
import { contactFor, emailFor, phoneFor } from "./AccountsViews";
import { leadsFromList } from "./CampaignWizard";
import { openPicks, researchFound, shownContact } from "./accounts/accountsLogic";

const researched = {
  contact_name: "", email: "info@jjx.co.uk",
  research: { team: [], people: [], email_contacts: [], emails: ["info@jjx.co.uk", "sales@jjx.co.uk", "ellis.blackham@jjx.co.uk", "ali.karim@jjx.co.uk"] },
};

describe("what a saved company shows for contact and email", () => {
  it("uses what is saved on the company first", () => {
    expect(contactFor({ ...researched, contact_name: "Ann Lee", contact_title: "MD" })).toEqual({ text: "Ann Lee", title: "MD", fromResearch: false });
    expect(emailFor(researched)).toEqual({ text: "info@jjx.co.uk", fromResearch: false });
  });

  it("falls back to a person the research found, with their title", () => {
    const a = { contact_name: "", research: { team: [{ name: "Adam Bull", title: "Director", email: "" }], emails: [] } };
    expect(contactFor(a)).toEqual({ text: "Adam Bull", title: "Director", fromResearch: true });
  });

  it("shows a named mailbox when no person was named, never a role inbox like info@ or sales@", () => {
    expect(contactFor(researched)).toEqual({ text: "ellis.blackham@jjx.co.uk", title: "", fromResearch: true });
    expect(contactFor({ contact_name: "", research: { emails: ["info@jjx.co.uk", "sales@jjx.co.uk"] } })).toBeNull();
  });

  it("never shows, calls or emails a phone or email research found but did not save; offers it as not saved yet instead", () => {
    const a = { email: "", phone: "", research: { emails: ["hello@x.co.uk"], phones: ["0113 550 0102"] } };
    expect(emailFor(a)).toBeNull();
    expect(phoneFor(a)).toBeNull();
    expect(researchFound(a, "email")).toEqual({ text: "hello@x.co.uk", fromResearch: true });
    expect(researchFound(a, "phone")).toEqual({ text: "0113 550 0102", fromResearch: true });
    expect(emailFor({ email: "" })).toBeNull();
    expect(contactFor({ contact_name: "" })).toBeNull();
  });

  it("while Enrich waits for a choice between several numbers, none of them is offered", () => {
    // Priory Park Hair Salon, Newcastle-under-Lyme: the first number its research found is a Newcastle upon Tyne salon's.
    const a = { phone: "", research: { phones: ["01912366227", "01782 642470"] },
      verification: { fixes: [{ kind: "pick", field: "phone", applied: false, options: [{ value: "01912366227" }, { value: "01782 642470" }] }] } };
    expect(openPicks(a)).toEqual({ phone: 2 });
    expect(researchFound(a, "phone")).toBeNull();
    expect(phoneFor(a)).toBeNull();
    const chosen = { ...a, phone: "01782 642470", verification: { fixes: [{ ...a.verification.fixes[0], applied: true }] } };
    expect(openPicks(chosen)).toEqual({});
    expect(phoneFor(chosen)).toEqual({ text: "01782 642470", fromResearch: false });
  });
});

describe("a contact whose name needs checking", () => {
  const david = { contact_name: "Nigel David", email: "nigel.meeking@norsk.example" };

  it("shows the full name when the register settles it", () => {
    expect(contactFor({ ...david, contact_check: { code: "incomplete", suggest: "Nigel Meeking", text: "x" } })).toEqual({ text: "Nigel Meeking", title: "", fromResearch: false });
  });

  it("marks a name the email does not match, and never greets by it in a campaign", () => {
    const a = { ...david, id: "1", name: "Norsk", contact_check: { code: "email_mismatch", suggest: "", text: "x" } };
    expect(shownContact(a).check.code).toBe("email_mismatch");
    expect(leadsFromList([a])[0]).toMatchObject({ first_name: "", last_name: "" });
  });

  it("shows the register's contact in place of a name with no surname, but still greets by the saved one", () => {
    const a = { id: "1", contact_name: "Nigel", email: "nigel@norsk.example", registry_contact: { name: "Anna Holm", role: "director" }, contact_check: { code: "no_surname", suggest: "", text: "x" } };
    expect(shownContact(a)).toMatchObject({ text: "Anna Holm", fromRegister: true, check: { code: "no_surname" } });
    expect(leadsFromList([a])[0].first_name).toBe("Nigel");
  });

  it("skips a researched person with no surname, and never turns an email address into a first name", () => {
    expect(contactFor({ contact_name: "", research: { people: [{ name: "Nigel" }, { name: "Anna Holm", role: "CEO" }] } }).text).toBe("Anna Holm");
    expect(leadsFromList([{ ...researched, id: "2", name: "JJX" }])[0]).toMatchObject({ first_name: "", last_name: "" });
  });
});
