import { beforeEach, describe, expect, it } from "vitest";
import { readLastAdvisor, writeLastAdvisor } from "./TerritoryView";

describe("the advisor chosen last on My territory", () => {
  beforeEach(() => {
    const store = new Map();
    globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
  });
  it("is kept for each user separately", () => {
    writeLastAdvisor("u1", "adv_a");
    writeLastAdvisor("u2", "adv_b");
    expect(readLastAdvisor("u1")).toBe("adv_a");
    expect(readLastAdvisor("u2")).toBe("adv_b");
    expect(readLastAdvisor("u3")).toBe("");
  });
  it("keeps nothing without a user, and can be cleared", () => {
    writeLastAdvisor("", "adv_a");
    expect(readLastAdvisor("")).toBe("");
    writeLastAdvisor("u1", "adv_a");
    writeLastAdvisor("u1", "");
    expect(readLastAdvisor("u1")).toBe("");
  });
});
