import { C } from "../../../tokens";
import { inboxKind } from "../inboxes";
import { ORIGIN_LABEL, ORIGIN_WORDS, originWords } from "../originLabels";

// The Leads screens built on saved accounts (stored on the server, per company): Find Leads results,
// Saved Accounts, Decision Makers, Account Dossiers and Import, plus the account panel and the
// add-account form. Nothing here is made up: a field nobody found stays empty.

export const SOURCE_LABEL = ORIGIN_LABEL;
// Where a company came from, in a sentence a person understands.
export const SOURCE_WORDS = ORIGIN_WORDS;
export const sourceWords = originWords;

export function domainOf(url) {
  const raw = String(url || "").trim();
  if (!raw) return "";
  try {
    const host = new URL(raw.includes("://") ? raw : `https://${raw}`).hostname.toLowerCase();
    return host.startsWith("www.") ? host.slice(4) : host;
  } catch (_) {
    return "";
  }
}

export function hasFindings(a) {
  const r = a?.research;
  return Boolean(r && (r.overview || r.people?.length || r.team?.length || r.phones?.length || r.emails?.length || r.other_offices?.length || Object.keys(r.socials || {}).length));
}

// What happens next for a company that still isn't complete or verified. Finding data is our job, so every point is something
// we do or something the person already knows, never a pointer to another service. When we have searched everything, we say so.
const SHARED_INBOX = /^(info|hello|contact|enquiries|enquiry|office|admin|sales|support|accounts|mail|team|reception)@/i;
const NAMES = { website: "website", phone: "phone", email: "email", contact_name: "contact" };
// What to do next, chosen from this company's own state. Each tip names what is actually wrong here, and nothing shows when nothing is.
export function tipsFor(a) {
  const has = (k) => Boolean(String(a[k] || "").trim());
  const v = a.verification || {};
  const searched = Boolean(a.researched_at);
  const gaps = ["website", "phone", "email", "contact_name"].filter((k) => !has(k));
  const tips = [];
  if (gaps.length) {
    const list = gaps.map((k) => NAMES[k]).join(", ");
    tips.push(searched
      ? ["Still missing: " + list, "Our records and the web were searched and these are not published anywhere we can reach. Research again re-runs the search. New details appear here as we find them."]
      : ["Missing: " + list, "Press Research this company on this tab. We check our records, then the web, and fill in what we find."]);
  }
  if (!has("website") && gaps.length) tips.push(["Know the website?", "If you have it from your own file or a conversation, use Edit on the Overview tab. We then read that site for the phone, email and contact."]);
  if (has("website") && !has("phone") && searched) tips.push(["No phone on their site", "We read the company's own pages and found no number. A deep web search looks beyond the site and runs as part of Research again."]);
  if (has("website") && !has("contact_name")) tips.push(["No named contact", has("email") && SHARED_INBOX.test(a.email) ? "Only a shared inbox was found. An email to it reaches the firm, not a person. Research looks for the owner or director on their pages." : "We look for the owner or director on the company's own pages."]);
  if (has("email") && SHARED_INBOX.test(a.email) && has("contact_name")) tips.push(["Shared inbox", "The email is a shared address. It works, but a message to a named person usually gets more replies. Check the email lines for this lead."]);
  if (v.phone?.state === "invalid") tips.push(["This number isn't usable", (v.phone.note ? v.phone.note + " " : "") + "Correct it with Edit on the Overview tab, or use Research this company to look for another."]);
  else if (has("phone") && v.phone?.verified !== true) tips.push(["Number not confirmed", "Use Enrich contact from the list. We check whether the number is real and live (the price shows before it runs) and tag it when it matches the company's own website."]);
  if (v.email?.state === "invalid") tips.push(["This email will bounce", "The address failed our test. Correct it with Edit on the Overview tab, or use Research this company to look for another."]);
  else if (has("email") && !GOOD_EMAIL.has(v.email?.state)) tips.push(["Email not confirmed", "Use Enrich contact from the list. We test the address before you send, so it doesn't bounce."]);
  if (gaps.length && searched) tips.push(["If it stays incomplete", "Small firms often publish no contact details. You are charged only when we find something. You can also leave this company out of an email campaign."]);
  return tips;
}

// ---------------------------------------------------------------- Saved Accounts
// Columns a person can hide from their own view of the table (kept in their browser; nothing is deleted).

// What a row can honestly show for "Contact" and "Email": what is saved on the company first, then what its
// research found, so a researched company is never shown as empty while its dossier holds the details.
// A blank cell means two different things: we looked and found nothing, or nobody has looked yet.
export function wasLookedUp(a) {
  return Boolean(a?.researched_at || (a?.verification && a.verification.checked_at));
}

