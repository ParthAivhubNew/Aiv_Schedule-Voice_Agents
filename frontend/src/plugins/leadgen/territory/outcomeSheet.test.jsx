import { describe, expect, it } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ActionButtons, OutcomeSheet, StatusChip } from "./OutcomeSheet";
import { PrivacyNote } from "./TerritoryView";
import { PRIVACY_NOTE } from "./territoryLogic";

const yes = { state: "yes", reason: "ok" };
const no = { state: "no", reason: "Number is on TPS" };
const row = (call, extra = {}) => ({ id: "b1", name: "Alpha Ltd", dnc: false, channels: { visit: yes, post: yes, call, email: yes }, ...extra });
const buttons = (html) => [...html.matchAll(/data-action="(\w+)"/g)].map((m) => m[1]);

describe("the four buttons (plan 17, C2)", () => {
  it("shows Call only when a call is allowed now", () => {
    expect(buttons(renderToStaticMarkup(<ActionButtons row={row(yes)} onAction={() => {}} />))).toEqual(["call", "visit", "letter", "note"]);
    expect(buttons(renderToStaticMarkup(<ActionButtons row={row(no)} onAction={() => {}} />))).toEqual(["visit", "letter", "note"]);
    expect(buttons(renderToStaticMarkup(<ActionButtons row={row({ state: "google", reason: "x" })} onAction={() => {}} />))).toEqual(["visit", "letter", "note"]);
    expect(buttons(renderToStaticMarkup(<ActionButtons row={row({ state: "google", reason: "x" })} liveNumber="+44 1273 999999" onAction={() => {}} />))).toContain("call");
  });
  it("leaves only Note on a do-not-contact business, and nothing when read-only", () => {
    expect(buttons(renderToStaticMarkup(<ActionButtons row={row(no, { dnc: true })} onAction={() => {}} />))).toEqual(["note"]);
    expect(renderToStaticMarkup(<ActionButtons row={row(yes)} canEdit={false} onAction={() => {}} />)).toBe("");
  });
  it("makes every button at least 44px high for a thumb", () => {
    const html = renderToStaticMarkup(<ActionButtons row={row(yes)} onAction={() => {}} />);
    expect(html.match(/min-height:44px/g)).toHaveLength(4);
  });
});

describe("the outcome sheet", () => {
  const choices = { outcomes: { call: [{ code: "no_answer", label: "No answer or not in" }, { code: "voicemail", label: "Left voicemail" }], note: [] },
    spoke_to_options: [{ code: "owner", label: "The owner" }] };
  it("asks who they spoke to and what happened on a call, with the server's outcomes", () => {
    const html = renderToStaticMarkup(<OutcomeSheet target={{ id: "b1", name: "Alpha Ltd" }} kind="call" choices={choices} onClose={() => {}} />);
    expect(html).toContain("Log a call");
    expect(html).toContain("Who did you speak to?");
    expect(html).toContain("Left voicemail");
    expect(html).toContain("Follow up");
  });
  it("asks only for the note and a follow-up on a note", () => {
    const html = renderToStaticMarkup(<OutcomeSheet target={{ id: "b1", name: "Alpha Ltd" }} kind="note" choices={choices} onClose={() => {}} />);
    expect(html).not.toContain("What happened?");
    expect(html).not.toContain("Who did you speak to?");
  });
  it("shows the lead status", () => {
    expect(renderToStaticMarkup(<StatusChip status={{ code: "interested", label: "Interested" }} />)).toContain("Interested");
    expect(renderToStaticMarkup(<StatusChip />)).toContain("New");
  });
});

describe("the privacy note (plan 17, C10)", () => {
  it("is one link, with its words in one constant", () => {
    const html = renderToStaticMarkup(<PrivacyNote />);
    expect(html).toContain("What&#x27;s recorded and who sees it");
    expect(html).toContain('aria-expanded="false"');
    const words = PRIVACY_NOTE.lines.join(" ");
    expect(words).toMatch(/regional manager and your organisation's administrators/);
    expect(words).toMatch(/don't track where you are/);
    expect(words).toMatch(/calls are never recorded/);
    expect(words).toMatch(/your own figures/);
  });
});
