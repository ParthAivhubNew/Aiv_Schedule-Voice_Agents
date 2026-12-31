import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/apiClient", () => ({ api: {} }));
vi.mock("./Notes", () => ({ NotesButton: () => null })); // it reads a live store that cannot be drawn to a string

import { ActionMenu, menuPlace } from "./ActionMenu";
import { AdminBar } from "./ListsAdmin";
import { bucket, nextInList, nextStepOf } from "./listLogic";
import { nextWords, RowActions } from "./accounts/ListNextStep";

const needs = { id: "n" }; // nothing known about it yet
const contacted = { id: "c", connection: { last_contact_at: "2026-12-01" } };
const other = { id: "o", email_route: { email: false, group: "reach_other_way" } };
const ready = {
  id: "r", email: "a@acme.co.uk", phone: "0113 496 0000", phone_screening: { status: "clear", ctps: false }, completeness: { pct: 100 },
  verification: { verdict: "verified", reasons: ["Company register: Active (checked live)"], email: { state: "verified" } },
};

describe("a list's next step", () => {
  it("is to add companies when it is empty, and to check details while any still miss something", () => {
    expect(nextStepOf([])).toBe("add");
    expect(nextStepOf(undefined)).toBe("add");
    expect(nextStepOf([contacted, needs])).toBe("check");
  });
  it("is just to open it when everyone was contacted or needs another way", () => {
    expect([contacted, other].map(bucket)).toEqual(["contacted", "other"]);
    expect(nextStepOf([contacted, other])).toBe("open");
  });
  it("is a campaign once everyone left to contact is ready", () => {
    expect(nextStepOf([ready, contacted])).toBe("campaign");
    expect(nextStepOf([ready, needs])).toBe("check");
  });
});

describe("menus on the Lists page", () => {
  it("stay on the screen: under the button, above it near the bottom, never past an edge", () => {
    const view = { width: 1000, height: 800 };
    expect(menuPlace({ top: 100, bottom: 136, right: 900 }, 5, view)).toEqual({ top: 140, left: 680 });
    expect(menuPlace({ top: 740, bottom: 776, right: 900 }, 5, view).top).toBe(740 - 190 - 4);
    expect(menuPlace({ top: 100, bottom: 136, right: 60 }, 5, view).left).toBe(8);
  });
  it("say they open a menu, and are not drawn with nothing in them", () => {
    const html = renderToStaticMarkup(<ActionMenu label="Import" items={[{ label: "Import a file", onClick() {} }, null]} />);
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).toContain("Import");
    expect(renderToStaticMarkup(<ActionMenu label="Import" items={[null, false]} />)).toBe("");
  });
  it("search stays in sight; grouping is one button that says whether it is on", () => {
    const bar = (group) => renderToStaticMarkup(<AdminBar q="" onQ={() => {}} sort={{ key: "edited", dir: "desc" }} onSort={() => {}} group={group} onGroup={() => {}} />);
    expect(bar(false)).toContain("Search lists or people");
    expect(bar(false)).toContain('aria-pressed="false"');
    expect(bar(true)).toContain('aria-pressed="true"');
    expect(bar(false)).toContain("Sorted by last edited, descending");
  });
});

describe("the next step inside an open list", () => {
  const checked = { id: "k", verification: { verdict: "verified", checked_at: "2026-12-01" } };
  it("offers a check only for companies that were never checked, so nobody pays twice", () => {
    expect(nextInList([needs, checked, ready])).toMatchObject({ step: "check", ids: ["n"], ready: 1 });
    expect(nextInList([checked, ready])).toMatchObject({ step: "campaign", ready: 1 });
    expect(nextInList([])).toMatchObject({ step: "add" });
    expect(nextInList([contacted, other])).toMatchObject({ step: "open" });
  });
  it("then points at what the rest still miss", () => {
    const next = nextInList([checked, contacted]);
    expect(next).toMatchObject({ step: "fix", ids: ["k"] });
    expect(nextWords(next)[0]).toBe("Next: sort out 1 company.");
    expect(nextWords(next)[1]).toContain("Most common: no email.");
  });
  it("says the cost comes first, and has no button when the green one above does the job", () => {
    expect(nextWords(nextInList([needs]))).toEqual(["Next: check 1 company.", "We confirm each company, email and phone. You see the cost before anything starts.", "Check details"]);
    expect(nextWords(nextInList([ready]))[2]).toBe("");
    expect(nextWords(nextInList([contacted]))).toBeNull();
  });
  it("greys out writing and calling when there is no email or phone", () => {
    const html = renderToStaticMarkup(<RowActions a={{ id: "x", name: "Acme" }} onOpen={() => {}} onReveal={() => {}} />);
    expect(html).toContain("No email yet");
    expect(html).toContain("No phone number yet");
    expect(html).not.toContain("to a list");
  });
});
