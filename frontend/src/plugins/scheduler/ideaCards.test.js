import { describe, expect, it } from "vitest";
import { ideaCards } from "./ideaCards";

describe("idea cards", () => {
  it("puts best posts first, then calls, then industries, each with its headlines", () => {
    const cards = ideaCards(
      [{ kind: "best_post", title: "More on “A”", why: "w", post_id: "p1" }, { kind: "sector", tag: "Accounting", title: "T1", titles: ["T1", "T2"], why: "w" }, { kind: "town", tag: "Didcot", title: "T3", why: "w" }],
      [{ key: "wrong_person", label: "Not the right person", title: "Who should hear about this?", calls: 1, angle: "Say who decides." }],
    );
    expect(cards.map((c) => c.source)).toEqual(["best", "calls", "sector", "town"]);
    expect(cards[2].titles).toEqual(["T1", "T2"]);
    expect(cards[1].why).toBe("“Not the right person” came up on 1 call. Say who decides.");
  });

  it("gives every card its own key", () => {
    const cards = ideaCards([{ kind: "sector", tag: "A", title: "x" }, { kind: "sector", tag: "B", title: "y" }], []);
    expect(new Set(cards.map((c) => c.key)).size).toBe(2);
  });
});
