import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SummaryTab } from "./SummaryParts";

const render = (props) => renderToStaticMarkup(<SummaryTab profile={null} account={null} loading={false} error="" onGoTab={() => {}} companyId="c1" {...props} />);

describe("Summary tab for a contact the register holds but has not opened", () => {
  it("shows Held with a Reveal button, not 'Not found yet'", () => {
    const html = render({ closed: { email: true, phone: true, website: true }, onReveal: () => {} });
    expect(html).toContain("Held");
    expect(html).toContain("Reveal");
    expect(html).not.toContain("Not found yet");
  });
  it("only the held contact gets the button", () => {
    const html = render({ closed: { email: true }, onReveal: () => {} });
    expect(html.match(/Reveal<\/button>/g)).toHaveLength(1);
    expect(html).toContain("Not found yet");
  });
  it("with nothing held it still says Not found yet", () => {
    const html = render({ closed: {}, onReveal: () => {} });
    expect(html).not.toContain("Held");
    expect(html).toContain("Not found yet");
  });
});

describe("the next step at the top of the Summary", () => {
  const withEmail = { next_action: { key: "email", label: "Add to a campaign", why: "There is an email we can write to." } };
  it("offers Save for a company that is not saved, and is not green beside a person's own button", () => {
    const html = render({ profile: withEmail, onSave: () => {} });
    expect(html).toContain("Next: save this company");
    expect(html).toContain("ui-btn--primary");
    expect(render({ profile: withEmail, onSave: () => {}, quietNext: true })).not.toContain("ui-btn--primary");
  });
  it("never tells you to add a company to the campaign it is already in", () => {
    const html = render({ account: { id: "a1", next_step: withEmail.next_action }, campaign: { id: "j", name: "Leeds" }, onCampaign: () => {} });
    expect(html).toContain("It is in Leeds.");
    expect(html).not.toContain("add to a campaign");
  });
});
