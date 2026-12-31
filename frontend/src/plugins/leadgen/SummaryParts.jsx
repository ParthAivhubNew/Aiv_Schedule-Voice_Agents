import React, { useEffect, useState } from "react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { ArrowRight, Check, Copy, Globe, Mail, Newspaper, Phone, Target } from "lucide-react";
import { Spinner } from "../../app/Loader";
import { Avatar } from "./FindLeadsParts";
import { FitBadge } from "./FitParts";
import { nextTarget, summaryRows } from "./summaryLogic";
import { CheckNameTag } from "./accounts/accountParts";
import { AccessNotice } from "./AccessNotice";
import { isOutsideAccess } from "./accessLogic";
import { onCompanyChanged } from "../../api/companySync";
import { fromEnrich, noneAreRight, saveContactPick, waitingFor } from "./contactPicks";

// The Summary tab of the company drawer and the saved-company panel: the fit, who to contact, the best email and phone with where
// each came from, and the one next step.

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const CONTACTS = [["email", "Best email", Mail], ["phone", "Best phone", Phone], ["website", "Website", Globe]];
const SOURCE_NOTE = { Register: "from the register", Web: "from the web", "Your file": "from your file", "Found by us": "found by us" };
const sourceNote = (word) => SOURCE_NOTE[word] || (word ? word[0].toLowerCase() + word.slice(1) : "");

const siteOf = (u) => String(u).replace(/^https?:\/\/(www\.)?/, "").split("/")[0];

const asked = new Map(); // company id -> profile promise, so the tab asks the server once per company

// The company profile for one company, read once when the Summary tab is first shown for it.
export function useCompanyProfile(id, active) {
  const [state, setState] = useState({ id: "", data: null, error: "", denied: false });
  const [tick, setTick] = useState(0); // bumped after a pick, so the profile is read again
  useEffect(() => onCompanyChanged((d) => { if (id && (d.ids || []).includes(id)) { asked.delete(id); setTick((n) => n + 1); } }), [id]);
  useEffect(() => {
    if (!id || !active) return undefined;
    let live = true;
    if (!asked.has(id)) asked.set(id, api.companyProfile(id).then((r) => r.company || r));
    asked.get(id).then((data) => { if (live) setState({ id, data, error: "" }); }).catch((e) => { asked.delete(id); if (live) setState({ id, data: null, error: e.message || "Couldn't load the summary.", denied: isOutsideAccess(e) }); });
    return () => { live = false; };
  }, [id, active, tick]);
  const mine = state.id === id;
  return { profile: mine ? state.data : null, loading: Boolean(id && active && !(mine && (state.data || state.error))), error: mine ? state.error : "", denied: mine ? state.denied : false, reload: () => { asked.delete(id); setTick((n) => n + 1); } };
}

function NewsLine({ companyId }) {
  const [news, setNews] = useState({ id: "", data: null });
  useEffect(() => {
    if (!companyId) return undefined;
    let live = true;
    api.companyNews(companyId).then((r) => { if (live) setNews({ id: companyId, data: r }); }).catch(() => { if (live) setNews({ id: companyId, data: null }); });
    return () => { live = false; };
  }, [companyId]);
  const n = news.id === companyId ? news.data : null;
  if (!n || n.skipped || !n.headline) return null;
  return (
    <div style={card}><Row icon={Newspaper} label="Recent news" last>
      {n.url ? <a href={n.url} target="_blank" rel="noreferrer" style={{ color: C.textInk }}>{n.headline}</a> : <span>{n.headline}</span>}
      {n.source ? <span style={{ ...muted, fontSize: 12 }}>{n.source}</span> : null}
    </Row></div>
  );
}

const card = { border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface, overflow: "hidden" };

function Row({ icon: Icon, label, note = "", right = null, last = false, children }) {
  return (
    <div style={{ display: "flex", gap: 12, padding: "11px 14px", borderBottom: last ? 0 : `1px solid ${C.borderLight}`, alignItems: "center" }}>
      <span aria-hidden="true" style={{ flex: "none", width: 36, display: "inline-flex", justifyContent: "center", color: C.slate }}><Icon size={17} /></span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ ...text, fontSize: 14, fontWeight: 500, color: C.ink, display: "flex", gap: "4px 8px", flexWrap: "wrap", alignItems: "center", minWidth: 0 }}>{children}</div>
        <div style={{ ...muted, fontSize: 12, lineHeight: 1.4, marginTop: 1 }}>{[label, note].filter(Boolean).join(" · ")}</div>
      </div>
      {right}
    </div>
  );
}

