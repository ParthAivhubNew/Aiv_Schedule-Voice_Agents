import { describe, expect, it } from "vitest";
import { countByKind, lastChecked, problems, sourcesFor, splitMatches, wordList } from "./mentionWords";

describe("mentions", () => {
  it("marks the words that were found, whatever their case", () => {
    expect(splitMatches("Can you Recommend an Accountant?", ["accountant", "recommend an accountant"])).toEqual([["Can you ", false], ["Recommend an Accountant", true], ["?", false]]);
    expect(splitMatches("a (b) c", ["(b)"])).toEqual([["a ", false], ["(b)", true], [" c", false]]);
    expect(splitMatches("plain", [])).toEqual([["plain", false]]);
  });

  it("asks Instagram only when there is a one-word entry", () => {
    expect(sourcesFor(wordList("need an accountant, "))).not.toContain("instagram");
    expect(sourcesFor(wordList("acme, need an accountant"))).toContain("instagram");
  });

  it("counts each kind, and older topics only under all", () => {
    expect(countByKind({ a: 2, b: 3, c: 1 }, [{ id: "a", kind: "buy" }, { id: "b", kind: "you" }, { id: "c", kind: "" }])).toEqual({ all: 6, buy: 2, you: 3, rival: 0 });
  });

  it("speaks only for networks that are on", () => {
    const topics = [{ checked: { reddit: "2026-12-28T10:00:00", x: "2026-12-28T12:00:00" }, errors: { x: "no X", reddit: "slow" } }, { checked: {}, errors: { reddit: "slow" } }];
    expect(lastChecked(topics, { reddit: "on", x: "soon" })).toBe(Date.parse("2026-12-28T10:00:00Z"));
    expect(problems(topics, { reddit: "on", x: "soon" })).toEqual(["slow"]);
  });
});
