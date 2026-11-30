import React from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ImportProgress, clock, timeLeft } from "./ImportProgress";

describe("import progress", () => {
  it("writes seconds and minutes", () => {
    expect(clock(42)).toBe("42s");
    expect(clock(125)).toBe("2m 05s");
  });
  it("says nothing about time left until there is enough to go on", () => {
    expect(timeLeft(0, 1000, 10)).toBe("");
    expect(timeLeft(100, 1000, 2)).toBe("");
    expect(timeLeft(1000, 1000, 50)).toBe("");
    expect(timeLeft(250, 1000, 10)).toBe("about 30s left");
  });
  it("shows the real count while saving", () => {
    const html = renderToStaticMarkup(<ImportProgress stage="saving" fileName="big.xlsx" done={500} total={2000} />);
    expect(html).toContain("500 of 2,000 saved (25%)");
    expect(html).toContain('aria-valuenow="25"');
  });
  it("tells people to keep the page open while reading", () => {
    expect(renderToStaticMarkup(<ImportProgress stage="reading" fileName="big.xlsx" />)).toContain("Keep this page open");
  });
});
