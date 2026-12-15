import { describe, expect, it } from "vitest";
import { accountFor, savedNotice, whenText } from "./savedNotice";

const page = { id: "a1", platform: "linkedin", label: "Aivhub Ltd", status: "connected", isDefault: false, extra: { authorType: "organization", orgId: "123" } };
const person = { id: "a2", platform: "linkedin", label: "Parth B", status: "connected", isDefault: true, extra: {} };
const post = { date: "2026-12-10", time: "09:00", status: "draft", channel: "linkedin" };

describe("the message after a post is changed by hand", () => {
  it("says where a post moved to another network will go, the default account first", () => {
    expect(savedNotice({ channel: "linkedin" }, { accounts: [page, person], post }))
      .toBe("Moved to LinkedIn. It will post to Parth B (personal profile) on Thu 10 Dec, 09:00, once approved.");
    expect(savedNotice({ channel: "linkedin" }, { accounts: [page], post: { ...post, status: "scheduled" } }))
      .toBe("Moved to LinkedIn. It will post to Aivhub Ltd (company page) on Thu 10 Dec, 09:00.");
  });

  it("warns when no account is connected for that network", () => {
    expect(savedNotice({ channel: "x" }, { accounts: [page], post }))
      .toBe("Moved to X, but no X account is connected, so it won't post. Connect one under Accounts.");
    expect(accountFor([{ ...page, status: "disconnected", hasToken: false }], "linkedin")).toBeNull();
  });

  it("says test mode sends nothing", () => {
    expect(savedNotice({ channel: "linkedin" }, { accounts: [page], post, testMode: true })).toContain("Test mode is on, so nothing is sent");
  });

  it("names the other changes", () => {
    expect(savedNotice({ date: "2026-12-11", time: "14:30" }, { post })).toBe("Rescheduled to Fri 11 Dec, 14:30, once approved.");
    expect(savedNotice({ caption: "x" }, { post })).toBe("Text saved.");
    expect(savedNotice({ media: [] }, { post })).toBe("Picture saved.");
    expect(savedNotice({ firstComment: "x" }, { post })).toBe("First comment saved.");
    expect(savedNotice({}, { post })).toBe("Saved.");
    expect(whenText("bad", "09:00")).toBe("");
  });
});
