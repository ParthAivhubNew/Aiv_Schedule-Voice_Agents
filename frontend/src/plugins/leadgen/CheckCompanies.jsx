import React, { useEffect, useRef, useState } from "react";
import { Spinner, TopBar } from "../../app/Loader";
import { AlertTriangle, ArrowLeft, Check, ChevronDown, Database, Globe, Mail, Minimize2, Pause, Phone, Play, RefreshCw, Search, Share2, ShieldCheck, X } from "lucide-react";
import { ApolloLogo, CompaniesHouseLogo, WebCrawlerLogo } from "./ConnectorLogos";
import { Logo as ConnectorLogo } from "./ConnectorsView";
import { GoogleG } from "./SourceMark";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { Tooltip } from "../../app/ui";
import { nothingNew } from "./accounts/accountsLogic";
import { announceCreditsChanged } from "./CreditsChip";
import { openConnectionSettings, openPlans } from "../../hooks/useConnections";
import { navigateHash } from "../../utils/route";

// "Check companies" on Saved Accounts: tick some companies (or all), see the most it could cost,
// and follow the run. Each company gets a verdict with its reasons. Nothing the user saved is
// changed by a check; the answer is kept beside it. The words here are generic on purpose.

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 13, color: C.slate, lineHeight: 1.5 };

export const VERDICTS = {
  verified: { label: "Verified", color: C.green, bg: C.greenSoft },
  looks_ok: { label: "Looks OK", color: "var(--ui-accent)", bg: "var(--ui-accent-soft)" },
  not_found: { label: "Not found", color: C.amber, bg: C.amberSoft },
  problem: { label: "Ended", color: C.red, bg: C.redSoft }, // closed or dissolved on a register, or closed for good (plan 16, step 1.4)
  unclear: { label: "Unclear", color: C.slate, bg: C.paperSoft },
  person: { label: "Person", color: C.slate, bg: C.paperSoft },
  mismatch: { label: "Wrong number", color: C.red, bg: C.redSoft },
};
export const VERDICT_ORDER = ["verified", "looks_ok", "problem", "mismatch", "not_found", "unclear", "person"];

const STAGE_LABEL = { web: "Web research", our_records: "Our records", registry: "Outreach register", website: "Website", email: "Email", phone: "Phone", deep_search: "Deep web search", email_finder: "Email finder", listing: "Directory page" };
const STATE_WORDS = {
  email: { verified: "Confirmed", found: "A verified address was found", ok: "Looks right", invalid: "Not working", none: "None given", unchecked: "Couldn't check" },
  phone: { ok: "Looks right", unconfirmed: "Not a normal phone line", invalid: "Not a usable number", none: "None given", unchecked: "Couldn't check" },
  website: { live: "Working", dead: "Not working", parked: "Parked or for sale", none: "None given", unchecked: "Couldn't check" },
};

const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1).toLowerCase() : "");

