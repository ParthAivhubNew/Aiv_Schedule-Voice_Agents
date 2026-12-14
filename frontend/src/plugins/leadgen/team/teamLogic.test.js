import { describe, expect, it } from "vitest";
describe("clickable activity cards", () => {
  it("a card keeps the advisors who logged that kind of thing, and each card has a territory filter", async () => {
    const { advisorsWith, statCards, TERRITORY_FILTER, COLUMNS } = await import("./teamLogic");
    const rows = [{ id: "a", visits: 2 }, { id: "b", visits: 0 }, { id: "c" }];
    expect(advisorsWith(rows, "visits").map((r) => r.id)).toEqual(["a"]);
    expect(advisorsWith(rows, "").length).toBe(3);
    expect(statCards({ visits: 1 }, "visits").find((c) => c.id === "visits").count).toBe(1);
    expect(COLUMNS.every((c) => TERRITORY_FILTER[c.id])).toBe(true);
  });
});

describe("entries behind a card", () => {
  it("names what was logged and how many", async () => {
    const { itemLine, itemsHeading } = await import("./teamLogic");
    expect(itemLine({ kind: "visit", outcome: "Spoke: interested" })).toBe("Visit · Spoke: interested");
    expect(itemLine({ kind: "letter", outcome: "" })).toBe("Letter");
    expect(itemsHeading("visits", 1, false)).toBe("Visits: 1 entry");
    expect(itemsHeading("calls", 500, true)).toBe("Calls: the newest 500 entries");
  });
});
