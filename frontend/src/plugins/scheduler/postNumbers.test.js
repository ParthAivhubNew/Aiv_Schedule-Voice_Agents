import { describe, expect, it } from "vitest";
import { bestPerNetwork, missingNote, postRows, seenBy, sortRows } from "./postNumbers";

const posts = [
  { id: "a", title: "A", channel: "facebook", channels: ["facebook", "threads"], engagements: 12, reach: 90, clicks: 4,
    perChannel: { facebook: { engagements: 2, reach: 90, impressions: 100, clicks: 4 }, threads: { engagements: 10, reach: null, impressions: 40, clicks: null } } },
  { id: "b", title: "B", channel: "facebook", engagements: 5, reach: 20, clicks: null },
];

describe("post numbers", () => {
  it("gives each network its own numbers and picks its best post", () => {
    const best = bestPerNetwork(postRows(posts));
    expect(best.map((r) => [r.channel, r.id, r.engagements])).toEqual([["threads", "a", 10], ["facebook", "b", 5]]);
  });

  it("calls views views, and never shows zero reach beside an engagement", () => {
    expect(seenBy({ reach: null, impressions: 40, engagements: 1 })).toEqual({ label: "views", value: 40, late: false });
    expect(seenBy({ reach: 0, impressions: 3, engagements: 1 })).toEqual({ label: "reach", value: null, late: true });
    expect(seenBy({ reach: 0, engagements: 0 }).value).toBe(0);
  });

  it("sorts by any column with missing numbers last", () => {
    expect(sortRows(postRows(posts), "clicks").map((r) => r.id + r.channel)).toEqual(["afacebook", "athreads", "bfacebook"]);
  });

  it("says why a number is missing", () => {
    expect(missingNote({ reach: 0, engagements: 1, clicks: null }, "instagram", "Instagram")).toBe("Reach is not in yet. Networks often send it later than likes. Instagram does not report clicks.");
    expect(missingNote({ engagements: null, reach: null }, "x", "X")).toContain("No numbers from X yet");
    expect(missingNote({ engagements: 9, reach: null, clicks: null }, "linkedin", "LinkedIn")).toBe("LinkedIn does not report reach or clicks here.");
    expect(missingNote({ engagements: 3, reach: 9, clicks: 1 }, "facebook", "Facebook")).toBe("");
  });
});
