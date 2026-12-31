import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { usedLine } from "./WorkLog";
import { ownModelNote, priceWord } from "../../app/usePrice";

const panel = readFileSync(new URL("./AssistantPanel.jsx", import.meta.url), "utf8");

describe("an assistant search costs credits", () => {
  it("says what a search took, and nothing for a free answer", () => {
    expect(usedLine(1)).toBe("1 credit used");
    expect(usedLine(2.5)).toBe("2.5 credits used");
    expect(usedLine(0)).toBe("");
    expect(usedLine(undefined)).toBe("");
  });
  it("shows the price from the price list under the message box, and refreshes the balance after a paid search", () => {
    expect(panel).toContain('useRatePrice("ai_search")');
    expect(panel).toContain("A new search uses ${searchPrice}${searchOwn}");
    expect(panel).toContain("if (res.credits_charged > 0) announceCreditsChanged()");
  });
  it("says when the lower price is the fee for the organisation's own AI model", () => {
    expect(priceWord({ credits: 0.3, unit: "post", own_model: true })).toBe("0.3 credits per post on your own AI model");
    expect(priceWord({ credits: 2, unit: "post" })).toBe("2 credits per post");
    expect(ownModelNote(null)).toBe("");
  });
});
