import React, { useEffect, useState } from "react";
import { Check, FileText, Globe, Lightbulb, PenLine, Search } from "lucide-react";
import { Spinner } from "../../../app/Loader";
import { creditWord, useLeadCredits } from "../CreditsChip";
import { useCompanyProfile } from "../SummaryParts";
import { C } from "../../../tokens";
import { TpsChip } from "../ListFilterBar";
import { muted, text } from "./accountParts";

const SHARED_INBOX = /^(info|hello|contact|enquiries|enquiry|office|admin|sales|support|accounts|mail|team|reception|bookings|help|general)@/i;
const shared = (email) => SHARED_INBOX.test(String(email || ""));
const dateWord = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const label = { ...text, fontSize: 12, fontWeight: 600, color: C.slate, marginBottom: 4 };
const body = { ...text, fontSize: 13.5, color: C.textInk, lineHeight: 1.55 };
const NAMED_NOTE = "Named people's email addresses found on websites are not shown. Use Find email on a person to look for theirs.";

function sourceOf(s) {
  const url = typeof s === "string" ? s : s?.url;
  if (!url) return null;
  let host = url;
  try { host = new URL(url).hostname.replace(/^www\./, ""); } catch (_) { /* keep the address as given */ }
  return { url, title: (typeof s === "object" && s.title) || host };
}

const SOCIAL_WORD = { linkedin: "LinkedIn", facebook: "Facebook", twitter: "X", x: "X", instagram: "Instagram", youtube: "YouTube", tiktok: "TikTok" };

// The website signals as short phrases; the same words as the server's research_extras.site_words.
export function siteWords(site) {
  const s = site || {};
  return [
    s.software?.length ? `Uses ${s.software.join(", ")}` : "",
    s.mtd ? "Mentions Making Tax Digital" : "",
    s.hiring ? "Hiring" : "",
    s.bcorp ? "Says it is a certified B Corp" : "",
    s.team_size ? `Team of about ${s.team_size}` : "",
  ].filter(Boolean);
}

// What research found that no other tab shows: the summary, its other offices, its people's own lines and the pages it read.
// The register, officers, owners and contact details live on the Overview tab.
export function ResearchFindings({ research, researchedAt, history = [], onGoOverview }) {
  const r = research || {};
  const team = (r.team || []).map((p) => ({ ...p, email: shared(p.email) ? p.email : "" }));
  const sources = (r.sources || []).map(sourceOf).filter(Boolean).slice(0, 5);
  const site = siteWords(r.site);
  const socials = Object.entries(r.socials || {}).filter(([, url]) => /^https?:\/\//.test(String(url || ""))).slice(0, 6);
  const any = r.overview || site.length || socials.length || (r.other_offices || []).length || team.length || sources.length;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {!any ? <div style={muted}>The last research found nothing beyond the register and the contact details on the Overview tab.</div> : null}
      {r.overview ? <section><div style={label}>About the business</div><div style={body}>{r.overview}</div></section> : null}
      {site.length ? (
        <section>
          <div style={label}>What their website says</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>{site.map((w) => <span key={w} className="as-tag" style={{ ...text, fontSize: 12.5, color: C.textInk, border: `1px solid ${C.border}`, borderRadius: 999, padding: "2px 10px" }}>{w}</span>)}</div>
        </section>
      ) : null}
      {(r.other_offices || []).length ? (
        <section>
          <div style={label}>Other offices</div>
          {r.other_offices.map((o) => (
            <div key={`${o.town}-${o.phone || o.email}`} style={{ ...body, fontVariantNumeric: "tabular-nums" }}>
              <span style={{ color: C.slate }}>{o.town}:</span> {o.phone || (shared(o.email) ? o.email : "")}{o.phone ? <TpsChip screening={o.phone_screening} /> : null}
            </div>
          ))}
        </section>
      ) : null}
      {team.length ? (
        <section>
          <div style={label}>People, with their own details</div>
          {team.map((p) => (
            <div key={p.name} style={body}>
              <span style={{ fontWeight: 600 }}>{p.name}</span>{p.title ? <span style={{ color: C.slate }}> · {p.title}</span> : null}
              {p.phone || p.email ? <span style={{ color: C.slate, fontVariantNumeric: "tabular-nums" }}> · {[p.phone, p.email].filter(Boolean).join(" · ")}</span> : null}
              {p.phone ? <TpsChip screening={p.phone_screening} /> : null}
            </div>
          ))}
          <div style={{ ...muted, fontSize: 12, marginTop: 4 }}>{NAMED_NOTE}</div>
        </section>
      ) : null}
      {socials.length ? (
        <section>
          <div style={label}>Social pages</div>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            {socials.map(([k, url]) => <a key={k} href={url} target="_blank" rel="noreferrer" style={{ ...text, fontSize: 13, color: C.cobalt }}>{SOCIAL_WORD[k] || k}</a>)}
          </div>
        </section>
      ) : null}
      {sources.length ? (
        <section>
          <div style={label}>Pages we read</div>
          {sources.map((s) => (
            <a key={s.url} href={s.url} target="_blank" rel="noreferrer" style={{ ...text, display: "block", fontSize: 12.5, color: C.cobalt, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.title}</a>
          ))}
        </section>
      ) : null}
      <div style={{ ...muted, fontSize: 12 }}>
        {researchedAt ? `Researched ${dateWord(researchedAt)}. ` : ""}Register details and contact details are on the{" "}
        {onGoOverview ? <button type="button" onClick={onGoOverview} style={{ all: "unset", cursor: "pointer", color: C.cobalt, textDecoration: "underline" }}>Overview tab</button> : "Overview tab"}.
      </div>
      {history.length ? (
        <section style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={label}>Previous research ({history.length})</div>
          {history.map((entry, i) => <HistorySnapshot key={entry.researched_at || i} entry={entry} />)}
        </section>
      ) : null}
    </div>
  );
}

// A past research run, folded to its date, so re-researching never quietly throws away an earlier result.
function HistorySnapshot({ entry }) {
  const [open, setOpen] = useState(false);
  const r = entry.research || {};
  return (
    <div style={{ borderTop: `1px solid ${C.border}`, paddingTop: 8 }}>
      <button title="Show or hide what that research found" type="button" onClick={() => setOpen((v) => !v)}
        style={{ ...text, fontSize: 12.5, color: C.slate, background: "none", border: "none", padding: 0, cursor: "pointer", textDecoration: "underline" }}>
        {open ? "Hide" : "Show"} research from {dateWord(entry.researched_at)}
      </button>
      {open ? <div style={{ marginTop: 8 }}><ResearchFindings research={r} /></div> : null}
    </div>
  );
}

// What research costs, from the price list: nothing when it finds nothing, less when it only writes a summary.
export function priceLine(rates) {
  const c = (k) => rates?.[k]?.credits;
  if (c("lead_summary") == null || c("lead_lookup") == null) return "Free when it finds nothing.";
  const deep = c("google_deep_search");
  return `Free when it finds nothing · ${creditWord(c("lead_summary"))} for a summary only · ${creditWord(c("lead_lookup"))} when it fills a missing detail${deep ? ` (+${creditWord(deep)} if the deeper search adds the phone or website)` : ""}.`;
}

function Opener({ text: t }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => { try { await navigator.clipboard.writeText(t); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* the browser refused: nothing to show */ } };
  return (
    <div style={{ marginTop: 8, padding: "10px 12px", borderRadius: 10, background: "var(--ui-sunken, #F6F7FA)", display: "flex", gap: 10, alignItems: "flex-start" }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ ...muted, fontSize: 12 }}>Suggested first line</div>
        <div style={body}>“{t}”</div>
      </div>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
    </div>
  );
}

