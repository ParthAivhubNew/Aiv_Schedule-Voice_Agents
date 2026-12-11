import React, { useCallback, useEffect, useState } from "react";
import { C } from "../tokens";
import { adminApi } from "./adminApi";
import { Note, Table, btn, cell, fmt, heading, input, mono } from "./ui";

const usd = (n) => `$${Number(n || 0).toFixed(2)}`;
const DIFF = (now, before) => (before > 0 ? `${now >= before ? "+" : ""}${Math.round(((now - before) / before) * 100)}% vs last month` : "no data last month");

function Stat({ label, value, sub }) {
  return (
    <div style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: "10px 14px", minWidth: 150, background: C.surface }}>
      <div style={{ fontSize: 12, color: C.slate }}>{label}</div>
      <div style={{ fontSize: 20, fontWeight: 700, color: C.textInk }}>{value}</div>
      {sub ? <div style={{ fontSize: 11.5, color: C.slate }}>{sub}</div> : null}
    </div>
  );
}

function Split({ title, rows, nameKey }) {
  return (
    <div style={{ flex: "1 1 320px", minWidth: 280 }}>
      <div style={{ fontSize: 12.5, fontWeight: 600, color: C.slate, margin: "10px 0 4px" }}>{title}</div>
      <Table head={[title.replace(/^By /, ""), "Calls", "Cost"]} minWidth={0}>
        {rows.length ? rows.map((r) => (
          <tr key={r[nameKey]}><td style={cell}>{r[nameKey]}</td><td style={{ ...cell, ...mono }}>{fmt(r.calls)}</td><td style={{ ...cell, ...mono }}>{usd(r.costUsd)}</td></tr>
        )) : <tr><td style={{ ...cell, color: C.slate }} colSpan={3}>Nothing this month.</td></tr>}
      </Table>
    </div>
  );
}

export function ProviderUsage() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [provider, setProvider] = useState("google_places");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    setError("");
    try { setData(await adminApi.providerUsage(provider, month)); } catch (e) { setError(e.message); }
    setBusy(false);
  }, [provider, month]);
  useEffect(() => { load(); }, [load]);

  const peak = Math.max(1, ...(data?.byDay || []).map((d) => d.calls));
  return (
    <>
      <div style={{ ...heading, display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <span>Provider usage</span>
        <select aria-label="Provider" value={provider} onChange={(e) => setProvider(e.target.value)} style={{ ...input, width: "auto" }}>
          {[...new Set(["google_places", ...(data?.providers || []).map((p) => p.provider)])].map((id) => <option key={id} value={id}>{id === "google_places" ? "Google Places" : id}</option>)}
        </select>
        <input type="month" aria-label="Month" value={month} onChange={(e) => setMonth(e.target.value)} style={input} />
        <button type="button" style={btn(false, busy)} disabled={busy} onClick={load}>Refresh</button>
      </div>
      <div style={{ fontSize: 12.5, color: C.slate, marginBottom: 8 }}>
        What was asked of this provider and what it cost us at each day's price, from the call log. Answers reused from the saved copy are not calls, so they are not counted.
      </div>
      <Note error={!!error}>{error}</Note>
      {data ? (
        <>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <Stat label={`Calls in ${data.month}`} value={fmt(data.calls)} sub={DIFF(data.calls, data.previous.calls)} />
            <Stat label="Cost (USD)" value={usd(data.costUsd)} sub={data.unitUsd ? `${DIFF(data.costUsd, data.previous.costUsd)} · list price $${data.unitUsd} per ${data.unit}` : DIFF(data.costUsd, data.previous.costUsd)} />
            <Stat label="Found / nothing / failed" value={`${fmt(data.found)} / ${fmt(data.none)} / ${fmt(data.errors)}`} sub={data.calls ? `${Math.round((data.found / data.calls) * 100)}% found` : ""} />
            <Stat label="Average answer time" value={`${fmt(data.avgMs)} ms`} sub={data.lastAt ? `last call ${new Date(data.lastAt).toLocaleString()}` : "no calls yet"} />
          </div>
          {data.unpriced ? <Note error>{`${fmt(data.unpriced)} calls have no price set, so their cost shows as $0. Set the price on Balances → Model Pricing.`}</Note> : null}
          <div style={{ fontSize: 12.5, fontWeight: 600, color: C.slate, margin: "14px 0 4px" }}>Calls per day</div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 3, height: 64, overflowX: "auto" }} role="img" aria-label="Calls per day">
            {data.byDay.length ? data.byDay.map((d) => (
              <div key={d.day} title={`${d.day}: ${d.calls} calls, ${usd(d.costUsd)}`} style={{ width: 14, flex: "0 0 14px", height: `${Math.max(4, (d.calls / peak) * 100)}%`, background: C.cobalt, borderRadius: 3 }} />
            )) : <span style={{ fontSize: 12, color: C.slate }}>No calls this month.</span>}
          </div>
          <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
            <Split title="By call type" rows={data.byOp} nameKey="op" />
            <Split title="By feature" rows={data.byFeature} nameKey="feature" />
            <Split title="By client" rows={data.byOrg} nameKey="org" />
            <Split title="By person" rows={data.byPerson} nameKey="person" />
          </div>
        </>
      ) : null}
    </>
  );
}
