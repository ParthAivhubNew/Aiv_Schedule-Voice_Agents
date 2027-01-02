import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("./SocialCarousel", () => ({ BrandedImg: ({ fallback }) => <img alt="" src={fallback} /> }));
const { PostGrid, ViewPicker, VIEWS, gridGroups, gridOrder, gridStatus, previewSpot } = await import("./SocialGrid");

const posts = [
  { id: "b", date: "2027-01-05", time: "09:00", channel: "linkedin", headline: "Second", status: "approved", imageUrl: "https://cdn.test/b.png" },
  { id: "a", date: "2027-01-01", time: "09:00", channel: "instagram", headline: "Happy New Year", status: "draft" },
];

describe("the ways to see your posts", () => {
  it("offers Calendar, Carousel and Grid in one dropdown", () => {
    expect(VIEWS.map((v) => v[1])).toEqual(["Calendar", "Carousel", "Grid"]);
    const html = renderToStaticMarkup(<ViewPicker value="grid" onChange={() => {}} />);
    expect(html).toContain('aria-label="Show posts as"');
    expect(html).toMatch(/<option value="grid" selected="">Grid<\/option>/);
  });
  it("shows every post as a square, earliest first, with its network, day and status", () => {
    expect(gridOrder(posts).map((p) => p.id)).toEqual(["a", "b"]);
    expect(gridGroups([...posts, { id: "c", date: "2026-12-30", channel: "linkedin" }]).map((g) => [g.name, g.posts.map((p) => p.id)])).toEqual([["LinkedIn", ["c", "b"]], ["Instagram", ["a"]]]);
    const html = renderToStaticMarkup(<PostGrid posts={posts} onOpen={() => {}} />);
    ["All your posts (2)", "Instagram", "LinkedIn", "Waiting for approval", "https://cdn.test/b.png", "Happy New Year"].forEach((x) => expect(html).toContain(x));
    expect(renderToStaticMarkup(<PostGrid posts={[]} onOpen={() => {}} />)).toContain("No posts yet");
  });
  it("names each status and keeps the preview inside the window", () => {
    expect(gridStatus("missed")).toEqual(["Approval missed", "bad"]);
    expect(gridStatus(undefined)[0]).toBe("Waiting for approval");
    expect(previewSpot({ left: 100, right: 228, top: 50 }, { w: 1200, h: 800 }).left).toBe(238);
    expect(previewSpot({ left: 1000, right: 1128, top: 700 }, { w: 1200, h: 800 })).toMatchObject({ left: 670, top: 312 });
  });
});