// The rating in plain words: a short headline, what we found, what it means for the person, and what to do about it.
// Built from the verdict and the reasons the check saved, so checks made before this still explain themselves.
export function explainCheck(v) {
  const reasons = v?.reasons || [];
  const when = v?.checked_at ? new Date(v.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
  const reg = reasons.map((r) => r.match(/^Company register: (.+?) \(checked live\)$/)).find(Boolean);
  const store = reasons.map((r) => r.match(/^Our records: ([^,]+)/)).find(Boolean);
  const status = ((reg && reg[1]) || (store && store[1]) || "").trim();
  const found = reasons.map((r) => {
    let m;
    if ((m = r.match(/^Company register: (.+?) \(checked live\)$/))) return `The Outreach register${when ? ` (checked live on ${when})` : ""} lists it as ${m[1].toLowerCase()}.`;
    if ((m = r.match(/^Our records said (.+?); the register is newer/))) return `Our own records still said ${m[1].toLowerCase()}, but the register is more up to date, so we trust the register.`;
    if ((m = r.match(/^Our records: ([^,]+)(?:, updated (.+))?$/))) return `Our own records list it as ${m[1].toLowerCase()}${m[2] ? `, last updated ${m[2]}` : ""}.`;
    if (r === "Found on a register but its status isn't clear") return "It is on a register, but the register doesn't say whether it is still trading.";
    if (r === "Deep web search: permanently closed") return "A web search found the business, and it is marked as permanently closed.";
    if (r.startsWith("Deep web search: found as a working")) return "A web search found it as a business that is open and working.";
    if (r.startsWith("Deep web search: found, temporarily")) return "A web search found it, but it is marked as temporarily closed.";
    if (r.startsWith("Company register check pending")) return "The Outreach register had not answered yet.";
    if (r.startsWith("Website works and shows")) return "Its website works and shows the company name. No register or search matched it.";
    if (r.startsWith("No register or search could")) return "We couldn't reach any register or search just now.";
    if (r.startsWith("No register, record")) return "No register, record or search result matched this name.";
    if (r === "Website isn't working" || r.startsWith("Website looks parked")) return "";
    return r;
  }).filter(Boolean);
  const stop = "Leave it out of email campaigns. If it now trades under another name, change the name and run Check & improve again.";
  const byVerdict = {
    problem: reasons.some((r) => /permanently closed/i.test(r))
      ? { headline: "Closed for good", means: "The business has shut down, so calls and emails are unlikely to reach anyone.", todo: stop }
      : { headline: `${cap(status) || "Ended"} ${reg ? "on the company register" : "in our records"}`, means: "The company has legally ended or stopped trading, so calls and emails are unlikely to reach anyone.", todo: stop },
    // Only a live Companies House answer says "on the company register". A status from our own stored records says so plainly: it may be out of date or from a care, food or ICO listing.
    verified: reg
      ? { headline: `${cap(status) || "Active"} on the company register`, means: "This is a real company that is still trading.", todo: "Nothing to do here. Check the phone and email below before you contact them." }
      : { headline: `${cap(status) || "Active"} in our records, not checked live`, means: "Our own records list it as active. That is not a live Companies House answer, and a care, food or ICO listing has no company number to check.", todo: "Run Check & improve to confirm it against the register before you rely on it." },
    looks_ok: { headline: "Exists, but not confirmed as trading", means: "We found signs that it exists, but no register told us it is active, so we can't promise it is.", todo: "Fine to contact. For a firm answer, add its registered name or company number and check again." },
    mismatch: { headline: "The company number belongs to another company", means: "The number in your file is registered to a different company than the name in your file, so this row may describe the wrong business.", todo: "Correct the number or the name under Details, then run Check & improve again. Leave it out of email campaigns until then." },
    not_found: { headline: "Not found on any register or search", means: "We couldn't confirm that this company exists. The name may be spelt differently, or it may be a sole trader or a trading name.", todo: "Check the spelling, or add the registered name or number under Details, then run Check & improve again." },
    person: { headline: "A person, not a company", means: "There is no company on this row, so only the phone number and email were checked.", todo: "Add the company name or website if you want it checked against the registers too." },
    unclear: { headline: "Couldn't confirm just now", means: "The sources we ask didn't answer, so this says nothing about the company itself.", todo: "Run Check & improve again in a few minutes. Nothing is charged for a source that didn't answer." },
  };
  const base = byVerdict[v?.verdict] || { headline: "", means: "", todo: "" };
  const also = [["Website", v?.website, { dead: "isn't working", parked: "looks parked or for sale" }], ["Email", v?.email, { invalid: "will bounce" }],
    ["Phone", v?.phone, { invalid: "isn't a usable number", unconfirmed: "isn't a normal phone line" }]]
    .map(([label, st, words]) => (st && words[st.state] ? `${label} ${words[st.state]}.` : "")).filter(Boolean);
  return { ...base, found, also };
}

const clamp = { display: "block", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" };

// The Check cell: a few short lines that always stay inside it, each cut with "…" when long, and the whole story in one white card on hover.
// `missing`: labels of what stops the company being Ready. `checking`: the step a check is on right now. `note`: "just checked" or "checked 3 Nov".
export function VerdictBadge({ verification, withWhy = false, note = "", missing = [], checking = "" }) {
  const v = verification?.verdict && VERDICTS[verification.verdict];
  const why = v ? explainCheck(verification) : null;
  const bad = verification?.verdict === "problem";
  const nothing = nothingNew(verification);
  const when = verification?.checked_at ? new Date(verification.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
  const badge = v ? (
    <span style={{ ...text, display: "inline-block", maxWidth: "100%", ...clamp, fontSize: bad ? 13 : 12, fontWeight: bad ? 700 : 600, padding: bad ? "3px 11px" : "2px 8px", borderRadius: 999, background: v.bg, color: v.color, border: bad ? `1px solid ${v.color}` : "none" }}>
      {v.label}
    </span>
  ) : <span style={{ ...clamp, color: C.slateLight }}>Not checked</span>;
  const fullMissing = missing.length ? `Missing: ${missing.join(", ")}` : ""; // every reason, wrapped: a cut-off list hides what to fix
  const card = [
    why ? <div key="h" style={{ fontWeight: 700, color: C.ink }}>{why.headline}</div> : <div key="h" style={{ fontWeight: 700, color: C.ink }}>Not checked yet</div>,
    why?.means ? <div key="m" style={{ marginTop: 3 }}>{why.means}</div> : null,
    why?.found?.length ? <ul key="f" style={{ margin: "8px 0 0", paddingLeft: 16, display: "grid", gap: 3 }}>{why.found.map((f) => <li key={f}>{f}</li>)}</ul> : null,
    why?.todo ? <div key="t" style={{ marginTop: 8, color: C.slate }}>{why.todo}</div> : null,
    missing.length ? <div key="x" style={{ marginTop: 8 }}><span style={{ color: C.warning, fontWeight: 600 }}>Missing before Ready: </span>{missing.join(", ")}</div> : null,
    nothing ? <div key="n" style={{ marginTop: 8 }}>Searched {nothing.sources.join(", ")} on {nothing.when}. Nothing new found, and nothing was charged.</div> : null,
    verification?.email?.found_by ? <div key="b" style={{ marginTop: 8 }}>Email found by {verification.email.found_by}.</div> : null,
    when ? <div key="w" style={{ marginTop: 8, paddingTop: 8, borderTop: `1px solid ${C.border}`, color: C.slate }}>Checked on {when}</div> : null,
  ];
  const trigger = (
    <span style={{ display: "flex", flexDirection: "column", gap: 2, alignItems: "flex-start", minWidth: 0, width: "100%" }}>
      {badge}
      {withWhy && why?.headline ? <span style={{ ...text, ...clamp, fontSize: 11.5, color: bad ? C.red : C.slate, fontWeight: bad ? 600 : 400, lineHeight: 1.3 }}>{why.headline}{note ? ` · ${note}` : ""}</span> : null}
      {nothing ? <span style={{ ...text, ...clamp, fontSize: 11.5, color: C.slate }}>Searched {nothing.sources.length} sources, nothing new found</span> : null}
      {fullMissing ? <span style={{ ...text, fontSize: 11.5, color: C.warning, lineHeight: 1.35, overflowWrap: "anywhere" }}>{fullMissing}</span> : null}
      {checking ? <span style={{ ...text, ...clamp, fontSize: 11.5, fontWeight: 600, color: C.cobalt }}>Checking: {checking}</span> : null}
    </span>
  );
  return (
    <Tooltip trigger={trigger} width={340} label={why ? [why.headline + ".", ...why.found, why.todo].filter(Boolean).join(" ") : "Not checked yet"} triggerStyle={{ minWidth: 0, minHeight: 0, width: "100%", display: "flex", justifyContent: "flex-start", borderRadius: 6 }}>
      {card}
    </Tooltip>
  );
}

// A company that has ended is never a small label: this sits at the top of its panel every time.
export function EndedBanner({ account }) {
  const v = account?.verification;
  if (v?.verdict !== "problem") return null;
  const why = explainCheck(v);
  return (
    <div role="alert" style={{ display: "flex", gap: 12, alignItems: "flex-start", background: C.redSoft, border: `2px solid ${C.red}`, borderRadius: 10, padding: "14px 16px" }}>
      <AlertTriangle size={26} color={C.red} style={{ flex: "none", marginTop: 1 }} />
      <div style={{ ...text, color: C.red }}>
        <div style={{ fontSize: 17, fontWeight: 700, lineHeight: 1.25 }}>{why.headline}</div>
        <div style={{ fontSize: 13.5, color: C.textInk, marginTop: 4, lineHeight: 1.5 }}>{why.means} {why.todo}</div>
      </div>
    </div>
  );
}

// Every contact detail with what the checks made of it, and the reason, so nothing is a bare tick or a bare dash.
export function detailChecks(a) {
  const v = a.verification || {};
  const has = (k) => Boolean(String(a[k] || "").trim());
  const checked = Boolean(v.checked_at);
  const how = ((a.found?.filled || []).find((f) => f.field === "contact_name") || {}).how;
  const todo = (why) => ({ tone: "todo", word: "Not checked yet", why });
  const rows = [];

  const web = v.website || {};
  const onDirectory = web.state === "directory" || /globaldatabase\.|endole\.|opencorporates\.|companycheck\.|dnb\.com|zoominfo\.|yell\.com|192\.com/i.test(a.website || a.domain || "");
  const site = onDirectory ? "" : a.website || a.domain || "";
  rows.push({ label: "Website", value: site, ...((!has("website") && !a.domain) || onDirectory
    ? { tone: "missing", word: "Missing", why: onDirectory ? "The address we had belongs to a business directory, not the company. Check & improve looks for the company's own site." : "We need it to read the company's own pages for a phone, email and contact, and to see that it still trades." }
    : web.state === "live" ? { tone: "good", word: "Working", why: web.note || "The site loads and shows the company name." }
    : web.state === "dead" ? { tone: "bad", word: "Not working", why: "The site didn't load. It may be closed down, or the address is wrong." }
    : web.state === "parked" ? { tone: "bad", word: "Parked or for sale", why: "The address is a placeholder page, so it isn't the company's own site." }
    : checked ? { tone: "todo", word: "Couldn't check", why: "The site didn't answer this time." }
    : todo("Check & improve opens the site to see that it loads and shows the company name.")) });
  if (v.listing && v.listing.url) {
    rows.push({ label: "Listing page", value: v.listing.url, tone: v.listing.confirmed ? "good" : "missing", word: `${v.listing.site} · ${v.listing.confirmed ? "confirmed" : "unconfirmed"}`,
      why: `No website of its own was found. This is the company's page on ${v.listing.site}, not a website. It is not put in the website field. ${v.listing.why || ""}` });
  }

  const em = v.email || {};
  rows.push({ label: "Email", value: a.email || "", ...(!has("email")
    ? { tone: "missing", word: "Missing", why: "Without an email we can't include this company in an email campaign." }
    : em.state === "verified" ? { tone: "good", word: "Confirmed", why: "The address was found and confirmed for this contact." }
    : em.state === "found" ? { tone: "good", word: "Verified address found", why: "A verified address for this contact was found, shown under fixes." }
    : em.state === "ok" ? { tone: "good", word: "Looks right", why: em.note || "The format and the mail server look right, so it should not bounce." }
    : em.state === "invalid" ? { tone: "bad", word: "Will bounce", why: em.note || "The address failed our test, so it would bounce." }
    : checked ? { tone: "todo", word: "Couldn't check", why: em.note || "The mail server didn't answer this time." }
    : todo("Check & improve tests the address before you send, so it doesn't bounce.")) });

  const ph = v.phone || {};
  rows.push({ label: "Phone", value: a.phone || "", ...(!has("phone")
    ? { tone: "missing", word: "Missing", why: "Needed for calls, and to match the company to its own website." }
    : ph.verified === true ? { tone: "good", word: "Confirmed", why: ph.note || "The phone network confirms the number is real and live." }
    : ph.state === "invalid" ? { tone: "bad", word: "Not usable", why: ph.note || "It isn't a valid number, or the phone network doesn't know it." }
    : ph.state === "unconfirmed" ? { tone: "warn", word: "Not a normal phone line", why: ph.note || "The phone network has it, but not as a mobile or landline." }
    : ph.state === "ok" ? { tone: "warn", word: "Format looks right", why: "The phone network hasn't confirmed it is live yet. Check & improve asks it." }
    : todo("Check & improve asks the phone network whether the number is real and live.")) });
  if (ph.match) rows[rows.length - 1].why += ph.match === "differs" ? ` ${ph.match_note || "The website shows a different number."}` : ` ${ph.match_note || `It matches the company's ${ph.match}.`}`;

  const people = (a.research?.people || []).length;
  rows.push({ label: "Contact", value: a.contact_name ? `${a.contact_name}${a.contact_title ? ` · ${a.contact_title}` : ""}` : "", ...(!has("contact_name")
    ? { tone: "missing", word: "Missing", why: "A message to a named person gets more replies than one to a shared inbox." }
    : how ? { tone: "good", word: "Named", why: "Found by us on the company's own pages, not from your file." }
    : { tone: "good", word: "Named", why: people ? "From your file. Our research found other people too, shown below." : "From your file. We haven't checked it against the company's pages." }) });
  return rows;
}

const TONES = { good: [C.green, C.successSoft], warn: [C.warningInk, C.warningBg], bad: [C.dangerInk, C.pillBadBg], todo: [C.neutralInk, C.neutralSoft], missing: [C.neutralInk, C.neutralSoft] };

export function DetailChecks({ account }) {
  const rows = detailChecks(account);
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink }}>Checks on each detail</div>
      <div style={{ display: "grid", gap: 10 }}>
        {rows.map((r) => (
          <div key={r.label} style={{ display: "grid", gridTemplateColumns: "76px minmax(0, 1fr)", gap: "2px 10px", borderLeft: `3px solid ${TONES[r.tone][0]}`, paddingLeft: 10 }}>
            <span style={{ ...text, fontSize: 13, color: C.slate }}>{r.label}</span>
            <span style={{ ...text, fontSize: 13, color: r.value ? C.textInk : C.slateLight, overflowWrap: "anywhere" }}>{r.value || "—"}</span>
            <span />
            <span style={{ ...text, fontSize: 12.5, lineHeight: 1.45, color: C.slate }}>
              <strong style={{ color: TONES[r.tone][0], background: TONES[r.tone][1], borderRadius: 4, padding: "1px 6px", marginRight: 6, fontSize: 11.5 }}>{r.word}</strong>{r.why}
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

// What a check found for one company: the verdict, why, and how each contact detail looked.
export function CheckDetails({ account }) {
  const v = account?.verification;
  if (!v) return null;
  const why = explainCheck(v);
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, marginRight: "auto" }}>Company check</div>
        <VerdictBadge verification={v} />
      </div>
      <div style={{ ...text, fontSize: 14, fontWeight: 600, color: C.ink }}>{why.headline}</div>
      <div style={{ display: "grid", gridTemplateColumns: "92px minmax(0, 1fr)", gap: "8px 12px", ...text, fontSize: 13, color: C.textInk, lineHeight: 1.5, borderLeft: `3px solid ${(VERDICTS[v.verdict] || {}).color || C.border}`, paddingLeft: 12 }}>
        <span style={{ color: C.slate }}>What we found</span>
        <span>{why.found.map((f, i) => <span key={i} style={{ display: "block" }}>{f}</span>)}</span>
        {why.means ? <><span style={{ color: C.slate }}>What it means</span><span>{why.means}</span></> : null}
        {why.also.length ? <><span style={{ color: C.slate }}>Also noticed</span><span>{why.also.join(" ")}</span></> : null}
        {why.todo ? <><span style={{ color: C.slate }}>What to do</span><span>{why.todo}</span></> : null}
      </div>
      <div style={{ ...muted, fontSize: 12 }}>
        Checked {new Date(v.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}
        {v.stages?.length ? ` using ${v.stages.map((s) => STAGE_LABEL[s] || s).join(", ").toLowerCase()}` : ""}.
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- companies in the running check
// They can be edited while it runs, but not deleted or taken out of a list (the server refuses too), so one shared set tells every screen.
let lockedNow = new Set();
const lockWatchers = new Set();
function setLocked(ids) {
  lockedNow = new Set(ids || []);
  lockWatchers.forEach((f) => f());
}
export function useLocked() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    lockWatchers.add(f);
    return () => { lockWatchers.delete(f); };
  }, []);
  return lockedNow;
}
// What the running check is doing with one company: "now" while it is being worked on (with the step it is at), "waiting" while it is
// in the run but not reached yet, "" once it is done or when it is not in the run. `working` is a single lookup started from the row itself.
export function rowRunState(id, job, locked, working = false) {
  if (working) return { state: "now", step: "" };
  if (!job || job.status !== "running" || !locked?.has?.(id)) return null;
  const at = (job.now || []).find((n) => n.id === id);
  if (at) return { state: "now", step: String(at.step || "") };
  if ((job.results || []).some((r) => r.id === id) || (job.recent || []).some((r) => r.id === id)) return null;
  return { state: job.pause ? "paused" : "waiting", step: "" };
}

const RUN_WORDS = {
  now: ["Enriching now", "Work in progress. This company is being checked and enriched right now. Its details fill in on this row as soon as it finishes; you can keep working."],
  waiting: ["Waiting to enrich", "Work in progress. This company is in the running check and has not been reached yet. It is enriched in turn; you can keep working."],
  paused: ["Enrich paused", "The check this company is in is paused. Nothing more is spent until it is resumed."],
};

// The mark on a grid row while its company is being enriched, also when the run was sent to the background.
export function EnrichingMark({ run }) {
  if (!run) return null;
  const [label, tip] = RUN_WORDS[run.state] || RUN_WORDS.waiting;
  const live = run.state === "now";
  const chip = (
    <span role="status" style={{ ...text, display: "inline-flex", alignItems: "center", gap: 5, fontSize: 11.5, fontWeight: 600, whiteSpace: "nowrap", borderRadius: 999, padding: "2px 8px",
      color: live ? "var(--ui-accent-ink)" : C.slate, background: live ? "var(--ui-accent-soft)" : C.paperSoft }}>
      {live ? <Spinner size={11} /> : <span aria-hidden="true" style={{ width: 6, height: 6, borderRadius: 3, background: "currentColor", opacity: 0.6 }} />}
      {label}
    </span>
  );
  return <Tooltip trigger={chip} width={300} label={`${tip}${run.step ? ` Step: ${run.step}.` : ""}`}><div>{tip}</div>{run.step ? <div style={{ marginTop: 6, color: C.slate }}>Step: {run.step}</div> : null}</Tooltip>;
}

export const LOCK_TIP = "A check is running on this company. You can edit it, but not delete it until the check has finished.";

// ---------------------------------------------------------------- following a run
export function useCompanyCheck({ onToast, reload }) {
  const [job, setJob] = useState(null);
  const beat = useRef(0);
  const latest = useRef({ onToast, reload });
  latest.current = { onToast, reload };
  const jobId = job?.job_id;
  const running = job?.status === "running";
  const queued = useRef(null); // a check asked for while one is running

  useEffect(() => {
    let alive = true;
    api.latestCompanyCheck().then((r) => { if (alive && r?.job?.status === "running") { setJob(r.job); setLocked(r.locked_ids); } }).catch(() => {});
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!jobId || !running) return undefined;
    const timer = setInterval(async () => {
      try {
        const r = await api.getCompanyCheck(jobId);
        setJob(r.job);
        beat.current += 1;
        const { onToast: toast, reload: refresh } = latest.current;
        if (r.job.status !== "running") {
          setLocked([]);
          refresh();
          announceCreditsChanged();
          toast(r.job.status === "done" ? "Check finished." : r.job.status === "cancelled" ? "Check cancelled. Finished companies keep their results."
            : r.job.status === "stalled" ? "The check stopped. Finished companies keep their results." : (r.job.error || "The check stopped early."));
        } else if (beat.current % 4 === 0) {
          refresh(); // show results as they come in
        }
      } catch (_) { /* a missed poll is fine; the next one catches up */ }
    }, 2500);
    return () => clearInterval(timer);
  }, [jobId, running]);

  useEffect(() => {
    if (queued.current && job && job.status !== "running") {
      const body = queued.current;
      queued.current = null;
      api.startCompanyCheck(body).then((r) => { setJob(r.job); announceCreditsChanged(); }).catch((e) => latest.current.onToast(e.message || "Couldn't start the queued check."));
    }
  }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const begin = async (body) => {
    const r = await api.startCompanyCheck(body);
    setJob(r.job);
    api.latestCompanyCheck().then((l) => setLocked(l.locked_ids)).catch(() => {});
    announceCreditsChanged(); // the credits it holds show straight away
    return r.job;
  };

  return {
    job,
    start: async (body) => {
      if (running) { queued.current = body; latest.current.onToast("Queued. It starts when the current check finishes."); return null; } // a check asked for while one runs waits its turn
      return begin(body);
    },
    cancel: async () => {
      if (!jobId) return;
      try {
        const c = (await api.cancelCompanyCheck(jobId)).job;
        setJob(c);
        if (c.status !== "running") { setLocked([]); latest.current.onToast("Check cancelled. Finished companies keep their results."); latest.current.reload?.(); announceCreditsChanged(); }
        else latest.current.onToast("Cancelling. Companies already checked keep their results.");
      } catch (e) { latest.current.onToast(e.message || "Couldn't cancel."); }
    },
    pause: async () => {
      if (!jobId) return;
      try { setJob((await api.pauseCompanyCheck(jobId)).job); latest.current.onToast("Paused. Nothing more is spent until you resume."); } catch (e) { latest.current.onToast(e.message || "Couldn't pause."); }
    },
    resume: async () => {
      if (!jobId) return;
      try { setJob((await api.resumeCompanyCheck(jobId)).job); latest.current.onToast("Resumed."); } catch (e) { latest.current.onToast(e.message || "Couldn't resume."); }
    },
    dismiss: () => setJob(null),
  };
}

// What the run is doing right now, in plain words, from how much of each step has been done so far.
const USED_WORDS = [["registry", "asked the Outreach register"], ["deep", "searched the web for"], ["phone", "checked the phone network for"],
  ["web", "researched"], ["email", "found emails for"]];
function liveLine(job) {
  const bits = USED_WORDS.filter(([k]) => job.used?.[k]).map(([k, w]) => `${w} ${job.used[k].toLocaleString()} ${job.used[k] === 1 ? "company" : "companies"}`);
  const started = job.started_at ? new Date(job.started_at + (job.started_at.endsWith("Z") ? "" : "Z")).getTime() : 0;
  let eta = "";
  if (job.status === "running" && !job.pause && started && job.done >= 3) {
    const left = Math.max(0, Math.round(((Date.now() - started) / job.done) * (job.total - job.done) / 1000));
    eta = left < 60 ? "less than a minute left" : `about ${Math.round(left / 60)} min left`;
  }
  return [bits.length ? `So far we've ${bits.join(", ")}.` : "Starting up: matching each company against our records.", eta ? `${eta[0].toUpperCase()}${eta.slice(1)}.` : ""].filter(Boolean).join(" ");
}

// How many places this run asks, and which of them are being asked right now (one company can be on several at once).
export const sourcesInUse = (job) => {
  const live = new Set();
  (job.now || []).forEach((n) => String(n.source || "").split(",").filter(Boolean).forEach((k) => live.add(k)));
  return live;
};

// A logo for each place a check asks. A plain tinted icon where the place has no logo of its own.
const plain = (Icon) => function PlainLogo({ size = 24 }) {
  return <span aria-hidden="true" style={{ width: size, height: size, borderRadius: 7, background: C.paperSoft, color: C.slate, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}><Icon size={Math.round(size * 0.6)} /></span>;
};
const SOURCE_LOGOS = { records: plain(Database), register: CompaniesHouseLogo, web: ({ size }) => <GoogleG size={size} title="Google" />, research: WebCrawlerLogo, website: plain(Globe),
  email: plain(Mail), phone: plain(Phone), finder: plain(Search), social: plain(Share2), screening: plain(ShieldCheck) };

// How many places this run asks, each with its logo and name, and the ones being asked right now lit up with a spinner (one company can be on
// several at once). Apollo shows by name and logo on the finder when it is one of the finders that can answer.
// The server counts how many companies each step has been asked about (job.used); this maps those steps onto the sources shown.
const USED_TO_SOURCE = { registry: ["register"], deep: ["web"], web: ["research"], phone: ["phone"], email: ["email", "finder"], tps: ["screening"] };

// Where each source is: waiting, being asked now, or finished. A quick source can start and end between two polls (the screen asks every
// 2.5 seconds), so a source that was seen working, or that the server has counted, or that the run has moved past, shows as done and never
// as "waiting". Our records and the website read are the first steps, so they are done as soon as one company has been through.
export function sourceStates(job, seen) {
  const live = sourcesInUse(job);
  const counts = {};
  Object.entries(USED_TO_SOURCE).forEach(([step, keys]) => keys.forEach((k) => { if (job.used?.[step]) counts[k] = Math.max(counts[k] || 0, job.used[step]); }));
  const ended = job.status && job.status !== "running";
  const out = {};
  for (const s of job.sources || []) {
    if (live.has(s.key)) seen.add(s.key);
    if (live.has(s.key)) out[s.key] = { state: "on" };
    else if (seen.has(s.key) || counts[s.key] || ((s.key === "records" || s.key === "website") && job.done > 0)) out[s.key] = { state: "done", n: counts[s.key] || 0 };
    else out[s.key] = { state: ended ? "skipped" : "waiting" };
  }
  return out;
}

function SourceStrip({ job }) {
  const sources = job.sources || [];
  const seen = useRef(new Set()); // sources seen working in an earlier poll of this run
  const idRef = useRef(job.job_id);
  if (idRef.current !== job.job_id) { idRef.current = job.job_id; seen.current = new Set(); }
  if (!sources.length || job.pause) return null;
  const states = sourceStates(job, seen.current);
  const ended = job.status !== "running";
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, borderTop: `1px solid ${C.borderLight}`, paddingTop: 10 }}>
      <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em" }}>
        {ended ? "Checked against" : "Checking against"} {sources.length} {sources.length === 1 ? "source" : "sources"}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: 8 }} aria-live="polite">
        {sources.map((s) => {
          const st = states[s.key] || { state: "waiting" };
          const on = st.state === "on";
          const done = st.state === "done";
          const Logo = SOURCE_LOGOS[s.key] || plain(Search);
          const apollo = (s.providers || []).includes("apollo");
          return (
            <div key={s.key} data-on={on || undefined} data-state={st.state}
              style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0, padding: "8px 10px", borderRadius: 10, border: `1px solid ${on ? C.cobalt : done ? "#B7E0C4" : C.border}`,
                background: on ? "var(--ui-accent-soft, #EEF2FE)" : done ? "#F1FAF4" : "transparent", opacity: st.state === "waiting" || st.state === "skipped" ? 0.8 : 1, transition: "background .15s, border-color .15s" }}>
              <Logo size={28} />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.label}</div>
                <div style={{ ...text, fontSize: 11.5, color: on ? C.cobalt : done ? "#1B6B3A" : C.slate, display: "flex", alignItems: "center", gap: 5, minWidth: 0 }}>
                  {on ? <><Spinner size={11} /> Searching now</>
                    : done ? <><Check size={12} aria-hidden="true" /> {st.n ? `Done · ${st.n.toLocaleString()} ${st.n === 1 ? "company" : "companies"}` : "Done"}</>
                    : st.state === "skipped" ? "Not needed" : "Waiting its turn"}
                </div>
                {apollo ? <div style={{ ...text, fontSize: 11.5, color: C.slate, display: "flex", alignItems: "center", gap: 5, marginTop: 2 }}><ApolloLogo size={14} /> Includes Apollo</div> : null}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// What the check is doing right now: each company being worked on and the step it is at, then the last few finished. So a slow step
// never looks like the screen is stuck.
function LiveFeed({ job }) {
  const now = job.now || [];
  const recent = job.recent || [];
  const row = { display: "flex", alignItems: "center", gap: 10, padding: "6px 0", minWidth: 0 };
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 14, borderTop: `1px solid ${C.borderLight}`, paddingTop: 10 }}>
      <div>
        <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em" }}>Working on now</div>
        {job.pause ? <div style={{ ...muted, padding: "6px 0" }}>Paused. Nothing is being checked.</div> : null}
        {!job.pause && !now.length ? <div style={{ ...row, ...muted }}><Spinner size={14} /> Getting the next company ready…</div> : null}
        {!job.pause ? now.map((n) => (
          <div key={n.id} style={row}>
            <Spinner size={14} />
            <div style={{ minWidth: 0 }}>
              <div style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {n.contact && n.contact !== n.name ? `${n.contact} · ${n.name}` : n.name}
              </div>
              <div style={{ ...muted, fontSize: 12.5 }}>{n.step}…</div>
            </div>
          </div>
        )) : null}
      </div>
      <div>
        <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em" }}>Just finished</div>
        {!recent.length ? <div style={{ ...muted, padding: "6px 0" }}>Results appear here as each company is done.</div> : null}
        {recent.map((r, i) => {
          const v = VERDICTS[r.verdict] || VERDICTS.unclear;
          return (
            <div key={`${r.name}-${i}`} style={row} title={r.note}>
              <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 4, background: v.color, flex: "none" }} />
              <div style={{ minWidth: 0 }}>
                <div style={{ ...text, fontSize: 13, color: C.ink, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  <strong>{r.contact && r.contact !== r.name ? `${r.contact} · ${r.name}` : r.name}</strong> <span style={{ color: v.color, fontWeight: 600 }}>{v.label}</span>
                </div>
                {r.note ? <div style={{ ...muted, fontSize: 12, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.note}</div> : null}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

const FIELD_NAME = { phone: "Phone", email: "Email", website: "Website" };
// A find keeps the word for who gave it on the record ("Google Places", "Apollo"; the Google no-export rule reads it), not a source id.
// This turns those stored words into the source's id, so its logo is picked by id like everywhere else in the window.
const STORED_SOURCE_IDS = { Apollo: "apollo", "Google Places": "key_google_places" };
const sourceBits = (name) => ({ id: STORED_SOURCE_IDS[name] || name, name, logo: name === "Web research" ? "web" : "email" });

// After a run: what was found, with the logo and name of the source that gave each value, so the person can judge whether it is right.
// Which data sources gave something in this run, and how much. The details themselves are in the companies list below, so none are repeated here.
export function sourceTally(found) {
  const by = new Map();
  for (const c of found || []) {
    for (const f of c.findings || []) {
      const row = by.get(f.source) || { source: f.source, details: 0, companies: new Set() };
      row.details += 1;
      row.companies.add(c.id);
      by.set(f.source, row);
    }
  }
  return [...by.values()].map((r) => ({ source: r.source, details: r.details, companies: r.companies.size })).sort((a, b) => b.details - a.details);
}

export function FoundPanel({ job, onMore }) {
  const found = job.found || [];
  if (job.status === "running" || !found.length) return null;
  const tally = sourceTally(found);
  const n = (v, one, many) => `${v.toLocaleString()} ${v === 1 ? one : many}`;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, borderTop: `1px solid ${C.borderLight}`, paddingTop: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em", marginRight: "auto" }}>
          Where the details came from
        </div>
        {onMore ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => onMore(job)}>Add more data sources and check again</button> : null}
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {tally.map((t) => (
          <span key={t.source} title={`${t.source} gave ${n(t.details, "detail", "details")} for ${n(t.companies, "company", "companies")}. They are in the list below.`}
            style={{ ...text, display: "inline-flex", alignItems: "center", gap: 6, border: `1px solid ${C.border}`, borderRadius: 999, padding: "4px 10px", fontSize: 12.5, color: C.ink, background: "#fff" }}>
            <SourceLogo s={sourceBits(t.source)} size={14} />
            <b style={{ fontWeight: 600 }}>{t.source}</b>
            <span style={{ color: C.slate }}>{n(t.details, "detail", "details")} · {n(t.companies, "company", "companies")}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

export function CheckProgress({ check, pendingCount, onRecheck, onFilter, onNothing, onMore }) {
  const { job } = check;
  if (!job) return null;
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  const running = job.status === "running";
  const counts = VERDICT_ORDER.filter((k) => job.counts?.[k]);
  return (
    <div className="ui-card" style={{ padding: "14px 16px", display: "flex", flexDirection: "column", gap: 10, position: "relative", overflow: "hidden" }}>
      {running && !job.pause ? <TopBar /> : null}
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        {running && !job.pause ? <span className="ld-orb" aria-hidden="true" style={{ width: 34, height: 34 }}><Spinner size={22} /></span> : <ShieldCheck size={18} color={C.cobalt} />}
        <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, marginRight: "auto" }}>
          {running ? `${job.pause ? "Paused at" : "Checking"} ${job.done.toLocaleString()} of ${job.total.toLocaleString()}` : job.status === "done" ? `Checked ${job.done.toLocaleString()} companies${job.nothing_new ? `, ${job.nothing_new.toLocaleString()} searched with nothing new found` : ""}`
            : job.status === "cancelled" ? `Cancelled after ${job.done.toLocaleString()} of ${job.total.toLocaleString()}` : `Stopped after ${job.done.toLocaleString()} of ${job.total.toLocaleString()}`}
        </div>
        {running && onMore ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Pick sources this check isn't using. They run on the same companies right after it" onClick={() => onMore(job)}>Try other sources</button> : null}
        {running ? (
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title={job.pause ? "Carry on from where it stopped" : "Hold the check. Nothing more is spent until you resume"} onClick={job.pause ? check.resume : check.pause}>{job.pause ? "Resume" : "Pause"}</button>
        ) : null}
        {running ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Stop now. Companies already checked keep their results, and unused credits are given back" onClick={check.cancel}>Cancel</button> : null}
        {!running && pendingCount > 0 ? <button title="Check the companies that are still waiting, again" type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={onRecheck}><RefreshCw size={13} /> Re-check {pendingCount} pending</button> : null}
        {!running ? <button type="button" className="ui-icon-btn" aria-label="Dismiss" onClick={check.dismiss}><X size={16} /></button> : null}
      </div>
      {running ? <div style={{ ...muted, fontSize: 12.5 }}>{job.pause ? "Paused. Nothing more is spent until you resume." : liveLine(job)}</div> : null}
      {running ? (
        <div role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} style={{ height: 6, borderRadius: 3, background: "var(--ui-accent-soft, #EEF2FE)", overflow: "hidden" }}>
          <div style={{ width: `${Math.max(pct, 3)}%`, height: "100%", borderRadius: 3, background: "linear-gradient(90deg, var(--ui-accent, #3457D5), #8FA6FF)", transition: "width .4s" }} />
        </div>
      ) : null}
      <SourceStrip job={job} />
      <FoundPanel job={job} onMore={onMore} />
      {running ? <LiveFeed job={job} /> : null}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        {counts.map((k) => (
          <button key={k} type="button" onClick={() => onFilter(k)} title={`Show ${VERDICTS[k].label.toLowerCase()} companies`}
            style={{ ...text, border: "none", cursor: "pointer", fontSize: 12.5, fontWeight: 600, padding: "3px 10px", borderRadius: 999, background: VERDICTS[k].bg, color: VERDICTS[k].color }}>
            {VERDICTS[k].label} {job.counts[k]}
          </button>
        ))}
        {job.nothing_new && onNothing ? (
          <button type="button" onClick={onNothing} title="Show the companies we searched the web for and found nothing new. Nothing was charged for them"
            style={{ ...text, border: "none", cursor: "pointer", fontSize: 12.5, fontWeight: 600, padding: "3px 10px", borderRadius: 999, background: C.paperSoft, color: C.slate }}>
            Nothing new {job.nothing_new.toLocaleString()}
          </button>
        ) : null}
        {!running && job.charged ? <span style={{ ...muted, fontSize: 12.5, marginLeft: "auto" }}>{job.charged.total ? `${job.charged.total} credits used` : "No credits used"}</span> : null}
      </div>
      {job.status === "stalled" ? <div style={{ ...muted, color: C.red }}>The check stopped (the server restarted). Companies already checked keep their results; credits held for the rest are given back.</div> : null}
      {job.error ? <div role="alert" style={{ ...muted, color: C.red }}>{job.error}</div> : null}
    </div>
  );
}

// ---------------------------------------------------------------- the run, in its own window
// After Start the same window shows the run: a ring and a bar, what has been found so far, each data source ticking off, and each find
// as it arrives with the source that gave it. "Run in background" folds it into a small pill at the foot of the screen; the pill opens
// it again. The server adds each company's finds to job.found as it finishes, so the counts move while the run goes.

const FIND_WORDS = { email: ["Emails", "email"], phone: ["Phones", "phone"], website: ["Websites", "website"] };
const NEW_WORDS = { email: "email", phone: "phone", website: "website", contact_name: "contact", linkedin_url: "LinkedIn" };
const CHECK_WORDS = { email: "Email", phone: "Phone", website: "Website" };
const GOOD = ["ok", "verified", "live", "found"];

// One line per company once it is done: its name, a tick or a warning for each detail that was checked, how many details are new,
// and the verdict. Opening the line shows what is new (with who gave it) and what each check said.
function RunResults({ results, limit = 8 }) {
  return (
    <div>
      {results.slice(0, limit).map((r) => {
        const v = VERDICTS[r.verdict] || VERDICTS.unclear;
        const checks = Object.entries(r.checks || {});
        const news = r.new || [];
        return (
          <details key={r.id} className="cr-co">
            <summary>
              <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: 4, background: v.color, flex: "none" }} />
              <b style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink, flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.contact && r.contact !== r.name ? `${r.contact} · ${r.name}` : r.name}</b>
              {news.length ? <span style={{ ...text, fontSize: 12, fontWeight: 600, color: C.green, flex: "none" }}>+{news.length} new</span> : null}
              {checks.map(([k, c]) => (
                <span key={k} title={`${CHECK_WORDS[k]}: ${c.note}`} style={{ ...text, fontSize: 12, color: C.slate, display: "inline-flex", alignItems: "center", gap: 3, flex: "none" }}>
                  {GOOD.includes(c.state) ? <Check size={12} color={C.green} aria-hidden="true" /> : <AlertTriangle size={12} color={C.amber} aria-hidden="true" />}{CHECK_WORDS[k]}
                </span>
              ))}
              <span style={{ fontSize: 12, fontWeight: 600, color: v.color, background: v.bg, borderRadius: 999, padding: "1px 8px", flex: "none" }}>{v.label}</span>
              <ChevronDown size={14} className="cr-src-more" aria-hidden="true" />
            </summary>
            <div style={{ display: "grid", gap: 3, padding: "0 0 8px 16px", fontSize: 12.5, color: C.slate }}>
              {news.map((f) => (
                <div key={f.field} style={{ color: C.green }}><b style={{ fontWeight: 600 }}>New {NEW_WORDS[f.field] || f.field}:</b> {f.value || "Open the company to see it"}{f.source ? ` · ${f.source}` : ""}</div>
              ))}
              {checks.map(([k, c]) => (
                <div key={k} style={{ display: "flex", gap: 4, alignItems: "flex-start" }}>
                  {GOOD.includes(c.state) ? <Check size={12} color={C.green} aria-hidden="true" style={{ marginTop: 3, flex: "none" }} /> : <AlertTriangle size={12} color={C.amber} aria-hidden="true" style={{ marginTop: 3, flex: "none" }} />}
                  <span>{CHECK_WORDS[k]}: {c.note}</span>
                </div>
              ))}
              {!news.length && !checks.length && r.note ? <div>{r.note}</div> : null}
            </div>
          </details>
        );
      })}
      {results.length > limit ? <div style={{ ...muted, fontSize: 12.5, paddingTop: 6 }}>And {(results.length - limit).toLocaleString()} more. See them all with "{seeCompanies(results.length).label}".</div> : null}
    </div>
  );
}

// What the run has found so far: a count per kind, and the finds (each with its company and the source that gave it). The server's
// per-company results (job.results: each detail that was blank and is filled now) are the full picture; job.found, the finders'
// own answers, is what older runs have.
export function runFinds(job) {
  const counts = { email: 0, phone: 0, website: 0 };
  const feed = [];
  if (job?.results) {
    for (const c of [...job.results].reverse()) {
      for (const f of c.new || []) {
        if (counts[f.field] !== undefined) counts[f.field] += 1;
        feed.push({ key: `${c.id}:${f.field}:${f.value}`, company: c.name, field: f.field, value: f.value, source: f.source || "Our records" });
      }
    }
    return { counts, feed };
  }
  for (const c of job?.found || []) {
    for (const f of c.findings || []) {
      if (counts[f.field] !== undefined) counts[f.field] += 1;
      feed.push({ key: `${c.id}:${f.field}:${f.value}`, company: c.name, field: f.field, value: f.value, source: f.source });
    }
  }
  return { counts, feed };
}

// "about 2 min left", once a few companies have been through (before that any guess is noise).
export function runEta(job, now = Date.now()) {
  if (!job || job.status !== "running" || job.pause || !job.started_at || job.done < 1) return "";
  const started = new Date(job.started_at + (String(job.started_at).endsWith("Z") ? "" : "Z")).getTime();
  const left = Math.max(0, Math.round(((now - started) / job.done) * (job.total - job.done) / 1000));
  return left < 45 ? "less than a minute left" : left < 90 ? "about a minute left" : `about ${Math.round(left / 60)} min left`;
}

function Ring({ pct, done }) {
  const r = 20, c = 2 * Math.PI * r;
  return (
    <span className="cr-ring" aria-hidden="true">
      <svg width="52" height="52" viewBox="0 0 52 52">
        <circle cx="26" cy="26" r={r} fill="none" stroke={C.cobaltSoft} strokeWidth="5" />
        <circle cx="26" cy="26" r={r} fill="none" stroke={done ? C.green : C.cobalt} strokeWidth="5" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} transform="rotate(-90 26 26)" style={{ transition: "stroke-dashoffset .5s ease" }} />
      </svg>
      <span className="cr-ring-num">{done ? <Check size={18} /> : `${pct}%`}</span>
    </span>
  );
}

const PILL_KEY = "aivhub_check_pill_at";
const RUN_CSS = `
.cr-ring{position:relative;width:52px;height:52px;flex:none;display:inline-flex}
.cr-ring-num{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font:600 12.5px ${FONT_BODY};color:${C.ink}}
.cr-tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.cr-tile{background:${C.paperSoft};border-radius:10px;padding:10px 12px}
.cr-tile b{display:block;font:700 22px ${FONT_BODY};color:${C.ink};font-variant-numeric:tabular-nums}
.cr-tile b.cr-bump{animation:cr-bump .5s ease}
.cr-step{display:flex;align-items:center;gap:10px;padding:7px 0;min-width:0}
.cr-src,.cr-co{border-bottom:1px solid ${C.borderLight}}
.cr-src>summary,.cr-co>summary{list-style:none;display:flex;align-items:center;gap:10px;padding:8px 0;cursor:pointer;min-width:0}
.cr-src>summary::-webkit-details-marker,.cr-co>summary::-webkit-details-marker{display:none}
.cr-src-more{color:${C.slate};flex:none;transition:transform .15s}
details[open]>summary .cr-src-more{transform:rotate(180deg)}
.cr-src[data-tone=skip]>summary{opacity:.8}
.cr-step[data-state=waiting],.cr-step[data-state=skipped]{opacity:.55}
.cr-feed-row{display:flex;gap:8px;align-items:baseline;padding:5px 0;font:13px ${FONT_BODY};color:${C.textInk};min-width:0;animation:cr-in .45s ease}
.cr-pill{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:900;display:flex;align-items:center;gap:10px;padding:8px 10px 8px 14px;
  background:${C.surface};border:1px solid ${C.border};border-radius:999px;box-shadow:0 10px 30px rgba(15,18,28,.16);font:13px ${FONT_BODY};color:${C.ink};cursor:pointer;animation:cr-in .3s ease}
.cr-pill{cursor:grab;touch-action:none;user-select:none;width:max-content;max-width:calc(100vw - 16px);white-space:nowrap}
.cr-pill:active{cursor:grabbing}
.cr-pill:hover{border-color:${C.cobalt}}
.cr-pill-bar{width:90px;height:5px;border-radius:3px;background:${C.cobaltSoft};overflow:hidden}
.cr-pill-bar>i{display:block;height:100%;background:${C.cobalt};transition:width .4s}
@keyframes cr-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.cr-pill{animation-name:cr-pill-in}
@keyframes cr-pill-in{from{opacity:0;transform:translate(-50%,8px)}to{opacity:1;transform:translate(-50%,0)}}
@keyframes cr-bump{0%{transform:scale(1)}40%{transform:scale(1.18);color:${C.green}}100%{transform:scale(1)}}
@media (prefers-reduced-motion: reduce){.cr-feed-row,.cr-pill,.cr-tile b.cr-bump{animation:none}}
`;

function Tile({ label, n }) {
  const last = useRef(n);
  const [bump, setBump] = useState(false);
  useEffect(() => {
    if (n > last.current) { setBump(true); const t = setTimeout(() => setBump(false), 520); last.current = n; return () => clearTimeout(t); }
    last.current = n;
    return undefined;
  }, [n]);
  return <div className="cr-tile"><span style={{ ...muted, fontSize: 12 }}>{label} found</span><b className={bump ? "cr-bump" : undefined}>{n.toLocaleString()}</b></div>;
}

function RunSteps({ job }) {
  const seen = useRef(new Set());
  const idRef = useRef(job.job_id);
  if (idRef.current !== job.job_id) { idRef.current = job.job_id; seen.current = new Set(); }
  const states = sourceStates(job, seen.current);
  const at = {}; // which company each source is busy with right now
  (job.now || []).forEach((n) => String(n.source || "").split(",").filter(Boolean).forEach((k) => { at[k] = n.contact && n.contact !== n.name ? `${n.contact} · ${n.name}` : n.name; }));
  return (
    <div aria-live="polite">
      {(job.sources || []).map((s) => {
        const st = states[s.key] || { state: "waiting" };
        const Logo = SOURCE_LOGOS[s.key] || plain(Search);
        return (
          <div key={s.key} className="cr-step" data-state={st.state}>
            <Logo size={24} />
            <span style={{ ...text, fontSize: 13.5, fontWeight: st.state === "on" ? 600 : 500, color: st.state === "on" ? C.cobalt : C.ink, flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {s.label}{(s.providers || []).includes("apollo") ? <span style={{ ...muted, fontSize: 12 }}> · with Apollo</span> : null}
            </span>
            <span style={{ ...muted, fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 6, maxWidth: "55%", overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis" }}>
              {st.state === "on" ? <><Spinner size={12} /> {at[s.key] ? `Checking ${at[s.key]}` : "Searching now"}</>
                : st.state === "done" ? <><Check size={14} color="#15803D" /> {st.n ? `Done · ${st.n.toLocaleString()} ${st.n === 1 ? "company" : "companies"}` : "Done"}</>
                : st.state === "skipped" ? "Not needed" : "Waiting"}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function RunFeed({ feed, running, now }) {
  if (!feed.length) {
    const first = (now || [])[0];
    return <div style={{ ...muted, fontSize: 12.5, padding: "4px 0" }}>{running ? (first ? `${first.step || "Working"} for ${first.name}…` : "Getting the first company ready…") : "Nothing new was found for these companies. Nothing was charged for them."}</div>;
  }
  return (
    <div>
      {feed.slice(-5).reverse().map((f) => (
        <div key={f.key} className="cr-feed-row">
          <span style={{ color: "#15803D", fontWeight: 600, flex: "none" }}>+ {(FIND_WORDS[f.field] || [f.field, f.field])[1]}</span>
          <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}><b style={{ fontWeight: 600 }}>{f.value || "Open the company to see it"}</b> <span style={{ color: C.slate }}>· {f.company}</span></span>
          <span style={{ ...muted, fontSize: 12, flex: "none", display: "inline-flex", alignItems: "center", gap: 4 }}><SourceLogo s={sourceBits(f.source)} size={13} /> {f.source}</span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- what each ticked source did, after a run
// The server keeps, per step, how many companies each source was asked about, how many it found something for (and by whom),
// and why it was skipped for the rest (job.trail). job.picked names the sources that were ticked. Together they answer "did it
// really go through every source I picked, and what did each one give?", one short line per source, with the detail a click away.
const TRAIL_STEPS = [
  // [trail step, the box's step its ticked sources come from, title, what it is asked about, the one source the step is (by id)]
  // A step that is one source takes that source's name from the run's ticked list (the Data sources screen's name), so the title
  // and the source are never said twice. The title here is only for a run with no ticked list.
  ["records", "records", "Our records", "company"],
  ["register", "register", "Company register", "company"],
  ["web", "web", "Web search", "company"],
  ["phone", "phone", "Phone number check", "number", "telnyx_lookup"],
  ["screening", "screening", "TPS & CTPS screening", "number", "provero_tps"],
  ["finder", "email", "Email finders", "company"],
  ["research", "research", "Web research", "company"],
  ["social", "", "Social pages", "company"],
];
const TRAIL_WHY = {
  records_recent: "our copy of the register entry is recent, so the register wasn't asked again",
  already_known: "the register already confirms the company exists. This step only checks that a company is real; it doesn't look for a phone, email or website",
  register_pending: "the register's answer was still on its way",
  no_phone: "there's no phone number to check, so nothing was checked or charged",
  bad_phone: "the number on file isn't a usable phone number",
  no_contact: "no contact name, and no current director on the company register to look up instead",
  email_on_file: "the email on file already matches the contact",
  researched_before: "searched before",
  person: "a person, not a company",
  checked_recently: "screened recently, so not asked or charged again",
  couldnt_check: "the service couldn't answer just then",
  not_set_up: "the screening service isn't set up yet",
  search_off: "web search is switched off in your company's rules, so only their own websites were read",
  no_record: "not matched to a register record yet",
};
// The same reasons in two or three words, for the status on the right.
const TRAIL_SHORT = {
  records_recent: "up to date", already_known: "company confirmed", register_pending: "waiting on the register", no_phone: "no number to check", bad_phone: "no usable numbers",
  no_contact: "no contact or director", email_on_file: "email on file", researched_before: "searched before", person: "people only",
  checked_recently: "checked recently", couldnt_check: "couldn't check", not_set_up: "not set up", search_off: "off in company rules", no_record: "no register match",
};
const howMany = (v, unit) => `${v.toLocaleString()} ${v === 1 ? unit : unit === "company" ? "companies" : `${unit}s`}`;

// Sources a run can skip for a company, by trail step: when it is skipped (for the hover text), the reason the trail records, and the
// source a run with nothing ticked would use. The person can force these to be asked anyway (plan 17, A2).
export const FORCEABLE = {
  register: { when: "our records are strong and recent", why: "records_recent", id: "companies_house" },
  web: { when: "the register already confirms the company exists", why: "already_known", id: "key_google_places" },
  finder: { when: "the email on file already matches the contact", why: "email_on_file", id: "" },
  research: { when: "the company was searched before", why: "researched_before", id: "key_tavily" },
  screening: { when: "the number was screened in the last 14 days", why: "checked_recently", id: "provero_tps" },
};

// The ids to tick and force for "Run again with this source" on a trail step that was skipped for a forceable reason, else null.
function rerunIds(key, from, t, picked) {
  const f = FORCEABLE[key];
  if (f && !t) { // ticked but not reached in this run: run it on the same companies
    const ticked = picked.filter((p) => p.step === from).map((p) => p.id);
    return ticked.length ? ticked : f.id ? [f.id] : null;
  }
  if (!f || !t || t.asked || !(t.skipped || {})[f.why]) return null;
  let ids = picked.filter((p) => p.step === from).map((p) => p.id);
  if (!ids.length && key === "register") ids = picked.filter((p) => p.id === "ds_companies_house").map((p) => p.id);
  if (!ids.length && f.id) ids = [f.id];
  return ids.length ? ids : null;
}
const FOUND_WORDS = { records: "found in our records", register: "found on the register", web: "found on the web", phone: "answered by the phone network",
  finder: "with an email found", research: "with something found", social: "with social pages found" };

// The status on the right of a source: {text, tone}. tone: good (found something), warn (found something to act on), none (asked,
// nothing found), skip (not asked).
function trailChip(key, t) {
  if (!t) return { text: "Not used", tone: "skip" };
  const reasons = Object.keys(t.skipped || {});
  const skipped = { text: reasons.length === 1 ? `Skipped · ${TRAIL_SHORT[reasons[0]] || reasons[0]}` : "Skipped", tone: "skip" };
  if (key === "screening") {
    const r = t.result || {};
    const parts = [r.listed ? `${r.listed} on TPS` : "", r.ctps ? `${r.ctps} on CTPS` : "", r.clear ? `${r.clear} clear` : ""].filter(Boolean);
    if (parts.length) return { text: parts.join(" · "), tone: r.listed || r.ctps ? "warn" : "good" };
    return t.asked ? { text: "Couldn't check", tone: "none" } : skipped;
  }
  if (!t.asked) return skipped;
  if (!t.found) return { text: "None found", tone: "none" };
  return { text: `${t.found.toLocaleString()} of ${t.asked.toLocaleString()} ${key === "phone" ? "answered" : "found"}`, tone: "good" };
}

// One entry per step that ran or was ticked: {key, title, names, chip, lines}. lines are the detail shown when the row is opened.
// Pure, so it can be tested.
export function trailLines(job) {
  const trail = job?.trail || {};
  const picked = job?.picked || [];
  const out = [];
  for (const [key, from, fallback, unit, only] of TRAIL_STEPS) {
    const t = trail[key];
    const itself = only ? picked.find((p) => p.id === only) : null;
    const title = (itself && itself.name) || fallback;
    const names = picked.filter((p) => from && p.step === from && p.id !== only).map((p) => p.name);
    if (!t && !names.length && !itself) continue; // a ticked one-source step still gets its line, saying it wasn't asked
    const lines = [];
    if (names.length) lines.push(`Sources: ${names.join(", ")}.`);
    if (!t) {
      lines.push("Not asked in this run.");
    } else if (key === "screening") {
      const r = t.result || {};
      const all = (r.clear || 0) + (r.listed || 0) + (r.ctps || 0) + (r.couldnt_check || 0);
      const parts = [r.clear ? `${r.clear} clear` : "", r.listed ? `${r.listed} on TPS` : "", r.ctps ? `${r.ctps} on CTPS` : "", r.couldnt_check ? `${r.couldnt_check} couldn't be checked` : ""].filter(Boolean);
      if (all) lines.push(`${howMany(all, "number")}: ${parts.join(", ")}.`);
      if (t.asked) lines.push(`${howMany(t.asked, "number")} screened in this run.`);
      if (t.forced) lines.push(`Asked again, as you chose, for ${howMany(t.forced, "number")} screened recently.`);
    } else if (t.asked) {
      const by = Object.entries(t.by || {}).map(([who, n]) => `${who} ${n}`).join(", ");
      lines.push(`Asked about ${howMany(t.asked, unit)}: ${t.found.toLocaleString()} ${FOUND_WORDS[key] || "found"}${by ? ` (${by})` : ""}.`);
      if (t.forced) lines.push(`Asked again, as you chose, for ${howMany(t.forced, unit)} we already had the details for.`);
      const viaDirector = (t.via || {}).director || 0;
      if (key === "finder" && viaDirector) lines.push(`${howMany(viaDirector, "company")} had no contact, so a director from Companies House was looked up.`);
      if (key === "records" && t.found) {
        const regs = picked.filter((p) => p.step === "records");
        const held = regs.filter((p) => (t.sources || {})[p.id]).map((p) => `${p.name} ${t.sources[p.id].toLocaleString()}`);
        const notHeld = regs.filter((p) => !(t.sources || {})[p.id]).map((p) => p.name);
        if (held.length) lines.push(`Held by ${held.join(" · ")}.`);
        if (notHeld.length) lines.push(`Not in ${notHeld.join(", ")}.`);
      }
    }
    Object.entries(t?.skipped || {}).forEach(([why, n]) => lines.push(`Not asked for ${howMany(n, why === "no_phone" ? "company" : unit)}: ${TRAIL_WHY[why] || why}.`));
    const chip = trailChip(key, t);
    const rerun = chip.tone === "skip" ? rerunIds(key, from, t, picked) : null; // never for a step with nothing to ask (TPS with no number)
    out.push({ key, title, names, chip, lines, rerun: rerun || undefined });
  }
  return out;
}

const CHIP_TONES = { good: [C.green, C.greenSoft], warn: [C.amber, C.amberSoft], none: [C.slate, C.paperSoft], skip: [C.slate, "transparent"] };

function SourceTrail({ job, onRerun = null }) {
  const rows = trailLines(job);
  if (!rows.length) return null;
  return (
    <div>
      <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 2 }}>Sources</div>
      {rows.map((r) => {
        const Logo = SOURCE_LOGOS[r.key] || plain(Search);
        const [fg, bg] = CHIP_TONES[r.chip.tone] || CHIP_TONES.none;
        return (
          <details key={r.key} className="cr-src" data-tone={r.chip.tone}>
            <summary>
              <Logo size={22} />
              <span style={{ ...text, fontSize: 13.5, fontWeight: 600, color: r.chip.tone === "skip" ? C.slate : C.ink, flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{r.title}</span>
              {onRerun && r.rerun ? (
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title={`Open the box for the same companies with ${r.title} ticked, asked even where we already have the details. You see the price before anything runs`}
                  onClick={(e) => { e.preventDefault(); e.stopPropagation(); onRerun(r.rerun); }}>{r.chip.text === "Not used" ? "Run it" : "Run it anyway"}</button>
              ) : null}
              <span style={{ ...text, fontSize: 12, fontWeight: 600, color: fg, background: bg, border: r.chip.tone === "skip" ? `1px solid ${C.border}` : "none", borderRadius: 999, padding: "2px 9px", whiteSpace: "nowrap", flex: "none" }}>{r.chip.text}</span>
              <ChevronDown size={14} className="cr-src-more" aria-hidden="true" />
            </summary>
            <div style={{ padding: "0 0 8px 32px" }}>
              {r.lines.map((l) => <div key={l} style={{ ...muted, fontSize: 12.5, lineHeight: 1.5 }}>{l}</div>)}
            </div>
          </details>
        );
      })}
    </div>
  );
}

// The run window and its pill. openSignal: a number the screen moves on when a run is started, which opens the window.
export function CheckRun({ check, openSignal = 0, title = "Enriching", onMore, onFilter, onNothing, onRecheck, pendingCount = 0, onShowCompanies }) {
  const { job } = check;
  const [open, setOpen] = useState(false);
  const [, tick] = useState(0);
  useEffect(() => { if (openSignal) setOpen(true); }, [openSignal]);
  const running = job?.status === "running";
  useEffect(() => { // the time left moves on between polls
    if (!running) return undefined;
    const t = setInterval(() => tick((n) => n + 1), 5000);
    return () => clearInterval(t);
  }, [running]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  // The pill can be dragged out of the way; where the person left it is kept. Before the first drag it sits at the foot, in the middle.
  const pillRef = useRef(null);
  const drag = useRef(null);
  const suppressClick = useRef(false); // set when a drag ends, so the click that follows it does not open the window
  const [pillAt, setPillAt] = useState(() => { try { const v = JSON.parse(localStorage.getItem(PILL_KEY)); return v && Number.isFinite(v.x) && Number.isFinite(v.y) ? v : null; } catch { return null; } });
  const keepOnScreen = (x, y, el) => {
    const w = el ? el.offsetWidth : 0;
    const h = el ? el.offsetHeight : 0;
    return { x: Math.min(Math.max(8, x), Math.max(8, window.innerWidth - w - 8)), y: Math.min(Math.max(8, y), Math.max(8, window.innerHeight - h - 8)) };
  };
  useEffect(() => { // a smaller window must not leave it off the screen
    if (!pillAt) return undefined;
    const back = () => setPillAt((p) => (p ? keepOnScreen(p.x, p.y, pillRef.current) : p));
    window.addEventListener("resize", back);
    return () => window.removeEventListener("resize", back);
  }, [pillAt]);
  const savePill = (p) => { try { localStorage.setItem(PILL_KEY, JSON.stringify(p)); } catch { /* it just starts in the middle next time */ } };
  const pillDown = (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    const r = pillRef.current.getBoundingClientRect();
    drag.current = { sx: e.clientX, sy: e.clientY, x: r.left, y: r.top, moved: false };
    pillRef.current.setPointerCapture?.(e.pointerId);
  };
  const pillMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.sx;
    const dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 5) return; // a click is not a drag
    d.moved = true;
    setPillAt(keepOnScreen(d.x + dx, d.y + dy, pillRef.current));
  };
  const pillUp = () => {
    const d = drag.current;
    drag.current = null;
    if (d && d.moved) { setPillAt((p) => { if (p) savePill(p); return p; }); suppressClick.current = true; }
  };
  const pillKey = (e) => {
    const step = e.shiftKey ? 48 : 16;
    const move = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (move) { // arrow keys move it for people who do not use a mouse
      e.preventDefault();
      const r = pillRef.current.getBoundingClientRect();
      const p = keepOnScreen(r.left + move[0], r.top + move[1], pillRef.current);
      setPillAt(p);
      savePill(p);
    } else if (e.key === "Enter" || e.key === " ") setOpen(true);
  };
  if (!job) return null;
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  const { counts, feed } = runFinds(job);
  const foundAll = counts.email + counts.phone + counts.website;
  const eta = runEta(job);
  const n = (v, one, many) => `${v.toLocaleString()} ${v === 1 ? one : many}`;
  const ended = !running;
  const head = running
    ? (job.pause ? `Paused at ${job.done.toLocaleString()} of ${job.total.toLocaleString()}` : `${title} ${n(job.total, "company", "companies")}`)
    : job.status === "done" ? `Finished ${n(job.done, "company", "companies")}` : job.status === "cancelled" ? `Cancelled after ${job.done.toLocaleString()} of ${job.total.toLocaleString()}` : `Stopped after ${job.done.toLocaleString()} of ${job.total.toLocaleString()}`;
  const sub = running
    ? (job.pause ? "Nothing more is spent until you resume." : [`${job.done.toLocaleString()} of ${job.total.toLocaleString()} done`, eta].filter(Boolean).join(" · "))
    : foundAll ? `Found ${n(foundAll, "new detail", "new details")}.` : (job.results || []).some((r) => Object.keys(r.checks || {}).length)
      ? "Nothing new to add: the details they already had were checked." : "Nothing new was found.";
  const verdicts = VERDICT_ORDER.filter((k) => job.counts?.[k]);

  if (!open) {
    return (
      <>
        <style>{RUN_CSS}</style>
        <div ref={pillRef} className="cr-pill" role="button" tabIndex={0} aria-label={`${head}. Open to see progress. Drag, or use the arrow keys, to move it`} title="Drag to move"
          data-moved={pillAt ? "true" : undefined} style={pillAt ? { left: pillAt.x, top: pillAt.y, bottom: "auto", transform: "none", animation: "none" } : undefined}
          onPointerDown={pillDown} onPointerMove={pillMove} onPointerUp={pillUp} onPointerCancel={pillUp}
          onClick={() => { if (suppressClick.current) { suppressClick.current = false; return; } setOpen(true); }} onKeyDown={pillKey}>
          {running && !job.pause ? <Spinner size={14} /> : ended ? <Check size={15} color={C.green} /> : <Pause size={14} />}
          <span style={{ fontWeight: 600 }}>{running ? `${title} · ${job.done.toLocaleString()} of ${job.total.toLocaleString()}` : head}</span>
          {running ? <span className="cr-pill-bar" aria-hidden="true"><i style={{ width: `${Math.max(pct, 4)}%` }} /></span> : null}
          {foundAll ? <span style={{ color: C.green, fontWeight: 600 }}>{n(foundAll, "find", "finds")}</span> : null}
          {ended ? <button type="button" className="ui-icon-btn" aria-label="Dismiss" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); check.dismiss(); }}><X size={14} /></button> : null}
        </div>
      </>
    );
  }

  return (
    <div onClick={() => setOpen(false)} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <style>{RUN_CSS}</style>
      <div role="dialog" aria-label={head} onClick={(e) => e.stopPropagation()} className="ui-card"
        style={{ width: "min(100%, 540px)", maxHeight: "calc(100vh - 32px)", overflowY: "auto", padding: 20, display: "flex", flexDirection: "column", gap: 14, position: "relative" }}>
        {running && !job.pause ? <TopBar /> : null}
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title={running ? "Back to the list. It keeps running" : "Back to the list"} onClick={() => setOpen(false)}><ArrowLeft size={14} /> Back</button>
          <Ring pct={pct} done={ended && job.status === "done"} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink }}>{head}</div>
            <div style={{ ...muted, fontSize: 12.5 }}>{sub}</div>
          </div>
          <button type="button" className="ui-icon-btn" aria-label={running ? "Run in background" : "Close"} title={running ? "Keep it running and close this window" : "Close"} onClick={() => setOpen(false)}>
            {running ? <Minimize2 size={16} /> : <X size={18} />}
          </button>
        </div>
        <div role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} style={{ height: 6, borderRadius: 3, background: C.cobaltSoft, overflow: "hidden" }}>
          <div style={{ width: `${Math.max(pct, 3)}%`, height: "100%", borderRadius: 3, background: ended ? C.green : C.cobalt, transition: "width .4s" }} />
        </div>
        {running || foundAll ? (
          <div className="cr-tiles">
            {Object.entries(FIND_WORDS).map(([k, [label]]) => <Tile key={k} label={label} n={counts[k]} />)}
          </div>
        ) : null}
        {ended && job.trail && trailLines(job).length ? <SourceTrail job={job} onRerun={onMore ? (ids) => { handRerun(ids); setOpen(false); onMore(job); } : null} /> : (job.sources || []).length ? (
          <div>
            <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".05em" }}>{ended ? "Checked against" : "Checking against"} {n(job.sources.length, "source", "sources")}</div>
            <RunSteps job={job} />
          </div>
        ) : null}
        <div style={{ borderTop: `1px solid ${C.borderLight}`, paddingTop: 10 }}>
          <div style={{ ...text, fontSize: 11, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 2 }}>
            {(job.results || []).length ? `Companies · ${job.results.length.toLocaleString()}` : running ? "Latest finds" : "What was found"}
          </div>
          {(job.results || []).length ? <RunResults results={job.results} /> : <RunFeed feed={feed} running={running && !job.pause} now={job.now} />}
        </div>
        {ended && (verdicts.length || job.nothing_new) ? (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {verdicts.map((k) => (
              <button key={k} type="button" disabled={!onFilter} onClick={() => { setOpen(false); onFilter?.(k); }} title={onFilter ? `Show ${VERDICTS[k].label.toLowerCase()} companies` : undefined}
                style={{ ...text, border: "none", cursor: onFilter ? "pointer" : "default", fontSize: 12.5, fontWeight: 600, padding: "3px 10px", borderRadius: 999, background: VERDICTS[k].bg, color: VERDICTS[k].color }}>
                {VERDICTS[k].label} {job.counts[k]}
              </button>
            ))}
            {job.nothing_new ? (
              <button type="button" disabled={!onNothing} onClick={() => { setOpen(false); onNothing?.(); }}
                style={{ ...text, border: "none", cursor: onNothing ? "pointer" : "default", fontSize: 12.5, fontWeight: 600, padding: "3px 10px", borderRadius: 999, background: C.paperSoft, color: C.slate }}>
                Nothing new {job.nothing_new.toLocaleString()}
              </button>
            ) : null}
          </div>
        ) : null}
        {job.status === "stalled" ? <div style={{ ...muted, color: C.red }}>The run stopped (the server restarted). Finished companies keep their results; credits held for the rest are given back.</div> : null}
        {job.error ? <div role="alert" style={{ ...muted, color: C.red }}>{job.error}</div> : null}
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", borderTop: `1px solid ${C.borderLight}`, paddingTop: 12 }}>
          <span style={{ ...muted, fontSize: 12.5, marginRight: "auto" }}>
            {running ? "Charged only for finds. Unused credits are given back." : job.charged ? (job.charged.total ? `${n(job.charged.total, "credit", "credits")} used` : "No credits used") : ""}
          </span>
          {onMore ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Run sources you didn't use this time on the same companies. The ones already used stay unticked" onClick={() => { setOpen(false); onMore(job); }}>Try other sources</button> : null}
          {!running && pendingCount > 0 && onRecheck ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => { setOpen(false); onRecheck(); }}><RefreshCw size={13} /> Re-check {pendingCount} pending</button> : null}
          {running ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Stop now. Finished companies keep their results, and unused credits are given back" onClick={check.cancel}>Cancel</button> : null}
          {running ? (
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={job.pause ? check.resume : check.pause}>
              {job.pause ? <><Play size={13} /> Resume</> : <><Pause size={13} /> Pause</>}
            </button>
          ) : null}
          {onShowCompanies && (job.results || []).length ? (
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" title={seeCompanies(job.results.length).tip}
              onClick={() => { setOpen(false); onShowCompanies(job.results.map((r) => r.id), job); }}>{seeCompanies(job.results.length).label}</button>
          ) : null}
          {running
            ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" title="Keep it running and carry on working. It shows at the foot of the screen" onClick={() => setOpen(false)}>Run in background</button>
            : <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={() => { setOpen(false); check.dismiss(); }}>Done</button>}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- the data sources shown in the box before a run
const SOURCE_STATE = { connected: ["On", "success"], off: ["Switched off in your company's rules", "slate"], not_connected: ["Not set up", "slate"],
  not_in_plan: ["Not in your plan", "slate"], no_credit: ["Out of credit", "warning"], paused: ["Paused", "warning"], error: ["Problem", "warning"] };

function SourceLogo({ s, size = 18 }) {
  if (s.id === "key_google_places") return <GoogleG size={size} title="Google" />;
  if (s.id === "apollo" || s.id === "key_apollo") return <ApolloLogo size={size} />;
  return <ConnectorLogo name={s.logo} size={size} />;
}

// One data source: its logo, name and whether it is on. A source that is off says why on hover, so it never just goes missing.
function SourceChip({ s, picked = null, onToggle = null, used = false }) {
  const [word, tone] = SOURCE_STATE[s.status] || [s.status, "slate"];
  const on = s.status === "connected";
  if (used) {
    return (
      <span title={`${s.name} was already searched on these companies, so it can't be picked again here.`}
        style={{ ...text, display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, padding: "3px 9px 3px 6px", borderRadius: 999, border: `1px solid ${C.borderLight}`, background: C.paperSoft, color: C.slate, opacity: 0.6, cursor: "not-allowed" }}>
        <SourceLogo s={s} />
        <span style={{ fontWeight: 600 }}>{s.name}</span>
        <span>· searched</span>
      </span>
    );
  }
  if (onToggle && on) {
    const yes = picked ? picked.has(s.id) : true;
    return (
      <button type="button" role="checkbox" aria-checked={yes} onClick={() => onToggle(s.id)} title={used ? `${s.name} was already used on these companies. Click to run it again.` : yes ? `${s.name} will be used. Click to leave it out.` : `${s.name} is left out. Click to use it.`}
        style={{ ...text, opacity: used && !yes ? 0.55 : 1, cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, padding: "3px 9px 3px 6px", borderRadius: 999,
          border: `1px solid ${yes ? C.cobalt : C.border}`, background: yes ? "var(--ui-accent-soft, #EEF2FE)" : "transparent", color: yes ? C.ink : C.slate }}>
        <span aria-hidden="true" style={{ width: 14, height: 14, borderRadius: 4, border: `1.5px solid ${yes ? C.cobalt : C.slateLight}`, background: yes ? C.cobalt : "transparent", color: "#fff", fontSize: 10, lineHeight: "11px", textAlign: "center" }}>{yes ? "✓" : ""}</span>
        <SourceLogo s={s} />
        <span style={{ fontWeight: 600 }}>{s.name}</span>
        {used ? <span style={{ color: C.slate }}>· used</span> : null}
      </button>
    );
  }
  return (
    <span title={on ? `${s.name}: ${word}` : `${s.name}: ${word}. ${s.why || ""}`}
      style={{ ...text, display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, padding: "3px 9px 3px 6px", borderRadius: 999, border: `1px solid ${on ? C.border : C.borderLight}`,
        background: on ? "transparent" : C.paperSoft, color: on ? C.ink : C.slate, opacity: on ? 1 : 0.85 }}>
      <SourceLogo s={s} />
      <span style={{ fontWeight: 600 }}>{s.name}</span>
      <span style={{ color: C[tone] || C.slate }}>{on ? "✓" : `· ${word}`}</span>
    </span>
  );
}

// One "Ask again" chip: off by default; its hover text names the skip it overrides.
function ForceChip({ c, on, onToggle }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} onClick={onToggle} title={c.tip}
      style={{ ...text, cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, padding: "3px 9px 3px 6px", borderRadius: 999,
        border: `1px solid ${on ? C.cobalt : C.border}`, background: on ? "var(--ui-accent-soft)" : "transparent", color: on ? C.ink : C.slate }}>
      <span aria-hidden="true" style={{ width: 14, height: 14, borderRadius: 4, border: `1.5px solid ${on ? C.cobalt : C.slateLight}`, background: on ? C.cobalt : "transparent", color: C.onAccent, fontSize: 10, lineHeight: "11px", textAlign: "center" }}>{on ? "✓" : ""}</span>
      <SourceLogo s={{ id: c.ids.length > 1 ? "" : c.ids[0], logo: c.logo }} />
      <span style={{ fontWeight: 600 }}>{c.name}</span>
    </button>
  );
}

// The sources behind one step. `limit`: how many to name before "+N more".
export function SourceRow({ items, limit = 6, picked = null, onToggle = null, used = null }) {
  if (!items || !items.length) return null;
  const isUsed = (s) => Boolean(used && used.has(s.id));
  const ordered = used ? [...items.filter(isUsed), ...items.filter((s) => !isUsed(s))] : items;
  const shown = ordered.slice(0, limit);
  return (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
      {shown.map((s) => <SourceChip key={s.id} s={s} picked={picked} onToggle={onToggle} used={isUsed(s)} />)}
      {items.length > limit ? <span style={{ ...text, fontSize: 12, color: C.slate, alignSelf: "center" }}>+{items.length - limit} more</span> : null}
    </div>
  );
}

// One step of the check: its name, what it costs, and the data sources behind it as ticks.
function StepRow({ label, note, items, limit = 6, picked = null, onToggle = null, used = null }) {
  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
        <span style={{ ...text, fontSize: 13, fontWeight: 600, color: C.ink }}>{label}</span>
        {note ? <span style={{ ...text, fontSize: 12, color: C.slate }}>{note}</span> : null}
      </div>
      <SourceRow items={items} limit={limit} picked={picked} onToggle={onToggle} used={used} />
    </div>
  );
}

// Social pages are found with a web search; when the company's rules switch web search off, only the companies' own websites are read.
const searchOff = (src) => Boolean(src && (src.research || []).length && src.research.every((s) => s.status === "off"));

// "Try other sources": what these companies were already run through, so an unticked list isn't a surprise.
function UsedBefore({ used, more }) {
  return (
    <div role="status" style={{ ...text, fontSize: 13, color: C.textInk, background: C.paperSoft, borderRadius: 6, padding: "8px 12px", lineHeight: 1.5 }}>
      {used.length ? <>Already used on these companies: <strong>{used.map((s) => s.name).join(", ")}</strong>. They are left unticked; tick one to run it again.</> : "Pick the sources to run on these companies."}
      {more ? null : <> Every source you can use was already used. Connect another with &quot;Add data source&quot;.</>}
    </div>
  );
}

// Connect another source. Inside Leads this is Leads' own Data sources page, so the person stays in the same app and menu;
// anywhere else (Voice) it is the Connections settings, as before.
export function addSource(hash = typeof window !== "undefined" ? window.location.hash : "") {
  if (String(hash || "").startsWith("#/leadgen")) navigateHash("#/leadgen/connectors");
  else openConnectionSettings();
}

// The button that opens a run's companies in Lists, worded for how many there are.
export function seeCompanies(count) {
  const n = Number(count) || 0;
  return n === 1
    ? { label: "See this company", tip: "Open this company in your Lists, on the Companies tab, with what was found and checked" }
    : { label: `See these ${n.toLocaleString()} companies`, tip: `Open these ${n.toLocaleString()} companies in your Lists, on the Companies tab, with what was found and checked for each` };
}

// "Run again with this source" opens the box through the screen's own "Try other sources" (onMore), which knows the companies. The
// sources to tick and force are handed over here, and the next box to open within a few seconds takes them (plan 17, A2).
const rerunNext = { ids: null, at: 0 };
export function handRerun(ids) { rerunNext.ids = ids; rerunNext.at = Date.now(); }
export function takeRerun(now = Date.now()) { return rerunNext.ids && now - rerunNext.at < 5000 ? rerunNext.ids : null; }
const clearRerun = () => { rerunNext.ids = null; }; // once the box has opened, so a box opened later starts as usual

// The ticked sources a run may skip for some companies, as the box's "Ask again" chips: [{step, ids, name, tip}]. The e-mail finders
// share one chip, as they share the step. Web research is only skipped in Check & improve (Enrich contact always searches again).
export function forceChoices(src, picked, { research = false } = {}) {
  if (!src || !picked) return [];
  const out = [];
  const add = (step, items) => {
    const on = (items || []).filter((s) => s.status === "connected" && picked.has(s.id));
    if (!on.length) return;
    const many = on.length > 1;
    const name = many ? "Email finders" : on[0].name;
    out.push({ step, ids: on.map((s) => s.id), name, logo: many ? "email" : on[0].logo || "",
      tip: `${name} ${many ? "are" : "is"} usually skipped when ${FORCEABLE[step].when}. Tick to ask ${many ? "them" : "it"} anyway.` });
  };
  add("register", [...(src.register || []), ...(src.records || []).filter((s) => s.id === "ds_companies_house")].slice(0, 1));
  add("web", src.web);
  add("finder", src.email);
  if (research) add("research", src.research);
  add("screening", src.screening);
  return out;
}

// ---------------------------------------------------------------- the box before a run
export function CheckDialog({ ids, pendingOnly = false, onStart, onClose, mode = "check", alreadyUsed = null }) {
  // Phone and email checks are part of every run, not options: a company isn't checked until both are.
  const regOnly = mode === "register"; // the register alone: free, no web search, phone or email lookups
  const email = !regOnly, phone = !regOnly;
  const [web, setWeb] = useState(!regOnly);
  const [est, setEst] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [src, setSrc] = useState(null); // the data sources behind each step, from the same statuses as the Connectors screen
  const [mailOpen, setMailOpen] = useState(true);
  const [picked, setPicked] = useState(null); // the ids of the data sources ticked for this run; null until the list has loaded
  const [rerun] = useState(() => takeRerun()); // "Run again with this source": only those sources, ticked and forced
  const [forced, setForced] = useState(() => new Set()); // the steps to ask even where the run would skip them (see FORCEABLE)
  useEffect(() => { clearRerun(); }, []);
  useEffect(() => { if (regOnly) setForced(new Set(["register"])); }, [regOnly]); // the register-only check always asks the register itself: it is there to get its live answer, not our stored copy
  const everySource = src ? [...new Map(Object.values(src).flat().map((s) => [s.id, s])).values()] : [];
  const canUse = everySource.filter((s) => s.status === "connected");
  const canAdd = everySource.filter((s) => s.status !== "connected");
  const usedSet = alreadyUsed && alreadyUsed.length ? new Set(alreadyUsed) : null;
  const stepIds = src ? (regOnly ? [src.records, src.register] : [src.records, src.register, src.web, src.phone, src.screening, src.email, mode === "contacts" ? src.research : null]) : [];
  const inRun = [...new Map(stepIds.flatMap((x) => x || []).map((x) => [x.id, x])).values()];
  const rank = (x) => (usedSet && usedSet.has(x.id) ? 0 : x.status === "connected" ? 1 : 2);
  const sourceList = inRun.map((x, i) => [x, i]).sort((l, r) => rank(l[0]) - rank(r[0]) || l[1] - r[1]).map((l) => l[0]);
  const usedList = sourceList.filter((x) => usedSet && usedSet.has(x.id));
  const freshList = sourceList.filter((x) => !(usedSet && usedSet.has(x.id)));
  const firstForced = () => new Set(forceChoices(src, new Set(rerun || []), { research: true }).map((c) => c.step));
  useEffect(() => {
    if (src && !picked && rerun) {
      setPicked(new Set(canUse.filter((s) => rerun.includes(s.id)).map((s) => s.id)));
      setForced(firstForced());
    } else if (src && !picked) setPicked(new Set(canUse.filter((s) => !(alreadyUsed || []).includes(s.id)).map((s) => s.id))); // adding more sources starts from the ones not used yet
  }, [src]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggleSource = (id) => setPicked((cur) => { const next = new Set(cur || []); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const toggleForce = (step) => setForced((cur) => { const next = new Set(cur); if (next.has(step)) next.delete(step); else next.add(step); return next; });
  const pickedList = picked ? [...picked] : undefined;
  const pickedKey = pickedList ? `[${pickedList.sort().join(",")}]` : ""; // "[]" (nothing ticked) must differ from "" (the list not loaded yet)
  const choices = forceChoices(src, picked, { research: mode !== "contacts" && web });
  const forceList = choices.filter((c) => forced.has(c.step)).flatMap((c) => c.ids); // only ticked sources can be forced
  const forceKey = forceList.slice().sort().join(",");
  useEffect(() => { let alive = true; api.companyCheckSources().then((r) => { if (alive) setSrc(r); }).catch(() => {}); return () => { alive = false; }; }, []);

  useEffect(() => {
    let alive = true;
    setEst(null);
    api.estimateCompanyCheck({ ids, pending_only: pendingOnly, include_email: email, include_web: web, include_phone: phone, include_social: mode === "contacts", include_web_all: mode === "contacts", sources: pickedList, force: forceList })
      .then((r) => { if (alive) setEst(r); })
      .catch((e) => { if (alive) setError(e.message || "Couldn't work out the cost."); });
    return () => { alive = false; };
  }, [ids, pendingOnly, email, web, phone, mode, pickedKey, forceKey]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Ids come best first, so a run that costs more than the balance can start on the best ones the balance covers.
  const [fitOnly, setFitOnly] = useState(false);
  const go = async () => {
    setBusy(true);
    setError("");
    try {
      await onStart({ ids: fitOnly && affordable > 0 ? ids.slice(0, affordable) : ids, pending_only: pendingOnly, include_email: email, include_web: web, include_phone: phone, include_social: mode === "contacts", include_web_all: mode === "contacts", sources: pickedList, force: forceList });
      onClose();
    } catch (e) {
      setError(e.message || "Couldn't start the check.");
      setBusy(false);
    }
  };
  const max = est?.max_credits;
  const short = Boolean(max && est && max.total > est.balance);
  const affordable = short && est.companies ? Math.floor(est.balance / (max.total / est.companies)) : 0;
  const li = { ...text, fontSize: 13, color: C.textInk, lineHeight: 1.5 };
  const contacts = mode === "contacts"; // "Enrich contact": web search is always part of it, and the most it can cost comes first
  const count = est ? est.companies : ids.length;
  const costBox = (
    <div style={{ background: C.paperSoft, borderRadius: 6, padding: "8px 12px", ...text, fontSize: 13, color: C.textInk }}
      title={est ? "You are charged only for what is found. The rest is given back." : ""}>
      {max ? <>Up to <strong>{max.total.toLocaleString()} credits</strong> · charged only for finds · balance {est.balance.toLocaleString()}</> : "Working out the cost…"}
    </div>
  );
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(15,18,28,0.45)", zIndex: 1000, display: "flex", alignItems: "center", justifyContent: "center", padding: 16 }}>
      <div role="dialog" aria-label={contacts ? "Enrich contact" : "Check & improve"} onClick={(e) => e.stopPropagation()} className="ui-card"
        style={{ width: "min(100%, 520px)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Go back without starting" onClick={onClose}><ArrowLeft size={14} /> Back</button>
          <div style={{ ...text, fontSize: 16, fontWeight: 600, color: C.ink, marginRight: "auto" }}>
            {rerun ? "Run again on" : alreadyUsed ? "Try other sources on" : regOnly ? "Register check for" : contacts ? "Enrich contact for" : "Check & improve"} {count.toLocaleString()} {count === 1 ? "company" : "companies"}
          </div>
          <button type="button" className="ui-icon-btn" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </div>
        {contacts ? costBox : null}
        {rerun && src ? <div role="status" style={{ ...text, fontSize: 13, color: C.textInk, background: C.paperSoft, borderRadius: 6, padding: "8px 12px", lineHeight: 1.5 }}>Only the source you chose is ticked, and it is asked even where we already have the details.</div> : null}
        {[usedList.length ? ["Already searched", usedList] : null, [usedList.length ? "Not searched yet" : "Data sources", freshList]].filter((g) => g && g[1].length).map(([title, list]) => (
          <div key={title} style={{ display: "grid", gap: 6 }}>
            <div style={{ ...text, fontSize: 12, fontWeight: 600, color: C.slate, textTransform: "uppercase", letterSpacing: ".04em" }}>{title}</div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {list.map((s) => <SourceChip key={s.id} s={s} picked={picked} onToggle={toggleSource} used={Boolean(usedSet && usedSet.has(s.id)) && !rerun} />)}
            </div>
          </div>
        ))}
        <div>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" title="Opens Data sources, where another source can be connected. It then joins this list" onClick={() => { onClose(); addSource(); }}>+ Add new</button>
        </div>
        {choices.length ? (
          <div>
            <div style={{ ...text, fontSize: 12.5, color: C.slate }}>Ask again even where we already have the details:</div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
              {choices.map((c) => <ForceChip key={c.step} c={c} on={forced.has(c.step)} onToggle={() => toggleForce(c.step)} />)}
            </div>
          </div>
        ) : null}
        {contacts || regOnly ? null : <label title="A live search of the open web for the company's people, phone numbers and emails" style={{ ...li, display: "flex", gap: 8, alignItems: "center" }}>
          <input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} />
          <span>Also search the web for people, phones and emails{est ? ` (${est.rates.lead_lookup} credits per find)` : ""}</span>
        </label>}
        {contacts || regOnly ? null : costBox}
        {regOnly ? <div style={{ ...li, background: C.paperSoft, borderRadius: 6, padding: "8px 12px" }}>Free. This only asks the company register, so nothing is charged. It does not search the web or look up phones and emails.</div> : null}
        {short ? (
          <div role="status" style={{ ...li, background: C.warningSoft, borderRadius: 6, padding: "10px 12px", display: "grid", gap: 8 }}>
            <span>The most this could cost is more than your {est.balance.toLocaleString()} credits. You only pay for what is found, so it may fit, but it can stop part-way.</span>
            <span style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => { onClose(); openPlans("leads"); }}>Top up {(max.total - est.balance).toLocaleString()} credits</button>
              {affordable > 0 && affordable < est.companies ? (
                <button type="button" className={`ui-btn ui-btn--sm ${fitOnly ? "ui-btn--primary" : "ui-btn--secondary"}`} aria-pressed={fitOnly} onClick={() => setFitOnly((v) => !v)}>Run on the best {affordable.toLocaleString()} now</button>
              ) : null}
            </span>
          </div>
        ) : null}
        {error ? <div role="alert" style={{ ...text, fontSize: 13, color: C.red }}>{error}</div> : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <button type="button" className="ui-btn ui-btn--ghost" title="Put the choices back to how they were" onClick={() => { setWeb(true); setForced(rerun ? firstForced() : new Set()); setError(""); }}>Reset</button>
          <button title="Close without saving" type="button" className="ui-btn ui-btn--ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="ui-btn ui-btn--primary" title="Start now. You can pause or cancel any time, and unused credits are given back" disabled={!est || busy || est.companies === 0} onClick={go}>{busy ? "Starting…" : "Start"}</button>
        </div>
      </div>
    </div>
  );
}
