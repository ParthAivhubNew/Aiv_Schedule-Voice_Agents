import { describe, expect, it } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ActionButtons } from "./OutcomeSheet";
import { activityCards, tileMissLine, wasLogged } from "./territoryLogic";

const yes = { state: "yes", reason: "ok" };
const row = (extra = {}) => ({ id: "b1", name: "Alpha Ltd", dnc: false, channels: { visit: yes, post: yes, call: yes, email: yes }, ...extra });
const lit = (html) => [...html.matchAll(/data-action="(\w+)" data-lit="true"/g)].map((m) => m[1]);

describe("Improvement 2.2: lit buttons, Do not contact beside Note, filters for everyone", () => {
  it("lights the buttons of what was logged on the business", () => {
    expect(wasLogged(row({ logged: ["note", "visit"] }), "note")).toBe(true);
    expect(wasLogged(row(), "note")).toBe(false);
    const html = renderToStaticMarkup(<ActionButtons row={row({ logged: ["letter", "note"] })} onAction={() => {}} />);
    expect(lit(html)).toEqual(["letter", "note"]);
    expect(html).toContain("a note is already logged");
  });

  it("puts a red Do not contact button after Note in the panel, and a lit label once marked", () => {
    const panel = renderToStaticMarkup(<ActionButtons row={row()} onAction={() => {}} onDnc={() => {}} />);
    expect(panel.indexOf("tr-dnc\"")).toBeGreaterThan(panel.indexOf('data-action="note"'));
    expect(renderToStaticMarkup(<ActionButtons row={row()} onAction={() => {}} />)).not.toContain("tr-dnc\"");
    const marked = renderToStaticMarkup(<ActionButtons row={row({ dnc: true })} onAction={() => {}} onDnc={() => {}} />);
    expect(marked).toContain("class=\"tr-dnc-on\"");
    expect(marked).not.toContain('class="ui-btn ui-btn--secondary ui-btn--sm tr-dnc"');
  });

  it("offers Has notes, Follow-up set and Do not contact as filters with their counts", () => {
    const ids = activityCards({ visited: 1, wrote: 2, noted: 3, follow_up_set: 1, dnc: 5 }).map((c) => [c.id, c.count]);
    expect(ids).toEqual([["visited", 1], ["wrote", 2], ["noted", 3], ["follow_up_set", 1], ["dnc", 5]]);
    expect(tileMissLine("noted", { all: 9 })).toContain('"Has notes"');
  });
});
