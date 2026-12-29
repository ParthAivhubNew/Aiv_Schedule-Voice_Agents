import { shortDate } from "./companyLogic";

export const LIST_ALL = 5000; // the most people the server takes from one list

const stamp = (l) => String(l.updated_at || l.created_at || "");
export const listWhen = (l) => (stamp(l) ? `Updated ${shortDate(stamp(l))}` : "");

// The chosen list first, then the most recently changed.
export function orderedLists(lists, value, query = "") {
  const q = query.trim().toLowerCase();
  return lists.filter((l) => !q || String(l.name).toLowerCase().includes(q))
    .sort((a, b) => (b.id === value) - (a.id === value) || stamp(b).localeCompare(stamp(a)));
}

// Saving under a name that is taken adds to that list, and the campaign would then go to everyone already in it.
export function freeListName(name, lists) {
  const base = String(name || "").trim().replace(/\s+/g, " ").slice(0, 70);
  const taken = new Set((lists || []).map((l) => String(l.name).trim().toLowerCase()));
  let out = base;
  for (let i = 2; taken.has(out.toLowerCase()); i += 1) out = `${base} (${i})`;
  return out;
}

const n = (k, one, many) => `${k.toLocaleString()} ${k === 1 ? one : many}`;

// What the box says before a list is made from ticked rows. `rows` are the accounts about to be saved; `personal` marks the ones with the person's own email.
export function campaignQuestion({ rows, people = false, personal = [], today = new Date() }) {
  const total = rows.length;
  const what = people ? n(total, "person", "people") : n(total, "company", "companies");
  const day = today.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const lines = ["A campaign needs a list, so we'll make one and open the campaign with it already chosen."];
  if (people) {
    const own = personal.filter(Boolean).length;
    const shared = rows.filter((r, i) => !personal[i] && r.email).length;
    const none = total - own - shared;
    const parts = [`${own.toLocaleString()} of ${total.toLocaleString()} ${total === 1 ? "has" : "have"} a personal email.`];
    if (shared) parts.push(`${shared.toLocaleString()} ${shared === 1 ? "has" : "have"} only the company email, and people who share one get a single email between them.`);
    if (none) parts.push(`${none.toLocaleString()} ${none === 1 ? "has" : "have"} no email and can't be emailed yet.`);
    if (shared || none) parts.push("To reach them personally, cancel and use Find personal email first.");
    lines.push(parts.join(" "));
  } else {
    const none = rows.filter((r) => !r.email).length;
    if (none) lines.push(`${none.toLocaleString()} of ${total.toLocaleString()} ${none === 1 ? "has" : "have"} no email and can't be emailed yet. To look for one, cancel and use Enrich contact first.`);
  }
  lines.push("Nothing is sent until you press Start on the campaign.");
  return { title: `Start a campaign with ${what}`, body: lines.join("\n\n"), name: total === 1 ? (people ? rows[0].contact_name : rows[0].name) : `Find Leads ${people ? "people" : "companies"}, ${day}` };
}

export const PEOPLE_PER_COMPANY = 3;

// The People tab lists companies in order, so one with thirty directors would fill the page: the first few of each show until it is opened.
export function trimPeople(people, opened, limit = PEOPLE_PER_COMPANY) {
  const seen = new Map();
  const shown = [];
  const more = {};
  people.forEach((p) => {
    const id = p.company.id;
    const at = (seen.get(id) || 0) + 1;
    seen.set(id, at);
    if (at <= limit || opened.has(id)) shown.push(p); else more[id] = (more[id] || 0) + 1;
  });
  return { shown, more };
}
