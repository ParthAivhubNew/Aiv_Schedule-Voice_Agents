import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Reach } from "./FindLeadsParts";

describe("D-14: the Website column shows the address", () => {
  it("shows a held website as a link to the site, never Held or an email link", () => {
    const html = renderToStaticMarkup(<Reach value="www.acme-plumbing.co.uk" kind="website" onFind={() => {}} />);
    expect(html).toContain('href="https://www.acme-plumbing.co.uk"');
    expect(html).toContain("acme-plumbing.co.uk");
    expect(html).not.toContain("mailto:");
    expect(html).not.toContain("Held");
  });

  it("keeps the source on hover", () => {
    const html = renderToStaticMarkup(<Reach value="https://acme.co.uk" kind="website" source="Companies House" onFind={() => {}} />);
    expect(html).toContain('title="From Companies House"');
    expect(html).toContain('href="https://acme.co.uk"');
  });
});
