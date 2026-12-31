import React from "react";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Building2, ShieldAlert } from "lucide-react";
import { Banner, EmptyState, Pill, StatTile, Toast, Tooltip } from "./ui";
import { Pill as PortalPill } from "../adminPortal/ui";

// Plan 10, Phase 4 item 4: one tooltip, one empty state and one notice for every screen.
describe("shared building blocks", () => {
  it("a tooltip is a labelled button described by its card, closed until asked", () => {
    const closed = renderToStaticMarkup(<Tooltip trigger={<b>i</b>} label="What this is">The card text</Tooltip>);
    expect(closed).toContain("<button");
    expect(closed).toContain("aria-describedby");
    expect(closed).toContain('aria-expanded="false"');
    expect(closed).toContain("What this is");
    expect(closed).toMatch(/role="tooltip" style="position:absolute;width:1px/); // clipped, still read aloud
    const open = renderToStaticMarkup(<Tooltip trigger={<b>i</b>} defaultOpen>The card text</Tooltip>);
    expect(open).toContain('aria-expanded="true"');
    expect(open).toContain("box-shadow");
  });

  it("an empty state has its icon, words and actions", () => {
    const html = renderToStaticMarkup(<EmptyState icon={Building2} title="No lists yet" body="Search or import."><button type="button">Go</button></EmptyState>);
    expect(html).toContain("No lists yet");
    expect(html).toContain("Search or import.");
    expect(html).toContain("<button");
  });

  it("a notice carries its meaning in words and icon, and a problem is an alert", () => {
    expect(renderToStaticMarkup(<Banner tone="warn" icon={ShieldAlert} title="Limited">Two areas only.</Banner>)).toMatch(/role="status".*Limited.*Two areas only/);
    expect(renderToStaticMarkup(<Banner tone="bad">It failed.</Banner>)).toContain('role="alert"');
  });

  it("a pill looks the same in the apps and the staff portal, and a toast is a polite status", () => {
    expect(PortalPill).toBe(Pill);
    expect(renderToStaticMarkup(<Pill tone="good">Ready</Pill>)).toBe(renderToStaticMarkup(<Pill tone="green">Ready</Pill>));
    expect(renderToStaticMarkup(<Toast message="Saved." />)).toMatch(/role="status" aria-live="polite".*Saved\./);
    expect(renderToStaticMarkup(<Toast message="" />)).toBe("");
  });

  it("no client screen depends on the staff portal's code", () => {
    const root = new URL("../", import.meta.url).pathname;
    const files = [];
    const walk = (d) => readdirSync(d).forEach((f) => { const p = join(d, f); if (statSync(p).isDirectory()) { if (f !== "adminPortal" && f !== "node_modules") walk(p); } else if (/\.(jsx|js)$/.test(f) && !f.includes(".test.")) files.push(p); });
    walk(root);
    const borrowing = files.filter((p) => /from\s+["'][./]*adminPortal\//.test(readFileSync(p, "utf8"))).map((p) => relative(root, p));
    expect(borrowing).toEqual([]);
  });

  it("a stat tile has its name, number, unit and a line under it, and an alert one carries a red mark", () => {
    const html = renderToStaticMarkup(<StatTile label="Connect rate" value={42} unit="%" delta="+3 pts" />);
    expect(html).toMatch(/42%.*Connect rate.*\+3 pts/);
    expect(renderToStaticMarkup(<StatTile label="Failed" value={2} tone="alert" />)).toContain("--c-red");
  });

  it("a compact stat tile has no card frame, for a row of figures inside a card, and every figure looks the same", () => {
    const compact = renderToStaticMarkup(<StatTile compact label="Leads from posts" value="3" />);
    expect(compact).not.toContain("border");
    expect(renderToStaticMarkup(<StatTile compact label="Leads from posts" value="3" tone="accent" />)).toBe(compact);
    expect(renderToStaticMarkup(<StatTile label="Reach" value="1,200" />)).toContain("border");
  });

  it("a pill can carry a status dot that pulses for something happening now", () => {
    const live = renderToStaticMarkup(<Pill tone="green" dot pulse>Live</Pill>);
    expect(live).toContain("ui-pulse");
    expect(live).toContain('aria-hidden="true"');
    expect(renderToStaticMarkup(<Pill tone="slate" dot>Ended</Pill>)).not.toContain("ui-pulse");
    expect(renderToStaticMarkup(<Pill tone="ok">Good</Pill>)).toBe(renderToStaticMarkup(<Pill tone="green">Good</Pill>));
  });
});
