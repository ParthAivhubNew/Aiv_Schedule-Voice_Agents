// What the company's Social rules leave on the screens (plan 12, F2). The server refuses the same things (services/social_rules.py);
// these only keep the screens from offering them. `social` is the brand context's copy of GET /org/policy's "social".

export const RULE_NOTES = {
  images: "Your company's rules don't allow AI pictures. Upload your own picture instead.",
  video: "Your company's rules don't allow AI video.",
  networks: "Your company's rules limit which networks you post to.",
};

// The channels the rules allow, in the screen's order. Nothing is filtered when there are no Social rules.
export function allowedChannels(channels, social) {
  if (!social) return channels;
  if (social.networks_none) return [];
  const nets = Array.isArray(social.networks) ? social.networks : [];
  return nets.length ? channels.filter((c) => nets.includes(c.id)) : channels;
}

// The networks with a working login, or null for no limit: accounts not loaded yet, or test mode (nothing is really sent).
export function connectedNetworks(accounts, testMode = false) {
  if (!accounts || testMode) return null;
  return [...new Set(accounts.filter((a) => a && a.status === "connected").map((a) => String(a.platform || "").toLowerCase()))];
}

// What a network menu offers. `chosen` networks that can no longer be picked stay in the list, marked `off`, so they can be seen and taken out.
export function networkOptions(channels, social, connected, chosen = []) {
  const allowed = allowedChannels(channels, social);
  return channels.flatMap((c) => {
    if (allowed.includes(c) && (!connected || connected.includes(c.id))) return [c];
    if (!chosen.includes(c.id)) return [];
    return [connected && !connected.includes(c.id) ? { ...c, off: true, label: `${c.label} (not connected)` } : c];
  });
}

// A new schedule's channels once the logins are known: the ones that cannot be posted to go, and it starts on one that can.
export function usableChannels(chosen, options) {
  const ids = options.filter((o) => !o.off).map((o) => o.id);
  const kept = (chosen || []).filter((c) => ids.includes(c));
  return kept.length || !(chosen || []).length ? kept : ids.slice(0, 1);
}

export const aiImagesOff = (social) => Boolean(social && social.ai_images === false);
export const aiVideoOff = (social) => Boolean(social && social.ai_video === false);
export const networksLimited = (social) => Boolean(social && (social.networks_none || (social.networks || []).length));
