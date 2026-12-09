// One shared signal for "this company's details just changed": a lookup, a pick, a check run or an opened contact announces it, and every
// screen that shows the company (a search row, the side drawer, the full page, the saved lists) refreshes from it, so none is left behind.
const EVENT = "aivhub:company-changed";

export function announceCompanyChanged(ids, company = null, source = "") {
  const list = [...new Set((ids || []).filter(Boolean))];
  if (!list.length || typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(EVENT, { detail: { ids: list, company, source } }));
}

// cb({ ids, company, source }) runs for every change; returns the function that stops listening.
export function onCompanyChanged(cb) {
  if (typeof window === "undefined") return () => {};
  const handler = (e) => cb(e.detail || { ids: [] });
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}

// The row the change belongs to gets the new values, and a lookup that found nothing still leaves its "Checked" mark.
const LOOKUPS = new Set(["findCompanyWebsite", "findSocial", "findLinkedin", "findPersonEmail", "companyContacts", "check"]);

export function mergeChanged(row, detail) {
  if (!row || !detail || !(detail.ids || []).includes(row.id)) return row;
  const co = detail.company || {};
  const searched = co.searched || (LOOKUPS.has(detail.source) ? { at: new Date().toISOString(), researched: false, checked: true } : row.searched);
  return { ...row, ...co, saved: row.saved, ...(searched ? { searched } : {}) };
}
