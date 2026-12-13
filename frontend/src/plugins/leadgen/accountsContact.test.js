import { describe, expect, it } from "vitest";
import { contactFor, emailFor, phoneFor } from "./AccountsViews";
import { openPicks, researchFound } from "./accounts/accountsLogic";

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
