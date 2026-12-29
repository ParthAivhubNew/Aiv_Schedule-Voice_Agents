import { describe, expect, it } from "vitest";
import { kitChanges, setColour } from "./brandLookChanges";

const COLOURS = { primary: "#111111", accent: "#222222", accent2: "#333333", surface: "#FFFFFF", text: "#444444", background: "#EEEEEE", muted: "#555555" };
const saved = {
  enabled: false, logoUrl: "/a.png", logoOptions: ["/a.png"], logoPosition: "bottom_left", logoSize: 18, logoOpacity: 100, networks: { x: { x: 1 } }, logoKnockout: false, logoBackdrop: false,
  preset: "default", colours: COLOURS, primary: "#111111", useInPictures: false, template: "footer", footerText: "Old", accentLine: false,
  name: "Willow", website: "a.example", useInPosts: false, business: { summary: "x", tagline: "", products: ["One"], howItWorks: [], pages: [] },
};
const edited = {
  enabled: true, logoUrl: "/b.png", logoOptions: ["/b.png", "/a.png"], logoPosition: "top_right", logoSize: 30, logoOpacity: 60, networks: {}, logoKnockout: true, logoBackdrop: true,
  preset: "ocean", colours: { primary: "#1", accent: "#2", accent2: "#3", surface: "#4", text: "#5", background: "#6", muted: "#7" }, primary: "#1", useInPictures: true, template: "frame", footerText: "New", accentLine: true,
  name: "Oak", website: "b.example", useInPosts: true, business: { summary: "y", tagline: "z", products: ["Two"], howItWorks: ["Call"], pages: ["Home"] },
};
const undoAll = (kit) => kitChanges(saved, kit).reduce((k, c) => c.back(k), kit);

describe("what changed on Brand look", () => {
  it("lists nothing until something changes", () => expect(kitChanges(saved, { ...saved })).toEqual([]));

  it("lists every field, and undoing each one brings the saved look back", () => {
    expect(Object.keys(edited).sort()).toEqual(Object.keys(saved).sort());
    expect(undoAll(edited)).toEqual(saved);
    Object.keys(saved).filter((k) => k !== "primary").forEach((k) => {
      const one = { ...saved, [k]: edited[k] };
      expect(kitChanges(saved, one).length, k).toBeGreaterThan(0);
      expect(undoAll(one), k).toEqual(saved);
    });
  });

  it("says old and new in plain words", () => {
    const say = (kit) => kitChanges(saved, { ...saved, ...kit }).map((c) => `${c.name}: ${c.from} > ${c.to}`);
    expect(say({ logoOpacity: 60, logoPosition: "top_right" })).toEqual(["Logo spot: Bottom left > Top right", "See-through: 0% > 40%"]);
    expect(say({ networks: {} })).toEqual(["Logo moved by hand for: X > none"]);
    expect(say({ business: { ...saved.business, products: ["Two"] } })).toEqual(["What you sell: 1 item > 1 item, reworded"]);
  });

  it("a colour typed back to what it was is no change", () => {
    const kit = setColour(saved, saved, "accent", "#ABCDEF");
    expect(kit.preset).toBe("custom");
    expect(setColour(kit, saved, "accent", "#222222")).toEqual(saved);
    expect(setColour(saved, saved, "primary", "#ABCDEF").primary).toBe("#ABCDEF");
  });
});
