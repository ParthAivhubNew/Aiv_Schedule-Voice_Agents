import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";
import { card, input, btn } from "../../app/ui";
import { notice } from "../../utils/notice";
import { money, pipelineColumns, sourceWord } from "./dealsLogic";

const small = { fontSize: 12.5, color: C.slate };
const head = { fontSize: 15, fontWeight: 700, margin: "0 0 8px" };

export function DealsView({ accounts = [], onOpenLead }) {
  const [deals, setDeals] = useState([]);
  const [stages, setStages] = useState([]);
  const [report, setReport] = useState(null);
  const [crm, setCrm] = useState([]);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState({ lead_id: "", value: "", close_date: "" });

  const load = useCallback(async () => {
    try {
      const [d, r, c] = await Promise.all([api.deals(), api.dealReport(90), api.crmStatus()]);
      setDeals(d.deals); setStages(d.stages); setReport(r); setCrm(c.providers || []);
    } catch (e) { notice(e.message || "Couldn't load deals. Try again."); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const m = /[?&]crm=(connected|failed)/.exec(window.location.search);
    if (m) notice(m[1] === "connected" ? "CRM connected. Press Send now to sync." : "The CRM wasn't connected. Try again.");
  }, []);

  const act = async (fn, ok) => {
    setBusy(true);
    try { await fn(); if (ok) notice(ok); await load(); } catch (e) { notice(e.message || "That didn't work. Try again."); } finally { setBusy(false); }
  };
  const columns = useMemo(() => pipelineColumns(deals, stages), [deals, stages]);

  return (
    <div style={{ display: "grid", gap: 16, fontFamily: FONT_BODY }}>
      {report ? (
        <section style={{ ...card, padding: 16, display: "flex", gap: 24, flexWrap: "wrap" }}>
          <div><div style={small}>Open pipeline</div><strong style={{ fontSize: 20 }}>{money(report.open_value)}</strong></div>
          <div><div style={small}>Won (last {report.days} days)</div><strong style={{ fontSize: 20 }}>{money(report.won_value)}</strong> <span style={small}>{report.won} deals</span></div>
          <div><div style={small}>Win rate</div><strong style={{ fontSize: 20 }}>{report.win_rate == null ? "–" : `${report.win_rate}%`}</strong></div>
          <div><div style={small}>Average days to win</div><strong style={{ fontSize: 20 }}>{report.avg_days_to_win == null ? "–" : report.avg_days_to_win}</strong></div>
          {report.won_by_source.length ? <div style={{ ...small, alignSelf: "end" }}>Won from: {report.won_by_source.map((s) => `${sourceWord(s.source)} ${money(s.value)}`).join(" · ")}</div> : null}
        </section>
      ) : null}

      <section style={{ ...card, padding: 16 }}>
        <h3 style={head}>Add a deal</h3>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          <select style={{ ...input, minWidth: 220 }} value={draft.lead_id} onChange={(e) => setDraft({ ...draft, lead_id: e.target.value })} aria-label="Company">
            <option value="">Pick a saved company</option>
            {accounts.slice(0, 500).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          <input style={{ ...input, width: 120 }} type="number" min="0" placeholder="Value (£)" value={draft.value} onChange={(e) => setDraft({ ...draft, value: e.target.value })} />
          <input style={input} type="date" value={draft.close_date} onChange={(e) => setDraft({ ...draft, close_date: e.target.value })} aria-label="Expected close date" />
          <button type="button" style={btn(true, busy || !draft.lead_id)} disabled={busy || !draft.lead_id}
            onClick={() => act(async () => { await api.dealAdd({ lead_id: draft.lead_id, value: Number(draft.value) || 0, close_date: draft.close_date || null }); setDraft({ lead_id: "", value: "", close_date: "" }); }, "Deal added.")}>Add deal</button>
        </div>
        <p style={small}>A meeting booked with a saved company opens a deal by itself.</p>
      </section>

      <section style={{ display: "grid", gridTemplateColumns: `repeat(${Math.max(columns.length, 1)}, minmax(200px, 1fr))`, gap: 12, overflowX: "auto" }}>
        {columns.map((col) => (
          <div key={col.id} style={{ ...card, padding: 12, display: "grid", gap: 8, alignContent: "start" }}>
            <div style={{ display: "flex", justifyContent: "space-between" }}><strong>{col.label}</strong><span style={small}>{col.deals.length} · {money(col.value)}</span></div>
            {col.deals.map((d) => (
              <div key={d.id} style={{ border: `1px solid ${C.borderLight}`, borderRadius: 8, padding: 8, display: "grid", gap: 4 }}>
                <button type="button" style={{ all: "unset", cursor: "pointer", fontWeight: 600, fontSize: 13 }} onClick={() => onOpenLead?.(d.lead_id)}>{d.company || d.name}</button>
                <span style={small}>{money(d.value)}{d.close_date ? ` · close ${d.close_date}` : ""}{d.source === "meeting" ? " · from a meeting" : ""}</span>
                <select style={{ ...input, padding: "4px 6px" }} value={d.stage} disabled={busy} aria-label="Stage" onChange={(e) => act(() => api.dealEdit(d.id, { stage: e.target.value }), "Moved.")}>
                  {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
            ))}
          </div>
        ))}
      </section>

      <section style={{ ...card, padding: 16 }}>
        <h3 style={head}>Send to your CRM</h3>
        <p style={small}>One way, from here to your CRM: your saved companies, their contacts, your deals and activity. Records sent before are updated, not added again.</p>
        <div style={{ display: "grid", gap: 8, marginTop: 8 }}>
          {crm.map((p) => (
            <div key={p.provider} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <strong style={{ minWidth: 100 }}>{p.name}</strong>
              {!p.configured ? <span style={small}>Not available yet</span> : p.connected ? (
                <>
                  <button type="button" style={btn(true, busy)} disabled={busy} onClick={() => act(async () => { const r = await api.crmSync(p.provider); notice(`Sent: ${Object.entries(r.sent).map(([k, v]) => `${v} ${k}`).join(", ") || "nothing new"}.`); })}>Send now</button>
                  <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => act(() => api.crmDisconnect(p.provider), "Disconnected.")}>Disconnect</button>
                  {p.last_sync ? <span style={small}>Last sent {new Date(p.last_sync.at).toLocaleString()}{p.last_sync.failed ? ` · ${p.last_sync.failed} failed` : ""}</span> : null}
                </>
              ) : <button type="button" style={btn(false, busy)} disabled={busy} onClick={() => act(async () => { const r = await api.crmConnect(p.provider); window.location.href = r.url; })}>Connect</button>}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
