import { describe, expect, it } from "vitest";
import { isNewList } from "./listOffer";

describe("a list made just now", () => {
  const list = (name, count) => ({ id: "l1", name, count });
  it("is new when it holds only what this save put in", () => {
    expect(isNewList({ list: list("Leeds", 40), added: 30, matched: 10 })).toBe(true);
  });
  it("is not new when it already had companies", () => {
    expect(isNewList({ list: list("Leeds", 90), added: 30, matched: 10 })).toBe(false);
  });
  it("never counts Unsorted or Favourites", () => {
    expect(isNewList({ list: list("Unsorted", 5), added: 5 })).toBe(false);
    expect(isNewList({ list: list("Favourites", 1), added: 1 })).toBe(false);
  });
  it("is not new when nothing was added", () => {
    expect(isNewList({ list: list("Leeds", 0), added: 0, matched: 0 })).toBe(false);
    expect(isNewList(null)).toBe(false);
  });
});
