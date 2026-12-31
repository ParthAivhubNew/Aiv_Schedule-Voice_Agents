// The Regional manager (plan 17, workstream D): who has the role, who manages whom, and the words the Data access screen uses for it.

export const REGIONAL_MANAGER = "Regional manager";
export const NO_MANAGER = "No regional manager";
export const MANAGER_HELP = "Their regional manager sees their activity and list. View only.";

const roleName = (r) => String((typeof r === "string" ? r : r?.name) || "").trim().toLowerCase();

export const isRegionalManagerRole = (r) => roleName(r) === REGIONAL_MANAGER.toLowerCase();

// Someone whose every role is Regional manager: they land on Team activity and get no Find Leads, Lists or My territory actions.
export function isRegionalManagerOnly(operator) {
  if (!operator || operator.is_admin || operator.role === "Admin") return false;
  const roles = (operator.roles || []).filter((r) => roleName(r));
  return roles.length > 0 && roles.every(isRegionalManagerRole);
}

export const managerName = (id, managers) => {
  if (!id) return "";
  const m = (managers || []).find((x) => x.id === id);
  return m ? m.name : "someone no longer a regional manager";
};

// The confirmation line for a change of regional manager, or none.
export function managerChange(fromId, toId, managers) {
  const from = fromId || "";
  const to = toId || "";
  if (from === to) return [];
  if (!to) return [`Remove ${managerName(from, managers)} as regional manager`];
  return [`Set regional manager to ${managerName(to, managers)}`];
}

// -- Team activity (D3) ---------------------------------------------------------------------------------------------------------------

export const PERIODS = [
  { id: "this_week", label: "This week" },
  { id: "last_week", label: "Last week" },
  { id: "this_month", label: "This month" },
  { id: "custom", label: "Your dates" },
];

// One figure per column, in the order of the table, the tiles and the CSV.
export const COLUMNS = [
  { id: "contacted", label: "Businesses contacted", short: "Contacted" },
  { id: "visits", label: "Visits", short: "Visits" },
  { id: "calls", label: "Calls", short: "Calls" },
  { id: "letters", label: "Letters", short: "Letters" },
  { id: "email_permissions", label: "Email permissions", short: "Email OK" },
  { id: "interested", label: "Interested", short: "Interested" },
  { id: "joined", label: "Joined", short: "Joined" },
  { id: "follow_ups_overdue", label: "Follow-ups overdue", short: "Overdue" },
  { id: "flagged_calls", label: "Calls to check", short: "To check", title: "Calls logged to a number the rules didn't allow. Kept, and shown here to check." },
];

// A card on My activity opens My territory under the matching filter (that list counts what anyone logged, at any time).
export const TERRITORY_FILTER = { contacted: "contacted", visits: "visited", calls: "called", letters: "wrote", email_permissions: "permission",
  interested: "interested", joined: "all", follow_ups_overdue: "follow_up", flagged_calls: "called" };

export function statCards(totals, active) {
  return COLUMNS.map((c) => ({ id: c.id, label: c.label, tip: c.title || "", count: Number(totals?.[c.id] ?? 0), bad: c.id === "flagged_calls" || c.id === "follow_ups_overdue", on: active === c.id }));
}

// The columns the table starts without (turn them on under Columns). One that a number was picked for shows, as the table is sorted by it.
const QUIET_COLUMNS = ["Last signed in", "Letters", "Email OK", "To check"];
export const hiddenColumns = (card) => QUIET_COLUMNS.filter((name) => name !== (COLUMNS.find((c) => c.id === card) || {}).short);

// The one next step for the page, or null: calls to check, then overdue follow-ups, then an advisor who may need support.
export function teamNext(data) {
  if (!data?.rows?.length) return null;
  const own = data.scope === "self";
  const n = (id) => Number(data.totals?.[id] ?? 0);
  const flagged = n("flagged_calls");
  const late = n("follow_ups_overdue");
  if (flagged) return { card: "flagged_calls", what: `Next: check ${flagged} ${flagged === 1 ? "call" : "calls"}.`, why: `${flagged === 1 ? "It was" : "They were"} logged to a number the rules didn't allow.`, button: flagged === 1 ? "See it" : "See them" };
  if (late) return { card: "follow_ups_overdue", what: own ? `Next: do ${late} overdue ${late === 1 ? "follow-up" : "follow-ups"}.` : `Next: ask about ${late} overdue ${late === 1 ? "follow-up" : "follow-ups"}.`, why: "The follow-up date has passed.", button: late === 1 ? "See it" : "See them" };
  const quiet = data.rows.filter((r) => (r.badges || []).includes("support"));
  if (!own && quiet.length) return { badge: "support", what: `Next: talk to ${quiet[0].name}${quiet.length > 1 ? ` and ${quiet.length - 1} more` : ""}.`, why: "They may need support.", button: "Show in the table" };
  return null;
}

const KIND_WORDS = { visit: "Visit", call: "Call", letter: "Letter", note: "Note", email: "Email", permission: "Email permission" };

export function itemLine(it) {
  return [KIND_WORDS[it.kind] || it.kind, it.outcome].filter(Boolean).join(" · ");
}

export function itemsHeading(card, n, capped) {
  const label = (COLUMNS.find((c) => c.id === card) || {}).label || "";
  return `${label}: ${capped ? `the newest ${n}` : n} ${n === 1 ? "entry" : "entries"}`;
}

export const advisorsWith = (rows, card) => (card ? rows.filter((r) => Number(r[card] || 0) > 0) : rows);

export const EMPTY_DATES = "Choose a start and an end date.";
export const LOAD_ERROR = "Couldn't load team activity. Try again.";

// The query for the API, or null while custom dates are incomplete.
export function periodQuery(period, from = "", to = "") {
  if (period !== "custom") return { period };
  if (!from || !to) return null;
  return { period, from, to };
}

export const queryString = (q) => new URLSearchParams(q || {}).toString();

export function headline(data) {
  if (!data) return "";
  if (data.scope === "self") return `You · ${data.period?.words || ""}`;
  const who = data.scope === "manager" ? "Your team" : "Everyone with a territory";
  const n = data.advisors || 0;
  return `${who} · ${n} ${n === 1 ? "advisor" : "advisors"} · ${data.period?.words || ""}`;
}

const DAY = 86400000;

// "Today", "Yesterday", "3 days ago" or "Never", counted in whole calendar days.
export function lastActiveText(iso, now = new Date()) {
  if (!iso) return "Never";
  const at = new Date(/[Z+]/.test(iso.slice(19)) ? iso : `${iso}Z`);
  if (Number.isNaN(at.getTime())) return "Never";
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.max(0, Math.round((start(now) - start(at)) / DAY));
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return `${days} days ago`;
}

export const BADGE_TONES = { champion: "green", support: "amber", on_track: "slate", new: "slate" };

export const csvName = (data) => (data?.period ? `team-activity-${data.period.from}-to-${data.period.to}.csv` : "team-activity.csv");
