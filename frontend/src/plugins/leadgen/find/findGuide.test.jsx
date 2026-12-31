import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { FindGuide, guideLine } from "./FindGuide";
import { StartCard } from "../../../hub/SidebarStart";

vi.mock("../../../api/apiClient", () => ({ api: {} }));

describe("what to do next", () => {
  it("follows what the person has done: tick, save, then check the list", () => {
    expect(guideLine({}).lead).toBe("Start here: tick the companies you like.");
    expect(guideLine({ people: true }).lead).toContain("people");
    expect(guideLine({ picked: 2, saved: true }).lead).toBe("Next: save them to a list.");
    expect(guideLine({ saved: true })).toMatchObject({ lead: "Saved. Next: check their details.", open: true });
  });

  it("offers the list only once something was saved, and can always be hidden", () => {
    expect(renderToStaticMarkup(<FindGuide />)).not.toContain("Open Lists");
    expect(renderToStaticMarkup(<FindGuide saved />)).toContain("Open Lists");
    expect(renderToStaticMarkup(<FindGuide />)).toContain("Hide");
  });

  it("the menu's card names the next unfinished step, and goes once all are done", () => {
    const html = renderToStaticMarkup(<StartCard data={{ steps: [{ label: "A", done: true }, { label: "Connect a mailbox", done: false }] }} />);
    expect(html).toContain("Next: Connect a mailbox");
    expect(html).toContain("1 of 2 steps done");
    expect(renderToStaticMarkup(<StartCard data={{ steps: [{ label: "A", done: true }] }} />)).toBe("");
    expect(renderToStaticMarkup(<StartCard data={null} />)).toBe("");
  });
});
