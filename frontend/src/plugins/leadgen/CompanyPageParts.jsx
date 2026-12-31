import { addressRows } from "./addressLogic";
import React, { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, Check, Copy, ExternalLink, Flag, Globe, Mail, Phone, Search } from "lucide-react";
import { C } from "../../tokens";
import { api } from "../../api/apiClient";
import { Spinner } from "../../app/Loader";
import { Note, Pill } from "../../app/ui";
import { Avatar } from "./FindLeadsParts";
import { LookupCost, useLookupPrice } from "./CreditsChip";
import { NotesButton } from "./Notes";
import { FactList, Section } from "./Section";
import { FieldMark } from "./SourceMark";
import { CheckNameTag } from "./accounts/accountParts";
import { PendingPick } from "./SummaryParts";
import { originWords } from "./originLabels";
import { daysUntil, dueWords, duplicateText, extraPoints } from "./companyPageLogic";
import { filingRows, niceName, personEmail, shortDate } from "./companyLogic";

const small = { fontSize: 12.5, color: C.slate, lineHeight: 1.45 };
const linkBtn = { all: "unset", cursor: "pointer", color: C.cobalt, fontSize: 12.5, fontWeight: 500 };
const line = (first) => ({ display: "flex", gap: 12, alignItems: "center", padding: "12px 18px", borderTop: first ? "none" : `1px solid ${C.borderLight}` });
const ICON = { website: Globe, phone: Phone, email: Mail };
const WORD = { website: "Website", phone: "Phone", email: "Email" };
export const NETS = { linkedin: "LinkedIn page", facebook: "Facebook page", x: "X profile", instagram: "Instagram profile" };
const NET_SHORT = { linkedin: "LinkedIn", facebook: "Facebook", x: "X", instagram: "Instagram" };

export function CopyButton({ value, what }) {
  const [done, setDone] = useState(false);
  useEffect(() => { if (!done) return undefined; const t = setTimeout(() => setDone(false), 1500); return () => clearTimeout(t); }, [done]);
  return (
    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={done ? "Copied" : `Copy the ${what}`} style={{ flex: "none", color: done ? C.green : C.slate }}
      onClick={() => navigator.clipboard?.writeText(value).then(() => setDone(true), () => {})}>{done ? <Check size={15} /> : <Copy size={15} />}</button>
  );
}

// Every website, phone, email and page any source gave us, read again when one of the shown details changes.
export function useContactPoints(id, stamp) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    api.getContactPoints(id).then((r) => { if (live) setData(r); }).catch(() => { if (live) setData(null); });
    return () => { live = false; };
  }, [id, stamp]);
  return data;
}

export function DuplicateNotice({ data }) {
  const words = duplicateText(data);
  if (!words) return null;
  return (
    <div role="note" style={{ display: "flex", gap: 10, fontSize: 13, lineHeight: 1.5, color: C.warningInk, background: C.warningBg, border: `1px solid ${C.pillWarnLine}`, borderRadius: 10, padding: "10px 14px" }}>
      <AlertTriangle size={16} aria-hidden="true" style={{ flex: "none", marginTop: 2 }} />
      <div><strong>Possible duplicate.</strong> {words}</div>
    </div>
  );
}

