// What the Summary tab shows, worked out from the company profile and the saved company. No screens here.
import { contactSourceWord, niceName, personName, shortDate } from "./companyLogic";
import { contactSourceLabel } from "./find/findLogic";

const GOOD = new Set(["ok", "verified", "found"]);

// Where a saved value came from: our own find (web or a check), or the person's file.
function savedSource(account, field) {
  const recorded = contactSourceLabel((account?.field_sources || {})[field]); // the same words as the Overview tab and the Find Leads row
  if (recorded) return recorded;
  const hit = (account?.found?.filled || []).find((f) => f.field === field);
  if (!hit) return "Your file";
  return hit.how === "web" ? "Web" : "Found by us";
}

function when(iso) {
  return iso ? shortDate(iso) : "";
}

// profile: the server's company profile (or null while it loads). account: the saved company row (or null for an unsaved one).
export function summaryRows({ profile, account } = {}) {
  const mine = profile?.mine || null;
  const checks = mine?.checks || {};
  const verification = account?.verification || {};
  const savedEmail = account?.email || mine?.email || "";
  const savedPhone = account?.phone || mine?.phone || "";
  const savedName = account?.contact_name || mine?.contact_name || "";
  const best = profile?.best_contact || null;
  const reg = account?.registry_contact || null;

  const nameCheck = savedName ? (account?.contact_name ? account.contact_check : mine?.contact_check) || null : null;
  const register = best?.name ? best : reg;
  const useSaved = savedName && !(nameCheck?.code === "no_surname" && register?.name);

  let who = null;
  if (useSaved) who = { name: nameCheck?.suggest || savedName, role: account?.contact_title || mine?.contact_title || "", source: savedSource(account, "contact_name") };
  else if (best?.name) who = { name: best.name, role: best.role || "", source: "Register" };
  else if (reg?.name) who = { name: reg.name, role: reg.role || "", source: "Register" };

  if (who && nameCheck && !nameCheck.suggest) who.check = nameCheck;

  const emailChecked = GOOD.has(verification.email?.state) ? verification.checked_at : GOOD.has(checks.email) ? checks.checked_at : "";
  let email = null;
  if (savedEmail) email = { value: savedEmail, source: savedSource(account, "email"), checked: when(emailChecked) };
  else if (best?.email) email = { value: best.email, source: "Register", checked: "" };
  else if (profile?.contact?.email?.value) email = { value: profile.contact.email.value, source: contactSourceWord(profile.contact.email.source), checked: "" };

  const companyOwn = String(profile?.contact?.email?.value || "").trim().toLowerCase();
  if (email && who && companyOwn && email.value.trim().toLowerCase() === companyOwn) email.company = true;

  const phoneOk = verification.phone?.verified === true || checks.phone_ok === true;
  const phoneChecked = phoneOk ? verification.checked_at || checks.checked_at : "";
  let phone = null;
  if (savedPhone) phone = { value: savedPhone, source: savedSource(account, "phone"), checked: when(phoneChecked) };
  else if (profile?.contact?.phone?.value) phone = { value: profile.contact.phone.value, source: contactSourceWord(profile.contact.phone.source), checked: "" };

  const savedSite = account?.website || mine?.website || "";
  let website = null;
  if (savedSite) website = { value: savedSite, source: savedSource(account, "website"), checked: "" };
  else if (profile?.contact?.website?.value) website = { value: profile.contact.website.value, source: contactSourceWord(profile.contact.website.source), checked: "" };

  if (website) website.href = /^https?:/i.test(website.value) ? website.value : `https://${website.value}`;

  return {
    fit: account?.fit ?? profile?.fit ?? null,
    website,
    who: who ? { ...who, name: personName(who.name) || niceName(who.name) } : null,
    email,
    phone,
    next: account?.next_step || profile?.next_action || null,
  };
}

// Which tab or action the next-step button leads to. The Summary only points; the work happens where it already lives.
export function nextTarget(next) {
  switch (next?.key) {
    case "choose": return null; // the choices are listed in the contact card itself
    case "email": return { tab: "activity", note: "Add to an email campaign" };
    case "call": return { tab: "activity", note: "Call" };
    case "find": return { tab: "research", note: "Find a contact" };
    default: return null;
  }
}

// What the green box at the top of the Summary says and does: { title, why, button, act, tab }.
// act: "save" | "add" (put it in an email campaign) | "campaign" (open the one it is in) | "tab" (go to that tab) | "" (nothing to press).
// campaign: the email campaign the company is in, if any, so nobody is told to add it a second time.
export function nextMove({ next, saved, canSave = false, campaign = null, loading = false }) {
  const target = nextTarget(next);
  if (!next?.label) return { title: loading ? "Reading…" : next?.why || "Nothing to do here", why: "", button: "", act: "", tab: "" };
  if (!saved && target) {
    return canSave ? { title: "Save this company", why: "It goes into your Unsorted list. Then you can call, email and book meetings here.", button: "Save", act: "save", tab: "" }
      : { title: next.label, why: "Save this company first, then you can do this here.", button: "", act: "", tab: "" };
  }
  if (next.key === "email" && campaign) return { title: "Follow its email campaign", why: `It is in ${campaign.name}.`, button: "Open campaign", act: "campaign", tab: "" };
  if (next.key === "email") return { title: next.label, why: next.why, button: "Add", act: "add", tab: "" };
  return { title: next.label, why: next.why, button: target ? "Open" : "", act: target ? "tab" : "", tab: target?.tab || "" };
}
