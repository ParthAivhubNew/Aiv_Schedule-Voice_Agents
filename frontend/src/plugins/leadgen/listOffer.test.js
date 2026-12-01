import { describe, expect, it } from "vitest";
import { isNewList, offersList } from "./listOffer";

describe("when the person is asked", () => {
  const list = (name, count, created) => ({ id: "l1", name, count, ...(created === undefined ? {} : { created }) });
  it("after every save into a named list, new or not", () => {
    expect(offersList({ list: list("Leeds", 90, false), added: 3 })).toBe(true);
    expect(offersList({ list: list("Leeds", 3, true), added: 3 })).toBe(true);
    expect(offersList({ list: list("Leeds", 5), added: 0, matched: 2 })).toBe(true);
  });
  it("not for Unsorted, Favourites or a save that put nothing in", () => {
    expect(offersList({ list: list("Unsorted", 3), added: 3 })).toBe(false);
    expect(offersList({ list: list("Leeds", 3), added: 0, matched: 0 })).toBe(false);
    expect(offersList(null)).toBe(false);
  });
  it("trusts the server's word on whether the list was made", () => {
    expect(isNewList({ list: list("Leeds", 90, true), added: 1 })).toBe(true);
    expect(isNewList({ list: list("Leeds", 3, false), added: 3 })).toBe(false);
  });
});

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
