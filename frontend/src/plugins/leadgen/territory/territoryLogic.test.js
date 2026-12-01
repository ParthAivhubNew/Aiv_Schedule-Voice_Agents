import { describe, expect, it } from "vitest";
import { NEW_FIRST, ago, lastLine, newHeading, newMoreText, newRows, permissionLine, pillOf, readyLine, showMoreText, territoryQuery, tileCards } from "./territoryLogic";

describe("My territory page logic", () => {
  it("draws each pill from the server's answer: tick, question mark, struck through, or Google", () => {
    expect(pillOf("call", { state: "yes", reason: "ok" })).toMatchObject({ mark: "✓", struck: false, label: "Call" });
    expect(pillOf("email", { state: "ask", reason: "Sole trader: ask permission first" })).toMatchObject({ mark: "?", struck: false });
    expect(pillOf("visit", { state: "no", reason: "Asked not to be contacted" })).toMatchObject({ struck: true, mark: "" });
    expect(pillOf("call", { state: "google", reason: "x" }).mark).toBe("G");
    expect(pillOf("call", undefined).struck).toBe(true); // no answer is never shown as allowed
  });

  it("keeps the four tiles in the note's order with the server's counts", () => {
    const cards = tileCards({ all: 10, call: 3, email: 4, visit: 2 });
    expect(cards.map((c) => [c.label, c.count])).toEqual([["All businesses", 10], ["Can call now", 3], ["Can email now", 4], ["Visit or post first", 2]]);
  });

  it("says who last touched a business and when", () => {
    const now = Date.parse("2026-12-04T12:00:00Z");
    expect(ago("2026-12-04T09:00:00Z", now)).toBe("today");
    expect(lastLine({ kind: "visit", at: "2026-12-01T09:00:00Z", by_name: "Sam" }, now)).toBe("Visited 3 days ago by Sam");
    expect(lastLine(null)).toBe("");
  });

  it("builds the list query and leaves defaults out", () => {
    expect(territoryQuery({})).toBe("");
    expect(territoryQuery({ tile: "call", q: " bn1 ", page: 2, forId: "op_1" })).toBe("?tile=call&q=bn1&page=2&for=op_1");
  });

  it("writes a permission record as a sentence", () => {
    const line = permissionLine({ channel: "email", granted: true, method: "visit", person_name: "Jo", by_name: "Sam", at: "2026-12-01T10:00:00Z" });
    expect(line).toMatch(/^Said yes to email \(Jo\), on a visit, recorded by Sam on 1 Dec 2026$/);
    expect(permissionLine({ channel: "call", granted: false, method: "call" })).toBe("Withdrew phone calls, on a call");
  });

  it("offers more rows only while some are left", () => {
    expect(showMoreText(50, 120)).toBe("Show more (70 left)");
    expect(showMoreText(120, 120)).toBe("");
  });

  it("says the territory is being got ready on its first open", () => {
    expect(readyLine(["BN1", "BN2"])).toBe("Getting your territory (BN1, BN2) ready. The first time takes about half a minute; this page fills in by itself.");
  });

  it("heads New in your areas with the count, shows a few first, then all", () => {
    expect(newHeading(null)).toBe("");
    expect(newHeading({ days: 30, total: 0, rows: [] })).toBe("Nothing new in your areas in the last 30 days.");
    const rows = Array.from({ length: 50 }, (_, i) => ({ id: `b${i}` }));
    const info = { days: 30, total: 120, rows };
    expect(newHeading(info)).toBe("120 new in your areas in the last 30 days");
    expect(newRows(info)).toHaveLength(NEW_FIRST);
    expect(newMoreText(info)).toBe("Show all 50");
    expect(newRows(info, true)).toHaveLength(50);
    expect(newMoreText(info, true)).toBe("The 50 newest are listed.");
    expect(newMoreText({ days: 30, total: 3, rows: rows.slice(0, 3) })).toBe("");
  });
});
