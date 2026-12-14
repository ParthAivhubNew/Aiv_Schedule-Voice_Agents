// What the company page shows, worked out from the server's profile. No screens here, so it can be tested on its own.

export const TABS = [["overview", "Overview"], ["people", "People"], ["filings", "Filings and money"], ["activity", "Activity"]];
export const STATUS_PILL = { green: "green", amber: "amber", red: "red", slate: "slate" };
export const SIGNAL_TONES = { opportunity: "green", caution: "amber", info: "blue" };
export const SOURCE_WORDS = { register: "Register", web: "Web", missing: "Not known", website: "Company site", licensed: "Business data", scrape: "Web scrape",
  research: "Research", google_places: "Google", apollo: "Apollo", record: "Company record" };
// The word for where a company page contact came from (the server's contact.source), "Register" only for a register.
export const contactSourceWord = (source) => SOURCE_WORDS[source] || "Company record";

// "BRIGHT CAFE LIMITED" -> "Bright Cafe Limited". Names that are already mixed case are left as they are.
export function niceName(name) {
  const s = String(name || "");
  if (!s || s !== s.toUpperCase()) return s;
  return s.toLowerCase().replace(/(^|[\s&(/-])([a-z])/g, (_, a, b) => a + b.toUpperCase()).replace(/\b(Ltd|Llp|Plc|Uk)\b/g, (w) => (w === "Uk" ? "UK" : w.toUpperCase() === "LTD" ? "Ltd" : w.toUpperCase()));
}

// The line under the name: type, place, age, size. Only what is known.
export function subLine(c) {
  return [c.type, c.region ? niceName(c.region) : "", c.age ? c.age : c.incorporated ? `since ${c.incorporated.split(" ").slice(-1)[0]}` : "", c.size ? `${c.size} company` : ""].filter(Boolean).join(" · ");
}

// Contact details in display order, each with a link and where it came from. A missing one has no link and offers to be found.
export function contactRows(contact) {
  const link = { website: (v) => (/^https?:/i.test(v) ? v : `https://${v}`), phone: (v) => `tel:${v.replace(/\s+/g, "")}`, email: (v) => `mailto:${v}` };
  return ["website", "phone", "email"].map((kind) => {
    const c = (contact && contact[kind]) || { value: "", source: "missing", label: "Not known yet" };
    const shown = kind === "website" ? c.value.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "") : c.value;
    return { kind, value: c.value, shown, href: c.value ? link[kind](c.value) : "", source: c.source, sourceWord: SOURCE_WORDS[c.source] || c.source, label: c.label, canFind: c.source === "missing", missed: c.missed || "", closed: Boolean(c.closed) };
  });
}

// Why now: opportunities first, then cautions, then plain information.
export function orderSignals(signals) {
  const rank = { opportunity: 0, caution: 1, info: 2 };
  return [...(signals || [])].sort((a, b) => (rank[a.tone] ?? 3) - (rank[b.tone] ?? 3));
}

// One person's second line: how long in the role, nationality, trade, where they live, birth year. Only what the register publishes.
export function personMeta(o) {
  const y = o.years_in_role;
  const years = y == null ? "" : y === 0 ? "joined this year" : `${y} ${y === 1 ? "year" : "years"} in the role`;
  return [years, o.nationality, o.occupation, o.country_of_residence ? `lives in ${o.country_of_residence}` : "", o.born_year ? `born ${o.born_year}` : ""].filter(Boolean).join(" · ");
}

// Filings as label/value rows, skipping what is not stored. `warn` marks a date that has passed.
export function filingRows(c) {
  const rows = [];
  if (c.accounts && c.accounts.category) rows.push({ label: "Accounts filed as", value: c.accounts.category });
  if (c.accounts && c.accounts.last_made) rows.push({ label: "Last accounts", value: c.accounts.last_made });
  if (c.accounts && c.accounts.next_due) rows.push({ label: "Next accounts due", value: c.accounts.next_due, warn: Boolean(c.accounts.overdue), note: c.accounts.overdue ? "overdue" : "" });
  if (c.confirmation && c.confirmation.last) rows.push({ label: "Last confirmation statement", value: c.confirmation.last });
  if (c.confirmation && c.confirmation.next_due) rows.push({ label: "Next confirmation statement", value: c.confirmation.next_due });
  if (c.charges && c.charges.total) rows.push({ label: "Charges", value: `${c.charges.outstanding} outstanding, ${c.charges.satisfied} settled` });
  if (c.country) rows.push({ label: "Country of origin", value: c.country });
  return rows;
}

