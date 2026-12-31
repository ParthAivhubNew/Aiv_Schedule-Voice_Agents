import React, { useEffect, useState } from "react";
import { CardsSkeleton } from "../../../app/Loader";
import { Pager } from "../../../components/Pager";
import { C } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { card, muted, text } from "./adminUi";
import { filterWords, resultWords } from "./searchLogLogic";

const th = { ...muted, fontSize: 11.5, fontWeight: 600, textAlign: "left", padding: "8px 12px", whiteSpace: "nowrap" };
const td = { ...text, fontSize: 13, color: C.textInk, padding: "8px 12px", borderTop: `1px solid ${C.borderLight}`, whiteSpace: "nowrap" };
const num = (n) => (n || 0).toLocaleString();
export const PAGE_SIZES = [10, 25, 50];

function ByPerson() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  useEffect(() => {
    let live = true;
    setError("");
    setPage(1);
    api.getAuditSummary(days).then((r) => live && setData(r), (e) => live && setError(e.message || "The summary could not be loaded."));
    return () => { live = false; };
  }, [days]);
  return (
    <div style={{ display: "grid", gap: 8 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <span style={{ ...text, fontSize: 14, fontWeight: 600, color: C.textInk }}>By person</span>
        <select className="ui-input" aria-label="Period" style={{ width: "auto", height: 32 }} value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </select>
      </div>
      {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
      {!data && !error ? <CardsSkeleton count={1} label="Loading the summary" /> : null}
      {data && !data.people.length ? <div style={muted}>Nothing recorded in this period.</div> : null}
      {data && data.people.length ? (
        <div style={{ ...card, overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 640 }}>
            <thead><tr>{["Person", "Searches", "Companies revealed", "Exports", "Rows exported", "Credits used", "Today", "Last active"].map((h) => <th key={h} style={th}>{h}</th>)}</tr></thead>
            <tbody>
              {data.people.slice((page - 1) * size, page * size).map((p) => (
                <tr key={p.userId || "none"} data-person={p.userId}>
                  <td style={{ ...td, fontWeight: 600 }}>{p.name}</td>
                  <td style={td}>{num(p.searches)}</td>
                  <td style={td}>{num(p.reveals)}</td>
                  <td style={td}>{num(p.exports)}</td>
                  <td style={td}>{num(p.exportedRows)}</td>
                  <td style={td}>{num(p.credits)}{p.monthlyCap != null ? <span style={{ ...muted, fontSize: 11 }}> of {num(p.monthlyCap)}/month</span> : null}</td>
                  <td style={td}>{num(p.creditsToday)}{p.dailyCap != null ? <span style={{ ...muted, fontSize: 11 }}> of {num(p.dailyCap)}/day</span> : null}</td>
                  <td style={{ ...td, ...muted }}>{p.lastAt ? new Date(p.lastAt).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager page={page} size={size} total={data.people.length} shown={data.people.slice((page - 1) * size, page * size).length}
            onPage={setPage} sizes={PAGE_SIZES} onSize={(n) => { setSize(n); setPage(1); }} unit="People" />
        </div>
      ) : null}
    </div>
  );
}

export function SearchLog() {
  const [rows, setRows] = useState(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    setBusy(true);
    api.getSearchLog(page, size)
      .then((r) => { if (!live) return; setRows(r.searches || []); setTotal(Number(r.total) || (r.searches || []).length); setError(""); })
      .catch((e) => { if (!live) return; setError(e.message || "The search log could not be loaded."); setRows((old) => old || []); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [page, size]);
  return (
    <div style={{ display: "grid", gap: 12 }}>
      <ByPerson />
      <span style={{ ...text, fontSize: 14, fontWeight: 600, color: C.textInk }}>Recent searches</span>
      {error ? <div role="alert" style={{ ...muted, color: C.red }}>{error}</div> : null}
      {rows === null ? <CardsSkeleton count={2} label="Loading the search log" /> : null}
      {rows && !rows.length && !error ? <div style={muted}>No searches yet.</div> : null}
      {rows && rows.length ? (
        <div style={{ ...card, overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 560 }}>
            <thead><tr>{["Search", "Person", "Found", "When"].map((h) => <th key={h} scope="col" style={th}>{h}</th>)}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td style={{ ...td, whiteSpace: "normal", overflowWrap: "anywhere" }}>
                    {r.target || (r.action === "search.find" ? "Find Leads search" : "(no text)")}
                    {filterWords(r.detail) ? <span style={{ ...muted, fontSize: 12, display: "block" }}>{filterWords(r.detail)}</span> : null}
                  </td>
                  <td style={td}>{r.actor_name || "Someone"}</td>
                  <td style={td}>{resultWords(r.detail)}</td>
                  <td style={{ ...td, ...muted }}>{r.at ? new Date(r.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager page={page} size={size} total={total} shown={rows.length} busy={busy}
            onPage={setPage} sizes={PAGE_SIZES} onSize={(n) => { setSize(n); setPage(1); }} unit="Searches" />
        </div>
      ) : null}
    </div>
  );
}
