import { C } from "../../../tokens";

// My territory: everything the page shows about a channel comes from the server's answer (api/territory.py). These helpers only turn that
// answer into words and colours; no rule is decided here.

export const CHANNELS = [
  { id: "visit", label: "Visit" },
  { id: "post", label: "Post" },
  { id: "call", label: "Call" },
  { id: "email", label: "Email" },
];

export const TILES = [
  { id: "all", label: "All businesses", tip: "Every business in this territory, members left out" },
  { id: "call", label: "Can call now", tip: "A number that passed TPS/CTPS and nothing blocks a call" },
  { id: "email", label: "Can email now", tip: "A company, or a sole trader or partnership who gave permission" },
  { id: "visit", label: "Visit or post first", tip: "No call or email allowed yet, but a visit or a letter is" },
];

const TILE_TONES = { all: "var(--ui-accent)", call: C.success, email: C.info, visit: C.filterAmber };

export function tileCards(counts) {
  return TILES.map((t) => ({ ...t, tone: TILE_TONES[t.id], count: Number((counts || {})[t.id] || 0) }));
}

// The pill for one channel: ✓ green allowed, ? amber ask first, struck-through grey not allowed. Google: read live when opened.
export function pillOf(channel, answer) {
  const label = (CHANNELS.find((c) => c.id === channel) || {}).label || channel;
  const state = (answer && answer.state) || "no";
  const reason = (answer && answer.reason) || "";
  if (state === "yes") return { label, mark: "✓", state, tone: C.success, bg: C.greenSoft, struck: false, title: `${label}: allowed. ${reason}` };
  if (state === "ask") return { label, mark: "?", state, tone: C.amber, bg: C.amberSoft, struck: false, title: `${label}: ${reason}` };
  if (state === "google") return { label, mark: "G", state, tone: C.cobalt, bg: C.cobaltSoft, struck: false, title: `${label}: ${reason}` };
  return { label, mark: "", state: "no", tone: C.slateLight, bg: "transparent", struck: true, title: `${label}: not allowed. ${reason}` };
}

export const KIND_WORDS = { visit: "Visited", call: "Called", letter: "Wrote", email: "Emailed" };

export function ago(iso, now = Date.now()) {
  if (!iso) return "";
  const t = Date.parse(/[Z+]/.test(String(iso).slice(19)) ? iso : `${iso}Z`);
  if (Number.isNaN(t)) return "";
  const days = Math.floor((now - t) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  return months === 1 ? "a month ago" : `${months} months ago`;
}

// "Visited 3 days ago by Sam" for a row, so two advisors don't knock on the same door.
export function lastLine(last, now = Date.now()) {
  if (!last) return "";
  const when = ago(last.at, now);
  return `${KIND_WORDS[last.kind] || "Contacted"} ${when}${last.by_name ? ` by ${last.by_name}` : ""}`;
}

export function territoryQuery({ tile = "all", q = "", page = 1, forId = "", size = 0 } = {}) {
  const p = new URLSearchParams();
  if (tile && tile !== "all") p.set("tile", tile);
  if (q && q.trim()) p.set("q", q.trim());
  if (page > 1) p.set("page", String(page));
  if (size) p.set("size", String(size));
  if (forId) p.set("for", forId);
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const forParam = (forId) => (forId ? `?for=${encodeURIComponent(forId)}` : "");

export const METHODS = [
  { id: "visit", label: "On a visit" },
  { id: "call", label: "On a call" },
  { id: "form", label: "On a form" },
];

export const PERMISSION_WORDS = { email: "email", call: "phone calls" };

export function permissionLine(p) {
  const what = PERMISSION_WORDS[p.channel] || p.channel;
  const how = (METHODS.find((m) => m.id === p.method) || {}).label || "";
  const who = p.person_name ? ` (${p.person_name})` : "";
  const by = p.by_name ? `, recorded by ${p.by_name}` : "";
  const when = p.at ? ` on ${new Date(p.at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}` : "";
  return `${p.granted ? "Said yes to" : "Withdrew"} ${what}${who}${how ? `, ${how.toLowerCase()}` : ""}${by}${when}`;
}

// The error a person reads: the server's own sentence when it sent one.
export function errorText(e, fallback = "Something went wrong. Try again.") {
  const generic = e && e.status && e.message === `Request failed with status ${e.status}`;
  if (e && e.message && !generic) return e.message;
  return fallback;
}

export function showMoreText(shown, total) {
  const left = Math.max(0, total - shown);
  return left ? `Show more (${left.toLocaleString("en-GB")} left)` : "";
}

// The first open of a territory: it is worked out in the background, and the page fills in by itself.
export function readyLine(districts) {
  const where = (districts || []).length ? ` (${districts.join(", ")})` : "";
  return `Getting your territory${where} ready. The first time takes about half a minute; this page fills in by itself.`;
}

export const STALE_LINE = "Showing your territory as it was earlier today. It is being refreshed and updates by itself.";

// "New in your areas" (plan 16, step 1.3): the heading over the server's list, read 10 at a time with Previous and Next.
export function newHeading(info) {
  if (!info) return "";
  const days = info.days || 30;
  const n = Number(info.total || 0);
  if (!n) return `Nothing new in your areas in the last ${days} days.`;
  return `${n.toLocaleString()} new in your areas in the last ${days} days`;
}
// How many "New in your areas" rows to a page: 10, 25, 50 or a number of their own up to 50. Remembered in this browser, like Find Leads' page size.
export const NEW_SIZES = [10, 25, 50];
export const NEW_MAX = 50;
const NEW_SIZE_KEY = "aivhub_territory_new_size";
export const clampNewSize = (n) => { const v = Math.floor(Number(n)); return v >= 1 && v <= NEW_MAX ? v : 10; };
export function readNewSize() {
  try { return clampNewSize(localStorage.getItem(NEW_SIZE_KEY)); } catch { return 10; }
}
export function writeNewSize(n) {
  try { localStorage.setItem(NEW_SIZE_KEY, String(clampNewSize(n))); } catch { /* the choice just isn't remembered */ }
}

// The page range under the list: "11 to 20 of 99", with whether there is a page before and after.
export function newPaging(info) {
  const total = Number((info && info.total) || 0);
  const size = Number((info && info.size) || 10);
  const page = Math.max(1, Number((info && info.page) || 1));
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(total, page * size);
  return { from, to, total, page, pages: Math.max(1, Math.ceil(total / size)), prev: page > 1, next: to < total };
}