// An owner who is also a director is one person: "Mr Martin Richard Zawadzki" is officer Martin Zawadzki.
const words = (t) => String(t || "").toLowerCase().replace(/\b(mr|mrs|ms|miss|dr|sir|dame|prof)\b\.?/g, " ").split(/[^a-z']+/).filter(Boolean);
// A person's email lookup as the screens show it: what was found in this visit, else the email kept from an earlier find.
export function personEmail(found, o) {
  const now = (found || {})[o.name];
  if (now && (now.email || now.busy || now.none || now.error)) return now;
  return o.work_email ? { email: o.work_email, status: o.work_email_status || "" } : now || {};
}

export function sameOfficer(controller, officers) {
  const w = words(controller.name);
  return (officers || []).some((o) => { const f = words(o.first_name)[0], l = words(o.last_name).pop(); return f && l && w.includes(f) && w[w.length - 1] === l; });
}

// A plain count for the People tab label: each person once, even when they are both a director and an owner.
export const peopleCount = (people) => (people ? (people.officers || []).length + (people.controllers || []).filter((c) => !sameOfficer(c, people.officers)).length : 0);

// What happened, when: newest first, with a plain "5 Nov" style date.
export function activityRows(activity) {
  return (activity || []).map((a) => ({ ...a, when: a.at ? new Date(a.at).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "" }));
}

// The register writes officers as "SURNAME, Forename": shown as "Forename Surname".
export function personName(raw) {
  const s = String(raw || "").trim();
  if (!s.includes(",")) return niceName(s);
  const [last, ...rest] = s.split(",");
  return `${niceName(rest.join(",").trim())} ${niceName(last.trim())}`.trim();
}

// "2026-08-31" -> "31 Aug 2026"
export function shortDate(iso) {
  const d = new Date(`${String(iso || "").slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? String(iso || "") : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

// The people as an org chart: one column per kind of role. The register gives no reporting lines, so columns are by role, not by boss.
// An owner who is also a director stays on the director's card ("also an owner") instead of appearing twice.
export function orgGroups(people, query = "") {
  const officers = (people && people.officers) || [];
  const controllers = (people && people.controllers) || [];
  const q = String(query || "").trim().toLowerCase();
  const card = (kind, p) => {
    const name = kind === "officer" ? `${p.first_name || ""} ${p.last_name || ""}`.trim() : personName(p.name);
    return {
      key: `${kind}:${p.name || name}`, kind, name, raw: p,
      role: kind === "officer" ? p.role || "Officer" : (p.controls || []).join(", ") || "Owner or controller",
      meta: kind === "officer" ? personMeta(p) : [p.since ? `since ${p.since.slice(0, 4)}` : "", p.nationality, p.country_of_residence ? `lives in ${p.country_of_residence}` : ""].filter(Boolean).join(" · "),
      reason: p.reason || "", alsoOwner: kind === "officer" && controllers.some((c) => sameOfficer(c, [p])),
      ownership: kind === "officer" ? ((controllers.find((c) => sameOfficer(c, [p])) || {}).controls || []).join(", ") : (p.controls || []).join(", "),
    };
  };
  const secretary = (o) => /secretar/i.test(o.role || "");
  const groups = [
    { key: "directors", title: "Directors", tone: "green", people: officers.filter((o) => !secretary(o)).map((o) => card("officer", o)) },
    { key: "secretaries", title: "Secretaries", tone: "blue", people: officers.filter(secretary).map((o) => card("officer", o)) },
    { key: "owners", title: "Owners and controllers", tone: "orange", people: controllers.filter((c) => !sameOfficer(c, officers)).map((c) => card("controller", c)) },
  ];
  return groups.map((g) => ({ ...g, people: q ? g.people.filter((p) => `${p.name} ${p.role}`.toLowerCase().includes(q)) : g.people })).filter((g) => g.people.length);
}

// The register's company type as one short tag. The raw codes ("PRI/LBG/NSC", "ltd") are never shown.
export function legalTag(category, regNo = "") {
  const t = String(category || "").toLowerCase().replace(/[-_]+/g, " ");
  const raw = String(category || "");
  if (/charit/.test(t) || /\bCIO\b/.test(raw) || /^CC-/i.test(String(regNo || ""))) return "Charity";
  if (/public limited|\bplc\b/.test(t)) return "PLC";
  if (/liability partnership|\bllp\b/.test(t)) return "LLP";
  if (/community interest|\bcic\b/.test(t)) return "CIC";
  if (/limited partnership/.test(t)) return "LP";
  if (/unlimited|\bpri\/ultd/.test(t)) return "Unlimited";
  if (/provident|society/.test(t)) return "Society";
  if (/oversea/.test(t)) return "Overseas";
  if (/guarant|^pri\/l(bg|bs)/.test(t)) return "Guarantee";
  if (/^pri\//.test(t) || /private limited|\bltd\b/.test(t)) return "Ltd";
  return "";
}

// "BRIGHT CAFE LIMITED" -> "Bright Cafe". The full legal name stays in the cell's title.
export function displayName(name) {
  const nice = niceName(name);
  const short = nice.replace(/[\s,]+(limited|ltd\.?|llp|plc)$/i, "").trim();
  return short || nice;
}

// "accountants reading" or "plumbers in leeds" typed as a company name: the trade words and the town, or null when it doesn't read that way.
export function nameAsKeywordTown(name) {
  const words = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (words.length < 2) return null;
  const at = words.findIndex((w, i) => i > 0 && w.toLowerCase() === "in");
  const keyword = at > 0 ? words.slice(0, at) : words.slice(0, -1);
  const town = at > 0 ? words.slice(at + 1) : words.slice(-1);
  if (!keyword.length || !town.length) return null;
  const cap = (t) => t.map((w) => w[0].toUpperCase() + w.slice(1).toLowerCase()).join(" ");
  const kw = keyword.join(" ").toLowerCase();
  // D-1: "sole traders" is a kind of business, not a trade word; "BN1, BN2 and BN3" are postcode districts, not a town.
  const sole = /^sole[\s-]?traders?$/.test(kw);
  const codes = town.join(" ").toUpperCase().replace(/^POSTCODES?\s+/, "").split(/\s*(?:,|\bAND\b|\s)\s*/).filter(Boolean);
  const postcode = codes.length && codes.every((c) => /^[A-Z]{1,2}\d[A-Z\d]?$/.test(c)) ? codes.join(", ") : "";
  return { keyword: sole ? "" : kw, sole, town: postcode ? "" : cap(town), postcode };
}

// What the "Search ... instead" button says and the form it searches with.
export function keywordTownLabel(g) {
  return `${g.sole ? "sole traders" : g.keyword} in ${g.postcode || g.town}`;
}

export function keywordTownForm(form, g) {
  return { ...form, name: "", sector: g.keyword, town: g.town, postcode: g.postcode || form.postcode || "", ...(g.sole ? { legalForm: "sole" } : {}) };
}