function CopyButton({ value, what }) {
  const [done, setDone] = useState(false);
  useEffect(() => { if (!done) return undefined; const t = setTimeout(() => setDone(false), 1500); return () => clearTimeout(t); }, [done]);
  return (
    <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" aria-label={done ? "Copied" : `Copy the ${what}`} style={{ flex: "none", color: done ? C.green : C.slate }}
      onClick={() => navigator.clipboard?.writeText(value).then(() => setDone(true), () => {})}>{done ? <Check size={15} /> : <Copy size={15} />}</button>
  );
}

function Contact({ c, none }) {
  if (!c) return <span style={{ color: C.slateLight, fontWeight: 400 }}>{none}</span>;
  return <span style={{ overflowWrap: "anywhere" }}>{c.href ? <a href={c.href} target="_blank" rel="noreferrer" style={{ color: C.cobalt, textDecoration: "none" }}>{c.value.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "")}</a> : c.value}</span>;
}

// A lookup found matches nobody has chosen from yet: shown right here with a "Use this" button, never as "Not found yet".
export function PendingPick({ companyId, kind, options, onPicked }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const act = async (tag, save) => {
    setBusy(tag); setErr("");
    try {
      await save();
      asked.delete(companyId);
      onPicked?.();
    } catch (e) { setErr(e.message || "Couldn't save that. Try again."); } finally { setBusy(""); }
  };
  return (
    <div style={{ display: "grid", gap: 6, width: "100%" }}>
      <strong style={{ fontSize: 13 }}>{options.length} found · choose the right one</strong>
      {options.map((o) => (
        <div key={o.value} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ overflowWrap: "anywhere", flex: "1 1 130px", minWidth: 0 }}>{o.value}
            {(o.sources || []).length ? <span style={{ ...muted, display: "block", fontSize: 11.5 }}>Seen on {o.sources.slice(0, 2).map((u) => <a key={u} href={u} target="_blank" rel="noreferrer" style={{ color: C.cobalt, marginRight: 6 }}>{siteOf(u)}</a>)}</span> : null}
            {(o.reasons || []).length ? <span style={{ ...muted, display: "block", fontSize: 11.5, color: C.warningInk }}>{o.reasons.join(". ")}</span> : null}
          </span>
          {o.label ? <span style={{ ...muted, fontSize: 11.5 }}>{o.label}</span> : null}
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={Boolean(busy)} onClick={() => act(o.value, () => saveContactPick(companyId, kind, o))}>{busy === o.value ? <Spinner size={12} /> : null} Use this</button>
        </div>
      ))}
      {fromEnrich(options) ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ justifySelf: "start", marginLeft: -8 }} disabled={Boolean(busy)} onClick={() => act("none", () => noneAreRight(kind, options))}>{busy === "none" ? <Spinner size={12} /> : null} None of these</button> : null}
      {err ? <div role="alert" style={{ ...muted, color: C.red }}>{err}</div> : null}
    </div>
  );
}

// One button for finding a missing contact: our records, then the web, then a deep web search, then the check.
// profile: the server's company profile or null; account: the saved company or null; onGoTab switches the tab the next step points at.
// A contact our register holds but has not opened yet. "Held" with a Reveal button, the same as the Find Leads table; opening is free.
function HeldReveal({ kind, onReveal }) {
  const [busy, setBusy] = useState(false);
  return (
    <>
      <span style={{ color: C.slateLight }} title="We hold this. Use Reveal to show it">Held</span>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" disabled={busy} title={`Show the ${kind} we hold for this company. Free.`}
        onClick={async () => { setBusy(true); try { await onReveal(kind); } finally { setBusy(false); } }}>{busy ? <Spinner size={12} /> : null} Reveal</button>
    </>
  );
}

