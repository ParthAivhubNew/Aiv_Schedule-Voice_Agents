import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it } from "vitest";
import { PickOptions } from "./PickOptions";

beforeAll(() => { globalThis.document = { querySelector: () => null }; }); // no anchor on the page: the panel is centred

const draw = (options) => renderToStaticMarkup(<PickOptions kind="website" company="Acme Ltd" options={options} anchorKey="none" onPick={() => {}} onClose={() => {}} onRetry={() => {}} />);

describe("when a lookup is not sure", () => {
  it("keeps the text box hidden behind a button, with and without suggestions", () => {
    const none = draw([]);
    expect(none).toContain("Add details");
    expect(none).not.toContain("<textarea");
    const some = draw([{ value: "https://acme.co.uk", score: 60, label: "Likely", sources: [] }]);
    expect(some).toContain("Search again with details");
    expect(some).not.toContain("<textarea");
  });

  it("selects the best match and offers one clear action", () => {
    const html = draw([{ value: "https://www.facebook.com/acme", title: "Acme", label: "Likely", reasons: ["Name matches"], sources: [] }, { value: "https://www.facebook.com/acme2", label: "Possible", sources: [] }]);
    expect(html).toContain("Use this page");
    expect(html).toContain("Name matches");
    expect(html).toContain("Likely match");
    expect(html).toMatch(/checked=""/);
    expect(html).toContain("None of these");
    expect(html).not.toContain("Paste the link");
  });

  it("offers pasting a link only when it can be saved", () => {
    const html = renderToStaticMarkup(<PickOptions kind="facebook" company="Acme" options={[]} anchorKey="none" onPick={() => {}} onClose={() => {}} onPaste={() => {}} />);
    expect(html).toContain("Paste the link");
  });

  it("sends nobody to a prepared Google search", () => {
    const html = draw([]);
    expect(html).not.toContain("google.com");
    expect(html).not.toContain("Where to look");
    expect(html).not.toContain("Look here");
  });
});
