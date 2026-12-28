import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { NO_MADE, isLoading, madeFirst, madeLabel, madeReady, nextMade } from "./madePosts";
import { SocialCarousel } from "./SocialCarousel";

vi.mock("./SocialWorkspace", () => ({
  EditableText: () => null, GenProgressBar: () => null, dayLabel: (d) => d, isPastSlot: () => false, todayIso: () => "2030-01-01", postDueMs: () => 0,
  queueProgress: (p) => (["queued", "writing", "imaging"].includes(p.genState) ? { pct: 45, label: "Writing the caption…" } : null),
}));

const post = (id, channel, genState, extra = {}) => ({ id, channel, genState, caption: "", status: "draft", date: "2030-01-01", time: "09:00", headline: id, ...extra });
const made = nextMade(NO_MADE, { created: [{ id: "a" }, { id: "b" }] }, [], 5);
const deck = (posts, m = made) => renderToStaticMarkup(<SocialCarousel posts={posts} made={m} hidden={[]} brandName="Willow" onSelect={() => {}} onOpenChange={() => {}} onRetry={() => {}} />);

describe("posts the chat has just made", () => {
  it("keeps unfinished posts of the batch before, and drops the finished ones", () => {
    const next = nextMade(made, { created: [{ id: "c" }] }, [post("a", "x", "writing"), post("b", "x", "")], 6);
    expect(next.ids).toEqual(["c", "a"]);
  });

  it("loads the whole new post, but keeps the old text up during a rewrite", () => {
    expect(isLoading(post("a", "x", "imaging", { caption: "Hi" }), made)).toBe(true);
    const redo = nextMade(NO_MADE, { updated: [{ id: "a" }] }, []);
    expect(isLoading(post("a", "x", "writing", { caption: "Old" }), redo)).toBe(false);
    expect(madeLabel(post("a", "x", "", { caption: "New text" }), redo)).toBe("Updated");
  });

  it("stops the highlight once opened or approved", () => {
    const done = post("a", "x", "", { caption: "Hi" });
    expect(madeLabel(done, made)).toBe("New");
    expect(madeLabel(done, { ...made, seen: ["a"] })).toBe("");
    expect(madeLabel({ ...done, status: "approved" }, made)).toBe("");
  });

  it("puts the networks being made first", () => {
    const groups = [{ channel: "linkedin", posts: [post("z", "linkedin", "")] }, { channel: "threads", posts: [post("a", "threads", "queued")] }];
    expect(madeFirst(groups, made).map((g) => g.channel)).toEqual(["threads", "linkedin"]);
  });

  it("shows an empty screen for each network with the wait in it, then the post marked New", () => {
    const wait = deck([post("a", "facebook", "queued"), post("b", "instagram", "writing"), post("z", "linkedin", "", { caption: "Old one" })]);
    expect(wait).toContain("Making your Facebook post");
    expect(wait).toContain("Making your Instagram post");
    expect(wait).not.toContain("sd-new\"");
    const ready = deck([post("a", "facebook", "", { caption: "Happy new year" }), post("b", "instagram", "", { caption: "Hello 2030" })]);
    expect(ready.match(/class="sd-new"/g)).toHaveLength(2);
    expect(ready).toContain("2 posts are ready");
  });

  it("says when a post failed and offers another try", () => {
    const html = deck([post("a", "facebook", "failed", { genError: "The writer timed out." })]);
    expect(html).toContain("The writer timed out.");
    expect(html).toContain("Try again");
    expect(madeReady([post("a", "facebook", "failed")], made)).toBe("");
  });
});
