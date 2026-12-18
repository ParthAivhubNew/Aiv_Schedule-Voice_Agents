// The chat's work log as data: built from the server's events while the AI works, kept with the answer, and read back from older chats.

export const emptyLog = () => ({ items: [], plan: [] });

const newAct = (ev) => ({ kind: "act", id: ev.id, name: ev.name || "", label: ev.text || "Working", arg: ev.arg || "", steps: [], ok: true, ms: 0, done: false });

export function applyLogEvent(log, ev) {
  if (!ev || !log) return log;
  if (ev.type === "narrate" && ev.text) return { ...log, items: [...log.items, { kind: "say", text: ev.text }] };
  if (ev.type === "plan" && Array.isArray(ev.items)) return { ...log, plan: [...log.plan, ...ev.items] };
  if (ev.type === "tool" && ev.id) return { ...log, items: [...log.items, newAct(ev)] };
  if (ev.type === "step" && ev.step) {
    const at = ev.act ? log.items.findIndex((x) => x.kind === "act" && x.id === ev.act) : -1;
    if (at < 0) return { ...log, items: [...log.items, { kind: "act", id: `s${log.items.length}`, label: ev.step.label, arg: "", steps: [ev.step], ok: !ev.step.failed, ms: ev.step.ms || 0, done: true }] };
    const items = log.items.slice();
    items[at] = { ...items[at], steps: [...items[at].steps, ev.step] };
    return { ...log, items };
  }
  if (ev.type === "act_done" && ev.id) {
    const items = log.items.map((x) => (x.kind === "act" && x.id === ev.id ? { ...x, done: true, ok: ev.ok !== false, ms: ev.ms || 0, ...(ev.retry ? { retry: ev.retry } : {}) } : x));
    return { ...log, items };
  }
  return log;
}

// Answers from before the log existed (and older saved chats) carry only their steps: each becomes one finished row.
export function logOf(m) {
  if (Array.isArray(m?.log) && m.log.length) return { items: m.log, plan: m.plan || [] };
  return { items: (m?.steps || []).map((s, i) => ({ kind: "act", id: `s${i}`, label: s.label, arg: "", steps: [s], ok: !s.failed, ms: s.ms || 0, done: true })), plan: [] };
}

// One row: the step that holds the result is its headline (the earlier ones, like "Checked the search", go under details).
export function actView(a) {
  const steps = a.steps || [];
  const bad = steps.find((s) => s.failed);
  const head = bad || steps[steps.length - 1] || null;
  const failed = a.done && (a.ok === false || !!bad);
  const open = !failed && a.done ? ([...steps].reverse().find((s) => s.open) || {}).open || null : null;
  return {
    title: a.done ? (head?.label || a.label) : a.label,
    result: head?.detail && !(a.arg && String(a.arg).toLowerCase().includes(String(head.detail).toLowerCase())) ? head.detail : "",
    extra: steps.filter((s) => s !== head),
    failed,
    stopped: !a.done,
    open,
  };
}

export function logSummary(log, tookMs) {
  const acts = (log?.items || []).filter((x) => x.kind === "act");
  const failed = acts.filter((a) => actView(a).failed).length;
  const stopped = acts.filter((a) => !a.done).length;
  const s = Math.round((tookMs || 0) / 1000);
  return {
    time: tookMs ? (s < 1 ? "less than a second" : `${s}s`) : "",
    steps: acts.length,
    failed,
    note: failed ? `${failed} needs you` : stopped ? `${stopped} stopped` : "all done",
  };
}

// The checklist: each planned action with how it stands now. Shown only when the AI set out to do two or more things.
export function planRows(log) {
  const byId = new Map((log?.items || []).filter((x) => x.kind === "act").map((a) => [a.id, a]));
  return (log?.plan || []).map((p) => {
    const a = byId.get(p.id);
    if (!a) return { id: p.id, label: p.label, state: "todo" };
    const v = actView(a);
    return { id: p.id, label: a.done ? v.title : p.label, state: !a.done ? "now" : v.failed ? "failed" : "done" };
  });
}

export const msText = (ms) => (ms >= 100 ? `${(ms / 1000).toFixed(1)}s` : ms > 0 ? "<0.1s" : "");
