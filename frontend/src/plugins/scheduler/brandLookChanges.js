import { sayChange, sayValue } from "./PageSaver";

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
export const POSITION_NAMES = {
  top_left: "Top left", top_center: "Top centre", top_right: "Top right",
  middle_left: "Middle left", middle_center: "Centre", middle_right: "Middle right",
  bottom_left: "Bottom left", bottom_center: "Bottom centre", bottom_right: "Bottom right",
};
export const LAYOUTS = { logo: ["Logo only", "Nothing but your logo"], footer: ["Footer bar", "A bar along the bottom"], banner: ["Top banner", "A bar along the top"], frame: ["Frame", "A border and a footer bar"] };
export const COLOURS = [
  ["primary", "Main colour", "The bar and frame on your pictures"],
  ["accent", "Highlight", "The thin line on the bar, and new AI pictures"],
  ["accent2", "Second highlight", "A third colour for new AI pictures"],
  ["surface", "Behind the logo", "The plain block, when it is switched on"],
  ["text", "Footer text", "Used when it can be read on the bar"],
];
const NETWORK_NAMES = { linkedin: "LinkedIn", x: "X", facebook: "Facebook", instagram: "Instagram", threads: "Threads", reddit: "Reddit", telegram: "Telegram" };
export const movedOn = (networks) => Object.keys(networks || {}).map((n) => NETWORK_NAMES[n] || n).join(", ");

const ORDER = ["switch", "logo", "colours", "layout", "business"];
const percent = (v) => `${v}%`;
const FIELDS = [
  ["logo", "logoPosition", "Logo spot", (v) => POSITION_NAMES[v] || v],
  ["logo", "logoSize", "Logo size", percent],
  ["logo", "logoOpacity", "See-through", (v) => percent(100 - v)],
  ["logo", "networks", "Logo moved by hand for", (v) => movedOn(v) || "none"],
  ["logo", "logoKnockout", "Remove the logo's white background"],
  ["logo", "logoBackdrop", "Block behind the logo"],
  ["colours", "useInPictures", "My colours in AI pictures"],
  ["layout", "template", "Layout", (v) => (LAYOUTS[v] || [v])[0]],
  ["layout", "footerText", "Footer line"],
  ["layout", "accentLine", "Thin line on the bar"],
  ["business", "name", "Business name"],
  ["business", "useInPosts", "AI uses these facts"],
];
const BUSINESS = [["summary", "What you do"], ["tagline", "Your slogan"], ["products", "What you sell"], ["howItWorks", "How it works"]];

const withColours = (kit, saved, colours) => {
  const back = COLOURS.every(([r]) => colours[r] === saved.colours[r]);
  return back ? { ...kit, colours: saved.colours, primary: saved.primary, preset: saved.preset } : { ...kit, colours, primary: colours.primary, preset: "custom" };
};

// Every difference between the saved look and the one on screen. `back(kit)` puts just that one back; with all of them put back, the saved look returns.
export function kitChanges(saved, kit, presets = []) {
  if (!saved || !kit) return [];
  const out = [];
  const add = (tab, name, from, to, back, more) => out.push({ tab, name, from, to, back, ...more });
  if (kit.enabled !== saved.enabled) add("switch", "Branding on posts", sayValue(saved.enabled), sayValue(kit.enabled), (k) => ({ ...k, enabled: saved.enabled }));
  if (kit.logoUrl !== saved.logoUrl || !same(kit.logoOptions, saved.logoOptions)) {
    const back = (k) => ({ ...k, logoUrl: saved.logoUrl, logoOptions: saved.logoOptions });
    if (kit.logoUrl !== saved.logoUrl) add("logo", "Logo", saved.logoUrl ? "old logo" : "none", kit.logoUrl ? "new logo" : "none", back, { fromPicture: saved.logoUrl, toPicture: kit.logoUrl });
    else add("logo", "Logos to pick from", String(saved.logoOptions.length), String(kit.logoOptions.length), back);
  }
  const colours = COLOURS.filter(([r]) => kit.colours[r] !== saved.colours[r]);
  colours.forEach(([r, name]) => add("colours", name, saved.colours[r], kit.colours[r], (k) => withColours(k, saved, { ...k.colours, [r]: saved.colours[r] }), { fromColour: saved.colours[r], toColour: kit.colours[r] }));
  if (!colours.length && (kit.preset !== saved.preset || !same(kit.colours, saved.colours))) {
    const setName = (id) => (presets.find((p) => p.id === id) || { name: "your own" }).name;
    add("colours", "Colour set", setName(saved.preset), setName(kit.preset), (k) => ({ ...k, colours: saved.colours, primary: saved.primary, preset: saved.preset }));
  }
  FIELDS.forEach(([tab, key, name, say = (v) => v]) => {
    const said = sayChange(say(saved[key]), say(kit[key]));
    if (!same(kit[key], saved[key])) add(tab, name, said.from, said.to, (k) => ({ ...k, [key]: saved[key] }));
  });
  BUSINESS.forEach(([key, name]) => {
    const a = saved.business[key], b = kit.business[key];
    if (same(a, b)) return;
    const reworded = Array.isArray(a) && a.length === b.length;
    const said = sayChange(a, b);
    add("business", name, said.from, reworded ? `${said.to}, reworded` : said.to, (k) => ({ ...k, business: { ...k.business, [key]: a } }));
  });
  if (kit.website !== saved.website || !same(kit.business.pages, saved.business.pages)) {
    add("business", "Website", sayValue(saved.website), kit.website === saved.website ? "read again" : sayValue(kit.website), (k) => ({ ...k, website: saved.website, business: { ...k.business, pages: saved.business.pages } }));
  }
  return out.sort((a, b) => ORDER.indexOf(a.tab) - ORDER.indexOf(b.tab));
}

export const setColour = (kit, saved, role, value) => withColours(kit, saved, { ...kit.colours, [role]: value });
