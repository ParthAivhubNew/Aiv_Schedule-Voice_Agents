import { describe, expect, it } from "vitest";
import { withPicture } from "./pictureSwap";

describe("a post's new picture", () => {
  it("replaces the one the cards show, and keeps the other slides", () => {
    const row = { id: "p", imageUrl: "/old.png", media: [{ id: "m1", url: "/old.png", kind: "image", width: 10 }, { id: "m2", url: "/two.png", kind: "image" }] };
    expect(withPicture(row, "/new.png")).toEqual({ id: "p", imageUrl: "/new.png", media: [{ url: "/new.png", kind: "image" }, row.media[1]] });
  });
  it("leaves a post without a media list, and a video, alone", () => {
    expect(withPicture({ id: "p" }, "/new.png")).toEqual({ id: "p", imageUrl: "/new.png" });
    const video = [{ url: "/v.mp4", kind: "video" }];
    expect(withPicture({ media: video }, "/new.png").media).toBe(video);
  });
});
