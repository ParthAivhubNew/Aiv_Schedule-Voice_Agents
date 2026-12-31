import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GoogleGroupBody, googleGroupPlace } from "./GoogleGroup";

const result = { looked_for: "garages", place: "Langley, Slough", note: "Shown live from Google.", attribution: "Google", no_staff_figures: true,
  rows: [{ name: "Unlisted Motors", address: "1 High St SL3 8HA", phone: "+44 1753 000001", website: "javascript:alert(1)", maps_url: "https://maps.google.com/?cid=9" }] };

describe("the Google group under the results", () => {
  it("is offered for one named place, never for registered companies only", () => {
    expect(googleGroupPlace({ areas: ["Langley, Slough"], towns: ["Slough"] })).toBe("Langley, Slough");
    expect(googleGroupPlace({ towns: ["Slough"] })).toBe("Slough");
    expect(googleGroupPlace({ towns: ["Slough", "Leeds"] })).toBe("");
    expect(googleGroupPlace({ towns: ["Slough"], legal_form: "company" })).toBe("");
    expect(googleGroupPlace({})).toBe("");
  });
  it("says what it costs before it is opened", () => {
    expect(renderToStaticMarkup(<GoogleGroupBody place="Slough" price="1 credit" phase="idle" />)).toContain("Uses 1 credit");
  });
  it("is view only: nothing to tick, save, call or download", () => {
    const html = renderToStaticMarkup(<GoogleGroupBody phase="done" result={result} />);
    expect(html).toContain("Unlisted Motors");
    expect(html).toContain("Google gives no staff numbers");
    expect(html).not.toMatch(/checkbox|tel:|javascript:|>Save|Download|Export/);
  });
});
