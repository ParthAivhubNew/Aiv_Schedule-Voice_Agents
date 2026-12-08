// What the Journeys page shows, worked out from the server's data. No screens here, so it can be tested on its own.

export const STEP_TYPES = [
  { channel: "email", label: "Email", plugin: "Leads", hint: "Sent for you inside the sending hours" },
  { channel: "call", label: "Call", plugin: "Voice", hint: "Your AI caller rings them", needs: "call_step" },
  { channel: "manual_email", label: "Email to write yourself", plugin: "Leads", hint: "Becomes a task with the text ready" },
  { channel: "call_task", label: "Call task", plugin: "Leads", hint: "A task for you to ring them" },
  { channel: "task", label: "Task", plugin: "Leads", hint: "Anything else you do by hand" },
  { channel: "social_task", label: "Social task", plugin: "Social", hint: "Like, comment or message on social" },
  { channel: "linkedin_task", label: "LinkedIn task", plugin: "Leads", hint: "A reminder: LinkedIn is never automated" },
  { channel: "letter_task", label: "Letter task", plugin: "Leads", hint: "A reminder to post a letter" },
];

export const TASK_CHANNELS = ["manual_email", "call_task", "task", "social_task", "linkedin_task", "letter_task"];
export const STATUS_WORDS = { draft: "Draft", running: "Running", paused: "Paused", completed: "Finished" };
export const STATUS_TONES = { draft: "slate", running: "green", paused: "amber", completed: "blue" };
export const PERSON_WORDS = {
  active: "In progress", replied: "Replied", booked: "Booked", completed: "Finished", finished: "Finished", unresponsive: "No answer", form_returned: "Sent the form back",
  bounced: "Bounced", unsubscribed: "Opted out", suppressed: "Opted out", blocked: "Reached another way",
};
export const FINISH_WORDS = {
  replied: "replied", not_interested: "not interested", meeting_booked: "booked a meeting", unsubscribed: "opted out", unresponsive: "never answered",
  interested: "interested on a call", do_not_contact: "asked not to be contacted", stage: "no longer a prospect", bounced: "email bounced", finished: "finished all steps",
  not_eligible: "company closed or wrong number",
};
export const CALL_OUTCOMES = [
  ["connected", "Spoke to them"], ["interested", "Interested"], ["callback_requested", "Call me back"], ["no_answer", "No answer"],
  ["left_voicemail", "Left a voicemail"], ["wrong_number", "Wrong number"], ["rejected", "Not interested"], ["do_not_call", "Don't call again"],
];
export const WEEKDAYS = [[1, "Mon"], [2, "Tue"], [3, "Wed"], [4, "Thu"], [5, "Fri"], [6, "Sat"], [7, "Sun"]];
export const STAGES = [["won", "Won"], ["lost", "Lost"], ["do_not_contact", "Do not contact"], ["meeting", "Meeting booked"], ["interested", "Interested"]];

export const typeOf = (channel) => STEP_TYPES.find((t) => t.channel === channel) || STEP_TYPES[0];

// "after 2 days", "first", "after 3 hours"
export function waitText(step, index) {
  if (index === 0) return "First step";
  const d = step.delay_days || 0;
  const h = step.delay_hours || 0;
  if (!d && !h) return "Straight after";
  return `After ${[d ? `${d} day${d === 1 ? "" : "s"}` : "", h ? `${h} hour${h === 1 ? "" : "s"}` : ""].filter(Boolean).join(" ")}`;
}

// One line saying what a step does.
export function stepLine(step) {
  switch (step.channel) {
    case "email": return step.subject || "Follow-up in the same thread";
    case "manual_email": return step.title || step.subject || "Write an email";
    case "call": return step.goal ? `Call: ${step.goal}` : "AI call";
    default: return step.title || typeOf(step.channel).label;
  }
}

// The numbers under a journey's name, in words. Only what is not zero.
export function headline(results, tasksOpen = 0, status = "running") {
  if (!results) return "";
  const parts = [];
  const by = results.by_status || {};
  if (results.in_progress) parts.push(status === "running" || status === "paused" ? `${results.in_progress} in progress` : `${results.in_progress} queued`);
  if (by.replied) parts.push(`${by.replied} replied`);
  if (by.booked) parts.push(`${by.booked} booked`);
  if (tasksOpen) parts.push(`${tasksOpen} task${tasksOpen === 1 ? "" : "s"} for you`);
  if (!parts.length) return results.people ? `${results.people} ${results.people === 1 ? "person" : "people"}` : "Nobody in it yet";
  return parts.join(" · ");
}

// A blank step of a type, with the fields that type needs.
export function blankStep(channel, index) {
  const base = { channel, delay_days: index === 0 ? 0 : (channel === "email" || channel === "call" ? 2 : 1), delay_hours: 0, subject: "", body: "", title: "", notes: "", goal: "", condition: "always", voicemail: "hang_up", retries: 0, retry_gap_hours: 24, subject_b: "", body_b: "" };
  if (channel === "email") return { ...base, subject: index === 0 ? "" : "", body: "" };
  if (channel === "call") return { ...base, condition: "no_reply" };
  return base;
}

