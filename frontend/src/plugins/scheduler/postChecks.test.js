import { describe, expect, it } from "vitest";
import { postChecks } from "./SocialCarousel";

const bad = (p) => postChecks(p).filter((c) => !c.ok).map((c) => c.text);

describe("post quick check", () => {
  it("passes a LinkedIn post that follows the network's habits", () => {
    const caption = "Short hook.\n\nSome body text here.\n\nWhat matters most to you?\n\n#One #Two #Three";
    expect(bad({ channel: "linkedin", caption, imageUrl: "x.png" })).toEqual([]);
  });

  it("flags too many hashtags, a long opening line, no picture and no question, each with a fix", () => {
    const caption = "a".repeat(250) + "\n\nBody.\n\n#a #b #c #d #e #f";
    const checks = postChecks({ channel: "linkedin", caption });
    const flagged = checks.filter((c) => !c.ok);
    expect(flagged.map((c) => c.text).join(" ")).toMatch(/opening line is 250/);
    expect(flagged.map((c) => c.text).join(" ")).toMatch(/6 hashtags/);
    expect(flagged.map((c) => c.text).join(" ")).toMatch(/No picture/);
    expect(flagged.map((c) => c.text).join(" ")).toMatch(/No question/);
    expect(flagged.every((c) => c.ask)).toBe(true);
  });

  it("holds X to its 280 character limit", () => {
    expect(bad({ channel: "x", caption: "b".repeat(300) + "?", imageUrl: "x.png" }).join(" ")).toMatch(/over X's 280 limit/);
  });

  it("asks for a caption when there is none", () => {
    expect(postChecks({ channel: "instagram", caption: "" })).toEqual([expect.objectContaining({ ok: false, ask: expect.any(String) })]);
  });
});
