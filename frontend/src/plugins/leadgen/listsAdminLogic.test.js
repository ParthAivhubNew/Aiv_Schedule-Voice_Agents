import { describe, expect, it } from "vitest";
import { filterLists, groupByPerson, isMine, peopleOf, personLine, sortLists } from "./listsAdminLogic";

const me = { id: "u1", name: "Priya Shah", username: "priya", admin: true };
const L = (id, name, owner, owner_id, n, created, updated) => ({ id, name, owner, owner_id, ids: Array.from({ length: n }, (_, i) => `${id}${i}`), created_at: created, updated_at: updated });
const lists = [
  L("a", "Leeds dentists", "Asha Patel", "u2", 120, "2026-11-03T10:00:00Z", "2026-11-29T10:00:00Z"),
  L("b", "Journey 12 Nov", "Priya Shah", "u1", 45, "2026-11-12T10:00:00Z", "2026-11-12T10:00:00Z"),
  L("c", "Old list", "asha patel", "", 8, "2026-10-01T10:00:00Z", "2026-10-02T10:00:00Z"), // older list: the name only
  L("d", "Mystery", "", "", 3, "", ""),
  L("e", "Hotels", "Raj Mehta", "u3", 8, "2026-11-20T10:00:00Z", "2026-11-21T10:00:00Z"),
];

describe("admin lists: people", () => {
  it("recognises the viewer by id only: an older list with the same name is not theirs", () => {
    expect(isMine(lists[1], me)).toBe(true);
    expect(isMine({ owner: "priya shah", owner_id: "" }, me)).toBe(false);
    expect(isMine(lists[0], me)).toBe(false);
  });
  it("puts an older list with the same person's newer ones, and the signed-in admin first", () => {
    const people = peopleOf(lists, me);
    expect(people[0]).toMatchObject({ label: "Priya Shah", me: true, lists: 1, companies: 45 });
    const asha = people.find((p) => p.key === "u2");
    expect(asha).toMatchObject({ lists: 2, companies: 128 });
    expect(people.some((p) => p.label === "No owner recorded")).toBe(true);
    expect(personLine(asha)).toBe("Asha Patel · 2 lists · 128 companies");
  });
});

describe("admin lists: filter, sort, group", () => {
  it("shows one person's lists, or only mine", () => {
    expect(filterLists(lists, { person: "u2", viewer: me }).map((l) => l.id)).toEqual(["a", "c"]);
    expect(filterLists(lists, { person: "me", viewer: me }).map((l) => l.id)).toEqual(["b"]);
    expect(filterLists(lists, { person: "all", viewer: me })).toHaveLength(5);
  });
  it("searches the list name and the owner", () => {
    expect(filterLists(lists, { q: "raj", viewer: me }).map((l) => l.id)).toEqual(["e"]);
    expect(filterLists(lists, { q: "journey", viewer: me }).map((l) => l.id)).toEqual(["b"]);
  });
  it("orders by last edited, newest first, with undated lists last", () => {
    expect(sortLists(lists, { key: "edited" }).map((l) => l.id)).toEqual(["a", "e", "b", "c", "d"]);
  });
  it("orders by date made, name, owner and size, either way", () => {
    expect(sortLists(lists, { key: "made" }).map((l) => l.id)[0]).toBe("e");
    expect(sortLists(lists, { key: "name", dir: "asc" }).map((l) => l.name)).toEqual(["Hotels", "Journey 12 Nov", "Leeds dentists", "Mystery", "Old list"]);
    expect(sortLists(lists, { key: "size" }).map((l) => l.id)[0]).toBe("a");
    expect(sortLists(lists, { key: "size", dir: "asc" }).map((l) => l.id)[0]).toBe("d");
    expect(sortLists(lists, { key: "owner", dir: "asc" }).map((l) => l.id)).toEqual(["a", "c", "d", "b", "e"]);
  });
  it("groups by person with the admin first and keeps the order inside each", () => {
    const g = groupByPerson(sortLists(lists, { key: "edited" }), me);
    expect(g.map((x) => x.label)).toEqual(["Priya Shah", "Asha Patel", "No owner recorded", "Raj Mehta"]);
    expect(g[1].rows.map((l) => l.id)).toEqual(["a", "c"]);
    expect(g[1].companies).toBe(128);
  });
});

describe("sorting by the count columns", () => {
  const rows = [
    { id: "a", name: "A", ids: [], withEmail: [1], stats: { ready: 5, avgFit: 40, source: "Your file" } },
    { id: "b", name: "B", ids: [], withEmail: [1, 2, 3], stats: { ready: 1, avgFit: null, source: "Find Leads" } },
    { id: "c", name: "C", ids: [], withEmail: [], stats: { ready: 9, avgFit: 70, source: "Added by hand" } },
  ];
  it("orders by ready, email, fit and source", () => {
    expect(sortLists(rows, { key: "ready" }).map((l) => l.id)).toEqual(["c", "a", "b"]);
    expect(sortLists(rows, { key: "email" }).map((l) => l.id)).toEqual(["b", "a", "c"]);
    expect(sortLists(rows, { key: "fit" }).map((l) => l.id)).toEqual(["c", "a", "b"]);
    expect(sortLists(rows, { key: "source" }).map((l) => l.id)).toEqual(["c", "b", "a"]);
  });
});
