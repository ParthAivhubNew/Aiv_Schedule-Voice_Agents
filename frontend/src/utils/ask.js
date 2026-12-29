// Questions in the app's own window instead of the browser's box. Each call returns a promise; <DialogHost /> is mounted once per page.
let host = null;

export function setAskHost(fn) {
  host = fn;
  return () => { if (host === fn) host = null; };
}

function show(question, unanswered) {
  if (host) return new Promise((resolve) => host({ ...question, resolve }));
  console.error("[ask] nothing on this page can show the question:", question.title);
  return Promise.resolve(unanswered);
}

export function askText({ title, body = "", label = "", initial = "", placeholder = "", confirm = "Save", multiline = false, maxLength = 200 }) {
  return show({ kind: "text", title, body, label, initial, placeholder, confirm, multiline, maxLength }, null);
}

// Pick one of the lists already made, or type a new name. Resolves with the list name, or null when closed.
export function askList({ title, body = "", confirm = "Add" }) {
  return show({ kind: "list", title, body, confirm }, null);
}

// rows: [[label, value], ...] shown as a tidy two-column summary under the body.
export function askConfirm({ title, body = "", confirm = "Yes", danger = false, cancel = "Cancel", rows = null, tick = false, notice = false }) {
  return show({ kind: "confirm", title, body, confirm, danger, cancel, rows, tick, notice }, false);
}

const YES = /^(Delete|Remove|Release|Disconnect|Suspend|Reject|Reset|Pause|Switch off|Switch on|Turn off|Turn on|Buy|Import and approve|Import|Approve|Close|Call|Stop looking|Rotate|Post|Move|Run)\b/;
const LOSES = /^(Delete|Remove|Release|Disconnect|Suspend|Reject|Reset|Stop looking)\b/;

// "Delete this post? It will leave the schedule." -> the question as the title, the rest under it, and a button that says "Delete".
export function questionParts(message) {
  const text = String(message || "").trim();
  const at = text.indexOf("?");
  const title = at < 0 ? "Are you sure?" : text.slice(0, at + 1);
  const yes = YES.exec(title);
  return { title, body: at < 0 ? text : text.slice(at + 1).trim(), confirm: yes ? yes[1] : "Yes, go ahead", danger: LOSES.test(title) };
}

export const askYes = (message) => askConfirm(questionParts(message));
