import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WrittenPosts, postState } from "./WrittenPosts";

const posts = {
  w: { id: "w", headline: "Happy New Year", date: "2027-01-01", time: "09:00", channel: "instagram", enriching: true },
  r: { id: "r", headline: "Happy New Year", date: "2027-01-01", channel: "instagram", caption: "Wishing you a bright 2027.", imagePrompt: "Fireworks over a city skyline", imageUrl: "https://cdn.test/a.png" },
  f: { id: "f", headline: "Offer", lastError: "The AI did not answer" },
};
const postOf = (id) => posts[id] || null;

describe("the posts the assistant started, under its card", () => {
  it("knows a post being written from one that is ready, failed or gone", () => {
    expect(postState(posts.w)).toBe("writing");
    expect(postState(posts.r)).toBe("ready");
    expect(postState(posts.f)).toBe("failed");
    expect(postState(null)).toBe("gone");
  });
  it("shows the caption, the picture prompt, the picture and a way to open the post", () => {
    const html = renderToStaticMarkup(<WrittenPosts ids={["r"]} postOf={postOf} onOpen={() => {}} />);
    ["Wishing you a bright 2027.", "Fireworks over a city skyline", "https://cdn.test/a.png", "Preview and change", "Instagram"].forEach((x) => expect(html).toContain(x));
  });
  it("says a post is still being written, and shows nothing when there is none", () => {
    expect(renderToStaticMarkup(<WrittenPosts ids={["w"]} postOf={postOf} onOpen={() => {}} />)).toContain("Work in progress");
    expect(renderToStaticMarkup(<WrittenPosts ids={[]} postOf={postOf} />)).toBe("");
    expect(renderToStaticMarkup(<WrittenPosts ids={["gone"]} postOf={postOf} />)).toContain("no longer on the calendar");
  });
});
