import { describe, expect, it } from "vitest";
import { feedProgress } from "./RegistryFeeds";

describe("RegistryFeeds progress helper", () => {
  it("calculates percentage and clamps completed parts", () => {
    expect(feedProgress({ parts: 33, parts_done: 11 })).toEqual({ parts: 33, done: 11, pct: 33 });
    expect(feedProgress({ parts: 33, parts_done: 40 })).toEqual({ parts: 33, done: 33, pct: 100 });
  });

  it("returns null pct when parts is zero or missing", () => {
    expect(feedProgress({ parts: 0, parts_done: 0 })).toEqual({ parts: 0, done: 0, pct: null });
    expect(feedProgress({})).toEqual({ parts: 0, done: 0, pct: null });
  });
});
