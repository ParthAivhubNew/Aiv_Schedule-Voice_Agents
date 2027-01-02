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
  { id: "call", label: "Can call", tip: "Every phone number we hold. Green bullet: TPS/CTPS checked in the last 14 days, call now. Amber or red: recheck first." },
  { id: "email", label: "Can email now", tip: "A company, or a sole trader or partnership who gave permission" },
  { id: "visit", label: "Visit or post first", tip: "No call or email allowed yet, but a visit or a letter is" },
  { id: "follow_up", label: "Follow-ups due", tip: "Your follow-ups due today or earlier, oldest first. Logging anything on the business closes it." },
  { id: "flagged", label: "Calls to check", tip: "Calls logged when the rules said not to call (TPS, CTPS, do not contact, or no recent check). Kept, never refused.", only: true },
];

const TILE_TONES = { all: "var(--ui-accent)", call: C.success, email: C.info, visit: C.filterAmber, follow_up: C.amber, flagged: C.dangerInk };

// Plan 17, D4: the filters on an advisor's list opened by their regional manager, from what was logged against each business. Counted over
// the whole territory by the server, like the tiles above.
export const ACTIVITY_FILTERS = [
  { id: "contacted", label: "Contacted", tip: "A visit, call or letter was logged on the business, by anyone, at any time" },
  { id: "visited", label: "Visited", tip: "A visit was logged on the business, by anyone, at any time" },
  { id: "called", label: "Called", tip: "A call was logged on the business, by anyone, at any time" },
  { id: "wrote", label: "Wrote", tip: "A letter was logged on the business, by anyone, at any time" },
  { id: "noted", label: "Has notes", tip: "A note was logged on the business, or written with a visit, call or letter, by anyone, at any time" },
  { id: "follow_up_set", label: "Follow-up set", tip: "Your open follow-ups, on any date, soonest first" },
  { id: "dnc", label: "Do not contact", tip: "Marked do not contact: every channel is closed" },
  { id: "permission", label: "Email permission", tip: "They said yes to email, and haven't withdrawn it" },
  { id: "interested", label: "Interested", tip: "Someone logged \"Spoke: interested\"" },
  { id: "not_contacted", label: "Not contacted", tip: "Nothing logged yet" },
];
const ACTIVITY_TONES = { contacted: "var(--ui-accent)", visited: C.filterAmber, called: C.success, wrote: C.slate, noted: C.info, follow_up_set: C.amber,
  dnc: C.dangerInk, permission: C.info, interested: C.success, not_contacted: C.slate };
export function activityCards(counts) {
  const c = counts || {};
  return ACTIVITY_FILTERS.filter((t) => t.id in c).map((t) => ({ ...t, tone: ACTIVITY_TONES[t.id], count: Number(c[t.id] || 0) }));
}
export const readOnlyLine = (name) => `View only: ${name || "this advisor"}'s list. You can see every business and what was logged, but can't log, contact or change anything for them. Every view is recorded.`;

// "Calls to check" only comes in the counts for administrators (plan 17, C6), so it only shows for them.
export function tileCards(counts) {
  const c = counts || {};
  return TILES.filter((t) => !t.only || t.id in c).map(({ only: _only, ...t }) => ({ ...t, tone: TILE_TONES[t.id], count: Number(c[t.id] || 0),
    sub: t.id === "call" ? callSub(c) : "" }));
}

function callSub(c) {
  const ready = Number(c.call_ready ?? c.call ?? 0), due = Number(c.tps_due || 0);
  return due ? `${ready.toLocaleString("en-GB")} ready now · ${due.toLocaleString("en-GB")} recheck due` : "";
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

export const KIND_WORDS = { visit: "Visited", call: "Called", letter: "Wrote", email: "Emailed", note: "Note" };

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
  { id: "soft_opt_in", label: "Soft opt-in", email: true },
];

// Plan 17, C8: the soft opt-in, for email only. Recorded with why it applies and since when; every email offers an opt-out.
export const SOFT_BASES = [
  { id: "existing_customer", label: "Existing customer" },
  { id: "lapsed_customer", label: "Past (lapsed) customer" },
  { id: "similar_enquiry", label: "Asked about a similar service" },
];
export const methodsFor = (channel, granted) => METHODS.filter((m) => !m.email || (channel === "email" && granted));

