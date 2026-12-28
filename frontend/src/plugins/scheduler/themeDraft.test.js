import { beforeEach, describe, expect, it, vi } from "vitest";
import { keepDraft, withDraft } from "./themeDraft";

const start = { footerText: "Old", networks: {}, enabled: true };

describe("unsaved Brand look changes", () => {
  beforeEach(() => {
    const m = new Map();
    vi.stubGlobal("sessionStorage", { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k) });
  });

  it("come back later, over what was saved meanwhile", () => {
    keepDraft("o1", { ...start, footerText: "New" }, start);
    const now = { ...start, networks: { x: { x: 1 } } };
    expect(withDraft("o1", now)).toEqual({ footerText: "New", networks: { x: { x: 1 } }, enabled: true });
    expect(withDraft("o2", now)).toEqual(now);
  });

  it("are forgotten once saved or undone", () => {
    keepDraft("o1", { ...start, footerText: "New" }, start);
    keepDraft("o1", start, start);
    expect(withDraft("o1", start)).toEqual(start);
  });
});
