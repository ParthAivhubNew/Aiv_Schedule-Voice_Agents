import { describe, it, expect } from "vitest";
import { addTarget, chosenList, listChoices } from "./addTarget";

const lists = [{ id: "l1", name: "Internal", owner: "Ann" }, { id: "l2", name: "Internal", owner: "Bo" }, { id: "l3", name: "Leeds" }, { id: "v", name: "All", virtual: true }];

describe("addTarget", () => {
  it("uses the open list on the Lists page", () => expect(addTarget(lists, "l3", "lists")).toEqual({ id: "l3", name: "Leeds" }));
  it("is none on the overview, on all companies, off the Lists page or for a virtual list", () => {
    expect(addTarget(lists, "", "lists")).toBeNull();
    expect(addTarget(lists, "all", "lists")).toBeNull();
    expect(addTarget(lists, "l3", "saved_companies")).toBeNull();
    expect(addTarget(lists, "v", "lists")).toBeNull();
  });
  it("chosenList skips virtual lists", () => { expect(chosenList(lists, "v")).toBeNull(); expect(chosenList(lists, "l3").name).toBe("Leeds"); });
  it("tells same-named lists apart by owner", () => expect(listChoices(lists).map((l) => l.label)).toEqual(["Internal (Ann)", "Internal (Bo)", "Leeds"]));
});
