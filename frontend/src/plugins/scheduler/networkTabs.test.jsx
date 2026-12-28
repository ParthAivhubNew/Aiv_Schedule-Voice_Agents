import { describe, expect, it, vi } from "vitest";
vi.mock("./SocialWorkspace", () => ({}));
const { networkTabs } = await import("./SocialCarousel");

describe("the network buttons above the carousel", () => {
  const groups = [{ channel: "threads", posts: [1, 2] }, { channel: "linkedin", posts: [1] }];
  it("lists networks with posts and connected ones without, in the usual order", () => {
    expect(networkTabs(groups, [{ platform: "facebook" }, { platform: "linkedin" }, { platform: "linkedin" }]))
      .toEqual([{ id: "linkedin", count: 1 }, { id: "facebook", count: 0 }, { id: "threads", count: 2 }]);
  });
  it("works before the accounts have loaded", () => {
    expect(networkTabs(groups, null).map((t) => t.id)).toEqual(["linkedin", "threads"]);
  });
});