export function SummaryTab({ profile, account, loading, error, denied = false, onGoTab, companyId, onPicked, closed = null, onReveal = null }) {
  const rows = summaryRows({ profile, account });
  const next = rows.next;
  const target = nextTarget(next);
  const saved = Boolean(account);
  const icpSet = profile ? profile.icp_set : rows.fit != null;
  if (denied) return <div style={{ paddingTop: 6 }}><AccessNotice message={error} /></div>; // outside this account's areas: the notice replaces the content
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, paddingTop: 14 }}>
      {error ? <div role="alert" style={{ ...muted, color: C.red, padding: "8px 0" }}>{error}</div> : null}
      <section aria-label="Next step" style={{ borderRadius: 12, background: C.cobaltSoft, padding: "14px", display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ flex: "1 1 200px", minWidth: 0 }}>
          <div style={{ ...text, fontSize: 12, fontWeight: 600, color: C.cobaltDeep }}>Next step</div>
          <div style={{ ...text, fontSize: 15, fontWeight: 600, color: C.ink, marginTop: 2 }}>{next?.label || (loading ? "Reading…" : next?.why || "Nothing to do here")}</div>
          {next?.label ? <div style={{ ...muted, marginTop: 1 }}>{target && !saved ? "Save this company first, then you can do this here." : next.why}</div> : null}
        </div>
        {next?.label && target && saved ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" aria-label={`Open: ${next.label}`} title={next.why} onClick={() => onGoTab?.(target.tab)}>Open <ArrowRight size={14} aria-hidden="true" /></button> : null}
      </section>
      <section aria-label="Contact" style={card}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, padding: "14px", borderBottom: `1px solid ${C.borderLight}`, background: C.neutralBg }}>
          <Avatar name={rows.who?.name || "?"} size={36} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ ...text, fontSize: 15, fontWeight: 600, color: rows.who ? C.ink : C.slate, overflowWrap: "anywhere" }}>{rows.who?.name || (loading ? "Reading…" : "No named person yet")}<CheckNameTag check={rows.who?.check} /></div>
            <div style={{ ...muted, fontSize: 12.5 }}>{rows.who ? [rows.who.role, sourceNote(rows.who.source)].filter(Boolean).join(" · ") : "Who to contact"}</div>
          </div>
        </div>
        {CONTACTS.map(([k, label, icon], i) => {
          const waiting = rows[k] ? [] : waitingFor(k, { profile, account });
          const c = rows[k];
          return (
            <Row key={k} icon={icon} label={c?.company ? "Company email, not a personal one" : label} note={c ? [sourceNote(c.source), c.checked ? `checked ${c.checked}` : ""].filter(Boolean).join(" · ") : ""} last={i === CONTACTS.length - 1}
              right={c ? <CopyButton value={c.value} what={k === "phone" ? "phone number" : k} /> : null}>
              {waiting.length ? <PendingPick companyId={companyId} kind={k} options={waiting} onPicked={onPicked} />
                : !c && closed?.[k] && onReveal ? <HeldReveal kind={k} onReveal={onReveal} />
                : <Contact c={c} none={loading ? "Reading…" : "Not found yet"} />}
            </Row>
          );
        })}
      </section>
      <section aria-label="Fit" style={{ ...card, padding: "12px 14px", display: "flex", gap: 12, alignItems: "flex-start" }}>
        <span aria-hidden="true" style={{ flex: "none", width: 36, display: "inline-flex", justifyContent: "center", color: C.slate, paddingTop: 1 }}><Target size={17} /></span>
        <div style={{ flex: 1, minWidth: 0, ...text, fontSize: 13.5, color: C.slate }}>
          {rows.fit ? <FitBadge fit={rows.fit} /> : loading ? "Reading…" : icpSet ? "No fit score for this company yet" : "Set your ideal customer to see a fit score"}
          {rows.fit?.reasons?.length ? <ul style={{ ...muted, margin: "6px 0 0", paddingLeft: 18 }}>{rows.fit.reasons.map((x) => <li key={x}>{x}</li>)}</ul> : null}
        </div>
      </section>
      {companyId ? <NewsLine companyId={companyId} /> : null}
    </div>
  );
}