export function NextStep({ next, saved, onStart }) {
  if (!next || !(next.label || next.why)) return null;
  return (
    <section aria-label="Next step" style={{ background: C.cobaltSoft, borderRadius: 12, padding: "16px 18px", display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
      <div style={{ flex: "1 1 220px", minWidth: 0 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: C.cobaltDeep }}>Next step</div>
        <div style={{ fontSize: 16, fontWeight: 600, color: C.ink, marginTop: 1 }}>{next.label || next.why}</div>
        {next.label ? <div style={small}>{onStart && !saved ? "Save this company first, then you can do this here." : next.why}</div> : null}
      </div>
      {next.label && onStart && saved ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" aria-label={`Open: ${next.label}`} onClick={onStart}>Open <ArrowRight size={14} aria-hidden="true" /></button> : null}
    </section>
  );
}

function MoreValues({ kind, items }) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  const word = `${items.length} more ${kind}${items.length === 1 ? "" : "s"}`;
  return (
    <div style={{ marginTop: 2 }}>
      <button type="button" style={linkBtn} aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? `Hide ${word}` : word}</button>
      {open ? items.map((p) => (
        <div key={p.id} style={{ ...small, marginTop: 4, overflowWrap: "anywhere" }}>
          {p.hidden ? "We hold this. Use Reveal." : <a href={p.href} target={kind === "website" ? "_blank" : undefined} rel="noreferrer" style={{ color: C.cobalt }}>{p.value}</a>}
          {p.owner ? ` · ${p.owner}` : ""} · {p.from}
        </div>
      )) : null}
    </div>
  );
}

function Listing({ page }) {
  const also = [...((page.also_seen || {}).phones || []), ...((page.also_seen || {}).emails || [])];
  return (
    <span title={`${page.why || ""}. The company's page on ${page.site}, not a website of its own.`}>
      <a href={page.url} target="_blank" rel="noreferrer" style={{ color: C.cobalt, overflowWrap: "anywhere" }}>Listed on {page.site}</a>{" "}
      <span style={{ fontSize: 11.5, color: page.confirmed ? C.green : C.slate }}>{page.confirmed ? "page confirmed" : "unconfirmed"}</span>
      {also.length ? <span style={{ ...small, display: "block" }}>Also on that page: {also.join(", ")}. Not added to the company. Use Find phone or Find email to pick it.</span> : null}
    </span>
  );
}

export function ContactCard({ c, contacts, points, busy, waiting, onPicked, onFind, onReveal, netBusy, onFindNetwork, onDropNetwork, socialPrice, msg }) {
  const extra = extraPoints(points, contacts, c.links);
  const others = extra.other;
  return (
    <Section title="Contact details" flush right={contacts.some((k) => k.closed) ? (
      <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy === "open"} title="Show the website, phone and email we hold. Free." onClick={onReveal}>{busy === "open" ? <Spinner size={12} /> : null} Reveal · free</button>
    ) : null}>
      {["email", "phone", "website"].map((kind, i) => {
        const k = contacts.find((x) => x.kind === kind);
        const Icon = ICON[kind];
        const found = k.value || k.closed ? [] : (c.pending || {})[kind] || [];
        const more = extra[kind].filter((p) => !found.some((o) => o.value === p.value));
        const listing = kind === "website" && !k.value && c.listing_page?.url ? c.listing_page : null;
        return (
          <div key={kind} data-reach={kind} style={line(i === 0)}>
            <Icon size={17} color={C.slate} aria-hidden="true" style={{ flex: "none" }} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 13.5, fontWeight: 500, overflowWrap: "anywhere" }}>
                {k.value ? <a href={k.href} target={kind === "website" ? "_blank" : undefined} rel="noreferrer" style={{ color: C.cobalt, textDecoration: "none" }}>{k.shown}</a>
                  : listing ? <Listing page={listing} />
                  : found.length ? <PendingPick companyId={c.id} kind={kind} options={found} onPicked={onPicked} />
                  : <span style={{ color: C.slate, fontWeight: 400 }}>{k.closed ? "We hold this" : k.missed && !waiting[kind] ? "Nothing confirmed" : "Not found yet"}</span>}
              </div>
              <div style={small} title={k.label}>{WORD[kind]}{k.value ? ` · ${k.source === "apollo" ? "business data" : k.sourceWord === "Google" ? "from Google" : k.sourceWord.toLowerCase()}` : ""}</div>
              <MoreValues kind={kind} items={more} />
            </div>
            {k.value ? <CopyButton value={k.value} what={kind === "phone" ? "phone number" : kind} /> : k.canFind && !found.length ? (
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ flex: "none" }} disabled={busy === kind} onClick={() => onFind(kind)}
                title={waiting[kind] ? "Check the closest matches and choose the right one" : `Look for this company's ${kind}. Charged only if one is found`}>
                {busy === kind ? <Spinner size={12} /> : <Search size={13} aria-hidden="true" />} {waiting[kind] ? "Check matches" : k.missed ? "Search again" : <>Find · <LookupCost /></>}
              </button>
            ) : null}
          </div>
        );
      })}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, padding: "14px 18px", borderTop: `1px solid ${C.borderLight}` }}>
        {Object.entries(NETS).map(([net, label]) => {
          const url = (c.links || {})[net];
          return (
            <span key={net} data-reach={net} style={{ display: "inline-flex", alignItems: "center" }}>
              {url ? (
                <>
                  <a href={url} target="_blank" rel="noreferrer" className="ui-btn ui-btn--secondary ui-btn--sm" title={`Open their ${label}`} style={{ textDecoration: "none" }}><Check size={13} color={C.green} aria-hidden="true" /> {NET_SHORT[net]}</a>
                  <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ padding: "0 7px", color: C.slate }} disabled={netBusy === net} aria-label={`Report the ${label} as wrong or broken`} title={`Wrong or broken? Remove this ${label} and never offer it again for this company`}
                    onClick={() => onDropNetwork(net)}>{netBusy === net ? <Spinner size={12} /> : <Flag size={13} />}</button>
                </>
              ) : (
                <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ borderStyle: "dashed", color: C.slate }} disabled={netBusy === net} aria-label={waiting[net] ? `Check ${label} matches` : `Find ${label}`} onClick={() => onFindNetwork(net)}
                  title={waiting[net] ? "Check the closest matches and choose the right one" : `Look for this company's ${label}${socialPrice ? `. ${socialPrice} if found` : ""}`}>
                  {netBusy === net ? <Spinner size={12} /> : <Search size={13} aria-hidden="true" />} {NET_SHORT[net]}{waiting[net] ? ": check matches" : ""}
                </button>
              )}
            </span>
          );
        })}
        {others.map((p) => <a key={p.id} href={p.href} target="_blank" rel="noreferrer" title={`${p.value} · ${p.from}`} style={{ ...small, color: C.cobalt, alignSelf: "center" }}>{p.title}</a>)}
      </div>
      {msg.text ? <div role="status" style={{ padding: "0 18px 14px" }}><Note error={msg.error}>{msg.text}</Note></div> : null}
    </Section>
  );
}

