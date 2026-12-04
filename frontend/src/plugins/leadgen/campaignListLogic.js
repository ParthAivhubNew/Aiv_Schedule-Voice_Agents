// The Campaigns page: the four tiles, the filter tabs and the table rows, worked out from the list the server sends.

const n = (v) => Number(v) || 0;

// Totals across the campaigns in the view the person is looking at (the same list the table pages through, so the tiles and the Sent and
// Replied columns add up). Replies and meetings are counted where the campaign counts them.
export function listTotals(journeys) {
  const t = { sent: 0, replied: 0, booked: 0, approval: 0 };
  (journeys || []).forEach((j) => {
    const r = j.results || {};
    t.sent += n(r.sent); t.replied += n(r.replied); t.booked += n((r.by_status || {}).booked); t.approval += n(r.waiting_for_approval);
  });
  t.replyRate = t.sent ? Math.round((1000 * t.replied) / t.sent) / 10 : 0;
  return t;
}

export const LIST_FILTERS = [["all", "All"], ["running", "Running"], ["draft", "Drafts"], ["completed", "Finished"], ["archived", "Archived"]];

export function inListFilter(j, k) {
  if (k === "archived") return Boolean(j.archived);
  if (j.archived) return false;
  if (k === "all") return true;
  return k === "running" ? j.status === "running" || j.status === "paused" : j.status === k;
}

// A campaign that ended without sending anything: "Finished" and "100% done" would say it worked.
export function endedEmpty(j) {
  const r = j.results || {};
  return j.status === "completed" && !n(r.sent);
}

// The one status word, used by the list and by the campaign page. Emails waiting for approval ride along with the state, they don't replace it.
export function statusOf(j) {
  const r = j.results || {};
  if (endedEmpty(j)) return { word: n(r.people) ? "Stopped · nothing sent" : "Ended · nobody to send to", tone: "slate" };
  const words = { draft: "Draft", running: "Running", paused: "Paused", completed: "Finished" };
  const tones = { draft: "slate", running: "green", paused: "amber", completed: "slate" };
  const w = n(r.waiting_for_approval);
  const base = words[j.status] || j.status;
  if (w > 0 && j.status !== "completed") return { word: `${base} — ${w} waiting for approval`, tone: "amber" };
  return { word: base, tone: tones[j.status] || "slate" };
}

// How far through it is: people who are no longer waiting, out of everyone in it.
export function progressOf(j) {
  const r = j.results || {};
  const people = n(r.people);
  if (endedEmpty(j)) return { pct: 0, text: "No emails were sent" };
  if (!people) return { pct: 0, text: "No one in it yet" };
  if (j.status === "draft") return { pct: 0, text: "Not started" };
  const pct = Math.round((100 * (people - n(r.in_progress))) / people);
  return { pct, text: `${pct}% done` };
}

export function lastColumn(j) {
  const r = j.results || {};
  if (n(r.waiting_for_approval) > 0) return `${n(r.waiting_for_approval)} email${n(r.waiting_for_approval) === 1 ? "" : "s"} to approve`;
  if (n(j.tasks_open) > 0) return `${n(j.tasks_open)} task${n(j.tasks_open) === 1 ? "" : "s"} for you`;
  if (j.status === "draft") return "Not started";
  return j.status === "completed" ? (endedEmpty(j) ? "Nothing sent" : "Finished") : `${n(r.in_progress)} in progress`;
}
