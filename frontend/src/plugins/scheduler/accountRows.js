import { NETWORKS } from "./SocialConnect";
import { allowedChannels } from "./socialRulesUi";

const KINDS = { facebook: "Page", instagram: "Business account", telegram: "Channel" };
const TAB_OF = { "AI pictures": "pictures", "Your company": "company", "New page or note": "company", "Links and testing": "links" };

export const needsSignIn = (a) => a.status !== "connected";
export const tabsWithChanges = (labels) => new Set((labels || []).map((l) => TAB_OF[l]).filter(Boolean));

function followersText(a) {
  if (a.followers == null) return "Follower count not shared";
  const n = Number(a.followers), d = Number(a.followersChange30d || 0);
  return `${n.toLocaleString("en-GB")} follower${n === 1 ? "" : "s"}${d ? ` (${d > 0 ? "+" : ""}${d.toLocaleString("en-GB")} in 30 days)` : ""}`;
}

function row(a, id, label, many) {
  const page = (a.extra || {}).authorType === "organization";
  const name = String(a.handle || "").trim() || String(a.label || "").replace(/^(LinkedIn|X|Facebook|Instagram|Threads|Reddit|Telegram)\s*[·•-]\s*/i, "").trim() || label;
  return { id: a.id, network: id, label, name, page, many, status: a.status, error: a.lastError || "", isDefault: Boolean(a.isDefault), followers: followersText(a),
    kind: id === "linkedin" ? (page ? "Company page" : "Personal profile") : KINDS[id] || "Profile" };
}

// One entry per network the company may use: its accounts, and whether another can be added. Until the server answers, nothing says "Coming soon".
export function networkCards(accounts, apps, social) {
  const ready = (id) => !apps || Boolean((apps.find((x) => x.platform === id) || {}).configured);
  return allowedChannels(Object.keys(NETWORKS).map((id) => ({ id })), social).map(({ id }) => {
    const label = NETWORKS[id][0];
    const mine = (accounts || []).filter((a) => String(a.platform || "").toLowerCase() === id);
    const pages = id === "linkedin" && Boolean(apps) && ready("linkedin_page");
    const soon = !ready(id) && !pages;
    const note = soon ? "We are setting this up" : id === "linkedin" ? (pages ? "Your profile or company pages" : "Personal profile. Company pages are coming soon.") : mine.length ? "Add one more" : "Not connected";
    return { id, label, soon, pages, note, rows: mine.map((a) => row(a, id, label, mine.length > 1)) };
  }).sort((a, b) => Number(a.soon) - Number(b.soon));
}
