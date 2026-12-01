import { describe, expect, it } from "vitest";
import { endedLine } from "./accountsLogic";
import { callState } from "../activityLogic";
import { SKIP_WORDS } from "../CallFlow";

// Plan 16, step 1.4: after an import, ended companies are found for free and kept out of calls.
describe("ended companies after an import", () => {
  it("says what the background check is doing, and nothing when there is nothing to check", () => {
    expect(endedLine(0)).toBe("");
    expect(endedLine(1)).toContain("which of the 1 new company has ended");
    expect(endedLine(441)).toContain("which of the 441 new companies have ended");
    expect(endedLine(441)).toContain("left out of calls and emails");
  });

  it("never offers a call to a company that has ended", () => {
    expect(callState({ lead: { blocked_reason: "ended" }, phone: "01273 000000", voice: { available: true } })).toMatchObject({ ok: false });
    expect(SKIP_WORDS.ended).toBe("have ended (closed or dissolved)");
  });
});