// A number saved on the company first, then what research found, so a researched company never looks empty.
// A saved company's phone and email are only what is saved on it. A number or address its web research found but did not save
// (Enrich couldn't tell which of several was right, or someone removed it) is never shown as its phone or email, called or emailed:
// researchFound() offers it as "not saved yet" instead, and not at all while several answers wait to be chosen from (openPicks).
export function phoneFor(a) {
  return a?.phone ? { text: a.phone, fromResearch: false } : null;
}
// { phone: 5, email: 3 }: how many answers Enrich found for a detail it could not decide on, until one is chosen.
export function openPicks(a) {
  const out = {};
  for (const f of a?.verification?.fixes || []) {
    if (f && f.kind === "pick" && !f.applied && ["phone", "email"].includes(f.field)) {
      const n = (f.options || []).filter((o) => o && o.value).length;
      if (n) out[f.field] = n;
    }
  }
  return out;
}
// What the web research found for a phone or email that is not saved, to offer as "not saved yet". Null while a pick is open.
export function researchFound(a, field) {
  if (!a || a[field] || openPicks(a)[field]) return null;
  const r = a.research || {};
  const found = field === "phone"
    ? (r.phones || [])[0] || (r.team || []).map((t) => t.phone).find(Boolean) || (r.other_offices || []).map((o) => o.phone).find(Boolean)
    : field === "email" ? (r.emails || [])[0] || (r.team || []).map((t) => t.email).find(Boolean) : "";
  return found ? { text: found, fromResearch: true } : null;
}
// The companies with the most details filled in (from the file, from research and from our register) come first, so the ones worth working are on top.
// A company with an email or a phone beats one without at the same level, and the rest keep their order.
export function completeFirst(rows) {
  const score = (a) => (a.completeness?.pct || 0) * 10 + (emailFor(a)?.text ? 2 : 0) + (phoneFor(a)?.text ? 1 : 0);
  return rows.map((a, i) => [a, i]).sort((x, y) => score(y[0]) - score(x[0]) || x[1] - y[1]).map(([a]) => a);
}
// Was this field empty before we looked, and filled in by us?
export const isNew = (a, field) => Boolean(a.found?.filled?.some((f) => f.field === field));
export const foundCount = (a) => a.found?.new_count || 0;

export const HOW_WORD = { web: "web search", check: "contact check" };
const FIELD_WORD = { website: "Website", phone: "Phone", email: "Email", contact_name: "Contact" };
export const barColor = (p) => (p >= 75 ? C.success : p >= 50 ? C.filterAmber : C.redSolid);

// How complete the company's record is, from the server's count over website, phone, email, address, industry, people and size.
// The tooltip names what is missing, so a low number says what to look for.
export function completenessTip(c) {
  if (!c) return "";
  const missing = c.missing || [];
  return `${c.pct}% complete: the key details (website, phone, email, address, industry, people, size) and the checks (register, email, TPS and CTPS).${missing.length ? ` Missing: ${missing.join(", ")}.` : " Nothing is missing."}`;
}

// A name from the user's own file columns (e.g. "Contact forename" + "Contact surname"), when it was not saved as the contact.
export function fileContact(a) {
  const c = a.custom || {};
  const pick = (re) => Object.entries(c).find(([k, v]) => re.test(k) && String(v || "").trim());
  const first = pick(/fore?name|first/i), last = pick(/surname|last/i);
  return [first?.[1], last?.[1]].filter(Boolean).join(" ").trim();
}

export function contactFor(a) {
  if (a.contact_name) {
    const check = a.contact_check;
    return { text: check?.suggest || a.contact_name, title: a.contact_title || "", fromResearch: false, ...(check && !check.suggest ? { check } : {}) };
  }
  const r = a.research || {};
  const full = (t) => /\S\s+\S/.test(String(t?.name || "").trim());
  const person = (r.team || []).find(full) || (r.people || []).find(full);
  if (person) return { text: person.name, title: person.title || person.role || "", fromResearch: true };
  const named = (r.email_contacts || []).find(full);
  if (named) return { text: named.name, title: "", fromResearch: true };
  const mailbox = [...(r.team || []).map((t) => t.email), ...(r.emails || [])].find((e) => /^[a-z]{2,}[._-][a-z]{2,}@/i.test(e || "") && inboxKind(e) === "person");
  if (mailbox) return { text: mailbox, title: "", fromResearch: true };
  return null;
}
// What a screen shows: a saved name with no surname gives way to the register's contact, and keeps its "Check name" note.
export function shownContact(a) {
  const own = contactFor(a);
  const reg = a.registry_contact;
  if (reg?.name && (!own || own.check?.code === "no_surname")) return { text: reg.name, title: reg.role || "", fromResearch: false, fromRegister: true, ...(own?.check ? { check: own.check } : {}) };
  return own;
}
export function emailFor(a) {
  return a?.email ? { text: a.email, fromResearch: false } : null;
}
export function otherEmails(a) {
  const r = a?.research || {};
  const all = [a?.email, ...(r.emails || []), ...(r.team || []).map((t) => t?.email), ...(r.people || []).map((t) => t?.email)];
  const shown = emailFor(a)?.text;
  const seen = new Set([String(shown || "").trim().toLowerCase()]);
  return all.map((e) => String(e || "").trim()).filter((e) => e && !seen.has(e.toLowerCase()) && seen.add(e.toLowerCase()));
}
export const HIDDEN_KEY = "aivhub_accounts_hidden_columns";
// Column hiding now lives only in the grid's "Columns" menu. Drop what the old top-row button saved so nothing stays hidden with no way back.
export const readHidden = () => {
  try { localStorage.removeItem(HIDDEN_KEY); } catch { /* nothing to clear */ }
  return [];
};
// The user's own columns from imported files, in the order they first appear.
export function customColumns(accounts) {
  const seen = [];
  (accounts || []).forEach((a) => Object.keys(a.custom || {}).forEach((k) => { if (!seen.includes(k)) seen.push(k); }));
  return seen;
}

