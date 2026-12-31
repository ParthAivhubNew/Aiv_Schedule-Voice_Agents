// The numbers Home shows, from GET /together/today (plan 13, 3.3). Only numbers the server sent appear: it leaves out the apps
// the company doesn't have, so nothing here is made up or a placeholder.
const n = (v) => Number(v || 0).toLocaleString();
const say = (v, one, many) => `${Number(v) === 1 ? one : many}`;

const ITEMS = [
  // [key in the reply, app, link key, one, many]
  ["replies_waiting", "leadgen", "replies", "reply waiting", "replies waiting"],
  ["approvals_waiting", "leadgen", "approvals", "email to approve", "emails to approve"],
  ["posts_to_approve", "scheduler", "posts_to_approve", "post to approve", "posts to approve"],
  ["meetings_this_week", "voice", "meetings", "meeting this week", "meetings this week"],
  ["calls_7d", "voice", "calls", "call in the last 7 days", "calls in the last 7 days"],
  ["posts_scheduled", "scheduler", "posts_scheduled", "post lined up", "posts lined up"],
];

export function homeActivity(today) {
  const items = [];
  if (today) {
    for (const [key, app, link, one, many] of ITEMS) {
      if (today[key] == null) continue;
      items.push({ key, app, value: n(today[key]), count: Number(today[key]) || 0, label: say(today[key], one, many), href: (today.links || {})[link] || "" });
    }
    const late = Number(today.tasks_overdue || 0);
    if (today.tasks_overdue != null || today.tasks_today != null) {
      const due = late + Number(today.tasks_today || 0);
      items.push({ key: "tasks", app: "leadgen", value: n(due), count: due, label: late ? `${say(due, "task", "tasks")} due, ${n(late)} late` : say(due, "task due today", "tasks due today"), href: (today.links || {}).tasks || "" });
    }
  }
  const byApp = {};
  for (const it of items) (byApp[it.app] = byApp[it.app] || []).push(it);
  return { items, byApp };
}