// What the person must still fix before Start: the red lines from the server, in order.
export const blockers = (preflight) => (preflight || []).filter((p) => p.level === "red");

// Which part of the page each setup check belongs to, so it shows where the problem is.
// "must" blocks Start (the server's red), "should" does not (amber), "info" is plain good news (green).
const WHERE = { people: "people", quick_choice: "people", step1: "step1", steps: "steps" };
export function routeIssues(preflight, skipText = "") {
  const out = { people: [], step1: [], steps: [], sending: [], must: [], should: [] };
  (preflight || []).forEach((p, i) => {
    if (skipText && p.text === skipText) return;
    const level = p.level === "red" ? "must" : p.level === "amber" ? "should" : "info";
    const item = { ...p, id: i, level };
    out[WHERE[p.fix] || "sending"].push(item);
    if (level === "must") out.must.push(item);
    if (level === "should") out.should.push(item);
  });
  return out;
}

// "Day 0", "Day 2", "Day 4": when each step happens, counted from the first step. Under a day it adds the hours.
export function dayLabels(steps) {
  let hours = 0;
  return (steps || []).map((s, i) => {
    if (i > 0) hours += (Number(s.delay_days) || 0) * 24 + (Number(s.delay_hours) || 0);
    const d = Math.floor(hours / 24);
    const h = hours % 24;
    return `Day ${d}${h ? ` + ${h}h` : ""}`;
  });
}

// The steps as the server wants them: only the fields it reads, in order. Existing steps keep their key so nobody loses their place.
export function stepsForSave(steps) {
  return (steps || []).map((s) => ({
    key: s.key || undefined, channel: s.channel, delay_days: Number(s.delay_days) || 0, delay_hours: Number(s.delay_hours) || 0, subject: s.subject || "", body: s.body || "",
    condition: s.condition || "always", title: s.title || "", notes: s.notes || "", goal: s.goal || "", voicemail: s.voicemail || "hang_up", retries: Number(s.retries) || 0,
    retry_gap_hours: Number(s.retry_gap_hours) || 24, subject_b: s.subject_b || "", body_b: s.body_b || "",
  }));
}

// Moves a step up (-1) or down (+1). Returns the same array when it cannot move. The first step has no wait, so the one that takes its place gets one.
export function moveStep(steps, index, by) {
  const to = index + by;
  if (to < 0 || to >= steps.length) return steps;
  const next = steps.map((s) => ({ ...s }));
  [next[index], next[to]] = [next[to], next[index]];
  next[0] = { ...next[0], delay_days: 0, delay_hours: 0 };
  for (let i = 1; i < next.length; i += 1) {
    if (!next[i].delay_days && !next[i].delay_hours && (next[i].channel === "email" || next[i].channel === "call")) next[i] = { ...next[i], delay_days: 2 };
  }
  return next;
}

// What "skipped" and "added" mean to the person when people are added.
export function addedText(out) {
  const s = out.skipped || {};
  const why = [[s.duplicate, "already in"], [s.do_not_email, "on the do-not-email list"], [s.invalid, "without a valid email"], [s.in_another_journey, "already in another email campaign"], [s.no_contact, "with no contact details"]]
    .filter(([n]) => n).map(([n, w]) => `${n} ${w}`);
  const kept = out.excluded_total || 0;
  const safety = kept ? ` ${kept} left out: ${[[s.problem, "closed or wrong company number"], [s.email_bad, "emails that can't receive mail"]]
    .filter(([n]) => n).map(([n, w]) => `${n} ${w}`).join(", ")}.` : "";
  const route = out.plan && (out.plan.quick_choice || out.plan.reach_other_way) ? ` ${planWords(out.plan)}.` : "";
  const queued = out.queued && !out.dry_run && out.added ? " They start when you press Start." : "";
  return `${out.dry_run ? "Would add" : "Added"} ${out.added}.${why.length ? ` Skipped: ${why.join(", ")}.` : ""}${safety}${route}${queued}`;
}

// "186 get email, 9 need a quick choice, 5 are reached another way". Never a refusal: everyone stays in the journey.
export function planWords(plan) {
  const p = plan || {};
  const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
  return [
    p.email ? n(p.email, "gets email", "get email") : "",
    p.quick_choice ? n(p.quick_choice, "needs a quick choice", "need a quick choice") : "",
    p.reach_other_way ? n(p.reach_other_way, "is reached another way", "are reached another way") : "",
  ].filter(Boolean).join(", ");
}

// Tasks overdue or due today come first.
export const sortTasks = (tasks) => [...(tasks || [])].sort((a, b) => String(a.due_at || "").localeCompare(String(b.due_at || "")));

