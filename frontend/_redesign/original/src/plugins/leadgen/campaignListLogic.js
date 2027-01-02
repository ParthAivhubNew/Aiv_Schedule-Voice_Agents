// The Campaigns page: the four tiles, the filter tabs and the table rows, worked out from the list the server sends.

const n = (v) => Number(v) || 0;

// Totals across the campaigns in the view the person is looking at (the same list the table pages through, so the tiles and the Sent and
// Replied columns add up). Replies and meetings are counted where the campaign counts them.
export function listTotals(journeys) {
  const t = { sent: 0, opened: 0, replied: 0, booked: 0, approval: 0 };
  (journeys || []).forEach((j) => {
    const r = j.results || {};
    t.sent += n(r.sent); t.opened += n(r.opened); t.replied += n(r.replied); t.booked += n((r.by_status || {}).booked); t.approval += n(r.waiting_for_approval);
  });
  t.replyRate = t.sent ? Math.round((1000 * t.replied) / t.sent) / 10 : 0;
  t.openRate = t.sent ? Math.round((1000 * t.opened) / t.sent) / 10 : 0;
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

// The search box: a campaign whose name holds every word typed, in any order, any case.
export function searchList(journeys, q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return journeys || [];
  return (journeys || []).filter((j) => { const name = String(j.name || "").toLowerCase(); return words.every((w) => name.includes(w)); });
}

// How many campaigns each filter tab holds, for the counts on the tabs.
export function filterCounts(journeys) {
  const out = {};
  LIST_FILTERS.forEach(([k]) => { out[k] = (journeys || []).filter((j) => inListFilter(j, k)).length; });
  return out;
}

// Which of the ticked campaigns each bulk button acts on: Pause only stops running ones, Resume only restarts paused ones.
export function bulkTargets(chosen) {
  const list = chosen || [];
  return { pause: list.filter((j) => j.status === "running"), resume: list.filter((j) => j.status === "paused") };
}

// The "Sending now" card: what the running campaigns hold. The list carries no send times, so it says how many, not when.
export function sendingNow(journeys) {
  const live = (journeys || []).filter((j) => !j.archived && j.status === "running");
  const all = (journeys || []).filter((j) => !j.archived);
  return {
    running: live.length,
    inProgress: live.reduce((s, j) => s + n((j.results || {}).in_progress), 0),
    approval: all.reduce((s, j) => s + n((j.results || {}).waiting_for_approval), 0),
    tasks: all.reduce((s, j) => s + n(j.tasks_open), 0),
    firstApproval: (all.find((j) => n((j.results || {}).waiting_for_approval) > 0) || {}).id || "",
  };
}

// Funnel bars: each is a share of the emails sent. Opens are left out when no campaign counts them.
export function funnel(t, opensTracked = true) {
  const pct = (v) => (t.sent ? Math.min(100, Math.round((100 * v) / t.sent)) : 0);
  return [
    { key: "sent", label: "Sent", value: t.sent, pct: t.sent ? 100 : 0 },
    ...(opensTracked ? [{ key: "opened", label: "Opened", value: t.opened, pct: pct(t.opened) }] : []),
    { key: "replied", label: "Replied", value: t.replied, pct: pct(t.replied), good: true },
    { key: "booked", label: "Booked", value: t.booked, pct: pct(t.booked), good: true },
  ];
}
