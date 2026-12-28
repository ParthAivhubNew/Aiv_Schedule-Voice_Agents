const WAITING = (p) => !p.status || p.status === "draft";

// The carousel filters: posts still in time, posts whose time passed with nobody approving them, and rejected ones.
export function approvalGroups(posts, { isPast, isBusy = () => false }) {
  const free = (posts || []).filter((p) => !isBusy(p));
  return {
    waiting: free.filter((p) => WAITING(p) && !isPast(p)),
    missed: free.filter((p) => p.status === "missed" || (WAITING(p) && isPast(p))),
    rejected: free.filter((p) => p.status === "rejected"),
  };
}

const addDays = (iso, n) => new Date(Date.parse(iso + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);

// Missed posts need a new time: one a day on each network, in their old order, from the day picked.
export function newTimes(missed, date, time) {
  const used = {};
  return missed.map((p) => {
    const n = used[p.channel] || 0;
    used[p.channel] = n + 1;
    return { id: p.id, date: addDays(date, n), time };
  });
}

export const nextDay = (iso) => addDays(iso, 1);

// At most `most` dots around the current post; the end ones shrink when there are more beyond them.
export function dotWindow(total, ix, most = 5) {
  const from = Math.max(0, Math.min(ix - Math.floor(most / 2), total - most));
  const to = Math.min(total, from + most);
  return Array.from({ length: to - from }, (_, k) => {
    const i = from + k;
    return { i, small: (i === from && from > 0) || (i === to - 1 && to < total) };
  });
}