// Tasks in three groups: Overdue (past their due time), Today, Later. Each group is oldest first; an empty group is left out.
export function taskGroups(tasks, now = new Date()) {
  const endOfDay = new Date(now); endOfDay.setHours(23, 59, 59, 999);
  const groups = { overdue: [], today: [], later: [] };
  sortTasks(tasks).forEach((t) => {
    const due = t.due_at ? new Date(t.due_at) : null;
    const k = !due || Number.isNaN(due.getTime()) ? "today" : due < now ? "overdue" : due <= endOfDay ? "today" : "later";
    groups[k].push(t);
  });
  return [["overdue", "Overdue", groups.overdue], ["today", "Today", groups.today], ["later", "Later", groups.later]].filter(([, , rows]) => rows.length);
}

// Phase 5: the results bar and the per-step table.
export const RESULT_BAR = [["sent", "Sent"], ["delivered", "Delivered"], ["opened", "Opened"], ["replied", "Replied"], ["booked", "Booked"], ["bounced", "Bounced"], ["opted_out", "Opted out"]];

export function resultsBar(results) {
  const r = results || {};
  return RESULT_BAR.map(([key, label]) => ({ key, label, value: Number(r[key]) || 0 }));
}

export function opensNote(results) {
  return results && results.opens_tracked === false
    ? "Opens are not counted: open tracking is off in Settings → Connections."
    : "Opens are a minimum; some mail apps hide them.";
}

export const rateText = (v) => (v === null || v === undefined ? "-" : `${v}%`);

// The per-step rows; calls and tasks that sent no email are left out.
export const stepTable = (results) => ((results && results.by_step) || []).filter((r) => r.channel === "email" || r.sent > 0);

// Adds a tag on its own line at the end of the text, unless it is already there.
export const withTag = (body, tag) => (String(body || "").includes(tag) ? body : [String(body || "").trimEnd(), tag].filter(Boolean).join("\n\n"));

// Puts text where a source statement belongs in an email: straight after the greeting (the first paragraph), or on top when there is none.
// Returns {body, from, to}: where the cursor goes, just after the text, so typing carries on. With `pick`, the part matching it is left
// selected (a [placeholder]), so the next keystroke replaces it.
export function placeAfterGreeting(body, text, pick = "") {
  const src = String(body || "").replace(/^\s+/, "");
  const cut = src.indexOf("\n\n");
  let before;
  let after;
  if (cut >= 0) { before = src.slice(0, cut + 2); after = src.slice(cut + 2); }
  else if (!src) { before = ""; after = ""; }
  else if (/^(hi|hello|hey|dear)\b/i.test(src)) { before = src.trimEnd() + "\n\n"; after = ""; }
  else { before = ""; after = src; }
  const rest = after ? (after.startsWith("\n") ? "" : " ") + after : "";
  const hit = pick ? text.indexOf(pick) : -1;
  const from = hit >= 0 ? before.length + hit : before.length + text.length;
  return { body: before + text + rest, from, to: hit >= 0 ? from + pick.length : from };
}

// Examples of how to say where the details came from, for lists that were bought or imported (their {{source_line}} is empty, because
// Outreach did not find them). UK GDPR Article 14 expects the source to be named. The [bracket] part is selected for them to type over.
export const SOURCE_EXAMPLES = [
  { label: "A list we bought", text: "We got your business contact details from [name of the data supplier], a business data provider.", pick: "[name of the data supplier]" },
  { label: "The public company register", text: "We found your company on the public Companies House register.", pick: "" },
  { label: "Their own website", text: "We found your details on your website, [website address].", pick: "[website address]" },
  { label: "A business directory", text: "Your business is listed on [directory name], which is where we found your contact details.", pick: "[directory name]" },
  { label: "An event or trade body", text: "We have your details from [event or organisation], where businesses shared them for this kind of contact.", pick: "[event or organisation]" },
  { label: "A personal recommendation", text: "[Name] suggested I get in touch with you.", pick: "[Name]" },
  { label: "They contacted us before", text: "You got in touch with us before, on [date].", pick: "[date]" },
];

// True when the text already holds {{source_line}}, and where it ends.
export function sourceTagEnd(body) {
  const m = /\{\{\s*source_?line\s*\}\}/i.exec(String(body || ""));
  return m ? m.index + m[0].length : -1;
}

// Whether an email says where the details came from: "auto" (it holds {{source_line}}), "written" (it holds one of the example sentences, with or
// without the bracket parts filled in), or "none".
export function sourceState(body) {
  const text = String(body || "");
  if (sourceTagEnd(text) >= 0) return "auto";
  const written = SOURCE_EXAMPLES.some((e) => e.text.split(/\[[^\]]*\]/).some((piece) => piece.trim().length >= 14 && text.includes(piece.trim())));
  return written ? "written" : "none";
}

// {{source_line}} goes after the greeting (the first paragraph), or on top when there is none. Every sent email carries the real sentence in its place.
export function withSourceLine(body) {
  const text = String(body || "");
  if (/\{\{\s*source_?line\s*\}\}/i.test(text)) return text;
  const cut = text.indexOf("\n\n");
  return cut < 0 ? "{{source_line}}\n\n" + text : text.slice(0, cut + 2) + "{{source_line}} " + text.slice(cut + 2);
}
