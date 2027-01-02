import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { OutlineNetworks, newPostCount, withNetworks } from "./OutlineNetworks";

const plan = {
  posts: [{ id: "old", existing: true, channel: "x" }, { date: "2027-01-01", time: "09:00", headline: "Happy New Year", channel: "instagram" }],
  networkChoice: { options: ["linkedin", "facebook", "instagram"], picked: ["linkedin", "facebook", "instagram"] },
};

describe("choosing the networks on the assistant's outline card", () => {
  it("writes the post once for each network ticked, all of them to start with", () => {
    expect(withNetworks(plan).posts.filter((p) => !p.existing).map((p) => p.channel)).toEqual(["linkedin", "facebook", "instagram"]);
    expect(newPostCount(plan, ["facebook"])).toBe(1);
    expect(withNetworks(plan, ["facebook"]).posts.map((p) => p.channel)).toEqual(["x", "facebook"]);
    expect(withNetworks(plan, ["facebook", "tiktok"]).channels).toEqual(["facebook"]);
  });
  it("leaves a plan alone when there is no choice to make", () => {
    const named = { posts: [{ channel: "linkedin", headline: "A" }] };
    expect(withNetworks(named, ["facebook"])).toBe(named);
    expect(renderToStaticMarkup(<OutlineNetworks plan={named} onChange={() => {}} />)).toBe("");
  });
  it("shows a box for each network and All, and says how many posts that makes", () => {
    const html = renderToStaticMarkup(<OutlineNetworks plan={plan} onChange={() => {}} />);
    ["Which networks?", "All", "LinkedIn", "Facebook", "Instagram", "Writes 3 posts"].forEach((x) => expect(html).toContain(x));
    expect(renderToStaticMarkup(<OutlineNetworks plan={plan} chosen={[]} onChange={() => {}} />)).toContain("Tick at least one network.");
  });
});