export function CompanyDetails({ c }) {
  return (
    <Section title="Company details">
      <FactList rows={[
        ["Reg. number", c.registration_number], ["Type", c.type], ["Incorporated", c.incorporated], ["Size", c.size],
        ["Industry", c.sic.map((s) => `${s.text} (${s.code})`).join("; ")],
        [addressRows(c)[0]?.[0] || "Address", c.address ? <>{c.address} <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(c.address)}`} target="_blank" rel="noreferrer" aria-label="Open the address in a map" title="Open the address in a map" style={{ color: C.cobalt }}><ExternalLink size={12} /></a></> : ""],
        ...addressRows(c).slice(1),
      ]} />
    </Section>
  );
}

// The stage, lists and campaigns, then what the person's own file said. A file value the contact card already shows is not repeated.
export function AccountCard({ c, onOpenJourney }) {
  const mine = c.mine || {};
  const marked = (field) => {
    const flags = mine.restricted || {};
    const same = String(mine[field] || "").trim().toLowerCase() === String(c.contact[field].value || "").trim().toLowerCase();
    if (!mine[field] || (same && !flags[field] && !flags[`web_${field}`])) return "";
    return <>{mine[field]}<FieldMark flags={mine.restricted} notes={mine.restricted_note} sources={mine.field_sources} field={field} /></>;
  };
  const campaigns = c.journeys.map((j) => (
    <button key={j.id} type="button" title={`Open the email campaign ${j.name}`} style={{ ...linkBtn, fontSize: 13, display: "block" }} onClick={() => onOpenJourney?.(j.id)}>{j.name} <span style={small}>· {j.person_status === "active" ? `step ${j.step}` : j.person_status}</span></button>
  ));
  const stage = (c.stage || "new").replace(/_/g, " ");
  return (
    <Section title="In your account">
      {!c.saved ? <div style={small}>Not saved yet. Save it to keep notes, lists and a history.</div> : null}
      <FactList rows={[
        ["Stage", c.saved ? stage[0].toUpperCase() + stage.slice(1) : ""],
        ["Lists", c.saved ? c.lists.join(", ") || "Not in a list" : ""],
        ["Campaigns", campaigns.length ? campaigns : c.saved ? "None yet" : ""],
        ["Added", c.mine ? [mine.added ? shortDate(mine.added) : "", mine.source ? originWords(mine.source) : "Saved by you"].filter(Boolean).join(" · ") : ""],
        ["Contact", mine.contact_name ? <>{[mine.contact_check?.suggest || mine.contact_name, mine.contact_title].filter(Boolean).join(" · ")}<CheckNameTag check={mine.contact_check?.suggest ? null : mine.contact_check} /></> : mine.contact_title],
        ["Your website", marked("website")], ["Your phone", marked("phone")], ["Your email", marked("email")],
        ["Your number", mine.registration_number && mine.registration_number !== c.registration_number ? mine.registration_number : ""],
        ...Object.entries(mine.custom || {}).filter(([, v]) => String(v || "").trim()),
        ["Check", mine.check?.verdict ? `${mine.check.verdict.replace(/_/g, " ")}${mine.check.reasons?.[0] ? ` · ${mine.check.reasons[0]}` : ""}` : ""],
        ...(mine.import_flags || []).map((f) => ["Warning", f.text, true]),
      ]} />
    </Section>
  );
}

// One officer: who they are, a way to find their email, and their own page.
export function OfficerRow({ c, o, first, found, onFindEmail, onOpen, detail = "" }) {
  const price = useLookupPrice();
  const f = personEmail(found, o);
  const paid = c.people.officers.some((x) => personEmail(found, x).email);
  const name = `${o.first_name} ${o.last_name}`.trim() || o.name;
  return (
    <div style={{ ...line(first), flexWrap: "wrap" }}>
      <Avatar name={name} size={36} />
      <div style={{ flex: "1 1 180px", minWidth: 0 }}>
        <div style={{ fontSize: 13.5, fontWeight: 600, color: C.ink, overflowWrap: "anywhere" }}>{name}</div>
        <div style={small}>{[o.role || "Officer", detail].filter(Boolean).join(" · ")}</div>
      </div>
      {o.reason ? <Pill tone={o.reason === "New in role" ? "green" : "slate"}>{o.reason}</Pill> : null}
      <NotesButton companyId={c.id} person={o.name} name={name} />
      {f.email ? <span style={{ fontSize: 13, fontWeight: 500, color: C.green, overflowWrap: "anywhere" }}>{f.email}{f.status ? <span style={small}> ({f.status})</span> : null}</span>
        : f.none ? <span style={small}>No email found. Nothing charged.</span>
        : (
          <>
            {f.error ? <span role="alert" style={{ ...small, color: C.red }}>{f.error}</span> : null}
            <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={f.busy} title={`Look for this person's work email. ${price || "Charged"} only if one is found`} onClick={() => onFindEmail(o)}>
              {f.busy ? <Spinner size={12} /> : <Mail size={13} aria-hidden="true" />} Find email · {paid ? "free" : <LookupCost />}
            </button>
          </>
        )}
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ color: C.cobalt }} aria-label={`Open ${name}'s profile`} onClick={() => onOpen(o)}>Open profile</button>
    </div>
  );
}