export const PERMISSION_WORDS = { email: "email", call: "phone calls" };

export function permissionLine(p) {
  const what = PERMISSION_WORDS[p.channel] || p.channel;
  const how = (METHODS.find((m) => m.id === p.method) || {}).label || "";
  const who = p.person_name ? ` (${p.person_name})` : "";
  const by = p.by_name ? `, recorded by ${p.by_name}` : "";
  const when = p.at ? ` on ${new Date(p.at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}` : "";
  if (p.method === "soft_opt_in") {
    const basis = (SOFT_BASES.find((b) => b.id === p.basis) || {}).label || "";
    return `Soft opt-in for ${what}${basis ? ` (${basis.toLowerCase()}${p.basis_on ? ` since ${p.basis_on}` : ""})` : ""}${by}${when}`;
  }
  return `${p.granted ? "Said yes to" : "Withdrew"} ${what}${who}${how ? `, ${how.toLowerCase()}` : ""}${by}${when}`;
}

// The error a person reads: the server's own sentence when it sent one.
export function errorText(e, fallback = "Something went wrong. Try again.") {
  const generic = e && e.status && (e.generic || e.message === `Request failed with status ${e.status}`);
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

// "New in your areas" (plan 16, step 1.3): the heading over the server's list, read 5 at a time with Previous and Next.
export function newHeading(info) {
  if (!info) return "";
  const days = info.days || 30;
  const n = Number(info.total || 0);
  if (!n) return `Nothing new in your areas in the last ${days} days.`;
  return `${n.toLocaleString()} new in your areas in the last ${days} days`;
}
// How many "New in your areas" rows to a page: 5 (so the tiles and the list below are in view), 10, 25, 50 or a number of their own up to 50.
// Remembered in this browser, like Find Leads' page size.
export const NEW_DEFAULT = 5;
export const NEW_SIZES = [5, 10, 25, 50];
export const NEW_MAX = 50;
const NEW_SIZE_KEY = "aivhub_territory_new_size";
export const clampNewSize = (n) => { const v = Math.floor(Number(n)); return v >= 1 && v <= NEW_MAX ? v : NEW_DEFAULT; };
export function readNewSize() {
  try { return clampNewSize(localStorage.getItem(NEW_SIZE_KEY)); } catch { return NEW_DEFAULT; }
}
export function writeNewSize(n) {
  try { localStorage.setItem(NEW_SIZE_KEY, String(clampNewSize(n))); } catch { /* the choice just isn't remembered */ }
}

// How many businesses the main list shows to a page: 7 to start, then 10, 25, 50 or their own number up to 50. Remembered in this browser.
export const LIST_DEFAULT = 7;
export const LIST_SIZES = [7, 10, 25, 50];
const LIST_SIZE_KEY = "aivhub_territory_list_size";
// A manager looking at an advisor's list (from Team activity) starts at 5, with its own remembered choice.
export const VIEW_DEFAULT = 5;
export const VIEW_SIZES = [5, 10, 25, 50];
const VIEW_SIZE_KEY = "aivhub_territory_view_size";
export const clampListSize = (n, fallback = LIST_DEFAULT) => { const v = Math.floor(Number(n)); return v >= 1 && v <= NEW_MAX ? v : fallback; };
export function readListSize(viewing = false) {
  const fallback = viewing ? VIEW_DEFAULT : LIST_DEFAULT;
  try { return clampListSize(localStorage.getItem(viewing ? VIEW_SIZE_KEY : LIST_SIZE_KEY), fallback); } catch { return fallback; }
}
export function writeListSize(n, viewing = false) {
  try { localStorage.setItem(viewing ? VIEW_SIZE_KEY : LIST_SIZE_KEY, String(clampListSize(n, viewing ? VIEW_DEFAULT : LIST_DEFAULT))); } catch { /* the choice just isn't remembered */ }
}

// The page range under the list: "11 to 20 of 99", with whether there is a page before and after.
export function newPaging(info) {
  const total = Number((info && info.total) || 0);
  const size = Number((info && info.size) || NEW_DEFAULT);
  const page = Math.max(1, Number((info && info.page) || 1));
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(total, page * size);
  return { from, to, total, page, pages: Math.max(1, Math.ceil(total / size)), prev: page > 1, next: to < total };
}

// -- Logging what happened (plan 17, C2) -------------------------------------------------------------------------------------------------
// The outcomes and who-they-spoke-to choices come from the server (the panel's `outcomes`); these helpers hold only the sheet's own rules,
// which the server checks again.
export const KIND_WORDS_LOG = { visit: "visit", call: "call", letter: "letter", note: "note" };
export const NEEDS_OUTCOME = ["visit", "call"];
export const NOTE_MAX = 1000;
export const BACKDATE_DAYS = 30;
export const FOLLOW_UPS = [
  { id: "none", label: "None" },
  { id: "3d", label: "3 days" },
  { id: "1w", label: "1 week" },
  { id: "2w", label: "2 weeks" },
  { id: "date", label: "A date" },
];
export function outcomeChoices(kind, fromServer) {
  const list = fromServer && fromServer[kind];
  return Array.isArray(list) ? list.map((o) => ({ code: o.code, label: o.label })) : [];
}

// One line of a business's history: "Called 3 days ago by Sam · Spoke: interested · follow up 9 Dec".
export function historyLine(a, now = Date.now()) {
  if (!a) return "";
  const head = a.kind === "note" ? `Note ${ago(a.at, now)}${a.by_name ? ` by ${a.by_name}` : ""}` : lastLine(a, now);
  const due = a.follow_up_due && !a.follow_up_done ? `follow up ${new Date(`${a.follow_up_due}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : "";
  return [head, a.outcome_label, due, a.flag ? `To check: ${a.flag}` : ""].filter(Boolean).join(" · ");
}

// Which of the four buttons a business gets. Call only when the server says a call is allowed now (it then holds a number we may dial, or
// Google's live number was read in the panel); Visit and Letter unless the business is do-not-contact; Note always. None when read-only.
export function actionsFor(row, { canEdit = true, liveNumber = "" } = {}) {
  if (!canEdit || !row) return [];
  const out = [];
  const call = row.channels && row.channels.call;
  if (call && call.state === "yes") out.push("call");
  else if (liveNumber) out.push("call");
  if (!row.dnc) out.push("visit", "letter");
  out.push("note");
  return out;
}

// Whether this kind was ever logged on the business (by anyone), so its button is lit.
export const wasLogged = (row, kind) => Boolean(row && Array.isArray(row.logged) && row.logged.includes(kind));

// A datetime-local value ("2026-12-02T14:05") for a time, in this browser's own time zone.
export function localInput(ms) {
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// The sheet's own check before saving: "" when it may be saved, else the sentence to show.
export function sheetProblem({ kind, outcome, note, when, now = Date.now(), followUp, followDate, emailYes, email }) {
  if (NEEDS_OUTCOME.includes(kind) && !outcome) return "Choose what happened.";
  if (String(note || "").trim().length > NOTE_MAX) return "Keep the note under 1,000 characters.";
  const t = when ? Date.parse(when) : now;
  if (Number.isNaN(t)) return "Give the date and time it happened.";
  if (t > now + 5 * 60000) return "That time is in the future.";
  if (t < now - BACKDATE_DAYS * 86400000) return "You can log something up to 30 days back.";
  if (followUp === "date" && !followDate) return "Choose the follow-up date.";
  if (emailYes && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(email || "").trim())) return "Give the email address they said yes for.";
  return "";
}

// The body the server takes (api/territory.py ActivityBody).
export function activityBody({ kind, outcome, spokeTo, note, when, followUp, followDate, clientId, emailYes, email, wording }) {
  const body = { kind, note: String(note || "").trim(), follow_up: followUp === "date" ? followDate : followUp || "none" };
  if (NEEDS_OUTCOME.includes(kind)) { body.outcome = outcome; if (spokeTo) body.spoke_to = spokeTo; }
  if (emailYes && NEEDS_OUTCOME.includes(kind)) body.email_permission = { granted: true, email: String(email || "").trim(), wording: wording || "" };
  if (when) body.occurred_at = new Date(when).toISOString();
  if (clientId) body.client_id = clientId;
  return body;
}

// The sheet's starting values when changing an entry already saved (plan 17, C7).
export function sheetStart(editing, now = Date.now()) {
  if (!editing) return { when: localInput(now), spokeTo: "", outcome: "", note: "", followUp: "none", followDate: "" };
  const t = Date.parse(editing.at);
  return { when: localInput(Number.isNaN(t) ? now : t), spokeTo: editing.spoke_to || "", outcome: editing.outcome || "", note: editing.note || "",
    followUp: editing.follow_up_due && !editing.follow_up_done ? "date" : "none", followDate: editing.follow_up_done ? "" : editing.follow_up_due || "" };
}

// What a change sends: the same fields as a new entry, without its id.
export function editBody(args) {
  const { kind: _k, client_id: _c, email_permission: _e, ...rest } = activityBody(args);
  return rest;
}

// The advisor's export (plan 17, C9): the query for a period, both ends optional (the server takes the last 90 days when none is given).
export function exportRange(from, to) {
  const p = new URLSearchParams();
  if (from) p.set("from", from);
  if (to) p.set("to", to);
  const s = p.toString();
  return s ? `?${s}` : "";
}

export function newClientId() {
  const c = globalThis.crypto;
  const hex = c && c.randomUUID ? c.randomUUID().replace(/-/g, "") : `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}`;
  return `act_${hex.slice(0, 32)}`;
}

// The Call button keeps {business_id, name, started_at} in this tab while the dialler is open; on coming back within two hours the outcome
// sheet opens with the time filled in. Nothing about the call itself is recorded.
export const PENDING_CALL_KEY = "aivhub_territory_call";
export const PENDING_CALL_MS = 2 * 3600 * 1000;

export function savePendingCall(store, entry) {
  try { store.setItem(PENDING_CALL_KEY, JSON.stringify(entry)); } catch { /* the sheet just won't open by itself */ }
}

export function readPendingCall(store, now = Date.now()) {
  try {
    const raw = store.getItem(PENDING_CALL_KEY);
    if (!raw) return null;
    const e = JSON.parse(raw);
    if (!e || !e.business_id || !(now - Number(e.started_at) < PENDING_CALL_MS)) { store.removeItem(PENDING_CALL_KEY); return null; }
    return e;
  } catch { return null; }
}

export function clearPendingCall(store) {
  try { store.removeItem(PENDING_CALL_KEY); } catch { /* nothing kept */ }
}

export const telHref = (number) => `tel:${String(number || "").replace(/[^\d+]/g, "")}`;

// "Follow up due 9 Dec" (or "Follow up overdue since 2 Dec") on a row.
export function dueLine(due, now = Date.now()) {
  if (!due) return "";
  const t = Date.parse(`${due}T00:00:00`);
  if (Number.isNaN(t)) return "";
  const day = new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const today = new Date(now); today.setHours(0, 0, 0, 0);
  if (t < today.getTime()) return `Follow-up overdue since ${day}`;
  if (t === today.getTime()) return "Follow-up due today";
  return `Follow-up due ${day}`;
}

// Plan 17, C4: "Another advisor (Sam) called 3 days ago", in amber, so two advisors don't contact the same business twice in a month.
const RECENT_VERBS = { visit: "visited", call: "called", letter: "wrote", email: "emailed" };
export function recentLine(r, now = Date.now()) {
  if (!r) return "";
  return `Another advisor${r.by_name ? ` (${r.by_name})` : ""} ${RECENT_VERBS[r.kind] || "contacted them"} ${ago(r.at, now)}`;
}

// Plan 17, C5: the sheet offers "They said yes to email" for a sole trader or partnership whose email is "ask first", or who has no address
// yet (they give it with their permission). The server's channel answer carries action "record_permission" in exactly those cases.
export function canTakeEmailYes(business) {
  if (!business || business.dnc) return false;
  if (business.kind === "company" || business.kind === "llp") return false;
  const e = business.channels && business.channels.email;
  return Boolean(e && e.action === "record_permission");
}

// The status chip on a row and in the panel.
const STATUS_TONES = { new: "slate", contacted: "info", interested: "success", not_now: "amber", joined: "success", do_not_contact: "slate", ended: "slate" };
export const DNC_STATUS = { code: "do_not_contact", label: "Do not contact" };
export function statusChip(status) {
  const s = status || { code: "new", label: "New" };
  return { label: s.label || "New", tone: STATUS_TONES[s.code] || "slate" };
}

// Plan 17, C10: what an advisor is told about what's recorded. FSB approves this wording before go-live (D6): change it here, and only here.
export const PRIVACY_NOTE = {
  link: "What's recorded and who sees it",
  title: "What's recorded and who sees it",
  lines: [
    "When you log a visit, call, letter or note, we keep what you entered, your name and the time.",
    "Your regional manager and your organisation's administrators can see the activity you log.",
    "We don't track where you are, and calls are never recorded.",
    "You can see your own figures, and download your own activity.",
    "You can change or delete an entry of your own for 24 hours after saving it.",
  ],
};

// The Today tab (services/today_list.py): ten businesses to contact first. Plain words for its summary and for the manager's report.
export const TODAY_TITLE = "Today";
export const TODAY_EMPTY = "Nothing to contact first today. Every business in your territory has been contacted lately, or has no phone number or email we may use.";
export const TODAY_WAITING = "Your Today list is being made. It appears here by itself.";

export function todayLine(data) {
  const total = Number(data?.total || 0);
  if (!total) return "";
  const done = Number(data?.contacted || 0);
  return done >= total ? `All ${total} contacted today. Well done.` : `${done} of ${total} contacted today.`;
}

const KIND_DONE = { call: "Called", visit: "Visited", letter: "Wrote" };
export const doneLine = (row) => (row?.contacted ? `${KIND_DONE[row.contacted_kind] || "Contacted"} today` : "");

export function reportLine(rep) {
  if (!rep || !rep.listed) return "";
  return `Last 7 days: ${rep.contacted} of ${rep.listed} listed businesses contacted (${Math.round((rep.rate || 0) * 100)}%).`;
}

// A search typed while a tile is picked looks only inside that tile: say so when the tile hides what the search found elsewhere.
export function tileMissLine(tile, counts) {
  const all = Number(counts?.all || 0);
  if (!tile || tile === "all" || !all) return "";
  const label = ([...TILES, ...ACTIVITY_FILTERS].find((t) => t.id === tile) || {}).label || "this filter";
  return `No match under "${label}". ${all.toLocaleString("en-GB")} ${all === 1 ? "business matches" : "businesses match"} in All businesses.`;
}

// Why "Can call now" is small: numbers we hold whose TPS/CTPS check is missing or more than 14 days old can't be called until rechecked.
export function tpsLine(counts) {
  const due = Number(counts?.tps_due || 0);
  if (!due) return "";
  const aged = Number(counts?.tps_aged || 0);
  const head = `${due.toLocaleString("en-GB")} ${due === 1 ? "number needs" : "numbers need"} a TPS/CTPS recheck before calling`;
  return aged ? `${head}: ${aged.toLocaleString("en-GB")} last checked more than 14 days ago, the rest never checked.` : `${head}.`;
}

export async function copyText(value) {
  try { await navigator.clipboard.writeText(value); return true; } catch (_) { /* older browsers and plain http fall back below */ }
  try {
    const box = document.createElement("textarea");
    box.value = value;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    return ok;
  } catch (_) { return false; }
}

export const TPS_DAYS = 14;
const shortDay = (ms) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

// The TPS bullet on a row: when the number was last checked and when it needs checking again. tone: ok (green), due (amber), never (red).
export function tpsRow(tps, now = Date.now()) {
  if (!tps) return null;
  const t = tps.checked_at ? Date.parse(tps.checked_at) : NaN;
  if (Number.isNaN(t)) return { tone: "never", text: "TPS/CTPS never checked · check before calling" };
  const due = t + TPS_DAYS * 86400000;
  if (tps.due || due <= now) return { tone: "due", text: `TPS/CTPS last checked ${shortDay(t)} · recheck due since ${shortDay(due)}` };
  return { tone: "ok", text: `TPS/CTPS checked ${shortDay(t)} · recheck by ${shortDay(due)}` };
}

export const tpsRowLine = (tps, now) => tpsRow(tps, now)?.text || "";

export function tpsRunLine(done, total) {
  return `Checked ${done.toLocaleString("en-GB")} of ${total.toLocaleString("en-GB")} numbers…`;
}
