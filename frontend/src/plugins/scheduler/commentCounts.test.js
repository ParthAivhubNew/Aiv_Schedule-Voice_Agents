import { describe, expect, it } from "vitest";
import { filterPosts, newComments, peopleIn, peopleWord, sharesComments } from "./commentCounts";

describe("comment counts", () => {
  it("counts new comments since the post was last opened", () => {
    expect(newComments({ comments: 5 }, 3)).toBe(2);
    expect(newComments({ comments: 5 }, undefined)).toBe(5);
    expect(newComments(undefined, 3)).toBe(0);
  });

  it("counts a person who comments twice once", () => {
    expect(peopleIn([{ network: "x", handle: "Ann" }, { network: "x", handle: "ann" }, { network: "threads", handle: "ann" }])).toBe(2);
    expect(peopleWord(1)).toBe("1 person commented");
  });

  it("knows which networks never share comments", () => {
    expect(sharesComments(["x"])).toBe(false);
    expect(sharesComments(["x", "facebook"])).toBe(true);
  });

  it("filters posts by whether anyone commented", () => {
    const posts = [{ id: "a" }, { id: "b" }];
    expect(filterPosts(posts, { a: { comments: 1 } }, "with")).toEqual([{ id: "a" }]);
    expect(filterPosts(posts, { a: { comments: 1 } }, "none")).toEqual([{ id: "b" }]);
  });
});
