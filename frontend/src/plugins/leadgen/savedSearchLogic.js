// Pure helpers for Find Leads: the radius and "reasons to get in touch now" filters, and saved searches.

export const SIGNAL_OPTIONS = [
  ["new_director", "New director (last 90 days)", "Only companies whose directors we have already read from the register."],
  ["accounts_due", "Accounts due in the next 60 days", "The register says their next accounts are due soon."],
  ["filed_late", "Accounts overdue", "The register shows a filing that is past its due date."],
  ["new_company", "New company (last 12 months)", "Incorporated in the last year."],
];

// How far back "New company" and "New director" look (plan 16, step 1.2): the form field, the filter it becomes, and the choices,
// the default first. A default window is never sent, so searches saved before the choice existed keep their key.
export const SIGNAL_WINDOWS = {
  new_company: { base: "New company", key: "newCompanyDays", filter: "new_company_days", choices: [["365", "last 12 months"], ["90", "last 90 days"], ["30", "last 30 days"]] },
  new_director: { base: "New director", key: "newDirectorDays", filter: "new_director_days", choices: [["90", "last 90 days"], ["30", "last 30 days"]] },
};

// A signal's name with the window the form has chosen: "New company (last 30 days)".
export function signalName(form, key) {
  const w = SIGNAL_WINDOWS[key];
  if (!w) return (SIGNAL_OPTIONS.find(([k]) => k === key) || [key, key])[1];
  const picked = w.choices.find(([d]) => d === String(form?.[w.key] || "")) || w.choices[0];
  return `${w.base} (${picked[1]})`;
}

export const RADIUS_MILES = [1, 3, 5, 10, 15, 20, 25, 50];

// What a radius lookup answered, as the form's `near` value (kept with the typed text so it can be shown again).
export function nearFromReply(postcode, miles, reply) {
  const districts = (reply?.districts || []).filter(Boolean);
  return { postcode: String(reply?.postcode || postcode || "").trim().toUpperCase(), miles: Number(miles) || 5, districts };
}

export function coversText(near) {
  const n = near?.districts?.length || 0;
  return n ? `Covers ${n} postcode ${n === 1 ? "district" : "districts"}` : "";
}

export function toggleIn(list, key) {
  return list.includes(key) ? list.filter((x) => x !== key) : [...list, key];
}

// The filters a saved search keeps, as the panel's own filter object: near only when it has districts, signals only when picked.
export function cleanFilters(filters) {
  const out = { ...(filters || {}) };
  if (!out.near || !(out.near.districts || []).length) delete out.near;
  if (!(out.signals || []).length) delete out.signals;
  return out;
}

// How often a saved search tops up its list (plan 16, step 1.3). "" means only when someone presses Run now.
export const EVERY_CHOICES = [["daily", "Every day"], ["weekly", "Every week"], ["", "Only when I run it"]];
export const everyOf = (s) => (s && ["daily", "weekly"].includes(s.every) ? s.every : s && s.every === undefined && s.weekly ? "weekly" : "");

export function weeklyLabel(s) {
  if (!s) return "";
  const on = s.last_run_at ? new Date(s.last_run_at).toLocaleDateString([], { day: "numeric", month: "short" }) : "";
  const added = s.last_added ? `${s.last_added} new` : "nothing new";
  const every = everyOf(s);
  if (every) {
    const word = every === "daily" ? "daily" : "weekly";
    return on ? `Updates ${word}. Last run ${on}, ${added}.` : `Updates ${word}.`;
  }
  return on ? `Last run ${on}, ${added}.` : "Runs when you ask.";
}
