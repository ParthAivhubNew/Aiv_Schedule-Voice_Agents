import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SearchedMark } from "./SearchedMark";
import { searchedLabel, searchedOf } from "./searchedLogic";

describe("the researched mark", () => {
  it("is empty when nothing was ever searched", () => {
    expect(searchedOf({ name: "A" }, null)).toBeNull();
    expect(renderToStaticMarkup(<SearchedMark company={{ name: "A" }} />)).toBe("");
  });
  it("takes the newest date across the row and the saved company", () => {
    const info = searchedOf({ searched: { at: "2026-12-08T10:00:00Z", researched: true } }, { verification: { checked_at: "2026-12-09T10:00:00Z" } });
    expect(info.at).toBe("2026-12-09T10:00:00Z");
    expect(info.researched && info.checked).toBe(true);
    expect(searchedLabel(info)).toMatch(/^Researched 9 Dec/);
  });
  it("says Checked when only the company check ran", () => {
    expect(searchedLabel(searchedOf({ verification: { checked_at: "2026-12-09T10:00:00Z" } }))).toMatch(/^Checked 9 Dec/);
  });
  it("shows on a row", () => {
    expect(renderToStaticMarkup(<SearchedMark company={{ searched: { at: "2026-12-08T10:00:00Z", researched: true } }} />)).toContain("Researched 8 Dec");
  });
});
