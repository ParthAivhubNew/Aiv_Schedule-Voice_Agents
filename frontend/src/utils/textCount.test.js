import { describe, expect, it } from "vitest";
import { countLabel, cutLabel, pasteCut } from "./textCount";

describe("the counter on a text box with a limit", () => {
  it("is there from the start on a prompt box, and says when it is full", () => {
    expect(countLabel(0, 600)).toEqual({ text: "0 of 600 characters", full: false });
    expect(countLabel(600, 600)).toEqual({ text: "600 of 600 characters: no room left", full: true });
    expect(countLabel(2100, 2000)).toEqual({ text: "2,100 of 2,000 characters: 100 too many", full: true });
  });
  it("waits on short names and on very long boxes, and never shows without a limit", () => {
    expect(countLabel(10, 80)).toBeNull();
    expect(countLabel(70, 80)).not.toBeNull();
    expect(countLabel(999, 10000)).toBeNull();
    expect(countLabel(5000, 10000)).not.toBeNull();
    expect(countLabel(50, -1)).toBeNull();
  });
  it("counts what a paste loses, allowing for the words it replaces", () => {
    expect(pasteCut({ length: 500, pasted: 300, max: 600 })).toBe(200);
    expect(pasteCut({ length: 500, selected: 500, pasted: 600, max: 600 })).toBe(0);
    expect(pasteCut({ length: 5, pasted: 900, max: -1 })).toBe(0);
    expect(cutLabel(200, 600)).toBe("200 characters were left out: this box holds 600");
  });
});
