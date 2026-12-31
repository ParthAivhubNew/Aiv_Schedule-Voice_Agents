// The one next step for Meetings, Forms, Website visitors and My territory, worked out from what the page already loaded.
// Each returns { go, what, why, button, ... } or null when nothing needs doing.
const many = (n, one, more) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : more}`;

export function meetingsNext({ openDays, ahead, canEdit }) {
  if (!openDays) return canEdit ? { go: "times", what: "Next: choose when people can book you.", why: "No days are open, so nobody can pick a time.", button: "Set your times" } : null;
  if (ahead) return null;
  return { go: "link", what: "Next: share your booking link.", why: "Nothing is booked yet. People pick a time that suits you both.", button: "Copy booking link" };
}

// Answers waiting first, then edits that are not live, then a draft, then a live form nobody has answered.
export function formsNext(forms) {
  const all = forms || [];
  const live = all.filter((f) => f.status === "published");
  const waiting = all.filter((f) => f.pending);
  if (waiting.length) {
    const n = waiting.reduce((sum, f) => sum + f.pending, 0);
    const f = waiting[0];
    return { go: "answers", id: f.id, what: `Next: look at ${many(n, "answer", "answers")} still being checked.`, why: waiting.length > 1 ? `Start with ${f.name}.` : `On ${f.name}. Most clear by themselves.`, button: "See answers" };
  }
  const edited = live.find((f) => f.dirty);
  if (edited) return { go: "open", id: edited.id, what: `Next: publish your edits to ${edited.name}.`, why: "People still see the old version.", button: "Open form" };
  const draft = all.find((f) => f.status !== "published");
  if (draft) return { go: "open", id: draft.id, what: `Next: finish and publish ${draft.name}.`, why: "Nobody can fill it in until it is published.", button: "Open form" };
  const quiet = live.find((f) => !f.submissions);
  return quiet ? { go: "copy", id: quiet.id, what: `Next: share ${quiet.name}.`, why: "It is live, but nobody has answered yet.", button: "Copy link" } : null;
}

export function visitorsNext(tracker, visits) {
  if (!tracker || !visits || !(tracker.domains || []).length) return null; // the Connect your website card is the next step then
  const known = (visits.known || []).find((v) => v.lead_id);
  if (known) return { go: "lead", id: known.lead_id, what: `Next: follow up with ${known.company || known.email}.`, why: `They opened your site from your email and saw ${many(known.views, "page", "pages")}.`, button: "Open lead" };
  if (!visits.page_views && tracker.snippet) return { go: "copy", what: "Next: put the code on your website.", why: "No visits have been counted yet.", button: "Copy code" };
  return null;
}

// The first business on Today's list that nobody has contacted today.
export function territoryNext(today) {
  const row = (today?.rows || []).find((r) => !r.contacted && !r.dnc);
  return row ? { id: row.id, what: `Next: contact ${row.name}.`, button: "Open" } : null;
}

function stamp(m) {
  const d = Date.parse(`${m.date}T${m.time || "00:00"}`);
  return Number.isNaN(d) ? 0 : d;
}

// The meetings still to come, soonest first; cancelled ones are left out.
export function meetingsAhead(rows, now = Date.now()) {
  return (rows || [])
    .filter((m) => !["cancelled", "canceled"].includes(String(m.status).toLowerCase()) && stamp(m) >= now)
    .sort((a, b) => stamp(a) - stamp(b));
}
