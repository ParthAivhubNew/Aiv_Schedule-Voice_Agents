import { describe, expect, it } from "vitest";
import { hiddenOf, toggleHide } from "./GridTools";

const fresh = { hidden: [], revealed: [], pinned: [], unpinned: [], widths: {}, names: {}, mode: "mine" };
const DEFAULTS = ["First seen via"];

describe("columns hidden by default", () => {
  it("starts with the default column hidden", () => {
    expect(hiddenOf(fresh, DEFAULTS)).toEqual(["First seen via"]);
    expect(hiddenOf(fresh, [])).toEqual([]);
  });
  it("turning a default column on is remembered, and turning it off again hides it", () => {
    const on = toggleHide(fresh, "First seen via", DEFAULTS);
    expect(hiddenOf(on, DEFAULTS)).toEqual([]);
    expect(on.revealed).toEqual(["First seen via"]);
    const off = toggleHide(on, "First seen via", DEFAULTS);
    expect(hiddenOf(off, DEFAULTS)).toEqual(["First seen via"]);
    expect(off.revealed).toEqual([]);
  });
  it("hiding any other column works as before and does not touch the default", () => {
    const hid = toggleHide(fresh, "Email", DEFAULTS);
    expect(hiddenOf(hid, DEFAULTS)).toEqual(["First seen via", "Email"]);
    expect(hiddenOf(toggleHide(hid, "Email", DEFAULTS), DEFAULTS)).toEqual(["First seen via"]);
  });
  it("the Default layout always starts from the table's own defaults", () => {
    expect(hiddenOf({ ...fresh, mode: "default", revealed: ["First seen via"], hidden: ["Email"] }, DEFAULTS)).toEqual(["First seen via"]);
  });
  it("a layout saved before this change still loads", () => {
    const old = { hidden: ["Email"], pinned: [], unpinned: [], widths: {}, names: {}, mode: "mine" };
    expect(hiddenOf(old, DEFAULTS)).toEqual(["First seen via", "Email"]);
    expect(toggleHide(old, "First seen via", DEFAULTS).revealed).toEqual(["First seen via"]);
  });
});
