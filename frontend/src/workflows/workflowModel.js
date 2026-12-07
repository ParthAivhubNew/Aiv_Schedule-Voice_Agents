// What a workflow looks like on screen, in words, and what has to be filled in before it can be saved.

export const PLUGIN_NAME = { voice: "Voice", leads: "Leads", social: "Social" };
export const PLUGIN_COLOR = { voice: "#3457D5", leads: "#8B5CF6", social: "#0C8C7D" };
export const STATUS_LABEL = { running: "Running", waiting: "Waiting", approval: "Needs your approval", done: "Done", failed: "Stopped: a step failed", stopped: "Stopped", skipped: "Skipped" };

export const blankAction = () => ({ type: "action", action: "add_note", value: "" });
export const blankWorkflow = (event = "call.completed") => ({
  name: "", enabled: true, event, when: {}, conditions: [], do: [blankAction()], limits: { reenroll: "every", days: 7, per_day: 100 },
});

const OPS = { is: "is", is_not: "is not", contains: "contains", not_contains: "does not contain" };
export const opLabel = (op) => OPS[op] || op;

export function conditionText(c, meta) {
  const f = meta.condition_fields[c.field];
  return `${f ? f.label : c.field} ${opLabel(c.op)} ${c.value}`;
}

export function blockText(b, meta) {
  if (b.type === "wait") return `Wait ${b.hours >= 24 && b.hours % 24 === 0 ? `${b.hours / 24} day${b.hours === 24 ? "" : "s"}` : `${b.hours} hour${b.hours === 1 ? "" : "s"}`}`;
  if (b.type === "stop") return "Stop";
  if (b.type === "if") return `If ${conditionText(b.cond, meta).toLowerCase()}`;
  return meta.actions[b.action] || b.action;
}

// Like blockText, but an if shows what both of its paths do, so a row in the list says everything the workflow does.
export function chipText(b, meta) {
  if (b.type !== "if") return blockText(b, meta);
  const path = (list) => list.map((x) => chipText(x, meta)).join(", ");
  return `${blockText(b, meta)}: ${path(b.then) || "nothing"}${b.else?.length ? `, otherwise ${path(b.else)}` : ""}`;
}

export function summary(w, meta) {
  const info = meta.event_info[w.event];
  const when = `${info ? info.hint : w.event}${w.when?.outcome ? `: ${w.when.outcome.replace(/_/g, " ")}` : ""}`;
  const flow = (w.do || []).map((b) => blockText(b, meta)).join(", then ");
  return `${when} → ${flow}`;
}

// Actions that need nothing typed. The list ones work on the list behind the event when no list name is given.
export const LIST_EVENTS = ["list.imported", "check.completed", "enrich.completed"];
// Where a run on a list is, in a few words (the steps, counts and credits used are in its log lines).
export const whereItIs = (r) => (!LIST_EVENTS.includes(r.event) ? "" : r.status === "approval" ? "Waiting for your approval." : r.status === "waiting" ? "Waiting for the check to finish. It looks again every minute." : "");
export const LIST_ACTIONS =["check_list", "enrich_list", "ask_campaign"];
const NO_VALUE = ["add_dnc", ...LIST_ACTIONS];

// The one line a person reads before approving a check or enrich in a workflow: the list, the companies, the most it can cost and the room left today.
export function quoteLine(q) {
  if (!q) return "";
  const n = Number(q.companies || 0);
  return `${q.list ? `“${q.list}”: ` : ""}${n} ${n === 1 ? "company" : "companies"}, up to ${q.credits} credits. You have ${q.balance}; ${q.cap_left} of today's ${q.cap} for automated steps is left.`;
}

const SENTENCE =/^(?:https?:\/\/)[^\s/]+\.[^\s]+$/i;

