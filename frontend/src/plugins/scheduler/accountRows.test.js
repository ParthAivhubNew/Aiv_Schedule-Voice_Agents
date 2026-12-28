import { describe, expect, it } from "vitest";
import { needsSignIn, networkCards, tabsWithChanges } from "./accountRows";

const apps = (...on) => on.map((platform) => ({ platform, configured: true }));
const get = (cards, id) => cards.find((c) => c.id === id);

describe("networks on the Social accounts page", () => {
  it("says coming soon only once the server has said a network is not set up", () => {
    expect(networkCards([], null, null).some((c) => c.soon)).toBe(false);
    const cards = networkCards([], apps("facebook"), null);
    expect(get(cards, "facebook").soon).toBe(false);
    expect(get(cards, "reddit").soon).toBe(true);
    expect(cards[0].id).toBe("facebook");
  });

  it("offers LinkedIn company pages only when that app is ready", () => {
    expect(get(networkCards([], apps("linkedin"), null), "linkedin").pages).toBe(false);
    expect(get(networkCards([], apps("linkedin", "linkedin_page"), null), "linkedin").pages).toBe(true);
  });

  it("describes each account in plain words", () => {
    const [a, b] = get(networkCards([
      { id: "1", platform: "LinkedIn", label: "LinkedIn · Willow Accounts", extra: { authorType: "organization" }, status: "connected", isDefault: true, followers: 1204, followersChange30d: 6 },
      { id: "2", platform: "linkedin", handle: "Sam Field", status: "expired", followers: null },
    ], apps("linkedin"), null), "linkedin").rows;
    expect(a).toMatchObject({ name: "Willow Accounts", kind: "Company page", many: true, isDefault: true, followers: "1,204 followers (+6 in 30 days)" });
    expect(b).toMatchObject({ name: "Sam Field", kind: "Personal profile", followers: "Follower count not shared" });
    expect([a, b].map(needsSignIn)).toEqual([false, true]);
  });

  it("marks the tab that holds each unsaved part", () => {
    expect([...tabsWithChanges(["AI pictures", "New page or note", "Your company"])]).toEqual(["pictures", "company"]);
  });
});
