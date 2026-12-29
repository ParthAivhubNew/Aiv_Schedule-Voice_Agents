const answerFor = (form, answers, target) => {
  const f = (form?.fields || []).find((x) => x.maps_to === target);
  return f ? String(answers?.[f.id] || "").trim() : "";
};

// One row per person: a form answer and a website visit with the same lead or email are the same person.
export function mergePeople(forms, submissions, labels, known) {
  const rows = [];
  const find = (lead, email) => rows.find((r) => (lead && r.leadId === lead) || (email && r.email === email));
  const formOf = Object.fromEntries(forms.map((f) => [f.id, f]));
  const all = submissions.filter((s) => formOf[s.form_id]).map((s) => ({ ...s, form: formOf[s.form_id], labels: labels[s.form_id] || {} }))
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
  for (const s of all) {
    const email = (s.email || "").toLowerCase();
    let row = find(s.lead_id, email);
    if (!row) { row = { id: s.id, email, leadId: "", name: "", company: "", answers: [], visit: null, at: s.created_at }; rows.push(row); }
    row.leadId = row.leadId || s.lead_id || "";
    row.name = row.name || answerFor(s.form, s.answers, "contact_name");
    row.company = row.company || answerFor(s.form, s.answers, "name");
    row.answers.push(s);
  }
  for (const v of known) {
    const email = (v.email || "").toLowerCase();
    let row = find(v.lead_id, email);
    if (!row) { row = { id: v.lead_id || email, email, leadId: v.lead_id || "", name: "", company: "", answers: [], visit: null, at: v.last_at }; rows.push(row); }
    row.leadId = row.leadId || v.lead_id || "";
    row.company = row.company || v.company || "";
    row.visit = v;
    if (Date.parse(v.last_at) > Date.parse(row.at)) row.at = v.last_at;
  }
  return rows.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

export const stateOf = (row) => {
  if (row.leadId) return "lead";
  if (row.answers.some((a) => a.status === "pending")) return "checking";
  return row.answers.length ? "blocked" : "visited";
};

export const FILTERS = [
  ["all", "Everyone", () => true],
  ["form", "Filled in a form", (r) => r.answers.length > 0],
  ["visit", "Visited your site", (r) => Boolean(r.visit)],
  ["checking", "Not saved yet", (r) => !r.leadId && r.answers.length > 0],
];

export function whatTheyDid(row) {
  const parts = [];
  if (row.answers.length) parts.push(`Filled in ${row.answers[0].form.name}${row.answers.length > 1 ? ` and ${row.answers.length - 1} more` : ""}`);
  if (row.visit) parts.push(`${row.visit.views} page view${row.visit.views === 1 ? "" : "s"}`);
  return parts.join(" · ");
}
