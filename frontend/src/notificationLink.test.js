import { describe, expect, it } from "vitest";
import { notificationActionLabel, notificationLinkHash, resolveNotificationTarget } from "./tokens";

describe("a notification that says where it goes", () => {
  const saved = { id: "n_1", text: "New company saved: Acme Ltd", link: { app: "leads", id: "acc_123" } };

  it("opens that saved company in Leads, not a Voice page", () => {
    expect(notificationLinkHash(saved)).toBe("#/leadgen/lead/acc_123");
    expect(notificationActionLabel(saved)).toBe("Open company →");
  });

  it("keeps the old guess for a notice with no link (the Voice ones)", () => {
    const old = { id: "n_2", text: "A meeting was booked with Acme" };
    expect(notificationLinkHash(old)).toBe("");
    expect(resolveNotificationTarget(old).targetView).toBe("meetings");
    expect(notificationActionLabel(old)).toBe("Open List view →");
  });

  it("ignores a link it does not understand and one with no id", () => {
    expect(notificationLinkHash({ text: "x", link: { app: "voice", id: "a" } })).toBe("");
    expect(notificationLinkHash({ text: "x", link: { app: "leads" } })).toBe("");
    expect(notificationLinkHash(null)).toBe("");
  });

  it("encodes an id so it cannot break the address", () => {
    expect(notificationLinkHash({ text: "x", link: { app: "leads", id: "a/b c" } })).toBe("#/leadgen/lead/a%2Fb%20c");
  });
});
