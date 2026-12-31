import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BrandContext } from "../../brand/BrandContext";
import { NO_BRAND, resolveBrand, withPolicyDefaults } from "../../brand/brandLogic";
import { StandingChip } from "../../brand/StandingChip";
import { aiImagesOff, aiVideoOff, allowedChannels, connectedNetworks, networkOptions, networksLimited, usableChannels } from "./socialRulesUi";

const CH = [{ id: "linkedin" }, { id: "x" }, { id: "facebook" }];

describe("network menus follow the connected accounts", () => {
  const NETS = [{ id: "linkedin", label: "LinkedIn" }, { id: "x", label: "X" }, { id: "facebook", label: "Facebook" }];
  const accounts = [{ platform: "linkedin", status: "connected" }, { platform: "facebook", status: "expired" }];

  it("offers every network the rules allow, marking the ones with no account", () => {
    expect(connectedNetworks(accounts)).toEqual(["linkedin"]);
    expect([connectedNetworks(accounts, true), connectedNetworks(null)]).toEqual([null, null]);
    expect(networkOptions(NETS, null, ["linkedin"]).map((c) => c.label)).toEqual(["LinkedIn", "X (not connected)", "Facebook (not connected)"]);
    expect(networkOptions(NETS, null, null)).toEqual(NETS);
    expect(networkOptions(NETS, { networks: ["x"] }, ["linkedin", "x"]).map((c) => c.id)).toEqual(["x"]);
  });

  it("keeps a network already chosen that the rules no longer allow", () => {
    const opts = networkOptions(NETS, { networks: ["linkedin"] }, ["linkedin"], ["facebook"]);
    expect(opts.map((c) => c.label)).toEqual(["LinkedIn", "Facebook (not connected)"]);
    expect(opts[1].off).toBe(true);
  });

  it("starts a new schedule on a connected network when there is one", () => {
    const only = networkOptions(NETS, null, ["facebook"]);
    expect(usableChannels(["linkedin"], only)).toEqual(["facebook"]);
    expect(usableChannels([], only)).toEqual([]);
    expect(usableChannels(["linkedin"], [])).toEqual([]);
    expect(usableChannels(["linkedin"], networkOptions(NETS, null, []))).toEqual(["linkedin"]);
  });
});

describe("the company's rules on the screens (plan 12, F2)", () => {
  it("offers only the networks and AI options the rules allow", () => {
    expect(allowedChannels(CH, null)).toEqual(CH);
    expect(allowedChannels(CH, { networks: [] })).toEqual(CH);
    expect(allowedChannels(CH, { networks: ["x"] }).map((c) => c.id)).toEqual(["x"]);
    expect(allowedChannels(CH, { networks: [], networks_none: true })).toEqual([]);
    expect([aiImagesOff({ ai_images: false }), aiImagesOff(null), aiVideoOff({ ai_video: false }), networksLimited({ networks: ["x"] })]).toEqual([true, false, true, true]);
  });

  it("reads the Social rules from the account's policy", () => {
    expect(resolveBrand({ policy: { social: { networks: ["x"] } } }).social).toEqual({ networks: ["x"] });
    expect(resolveBrand({}).social).toBe(null);
  });

  it("keeps a brand's Social rules when its editor fills the defaults", () => {
    expect(withPolicyDefaults({ social: { approver: "admin", networks: ["x"] } }).social).toEqual({ approver: "admin", networks: ["x"], ai_images: true, ai_video: true });
    expect(withPolicyDefaults({}).social.networks).toEqual([]);
  });

  it("lets an admin open the company's rules from Find Leads", () => {
    const wrap = (el) => renderToStaticMarkup(<BrandContext.Provider value={{ ...NO_BRAND, standingExclusions: true }}>{el}</BrandContext.Provider>);
    expect(wrap(<StandingChip canSeeRules />)).toContain("See rules");
    expect(wrap(<StandingChip />)).not.toContain("See rules");
  });
});
