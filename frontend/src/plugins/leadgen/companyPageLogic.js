// What the full company page works out from its data. No screens here.
const KIND_TITLE = { linkedin: "LinkedIn", facebook: "Facebook", x: "X", instagram: "Instagram", youtube: "YouTube", tiktok: "TikTok" };
// Where a value came from, in words a person knows. Suppliers are never named.
const SOURCE_WORD = { record: "company record", register: "register", web: "web search", linkedin: "page search", social: "page search", research: "research",
  licensed: "business data", scrape: "web scrape", apollo: "deep web search", google_places: "deep web search" };

const href = (p) => (p.kind === "phone" ? `tel:${p.value.replace(/\s+/g, "")}` : p.kind === "email" ? `mailto:${p.value}` : /^https?:/i.test(p.value) ? p.value : `https://${p.value}`);

function plain(kind, value) {
  const v = String(value || "").trim().toLowerCase();
  if (kind === "phone") return v.replace(/\D/g, "").replace(/^(0044|44)0?/, "0");
  if (kind === "email") return v;
  return v.replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/+$/, "");
}

// The other values we hold for a company, apart from the ones the contact card already shows. { email, phone, website, other }
export function extraPoints(data, contacts = [], links = {}) {
  const out = { email: [], phone: [], website: [], other: [] };
  const seen = new Set();
  for (const k of contacts) if (k.value) seen.add(`${k.kind}:${plain(k.kind, k.value)}`);
  for (const [net, url] of Object.entries(links || {})) if (url) seen.add(`${net}:${plain(net, url)}`);
  for (const p of data?.points || []) {
    if (p.hidden && contacts.some((k) => k.kind === p.kind && k.closed)) continue;
    const key = `${p.kind}:${p.hidden ? p.id : plain(p.kind, p.value)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const from = p.confidence === "picked" ? "you chose it" : SOURCE_WORD[p.source] || "found";
    if (out[p.kind]) out[p.kind].push({ ...p, href: p.hidden ? "" : href(p), from });
    else if (KIND_TITLE[p.kind] && !p.hidden) out.other.push({ ...p, href: href(p), from, title: KIND_TITLE[p.kind] });
  }
  return out;
}

export function duplicateText(data) {
  const shared = data?.shared_with || [];
  if (!shared.length) return "";
  const what = [...new Set(shared.map((s) => (s.kind === "phone" ? "phone number" : s.kind === "email" ? "email" : s.kind === "website" ? "website" : `${KIND_TITLE[s.kind] || s.kind} page`)))];
  const who = [...new Map(shared.flatMap((s) => s.records).map((r) => [r.id, `${r.name}${r.postcode ? ` (${r.postcode})` : ""}`])).values()].slice(0, 3);
  return `${who.join(", ")} ${who.length === 1 ? "has" : "have"} the same ${what.join(" and ")}.`;
}

export function daysUntil(text, now = new Date()) {
  const d = new Date(text);
  if (Number.isNaN(d.getTime())) return null;
  return Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000);
}

export function dueWords(days) {
  if (days == null) return "";
  if (days < 0) return "Date has passed";
  if (days === 0) return "Today";
  return days === 1 ? "Tomorrow" : `In ${days} days`;
}
