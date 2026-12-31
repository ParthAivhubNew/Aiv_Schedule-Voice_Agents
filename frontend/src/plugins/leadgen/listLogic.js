// What the saved-companies list and the lists page work out from rows. No screens here, so it can be tested on its own.
import { emailFor, phoneFor, readiness } from "./AccountsViews";
import { originLabel, originWords } from "./originLabels";
import { tpsComplete } from "./phoneNumbers";


// Where a company stands: already in touch, ready to write to, or still needs a way to reach it.
export function bucket(a) {
  const c = a.connection || {};
  if (c.last_contact_at || c.last_called_at || (c.stage && c.stage !== "new")) return "contacted";
  const route = a.email_route || {};
  if (route.email === false && route.group === "reach_other_way") return "other"; // a sole trader or individual: a call, letter or LinkedIn instead of email
  if (isReady(a)) return "ready";
  return "needs";
}

// Asked of the company register itself: our stored copy only says the company is on file, so it does not count as checked.
const checkedLive = (a) => ((a.verification || {}).reasons || []).some((r) => /^Company register: .*\(checked live\)/.test(String(r)));

// Everything that stops a company being Ready, each as [key, label, what to do]. A company can have several at once, which is why these are
// filters that overlap and not tabs that hold each company in one place.
export const MISSING = [
  ["email", "No email", "Use Enrich contact to look for one"],
  ["phone", "No phone", "Use Enrich contact to look for one"],
  ["register", "Register not checked live", "Use Enrich contact: it asks the company register itself"],
  ["emailcheck", "Email not confirmed", "Use Enrich contact: it tests the address before you send"],
  ["phonecheck", "Phone not working", "The phone network did not confirm a number. Open the company and fix it"],
  ["tps", "TPS not checked", "Use Check TPS/CTPS on these companies"],
  ["details", "Details incomplete", "Use Enrich contact to fill the website, people, size and the rest"],
  ["review", "Needs your review", "Open the company: a fix or a problem is waiting for you"],
  ["blocked", "Can't email yet", "Consent or a quick choice is needed before email can go to this company"],
];

// The keys of MISSING this company has. Empty means Ready.
export function missingOf(a) {
  const v = a.verification || {};
  const route = a.email_route || {};
  const have = Boolean(emailFor(a)?.text);
  const state = readiness(a);
  const out = [];
  if (!have) out.push("email");
  if (!phoneFor(a)) out.push("phone");
  if (!(v.verdict === "verified" && checkedLive(a))) out.push("register");
  if (have && !["ready", "fixes", "attention"].includes(state)) out.push("emailcheck");
  if (v.phone?.verified === false) out.push("phonecheck");
  if (phoneFor(a) && !tpsComplete(a)) out.push("tps");
  if (a.completeness?.pct !== 100) out.push("details");
  if (["fixes", "attention"].includes(state)) out.push("review");
  if (have && (a.send_block || route.email === false)) out.push("blocked");
  return out;
}

// Ready means checked, working and complete: nothing is missing.
export const isReady = (a) => missingOf(a).length === 0;

const CHECK_ITEMS = 4; // the register, the email, TPS and CTPS, and no open problem: counted with the 7 details the server tracks

// How complete the company is: the 7 details the server tracks plus the 4 checks, so 100% means Ready. Null when the server sent no count.
export function completenessOf(a) {
  const base = a?.completeness;
  if (!base) return null;
  const gaps = missingOf(a);
  const items = [
    ["Register checked live", !gaps.includes("register")],
    ["Email confirmed", !gaps.includes("email") && !gaps.includes("emailcheck")],
    ["TPS and CTPS checked", tpsComplete(a)],
    ["No open problems", !["review", "blocked", "phonecheck"].some((k) => gaps.includes(k))],
  ];
  const have = [...(base.have || []), ...items.filter(([, ok]) => ok).map(([label]) => label)];
  const missing = [...(base.missing || []), ...items.filter(([, ok]) => !ok).map(([label]) => label)];
  const total = (base.have || []).length + (base.missing || []).length + CHECK_ITEMS;
  return { pct: Math.round((100 * have.length) / total), have, missing };
}

// Phone or email answers we found more than one of, waiting for the person to choose.
export const openPicks = (a) => ((a.verification || {}).fixes || []).filter((f) => f.kind === "pick" && !f.applied);

const digits = (v) => String(v || "").replace(/\D+/g, "");

