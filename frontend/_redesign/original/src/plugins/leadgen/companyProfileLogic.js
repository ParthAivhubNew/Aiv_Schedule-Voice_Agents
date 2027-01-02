import { isIcpSet } from "./fitLogic";

// The Company profile page is four sections. Each shows a small status so a person sees what is left without opening them.
export const SECTIONS = [
  { id: "about", title: "About you", purpose: "What the AI may say about you" },
  { id: "ideal", title: "Ideal customer", purpose: "Who you want; powers fit scores" },
  { id: "footer", title: "Email footer", purpose: "Your name and address in every email" },
  { id: "lia", title: "Why you may email", purpose: "Why it is fair to email them" },
];

const filled = (v) => String(v || "").trim().length > 0;

// writing: the saved "About your business" answer, icp: the saved ideal customer, lia: the saved legitimate interests assessment.
// Anything not loaded yet is null: that section shows no status rather than a wrong one.
export function sectionStates({ writing, icp, lia }) {
  const about = writing ? { done: !(writing.missing || []).length, label: (writing.missing || []).length ? "To do" : "Done" } : null;
  const footerDone = writing ? filled(writing.edit && writing.edit.legal_name) && filled(writing.edit && writing.edit.postal_address) : null;
  const footer = writing ? { done: footerDone, label: footerDone ? "Done" : "To do" } : null;
  const idealDone = icp ? Boolean(icp.is_set) || isIcpSet(icp.icp) : null;
  const ideal = icp ? { done: idealDone, label: idealDone ? "Done" : "Not set" } : null;
  const liaState = lia ? { done: Boolean(lia.saved), label: lia.saved ? "Saved" : "Draft" } : null;
  return { about, ideal, footer, lia: liaState };
}

export function doneCount(states) {
  return Object.values(states).filter((s) => s && s.done).length;
}

// "Who it is for" is typed as its own phrase ("Owner-run small businesses") but is read mid-sentence ("We work with owner-run small businesses"),
// so its first letter drops to lower case. A word that is not an ordinary capitalised word (UK, SMEs, iPhone, Acme) is left alone.
export function midSentence(text) {
  const t = String(text || "").trim();
  const first = t.split(/[\s,;]/)[0];
  return /^[A-Z][a-z]+(-[a-z]+)*$/.test(first) && !PROPER_FIRST.has(first) ? t[0].toLowerCase() + t.slice(1) : t;
}
const PROPER_FIRST = new Set(["Londoners", "British", "English", "Scottish", "Welsh", "Irish", "European", "American"]);

// "How the AI will introduce you": built only from what was typed. Nothing is invented; a missing answer shows as a bracketed gap.
export function introLines(form) {
  const f = form || {};
  const gap = (word) => `[${word}]`;
  const name = filled(f.sender_name) ? f.sender_name.trim() : gap("your name");
  const title = filled(f.sender_title) ? `, ${f.sender_title.trim()},` : "";
  const company = filled(f.company) ? f.company.trim() : gap("your company");
  const lines = [`Hi [first name],`, `I'm ${name}${title} at ${company}. ${filled(f.sells) ? f.sells.trim() : gap("what your business does")}`];
  if (filled(f.audience)) lines.push(`We work with ${midSentence(f.audience).replace(/[.]+$/, "")}.${filled(f.offer) ? ` ${f.offer.trim().replace(/[.?]+$/, "")}?` : ""}`);
  else if (filled(f.offer)) lines.push(`${f.offer.trim().replace(/[.?]+$/, "")}?`);
  return { lines, tone: filled(f.tone) ? f.tone.trim() : "" };
}

// The bottom of every email, as the server prints it: the sender line, then the unsubscribe link.
export function footerLines(form) {
  const f = form || {};
  const sender = [f.legal_name, f.postal_address].map((x) => String(x || "").trim().replace(/\s*\n\s*/g, ", ")).filter(Boolean).join(" · ");
  return { sender: sender || "[registered company name · postal address]", unsubscribe: "Unsubscribe from these emails" };
}
