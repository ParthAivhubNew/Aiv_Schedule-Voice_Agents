import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { FilterBar, PostFilter } from "./PostFilter";

vi.mock("./SocialWorkspace", () => ({ isPastSlot: (d) => d < "2030-01-01", todayIso: () => "2030-01-01" }));

const post = (id, extra = {}) => ({ id, channel: "x", headline: "Title " + id, ...extra });
const bar = (props) => renderToStaticMarkup(<FilterBar onApprove={() => {}} onFix={() => {}} {...props} />);

describe("the post filter", () => {
  it("names the filter in use and how many posts it shows", () => {
    const html = renderToStaticMarkup(<PostFilter label="Show X posts" total={5} groups={{ waiting: [], missed: [post("a"), post("b")], rejected: [] }} value="missed" onChange={() => {}} />);
    expect(html).toContain("Missed approval (2)");
    expect(html).not.toContain("Title a");
  });

  it("asks for a new time for missed posts, and leaves blocked ones out of approve all", () => {
    const posts = [post("a"), post("b"), post("c")];
    const html = bar({ filter: "missed", posts, front: posts[0], isBlocked: (p) => p.id === "c" });
    expect(html).toContain('value="2030-01-02"');
    expect(html).toContain("Approve this post");
    expect(html).toContain("Approve all 2");
    expect(html).toContain("1 needs its text fixed first.");
  });

  it("shows why a post was rejected and never offers to approve it", () => {
    const p = post("a", { reviewNote: "Wrong price" });
    const html = bar({ filter: "rejected", posts: [p], front: p });
    expect(html).toContain("Wrong price");
    expect(html).not.toContain("Approve ");
  });
});
