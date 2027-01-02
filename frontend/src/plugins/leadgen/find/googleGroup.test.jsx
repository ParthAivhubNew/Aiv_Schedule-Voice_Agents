import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GoogleGroupBody, creditsUsedLine, googleGroupPlace } from "./GoogleGroup";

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
  it("shows the price on the button, and what was used once the list is open", () => {
    expect(renderToStaticMarkup(<GoogleGroupBody place="Slough" price="1 credit" phase="idle" />)).toMatch(/See what Google lists<span[^>]*> · 1 credit<\/span>/);
    expect(renderToStaticMarkup(<GoogleGroupBody phase="done" result={{ ...result, credits_charged: 1 }} />)).toContain("1 credit used for this list.");
    expect(renderToStaticMarkup(<GoogleGroupBody phase="done" result={{ ...result, credits_charged: 0 }} />)).toContain("No credits used this time.");
    expect(creditsUsedLine(2)).toBe("2 credits used for this list.");
  });
  it("asks for the kind the register does not record, and marks a place already in the results", () => {
    const idle = renderToStaticMarkup(<GoogleGroupBody place="Reading" special="Indian vegetarian" price="1 credit" phase="idle" />);
    expect(idle).toContain("Looking for Indian vegetarian ones in Reading?");
    expect(idle).toContain("No register records");
    const open = renderToStaticMarkup(<GoogleGroupBody phase="done" result={{ ...result, rows: [{ ...result.rows[0], on_register: true }] }} />);
    expect(open).toContain("also in the results above");
  });
  it("is view only: nothing to tick, save, call or download", () => {
    const html = renderToStaticMarkup(<GoogleGroupBody phase="done" result={result} />);
    expect(html).toContain("Unlisted Motors");
    expect(html).toContain("Google gives no staff numbers");
    expect(html).not.toMatch(/checkbox|tel:|javascript:|>Save|Download|Export/);
  });
});