export function FilingsTab({ c }) {
  const due = [["Next accounts due", c.accounts?.next_due, Boolean(c.accounts?.overdue)], ["Next confirmation statement", c.confirmation?.next_due, false]].filter(([, v]) => v);
  const shownAbove = new Set(due.map(([, v]) => v));
  const rows = filingRows(c).filter((r) => !(/^Next /.test(r.label) && shownAbove.has(r.value)));
  return (
    <>
      {due.length ? (
        <Section title="Coming up">
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 200px), 1fr))", gap: 12 }}>
            {due.map(([label, value, overdue]) => {
              const days = daysUntil(value);
              return (
                <div key={label} style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: 14 }}>
                  <div style={small}>{label}</div>
                  <div style={{ fontSize: 16, fontWeight: 600, color: C.ink, margin: "2px 0 6px" }}>{value}</div>
                  {days == null && !overdue ? null : <Pill tone={overdue || days < 0 ? "red" : days <= 45 ? "amber" : "slate"}>{overdue ? "Overdue" : dueWords(days)}</Pill>}
                </div>
              );
            })}
          </div>
        </Section>
      ) : null}
      <Section title="From the register">
        {rows.length ? <FactList rows={rows.map((r) => [r.label, `${r.value}${r.note ? ` (${r.note})` : ""}`, r.warn])} /> : <div style={small}>{due.length ? "Nothing else is stored for this company." : "No filing dates are stored for this company."}</div>}
      </Section>
      {c.previous_names.length ? (
        <Section title="Previous names" sub={String(c.previous_names.length)}>
          {c.previous_names.map((p) => <div key={p.name} style={{ fontSize: 13.5 }}>{niceName(p.name)}{p.until ? <span style={small}> · until {p.until}</span> : null}</div>)}
        </Section>
      ) : null}
      <div style={small}>Company figures such as turnover and profit are not shown yet.</div>
    </>
  );
}
