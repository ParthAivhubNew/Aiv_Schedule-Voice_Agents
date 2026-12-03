// The Campaigns page: the four tiles, the filter tabs and the table rows, worked out from the list the server sends.

const n = (v) => Number(v) || 0;

// Totals across the campaigns shown on the page. Replies and meetings are counted where the campaign counts them.
export function listTotals(journeys) {
  const t = { sent: 0, replied: 0, booked: 0, approval: 0 };
  (journeys || []).filter((j) => !j.archived).forEach((j) => {
    const r = j.results || {};
    t.sent += n(r.sent); t.replied += n(r.replied); t.booked += n((r.by_status || {}).booked); t.approval += n(r.waiting_for_approval);
  });
  t.replyRate = t.sent ? Math.round((1000 * t.replied) / t.sent) / 10 : 0;
  return t;
}

export const LIST_FILTERS = [["all", "All"], ["running", "Sending"], ["draft", "Drafts"], ["completed", "Finished"], ["archived", "Archived"]];

export function inListFilter(j, k) {
  if (k === "archived") return Boolean(j.archived);
  if (j.archived) return false;
  if (k === "all") return true;
  return k === "running" ? j.status === "running" || j.status === "paused" : j.status === k;
}

// What the status column says: waiting emails come first, because they need the person.
export function statusOf(j) {
  const r = j.results || {};
  if (n(r.waiting_for_approval) > 0 && j.status !== "completed") return { word: "Needs approval", tone: "amber" };
  const words = { draft: "Draft", running: "Sending", paused: "Paused", completed: "Finished" };
  const tones = { draft: "slate", running: "green", paused: "amber", completed: "slate" };
  return { word: words[j.status] || j.status, tone: tones[j.status] || "slate" };
}

// How far through it is: people who are no longer waiting, out of everyone in it.
export function progressOf(j) {
  const r = j.results || {};
  const people = n(r.people);
  if (!people) return { pct: 0, text: "No one in it yet" };
  const pct = Math.round((100 * (people - n(r.in_progress))) / people);
  return { pct, text: `${pct}% done` };
}

export function lastColumn(j) {
  const r = j.results || {};
  if (n(r.waiting_for_approval) > 0) return `${n(r.waiting_for_approval)} email${n(r.waiting_for_approval) === 1 ? "" : "s"} to approve`;
  if (n(j.tasks_open) > 0) return `${n(j.tasks_open)} task${n(j.tasks_open) === 1 ? "" : "s"} for you`;
  return j.status === "completed" ? "Finished" : `${n(r.in_progress)} in progress`;
}
