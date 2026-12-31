import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { Loader } from "../../app/Loader";
import { notice } from "../../utils/notice";
import { ActionMenu } from "./ActionMenu";
import { NextLine, StatStrip } from "./StatStrip";
import { crmItems, dayWords, dealNext, isLate, money, pipelineColumns, reportStats, wonFrom } from "./dealsLogic";

const muted = { fontSize: 12.5, color: C.slate, lineHeight: 1.5, margin: 0 };
const NO_DRAFT = { lead_id: "", value: "", close_date: "" };
const CRM_HELP = "One way, from here to your CRM: your saved companies, their contacts, your deals and activity. Records sent before are updated, not added again.";

const CSS = `
.dl-board { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; }
.dl-col { min-width: 0; padding: 12px; border-radius: 10px; background: var(--ui-sunken); border: 1px solid ${C.borderLight}; display: grid; gap: 10px; align-content: start; }
.dl-col h2 { display: flex; justify-content: space-between; gap: 8px; margin: 0; padding: 0 4px; font-size: 14px; font-weight: 600; color: ${C.ink}; }
.dl-card { min-width: 0; padding: 12px 14px; border: 1px solid var(--ui-line); border-radius: 10px; background: var(--ui-surface); display: grid; gap: 8px; }
.dl-name { all: unset; cursor: pointer; font-weight: 600; font-size: 13.5px; color: ${C.ink}; overflow-wrap: anywhere; }
.dl-name:hover { color: var(--ui-accent); text-decoration: underline; }
.dl-name:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; border-radius: 4px; }
.dl-add { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; padding: 16px; border: 1px solid var(--ui-line); border-radius: 12px; background: var(--ui-surface); }
.dl-add label { display: grid; gap: 4px; font-size: 12.5px; color: ${C.slate}; min-width: 0; }
.dl-add .ui-input { width: 100%; min-height: 40px; }
@media (min-width: 1100px) { .dl-col { min-height: 320px; } }
`;

