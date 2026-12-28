import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { PinNote, PinStrip } from "./PinnedDays";
import { comingPins, usedPins } from "./pinDays";

vi.mock("./SocialWorkspace", () => ({ dayLabel: (d) => "D" + d.slice(-2) }));

describe("pinned days", () => {
  it("drops days that have passed and puts the earliest first", () => {
    expect(comingPins(["2027-01-02", "2026-12-03", "2026-12-31"], "2026-12-28")).toEqual(["2026-12-31", "2027-01-02"]);
  });

  it("finds only the pinned days that got a new post", () => {
    expect(usedPins(["2026-12-31", "2027-01-02"], [{ date: "2026-12-31" }, { date: "2026-12-30" }])).toEqual(["2026-12-31"]);
    expect(usedPins(["2026-12-31"], [])).toEqual([]);
  });

  it("shows three days and how many more, or nothing", () => {
    const days = ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05"];
    const strip = renderToStaticMarkup(<PinStrip days={days} onUnpin={() => {}} onClear={() => {}} />);
    expect(strip).toContain("D03");
    expect(strip).not.toContain("D04");
    expect(strip).toContain("+2 more");
    expect(renderToStaticMarkup(<PinStrip days={[]} />)).toBe("");
    expect(renderToStaticMarkup(<PinNote days={days} onToggle={() => {}} />)).toContain("D01, D02, D03 and 2 more");
    expect(renderToStaticMarkup(<PinNote days={days} off onToggle={() => {}} />)).toContain("ignores your pinned days");
  });
});
