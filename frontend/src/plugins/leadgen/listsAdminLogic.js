// How an admin finds their way round everyone's lists: who made them, filtering to one person, ordering, and grouping by person.
// A list carries the maker as `owner` (a name) and, for newer ones, `owner_id`. An older list may have the name only, or nothing.

export const NO_OWNER = "No owner recorded";
export const NO_OWNER_KEY = "none";

const lower = (v) => String(v || "").trim().toLowerCase();

// The viewer is { id, name, username } from the lists reply.
export function isMine(list, viewer) {
  if (!viewer) return false;
  return !!list.owner_id && list.owner_id === viewer.id; // never by name: two people can share one
}

// One key per person, so a newer list (with an id) and an older one (name only) by the same person land together.
export function ownerKeyer(lists, viewer) {
  const idByName = new Map();
  (lists || []).forEach((l) => { if (l.owner_id && l.owner) idByName.set(lower(l.owner), l.owner_id); });
  return (l) => {
    if (l.owner_id) return l.owner_id;
    if (isMine(l, viewer)) return viewer.id;
    const maker = lower(l.owner);
    if (!maker) return NO_OWNER_KEY;
    return idByName.get(maker) || `name:${maker}`;
  };
}

export const ownerLabel = (l) => (l.owner && String(l.owner).trim()) || NO_OWNER;

// The People panel: everyone with lists, with how many lists and companies each holds. The signed-in admin first, then by name.
export function peopleOf(lists, viewer) {
  const keyOf = ownerKeyer(lists, viewer);
  const by = new Map();
  (lists || []).filter((l) => !l.virtual).forEach((l) => {
    const key = keyOf(l);
    const row = by.get(key) || { key, label: key === NO_OWNER_KEY ? NO_OWNER : ownerLabel(l), lists: 0, companies: 0, me: !!viewer && key === viewer.id };
    if (row.label === NO_OWNER && key !== NO_OWNER_KEY) row.label = ownerLabel(l);
    row.lists += 1;
    row.companies += (l.ids || []).length;
    by.set(key, row);
  });
  return [...by.values()].sort((a, b) => (b.me - a.me) || a.label.localeCompare(b.label));
}

// person: "all", "me", or a key from peopleOf. q: matched against the list name and its owner.
export function filterLists(lists, { person = "all", q = "", viewer = null } = {}) {
  const keyOf = ownerKeyer(lists, viewer);
  const needle = lower(q);
  return (lists || []).filter((l) => {
    if (person === "me" && !isMine(l, viewer)) return false;
    if (person !== "all" && person !== "me" && keyOf(l) !== person) return false;
    return !needle || lower(l.name).includes(needle) || lower(l.owner).includes(needle);
  });
}

export const SORTS = [
  { key: "edited", label: "Last edited", dir: "desc" },
  { key: "made", label: "Date made", dir: "desc" },
  { key: "name", label: "Name", dir: "asc" },
  { key: "owner", label: "Owner", dir: "asc" },
  { key: "size", label: "Companies", dir: "desc" },
  { key: "ready", label: "Ready to email", dir: "desc" },
  { key: "email", label: "With an email", dir: "desc" },
  { key: "fit", label: "Avg fit", dir: "desc" },
  { key: "source", label: "Source", dir: "asc" },
];
export const defaultDir = (key) => (SORTS.find((s) => s.key === key) || SORTS[0]).dir;

const when = (iso) => { const t = Date.parse(iso || ""); return Number.isNaN(t) ? 0 : t; };
const VALUE = {
  edited: (l) => when(l.updated_at || l.created_at),
  made: (l) => when(l.created_at),
  name: (l) => lower(l.name),
  owner: (l) => lower(ownerLabel(l)),
  size: (l) => (l.ids || []).length,
  ready: (l) => (l.stats && l.stats.ready) || 0,
  email: (l) => (l.withEmail || []).length,
  fit: (l) => (l.stats && l.stats.avgFit != null ? l.stats.avgFit : -1),
  source: (l) => lower(l.stats && l.stats.source),
};

// Stable: lists that tie keep the order they came in. A list with no date (older ones) goes last when newest-first.
export function sortLists(lists, { key = "edited", dir } = {}) {
  const d = dir || defaultDir(key);
  const read = VALUE[key] || VALUE.edited;
  const sign = d === "asc" ? 1 : -1;
  return (lists || []).map((l, i) => [l, i]).sort(([a, i], [b, j]) => {
    const x = read(a);
    const y = read(b);
    const c = typeof x === "string" ? x.localeCompare(y) : x - y;
    return c ? c * sign : i - j;
  }).map(([l]) => l);
}

// Sections, one per person, the signed-in admin first. Inside each, the lists keep the order given.
export function groupByPerson(lists, viewer) {
  const keyOf = ownerKeyer(lists, viewer);
  const groups = new Map();
  (lists || []).forEach((l) => {
    const key = keyOf(l);
    const g = groups.get(key) || { key, label: key === NO_OWNER_KEY ? NO_OWNER : ownerLabel(l), rows: [], companies: 0, me: !!viewer && key === viewer.id };
    if (g.label === NO_OWNER && key !== NO_OWNER_KEY) g.label = ownerLabel(l);
    g.rows.push(l);
    g.companies += (l.ids || []).length;
    groups.set(key, g);
  });
  return [...groups.values()].sort((a, b) => (b.me - a.me) || a.label.localeCompare(b.label));
}

// "Asha P. · 12 lists · 340 companies"
export const personLine = (p) => `${p.label} · ${p.lists ?? p.rows.length} ${(p.lists ?? p.rows.length) === 1 ? "list" : "lists"} · ${p.companies.toLocaleString("en-GB")} ${p.companies === 1 ? "company" : "companies"}`;
