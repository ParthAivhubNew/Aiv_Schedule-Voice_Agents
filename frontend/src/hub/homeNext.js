// What Home asks the person to do: the first steps of a new company, then what needs someone today. Worked out only from what the
// server sent (GET /auth/onboarding, /together/today, /together/next-actions and the plans), so nothing here is a guess.
const count = (n, one, more) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : more}`;

// Why each first step matters, its button, and the button once it is done. A step the server adds later still shows, with its label.
const STEP_WORDS = {
  company: ["The AI uses this in every email, call and post.", "Describe it", "Change"],
  plan: ["Your plan's credits pay for searches, emails and calls.", "See plans", "See plan"],
  team: ["Optional. You can do this at any time.", "Invite", "See team"],
  search: ["Search by trade, place and size, then save the ones you like.", "Find companies", "Find more"],
  mailbox: ["Emails go out from your own address.", "Connect", "Change"],
  hours: ["When calls can be made and meetings booked.", "Set hours", "Change"],
  number: ["Your calls come from this number.", "Add a number", "Change"],
  call: ["Start with one company to hear how it sounds.", "Make a call", "Call again"],
};
const GROUPS = [["Set up", ["company", "plan", "team"]], ["Find and email", ["search", "mailbox"]], ["Make calls", ["hours", "number", "call"]]];
const OPTIONAL = "team"; // someone working alone may never invite anyone, so it never holds up the rest

export const nextFirstStep = (steps) => {
  const left = (steps || []).filter((s) => !s.done);
  return left.find((s) => s.key !== OPTIONAL) || left[0] || null;
};

export function firstSteps(data) {
  const steps = data?.steps || [];
  const next = nextFirstStep(steps);
  const rows = steps.map((s, i) => {
    const [why = "", start = "Start", again = "Open"] = STEP_WORDS[s.key] || [];
    return { ...s, number: i + 1, next: s === next, why: (!s.done && s.sample?.label ? `${s.sample.label}.` : "") || why, button: s.done ? again : start };
  });
  const known = new Set(GROUPS.flatMap(([, keys]) => keys));
  const groups = GROUPS.map(([title, keys]) => ({ title, rows: rows.filter((s) => keys.includes(s.key)) }));
  groups.push({ title: "More", rows: rows.filter((s) => !known.has(s.key)) });
  const done = rows.filter((s) => s.done).length;
  const left = rows.length - done;
  return {
    title: steps.some((s) => s.key === "mailbox") ? "Get your first campaign out" : "Make your first call",
    line: `${done ? `${count(done, "step", "steps")} done, ${left} to go.` : `${count(left, "step", "steps")}.`} Do the green one next.`,
    percent: rows.length ? Math.round((done / rows.length) * 100) : 0,
    groups: groups.filter((g) => g.rows.length), next, done, total: rows.length,
  };
}

// The first steps fill Home until they are done or skipped. Anything waiting for the person today comes before them.
export function homeMode({ onboarding, skipped = false, todo = [] }) {
  const next = nextFirstStep(onboarding?.steps);
  return next && next.key !== OPTIONAL && !skipped && !todo.length ? "steps" : "today";
}

// What needs someone today, most pressing first. Each row does one thing: { key, what, why, button, href }.
export function homeTodo({ today, actions, empty = [] }) {
  const t = today || {};
  const link = t.links || {};
  const n = (k) => Number(t[k]) || 0;
  const rows = empty.map((app) => ({ key: `empty-${app.id}`, what: `Top up ${app.name}`, why: "It is out of credits, so it is paused.", button: "Top up", href: app.plans }));
  const replies = n("replies_waiting");
  if (replies) rows.push({ key: "replies", what: `Reply to ${count(replies, "email", "emails")}`, why: "They are interested or asked a question.", button: replies === 1 ? "Open reply" : "Open replies", href: link.replies || "#/leadgen/mail" });
  for (const a of (actions?.items || []).slice(0, 3)) {
    const meeting = a.kind === "meeting_outcome";
    if (!meeting && !a.lead_id) continue;
    rows.push({ key: `${a.kind}-${a.meeting_id || a.lead_id}`, what: a.title, why: a.detail || "", button: meeting ? "Record it" : "Open",
      href: meeting && actions.plugins?.voice ? "#/voice/schedule" : a.lead_id ? `#/leadgen/lead/${encodeURIComponent(a.lead_id)}` : "#/leadgen/meeting_hours" });
  }
  const late = n("tasks_overdue");
  const tasks = late + n("tasks_today");
  if (tasks) rows.push({ key: "tasks", what: `Do ${count(tasks, "campaign task", "campaign tasks")}`, why: late ? `${late.toLocaleString("en-GB")} ${late === 1 ? "is" : "are"} late.` : "Due today.", button: "Open tasks", href: link.tasks || "#/leadgen/outreach" });
  const emails = n("approvals_waiting");
  if (emails) rows.push({ key: "approvals", what: `Approve ${count(emails, "email", "emails")}`, why: "Nothing is sent until you say yes.", button: "Review", href: link.approvals || "#/leadgen/outreach" });
  const posts = n("posts_to_approve");
  if (posts) rows.push({ key: "posts", what: `Approve ${count(posts, "post", "posts")}`, why: "They go out once approved.", button: "Review", href: link.posts_to_approve || "#/scheduler/plan" });
  return rows;
}

const WORDS = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];
// The heading over the list. It only says "all caught up" when the server really answered.
export function homeHeading(todo, { known = false, hasApps = false } = {}) {
  const n = todo.length;
  if (n) return { title: `${WORDS[n] || n} ${n === 1 ? "thing needs" : "things need"} you today`, line: n === 1 ? "" : "Start at the top." };
  if (known) return { title: "You're all caught up", line: "Nothing is waiting for you." };
  return { title: hasApps ? "Pick up where you left off" : "Pick an app to get started", line: "" };
}

// Shortcuts into the apps the company has.
export function quickStart(apps) {
  const has = (id) => apps.includes(id);
  return [
    ...(has("leadgen") ? [["Find leads", "#/leadgen/find_leads"], ["Import a file", "#/leadgen/lists"], ["New campaign", "#/leadgen/outreach"], ["Add a deal", "#/leadgen/deals"]] : []),
    ...(has("voice") ? [["Call someone", "#/voice/list"]] : []),
    ...(has("scheduler") ? [["Plan a post", "#/scheduler/plan"]] : []),
  ].map(([label, href]) => ({ label, href }));
}