const FIELD_WORD = { phone: "phone", website: "website", email: "general email", contact_name: "contact name", contact_title: "contact's job title", region: "town" };

// The AI caller's first line from the research summary; the same rule as the server's lead_calls.opening_line.
export function openingLine(name, overview) {
  const first = String(overview || "").trim().split(/(?<=[.!?])\s/)[0].trim().slice(0, 220);
  if (!first) return "";
  return first.toLowerCase().startsWith(String(name || "").toLowerCase()) ? first : `I read that ${name} ${first[0].toLowerCase()}${first.slice(1)}`;
}

const POWERS = [
  [PenLine, "Fills the gaps", "Adds a missing phone, website, general email or contact name."],
  [FileText, "Writes a summary", "Your AI caller opens with it and the email writer uses it."],
  [Lightbulb, "Gives you a reason", "Why to get in touch now, and a first line for a call or email."],
  [Globe, "Reads their website", "Software they use, hiring, social pages, other offices and direct lines."],
];

// One Research block for the Find Leads drawer and the saved company's panel: what it does, one button, then what it found and where it is used.
export function ResearchTab({ flat = false, store, account, companyId = "", onSave = null, onGoOverview = null }) {
  const credits = useLeadCredits();
  const rates = credits?.rates || {};
  const profile = useCompanyProfile(account?.business_record_id || companyId, true).profile;
  const events = (profile?.signals || []).filter((x) => x.tone === "opportunity" || x.tone === "caution").slice(0, 4);
  const [queued, setQueued] = useState(false);
  const id = account?.id;
  const state = id ? store.improving?.[id] : null;
  const busy = Boolean(id && store.researching?.[id]);
  const ended = account?.verification?.verdict === "problem";
  const researched = Boolean(account?.researched_at);
  const r = state?.done ? state.result : null;
  useEffect(() => {
    if (queued && id) { setQueued(false); store.improve(id); }
  }, [queued, id, store]);
  const run = () => (id ? store.improve(id, { again: researched || Boolean(state?.done) }) : (setQueued(true), onSave?.()));
  const action = !id ? "Save and research" : researched || state?.done ? "Research again" : "Research this company";
  const proven = Boolean(account?.research?.proven);
  const line = researched && proven ? openingLine(account.name, account.research?.overview) : "";
  const filled = (proven ? account.research.filled || [] : []).filter((f) => FIELD_WORD[f.field] && f.value);
  const talk = researched && proven ? account.research?.talk || {} : {};
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }} data-research-tab>
      <section className="rs-card" style={{ ...(flat ? {} : { border: `1px solid ${C.border}`, borderRadius: 12, padding: "14px 16px" }), display: "flex", flexDirection: "column", gap: 10 }}>
        {researched ? null : (
          <>
            <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink }}>Look this company up on the web</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 180px), 1fr))", gap: 10 }}>
              {POWERS.map(([Icon, title, about]) => (
                <div key={title} style={{ border: `1px solid ${C.borderLight}`, borderRadius: 10, padding: 12 }}>
                  <Icon size={17} color={C.cobalt} aria-hidden="true" />
                  <div style={{ ...text, fontSize: 13.5, fontWeight: 600, color: C.ink, marginTop: 6 }}>{title}</div>
                  <div style={{ ...muted, fontSize: 12.5 }}>{about}</div>
                </div>
              ))}
            </div>
          </>
        )}
        <div style={{ ...muted, fontSize: 12.5 }}>
          How it works: our own records first (free), then the web, then a deeper search if a phone or website is still missing, then it checks what it found.
          It never changes a detail you already have, and never shows named people's email addresses.
        </div>
        {ended ? <div style={muted}>This company has ended, so it is not researched.</div> : (
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy || queued} onClick={run}>
              {busy || queued ? <Spinner size={13} /> : <Search size={14} aria-hidden="true" />} {busy ? "Researching…" : queued ? "Saving…" : action}
            </button>
            <span style={{ ...muted, fontSize: 12.5 }}>{priceLine(rates)}{!id ? " Saving is free." : ""}</span>
          </div>
        )}
        {busy && state?.steps ? (
          <ol role="status" style={{ margin: 0, paddingLeft: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 4 }}>
            {state.steps.map((st) => (
              <li key={st.key} style={{ ...muted, fontSize: 12.5, display: "flex", gap: 6, alignItems: "center", color: st.state === "run" ? C.textInk : undefined }}>
                {st.state === "run" ? <Spinner size={11} /> : st.state === "done" ? <Check size={12} color={C.green} aria-hidden="true" /> : <span style={{ width: 12 }} />}
                {st.label}{st.note && st.state !== "run" ? ` · ${st.note}` : ""}
              </li>
            ))}
          </ol>
        ) : null}
        {r && !busy ? <div style={{ ...text, fontSize: 13, color: C.textInk }}>{r.added.length ? `Added ${r.added.map((k) => FIELD_WORD[k] || k).join(", ")}. Nothing you already had was changed.` : r.problem ? `It stopped: ${r.problem}` : "Nothing more was found. Nothing was charged."}</div> : null}
      </section>
      {events.length || talk.points?.length || talk.opener ? (
        <section data-why-now>
          <div style={label}>Why get in touch now</div>
          <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 4 }}>
            {events.map((x) => <li key={x.key} style={body}>{x.label}{x.detail ? <span style={{ color: C.slate }}> · {x.detail}</span> : null}</li>)}
            {(talk.points || []).map((t) => <li key={t} style={body}>{t}</li>)}
          </ul>
          {talk.opener ? <Opener text={talk.opener} /> : null}
          {events.length && !researched ? <div style={{ ...muted, fontSize: 12, marginTop: 4 }}>From the company register. Research adds talking points and a suggested first line.</div> : null}
        </section>
      ) : null}
      {researched && !proven ? (
        <div role="status" style={{ ...body, background: C.warningBg, color: C.warningInk, borderRadius: 10, padding: "12px 14px" }}>
          This research is from before we checked that every page is about the right company, so it is not shown or used in calls and emails. Research again to replace it.
        </div>
      ) : null}
      {researched && proven ? (
        <>
          {filled.length || line ? (
            <section>
              <div style={label}>What research changed</div>
              {filled.map((f) => <div key={f.field} style={body}><span style={{ color: C.slate }}>Added {FIELD_WORD[f.field]}:</span> {f.value}</div>)}
              {line ? <div style={{ ...body, marginTop: filled.length ? 6 : 0 }}><span style={{ color: C.slate }}>Your AI caller opens with:</span> “{line}”</div> : null}
              {line ? <div style={{ ...muted, fontSize: 12 }}>The email writer also uses the summary, marked as not verified.</div> : null}
            </section>
          ) : null}
          <ResearchFindings research={account.research} researchedAt={account.researched_at} history={account.research_history || []} onGoOverview={onGoOverview} />
        </>
      ) : null}
    </div>
  );
}
