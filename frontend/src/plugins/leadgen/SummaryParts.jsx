import React, { useEffect, useState } from "react";
import { C, FONT_BODY } from "../../tokens";
import { api } from "../../api/apiClient";
import { Check, Copy } from "lucide-react";
import { Spinner } from "../../app/Loader";
import { FitBadge } from "./FitParts";
import { nextMove, summaryRows } from "./summaryLogic";
import { CheckNameTag } from "./accounts/accountParts";
import { AccessNotice } from "./AccessNotice";
import { isOutsideAccess } from "./accessLogic";
import { navigateHash } from "../../utils/route";
import { onCompanyChanged } from "../../api/companySync";
import { fromEnrich, noneAreRight, saveContactPick, waitingFor } from "./contactPicks";

// The Summary tab of the company drawer and the saved-company panel: the fit, who to contact, the best email and phone with where
// each came from, and the one next step.

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const CONTACTS = [["email", "Email"], ["phone", "Phone"], ["website", "Website"]];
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
    <Row label="Recent news" note={n.source || ""}>
      {n.url ? <a href={n.url} target="_blank" rel="noreferrer" style={{ color: C.textInk }}>{n.headline}</a> : <span>{n.headline}</span>}
    </Row>
  );
}

// One line of the Summary: what it is on the left, the answer with where it came from on the right.
export function Row({ label, note = "", right = null, children }) {
  return (
    <div style={{ display: "flex", gap: 12, padding: "10px 0", borderBottom: `1px solid ${C.borderLight}`, alignItems: "center" }}>
      <span style={{ ...muted, fontSize: 13, flex: "none", width: 92, alignSelf: "flex-start", paddingTop: 1 }}>{label}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ ...text, fontSize: 13.5, fontWeight: 500, color: C.ink, display: "flex", gap: "4px 8px", flexWrap: "wrap", alignItems: "center", minWidth: 0 }}>{children}</div>
        {note ? <div style={{ ...muted, fontSize: 12, lineHeight: 1.4, marginTop: 1 }}>{note}</div> : null}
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

// quietNext: a person is open above with their own main button, so this one is not green.
// onSave: saves a company that is not saved yet. campaign: the email campaign it is in. onCampaign(open): open that campaign, or the menu to add it to one.
export function SummaryTab({ profile, account, loading, error, denied = false, onGoTab, companyId, onPicked, closed = null, onReveal = null, onSave = null, campaign = null, onCampaign = null, quietNext = false }) {
  const [saving, setSaving] = useState(false);
  const rows = summaryRows({ profile, account });
  const move = nextMove({ next: rows.next, saved: Boolean(account), canSave: Boolean(onSave), campaign, loading });
  const icpSet = profile ? profile.icp_set : rows.fit != null;
  if (denied) return <div style={{ paddingTop: 6 }}><AccessNotice message={error} /></div>; // outside this account's areas: the notice replaces the content
  const go = async () => {
    if (move.act === "save") { setSaving(true); try { await onSave(); } finally { setSaving(false); } }
    else if (move.act === "tab" || !onCampaign) onGoTab?.(move.tab || "activity");
    else onCampaign(move.act === "campaign");
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", paddingTop: 14 }}>
      {error ? <div role="alert" style={{ ...muted, color: C.red, padding: "0 0 12px" }}>{error}</div> : null}
      <section aria-label="Next step" style={{ borderRadius: 10, background: C.cobaltSoft, padding: "12px 14px", marginBottom: 6, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ flex: "1 1 200px", minWidth: 0 }}>
          <div style={{ ...text, fontSize: 14, fontWeight: 600, color: C.ink }}>{move.act ? `Next: ${move.title.charAt(0).toLowerCase()}${move.title.slice(1)}` : move.title}</div>
          {move.why ? <div style={{ ...muted, marginTop: 1 }}>{move.why}</div> : null}
        </div>
        {move.button ? <button type="button" className={`ui-btn ui-btn--${quietNext ? "secondary" : "primary"} ui-btn--sm`} disabled={saving} aria-label={`${move.button}: ${move.title}`} title={move.why} onClick={go}>{saving ? <Spinner size={12} /> : null}{move.button}</button> : null}
      </section>
      <Row label="Contact" note={rows.who ? [rows.who.role, sourceNote(rows.who.source)].filter(Boolean).join(" · ") : ""}>
        {rows.who ? <span style={{ overflowWrap: "anywhere" }}>{rows.who.name}<CheckNameTag check={rows.who.check} /></span> : <span style={{ color: C.slateLight, fontWeight: 400 }}>{loading ? "Reading…" : "No named person yet"}</span>}
      </Row>
      {CONTACTS.map(([k, label]) => {
        const waiting = rows[k] ? [] : waitingFor(k, { profile, account });
        const c = rows[k];
        return (
          <Row key={k} label={c?.company ? "Company email, not a personal one" : label} note={c ? [sourceNote(c.source), c.checked ? `checked ${c.checked}` : ""].filter(Boolean).join(" · ") : ""}
            right={c ? <CopyButton value={c.value} what={k === "phone" ? "phone number" : k} /> : null}>
            {waiting.length ? <PendingPick companyId={companyId} kind={k} options={waiting} onPicked={onPicked} />
              : !c && closed?.[k] && onReveal ? <HeldReveal kind={k} onReveal={onReveal} />
              : <Contact c={c} none={loading ? "Reading…" : "Not found yet"} />}
          </Row>
        );
      })}
      <Row label="Fit score">
        {rows.fit ? <FitBadge fit={rows.fit} /> : loading ? <span style={{ color: C.slateLight, fontWeight: 400 }}>Reading…</span> : icpSet ? <span style={{ color: C.slateLight, fontWeight: 400 }}>No score for this company yet</span>
          : <button type="button" className="ui-link" title="Say who your best customers are, and every company gets a score" onClick={() => navigateHash("#/leadgen/business")}>Set your ideal customer to see it</button>}
        {rows.fit?.reasons?.length ? <ul style={{ ...muted, fontWeight: 400, margin: 0, paddingLeft: 18, flexBasis: "100%" }}>{rows.fit.reasons.map((x) => <li key={x}>{x}</li>)}</ul> : null}
      </Row>
      {companyId ? <NewsLine companyId={companyId} /> : null}
    </div>
  );
}