export function AddDeal({ accounts, draft, setDraft, busy, onSave, onCancel }) {
  const set = (k) => (e) => setDraft({ ...draft, [k]: e.target.value });
  return (
    <form className="dl-add" aria-label="Add a deal" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <label style={{ flex: "2 1 220px" }}>Company
        <select autoFocus className="ui-input" value={draft.lead_id} onChange={set("lead_id")}>
          <option value="">Pick a saved company</option>
          {accounts.slice(0, 500).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
      </label>
      <label style={{ flex: "1 1 120px" }}>Value (£)<input className="ui-input" type="number" min="0" step="any" value={draft.value} onChange={set("value")} /></label>
      <label style={{ flex: "1 1 150px" }}>Expected close<input className="ui-input" type="date" value={draft.close_date} onChange={set("close_date")} /></label>
      <span style={{ display: "flex", gap: 8 }}>
        <button type="submit" className="ui-btn ui-btn--primary" disabled={busy || !draft.lead_id}>Save deal</button>
        <button type="button" className="ui-btn ui-btn--ghost" onClick={onCancel}>Cancel</button>
      </span>
    </form>
  );
}

export function DealBoard({ deals, stages, busy, onMove, onOpenLead, now }) {
  const columns = useMemo(() => pipelineColumns(deals, stages), [deals, stages]);
  return (
    <div className="dl-board">
      {columns.map((col) => (
        <section key={col.id} className="dl-col" aria-label={col.label}>
          <h2>{col.label}<span style={{ ...muted, fontWeight: 400, whiteSpace: "nowrap" }}>{col.deals.length} · {money(col.value)}</span></h2>
          {col.deals.map((d) => {
            const name = d.company || d.name;
            const late = isLate(d, now);
            return (
              <article key={d.id} className="dl-card">
                <button type="button" className="dl-name" title="Open this company" onClick={() => onOpenLead?.(d.lead_id)}>{name}</button>
                <span style={muted}>{money(d.value)}{d.source === "meeting" ? " · from a meeting" : ""}
                  {d.close_date ? <span style={{ display: "block", color: late ? C.red : undefined }}>{late ? "Was due" : "Expected close"} {dayWords(d.close_date)}</span> : null}</span>
                <select className="ui-input" value={d.stage} disabled={busy} aria-label={`Stage of ${name}`} onChange={(e) => onMove(d.id, e.target.value)} style={{ width: "100%", height: 36 }}>
                  {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </article>
            );
          })}
          {!col.deals.length ? <p style={{ ...muted, padding: "0 4px" }}>Nothing here yet.</p> : null}
        </section>
      ))}
    </div>
  );
}

export function DealsView({ accounts = [], accountsLoading = false, onOpenLead, onFind }) {
  const [deals, setDeals] = useState([]);
  const [stages, setStages] = useState([]);
  const [report, setReport] = useState(null);
  const [crm, setCrm] = useState([]);
  const [state, setState] = useState("loading"); // loading, ready or failed (nothing has loaded yet)
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState(NO_DRAFT);

  const load = useCallback(async () => {
    try {
      const [d, r, c] = await Promise.all([api.deals(), api.dealReport(90), api.crmStatus()]);
      setDeals(d.deals); setStages(d.stages); setReport(r); setCrm(c.providers || []); setState("ready");
    } catch (e) { notice(e.message || "Couldn't load deals. Try again."); setState((s) => (s === "ready" ? s : "failed")); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const m = /[?&]crm=(connected|failed)/.exec(window.location.search);
    if (m) notice(m[1] === "connected" ? "CRM connected. Open Send to CRM to send your records." : "The CRM wasn't connected. Try again.");
  }, []);

  const act = async (fn, ok) => {
    setBusy(true);
    try { await fn(); if (ok) notice(ok); await load(); } catch (e) { notice(e.message || "That didn't work. Try again."); } finally { setBusy(false); }
  };
  const save = () => act(async () => {
    await api.dealAdd({ lead_id: draft.lead_id, value: Number(draft.value) || 0, close_date: draft.close_date || null });
    setDraft(NO_DRAFT); setAdding(false);
  }, "Deal added.");
  const onCrm = (what, provider) => {
    if (what === "connect") act(async () => { const r = await api.crmConnect(provider); window.location.href = r.url; });
    else if (what === "disconnect") act(() => api.crmDisconnect(provider), "Disconnected.");
    else act(async () => { const r = await api.crmSync(provider); notice(`Sent: ${Object.entries(r.sent).map(([k, v]) => `${v} ${k}`).join(", ") || "nothing new"}.`); });
  };

  if (state === "loading") return <div style={{ minHeight: "40vh", display: "grid", placeItems: "center" }}><Loader label="Loading your deals" /></div>;
  if (state === "failed") return <NextLine what="Your deals couldn't be loaded." button="Try again" onGo={() => { setState("loading"); load(); }} />;

  const next = adding || (!deals.length && accountsLoading) ? null : dealNext(deals, accounts.length);
  const go = () => (next.go === "add" ? setAdding(true) : next.go === "find" ? onFind?.() : onOpenLead?.(next.leadId));
  const usable = crm.filter((p) => p.configured);
  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16, fontFamily: FONT_BODY }}>
      <style>{CSS}</style>
      <div style={{ display: "flex", alignItems: "center", gap: "8px 12px", flexWrap: "wrap" }}>
        <p style={{ ...muted, flex: "1 1 260px" }}>A meeting booked with a saved company opens a deal by itself.</p>
        <ActionMenu label="Send to CRM" title={CRM_HELP} className="ui-btn ui-btn--ghost" items={crmItems(crm, onCrm, busy)} />
        <button type="button" className={next?.go === "add" ? "ui-btn ui-btn--secondary" : "ui-btn ui-btn--primary"} aria-expanded={adding} disabled={adding} onClick={() => setAdding(true)}><Plus size={15} aria-hidden="true" /> Add deal</button>
      </div>
      {adding ? <AddDeal accounts={accounts} draft={draft} setDraft={setDraft} busy={busy} onSave={save} onCancel={() => { setAdding(false); setDraft(NO_DRAFT); }} /> : null}
      {next ? <NextLine what={next.what} why={next.why} button={next.button} onGo={go} /> : null}
      {report ? <StatStrip label="Deals in numbers" items={reportStats(report)} note={wonFrom(report)} min={140} /> : null}
      <DealBoard deals={deals} stages={stages} busy={busy} onOpenLead={onOpenLead} onMove={(id, stage) => act(() => api.dealEdit(id, { stage }), "Moved.")} />
      {usable.length ? (
        <p style={muted}>Send to CRM is {CRM_HELP[0].toLowerCase()}{CRM_HELP.slice(1)}
          {usable.filter((p) => p.last_sync).map((p) => <span key={p.provider} style={{ display: "block" }}>{p.name}: last sent {new Date(p.last_sync.at).toLocaleString()}{p.last_sync.failed ? ` · ${p.last_sync.failed} failed` : ""}</span>)}
        </p>
      ) : null}
    </div>
  );
}
