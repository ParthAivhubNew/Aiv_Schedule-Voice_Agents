export const REACTIONS = [["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["saves", "Saves"]];
const NO_CLICKS = ["instagram", "threads", "reddit", "linkedin", "telegram"];

// One row per post and network, each with that network's own numbers.
export function postRows(posts) {
  return (posts || []).flatMap((p) => (p.channels && p.channels.length ? p.channels : [p.channel]).map((channel) => ({ ...p, ...((p.perChannel || {})[channel] || {}), channel })));
}

// How many people or views a post got. Threads and X report views, not reach. A zero next to engagements means the number is late, not real.
export function seenBy(m) {
  const views = m.reach == null && m.impressions != null;
  const value = views ? m.impressions : m.reach ?? null;
  const late = value === 0 && m.engagements > 0;
  return { label: views ? "views" : "reach", value: late ? null : value, late };
}

const byValue = { engagements: (r) => r.engagements, seen: (r) => seenBy(r).value, clicks: (r) => r.clicks };

export function sortRows(rows, by = "engagements") {
  const val = (r, k) => byValue[k](r) ?? -1;
  return [...rows].sort((a, b) => val(b, by) - val(a, by) || val(b, "engagements") - val(a, "engagements") || val(b, "seen") - val(a, "seen"));
}

export function bestPerNetwork(rows) {
  const best = new Map();
  sortRows(rows).forEach((r) => { if (!best.has(r.channel)) best.set(r.channel, r); });
  return [...best.values()];
}

// Why a number is missing, in plain words; "" when nothing needs saying.
export function missingNote(m, network, name) {
  const seen = seenBy(m);
  const out = [];
  if (m.engagements == null && seen.value == null && !seen.late) return `No numbers from ${name} yet. They are read every few hours after the post goes live.`;
  if (seen.late) out.push(`${seen.label === "views" ? "Views are" : "Reach is"} not in yet. Networks often send it later than likes.`);
  const noClicks = m.clicks == null && network;
  if (seen.value == null && !seen.late && noClicks && NO_CLICKS.includes(network)) return `${name} does not report reach or clicks here.`;
  if (seen.value == null && !seen.late) out.push(`${name} has not sent a reach number.`);
  if (noClicks) out.push(NO_CLICKS.includes(network) ? `${name} does not report clicks.` : `${name} has not sent a click number.`);
  return out.join(" ");
}