// Where a menu opens: just under its button, in the window, so the table's rounded edge never clips it.
export function menuSpot(box, side) {
  const r = box.current ? box.current.getBoundingClientRect() : { bottom: 0, left: 0, right: 0 };
  return side === "right" ? { top: r.bottom + 4, right: Math.max(8, window.innerWidth - r.right) } : { top: r.bottom + 4, left: Math.max(8, r.left) };
}

// Saved views: a name for a set of columns and a filter, kept in this browser. "Default view" is always there.
export const VIEWS_KEY = "aivhub_accounts_views";
export const readViews = () => {
  try { const v = JSON.parse(localStorage.getItem(VIEWS_KEY) || "[]"); return Array.isArray(v) ? v.filter((x) => x && typeof x.name === "string") : []; } catch { return []; }
};

export const openFixes = (a) => ((a.verification || {}).fixes || []).filter((f) => f.kind === "fix" && !f.applied);
const GOOD_EMAIL = new Set(["ok", "verified", "found"]);
const hasProblem = (a) => ["problem", "mismatch"].includes(a.verification?.verdict) || a.verification?.email?.state === "invalid";
// Where a company stands for emailing: the one answer the list shows and filters by.
export function readiness(a) {
  if (openFixes(a).length) return "fixes";
  if (hasProblem(a)) return "attention";
  if ((a.import_flags || []).some((f) => /^REGNO_/.test(f.code))) return "attention"; // the company number in the file is wrong or used twice
  if (a.send_block && a.send_block.code !== "unchecked") return "attention"; // an individual without consent, or a bad address: not sendable
  if (!a.send_block && emailFor(a)?.text && GOOD_EMAIL.has(a.verification?.email?.state)) return "ready";
  if (!emailFor(a)?.text && wasLookedUp(a)) return "noemail";
  return "other";
}

// ---- which companies a check has just been through
const checkedTime = (a) => Date.parse(a?.verification?.checked_at || "") || 0;

// The run that finished most recently: the job id on the newest saved result. It comes from the saved results, so it is still known after
// leaving the list and coming back.
export function lastRunId(rows) {
  let best = { id: "", at: 0 };
  (rows || []).forEach((a) => {
    const id = a?.verification?.job_id;
    const at = checkedTime(a);
    if (id && at >= best.at) best = { id, at };
  });
  return best.id;
}

// "now" while a run is on it, "new" when it came out of the latest run, "before" when an earlier run checked it, "never" otherwise.
export function checkState(a, lastRun, nowIds) {
  if (nowIds && nowIds.has(a.id)) return "now";
  if (!a?.verification?.checked_at) return "never";
  return lastRun && a.verification.job_id === lastRun ? "new" : "before";
}

// The colour of a saved company's row, or of a person's row in the People table: ended, checking now, just checked, otherwise plain.
export function rowTint(a, state) {
  if (a?.verification?.verdict === "problem") return C.redSoft;
  if (state === "now") return C.cobaltSoft;
  if (state === "new") return C.successBg;
  return "";
}

// "3 Nov 2026" from a saved result's time, or "".
export function checkedOn(a) {
  const t = checkedTime(a);
  return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
}

// What each saved step of a check is called on screen.
const STAGE_NAMES = { our_records: "Our records", company_number: "Company number", registry: "Outreach register", deep_search: "Web search (Google)", listing: "Directory page",
  website: "Company website", email: "Email address", phone: "Phone number", phone_lookup: "Phone network", email_finder: "Email finder", web: "Web research" };

// A company the web was searched for in its last check, where nothing was found: { sources: [names], when }. null otherwise.
export function nothingNew(v) {
  if (!v?.checked_at || !v.web_searched || !v.nothing_new) return null;
  const sources = [...new Set([...(v.stages || []), "web"].map((k) => STAGE_NAMES[k]).filter(Boolean))];
  const when = new Date(v.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return { sources, when };
}

// After an import (plan 16, step 1.4): what the background check that marks ended companies is doing.
export function endedLine(n) {
  const count = Number(n || 0);
  if (!count) return "";
  return `Checking with the company register which of the ${count.toLocaleString()} new ${count === 1 ? "company has" : "companies have"} ended. Free. `
    + "Ended ones are marked \"Ended\" and left out of calls and emails. You can keep working.";
}