// Hosts many unrelated businesses share: a company with only a Gmail address or a Facebook page is not the same company as the next one.
const SHARED_HOSTS = new Set(["gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk", "live.com", "yahoo.com", "yahoo.co.uk", "icloud.com", "aol.com",
  "btinternet.com", "sky.com", "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "tiktok.com", "youtube.com", "wixsite.com", "business.site", "yell.com"]);
const sharedHost = (d) => { const h = String(d || "").toLowerCase().replace(/^www\./, ""); return SHARED_HOSTS.has(h) || [...SHARED_HOSTS].some((x) => h.endsWith("." + x)); };

// id -> ["duplicate" | "shared_phone"]. A duplicate shares a company number, a website domain, or a name and postcode.
// Different named contacts at one company are separate rows on purpose, and a shared mail or social host says nothing: neither is flagged.
export function duplicateFlags(rows) {
  const groups = { dup: new Map(), phone: new Map() };
  const add = (map, key, row) => { if (key) map.set(key, [...(map.get(key) || []), row]); };
  rows.forEach((a) => {
    add(groups.dup, a.registration_number ? `n:${String(a.registration_number).trim().toUpperCase()}` : "", a);
    add(groups.dup, a.domain && !sharedHost(a.domain) ? `d:${String(a.domain).toLowerCase()}` : "", a);
    add(groups.dup, a.name && a.postcode ? `p:${String(a.name).trim().toLowerCase()}|${String(a.postcode).replace(/\s+/g, "").toLowerCase()}` : "", a);
    add(groups.phone, digits(phoneFor(a)?.text), a);
  });
  const out = {};
  const mark = (id, flag) => { out[id] = out[id] || []; if (!out[id].includes(flag)) out[id].push(flag); };
  groups.dup.forEach((list) => {
    if (list.length < 2) return;
    const byContact = new Map();
    list.forEach((a) => { const k = String(a.contact_name || "").trim().toLowerCase(); byContact.set(k, [...(byContact.get(k) || []), a]); });
    byContact.forEach((same) => { if (same.length > 1) same.forEach((a) => mark(a.id, "duplicate")); });
  });
  groups.phone.forEach((list) => {
    const companies = new Set(list.map((a) => (a.registration_number ? String(a.registration_number).toUpperCase() : a.id)));
    if (list.length > 1 && companies.size > 1) list.forEach((a) => mark(a.id, "shared_phone"));
  });
  return out;
}

export const FLAG_WORDS = {
  duplicate: ["Possible duplicate", "Another row has the same company number, website or name and postcode."],
  shared_phone: ["Shared phone", "Another company in this list has the same phone number."],
};

// "Imported · 3 Nov 2026" from where it came from and when it was saved.
export function firstSeen(a) {
  const how = originWords(a.source);
  const d = a.created_at ? new Date(a.created_at) : null;
  const when = d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
  return [how, when].filter(Boolean).join(" · ");
}

// The one thing to do next with a list: put companies in it, check the ones that still miss something, or email the ones that are ready.
// "open" is a list with nothing waiting: everyone in it was contacted, or needs a call or a letter instead.
export function nextStepOf(members) {
  const at = (members || []).map(bucket);
  if (!at.length) return "add";
  if (at.includes("needs")) return "check";
  return at.includes("ready") ? "campaign" : "open";
}

// The same question inside an open list, where each company is in view: check the ones never checked, then email the ones that are ready, then
// look at what the rest still miss. A company that was already checked is not offered again, as another check would cost again.
export function nextInList(members) {
  const rows = members || [];
  const needs = rows.filter((a) => bucket(a) === "needs");
  const ready = rows.filter((a) => bucket(a) === "ready").length;
  const never = needs.filter((a) => !a.verification?.checked_at);
  if (!rows.length) return { step: "add", ids: [], ready };
  if (never.length) return { step: "check", ids: never.map((a) => a.id), ready };
  if (ready) return { step: "campaign", ids: [], ready };
  if (!needs.length) return { step: "open", ids: [], ready };
  const count = (k) => needs.filter((a) => missingOf(a).includes(k)).length;
  const top = [...MISSING].sort((x, y) => count(y[0]) - count(x[0]))[0];
  return { step: "fix", ids: needs.map((a) => a.id), ready, top: count(top[0]) ? top : null };
}

// The numbers a list row shows: how many are ready, the average fit of the scored ones, and where most came from.
export function listStats(members) {
  const rows = members || [];
  const ready = rows.filter((a) => bucket(a) === "ready").length;
  const scored = rows.map((a) => a.fit?.score).filter((s) => typeof s === "number");
  const avgFit = scored.length ? Math.round(scored.reduce((x, y) => x + y, 0) / scored.length) : null;
  const counts = {};
  rows.forEach((a) => { const k = originLabel(a.source); counts[k] = (counts[k] || 0) + 1; });
  const top = Object.entries(counts).sort((x, y) => y[1] - x[1])[0];
  const source = !top ? "" : top[1] > rows.length / 2 ? top[0] : "Mixed";
  // With an email, but held until the register match or consent is settled: why the Ready to email count can drop after a check.
  const held = rows.filter((a) => emailFor(a)?.text && (a.email_route || {}).email === false && (a.email_route || {}).group === "quick_choice").length;
  return { ready, avgFit, source, held };
}