// The first thing wrong with a workflow, in words, or "". The server checks again; this is so the person is told which block.
export function problem(w, meta) {
  if (!w.name.trim()) return "Give the workflow a name.";
  const info = meta.event_info[w.event];
  if (!info) return "Choose what starts it.";
  for (const c of w.conditions || []) if (!String(c.value || "").trim()) return "Finish the filter, or remove it.";
  const check = (blocks, where) => {
    for (let i = 0; i < blocks.length; i += 1) {
      const b = blocks[i];
      const at = `${where}step ${i + 1}`;
      if (b.type === "wait") { if (!(Number(b.hours) >= 1 && Number(b.hours) <= 720)) return `${at}: wait between 1 hour and 30 days.`; continue; }
      if (b.type === "stop") continue;
      if (b.type === "if") {
        if (!String(b.cond?.value || "").trim()) return `${at}: finish the if.`;
        if (!b.then.length && !b.else.length) return `${at}: add something to do under the if.`;
        const inner = check(b.then, `${at}, yes: `) || check(b.else, `${at}, no: `);
        if (inner) return inner;
        continue;
      }
      if (NO_VALUE.includes(b.action)) continue;
      if (!String(b.value || "").trim()) return `${at}: ${b.action === "set_stage" ? "choose a stage" : b.action === "webhook" ? "give the web address" : "fill it in"}.`;
      if (b.action === "webhook" && !SENTENCE.test(b.value.trim())) return `${at}: the web address must start with https://.`;
    }
    return "";
  };
  return check(w.do || [], "");
}

// A step on the builder canvas is found by a path: "2" is the third step, "2/then/0" is the first step under the yes path of that step.
// A container is the list a step sits in: "" is the top list, "2/then" the yes path of step 2.
const cut = (id) => { const s = String(id).split("/"); return [s.slice(0, -1).join("/"), Number(s[s.length - 1])]; };
export const childId = (container, i) => (container ? `${container}/${i}` : String(i));

export function blockAt(blocks, id) {
  const s = String(id).split("/");
  let list = blocks;
  let b = null;
  for (let k = 0; k < s.length; k += 2) {
    b = list?.[Number(s[k])];
    if (!b) return null;
    if (k + 1 < s.length) list = b[s[k + 1]];
  }
  return b;
}

// Returns a new tree with the list at `container` replaced by fn(list).
export function editList(blocks, container, fn) {
  if (!container) return fn(blocks);
  const [i, branch, ...rest] = container.split("/");
  return blocks.map((b, k) => (k === Number(i) ? { ...b, [branch]: editList(b[branch] || [], rest.join("/"), fn) } : b));
}

export const insertAt = (blocks, container, i, block) => editList(blocks, container, (l) => [...l.slice(0, i), block, ...l.slice(i)]);
export const removeAt = (blocks, id) => { const [c, i] = cut(id); return editList(blocks, c, (l) => l.filter((_, k) => k !== i)); };
export const updateAt = (blocks, id, fn) => { const [c, i] = cut(id); return editList(blocks, c, (l) => l.map((b, k) => (k === i ? fn(b) : b))); };
// Swaps a step with its neighbour. Returns the new tree and the step's new id; the same tree and id when it is already at that end.
export function moveAt(blocks, id, dir) {
  const [c, i] = cut(id);
  let moved = false;
  const next = editList(blocks, c, (l) => {
    const j = i + dir;
    if (j < 0 || j >= l.length) return l;
    moved = true;
    const to = [...l];
    [to[i], to[j]] = [to[j], to[i]];
    return to;
  });
  return moved ? { blocks: next, id: childId(c, i + dir) } : { blocks, id };
}

// Every step that still needs something filled in, as [id, reason]. The builder marks each of these on the canvas.
export function setupIssues(w, meta) {
  const out = [];
  const say = (s) => { const t = s.replace(/^.*?step \d+: /, ""); return t.charAt(0).toUpperCase() + t.slice(1); };
  const walk = (blocks, container) => blocks.forEach((b, i) => {
    const id = childId(container, i);
    if (b.type === "if") {
      if (!String(b.cond?.value || "").trim()) out.push([id, "Finish the if."]);
      else if (!b.then?.length && !b.else?.length) out.push([id, "Add something to do under the if."]);
      walk(b.then || [], `${id}/then`);
      walk(b.else || [], `${id}/else`);
      return;
    }
    const own = problem({ ...w, name: "x", conditions: [], do: [b] }, meta);
    if (own) out.push([id, say(own)]);
  });
  walk(w.do || [], "");
  if ((w.conditions || []).some((c) => !String(c.value || "").trim())) out.unshift(["trigger", "Finish the filter, or remove it."]);
  return out;
}

export const when = (iso) => {
  if (!iso) return "never";
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  return d.toLocaleDateString([], { day: "numeric", month: "short" });
};
