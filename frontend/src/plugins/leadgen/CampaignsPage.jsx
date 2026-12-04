import React, { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { Pill } from "../../app/ui";
import { api } from "../../api/apiClient";
import { Pager } from "../../components/Pager";
import { askConfirm } from "./Dialogs";
import { CSS as TABLE_CSS } from "./ListsAdmin";
import { LIST_FILTERS, inListFilter, lastColumn, listTotals, progressOf, statusOf } from "./campaignListLogic";

// The Campaigns page: four totals, the filter tabs and one row per campaign. A row opens the campaign.

const css = `
.cp-tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.cp-tile { background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: 14px; padding: 14px 16px; display: grid; gap: 4px; }
.cp-tile b { font-size: 26px; font-weight: 700; color: ${C.ink}; line-height: 1.1; }
.cp-tabs { display: inline-flex; height: 36px; box-sizing: border-box; background: var(--ui-sunken); border: 1px solid var(--ui-line); border-radius: 10px; padding: 3px; gap: 3px; max-width: 100%; overflow-x: auto; align-self: flex-start; justify-self: start; width: fit-content; }
.cp-tab { border: none; cursor: pointer; border-radius: 7px; padding: 0 12px; font: 600 13px ${FONT_BODY}; display: inline-flex; align-items: center; gap: 6px; background: transparent; color: var(--ui-muted); white-space: nowrap; }
.cp-tab[aria-pressed="true"] { background: ${C.surface}; color: var(--ui-ink); box-shadow: 0 1px 3px rgba(0,0,0,.12); }
.cp-tab:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 1px; }
.cp-bar { height: 6px; border-radius: 3px; background: ${C.paperSoft}; overflow: hidden; }
.cp-bar > span { display: block; height: 100%; background: var(--ui-accent); }
@media (max-width: 900px) { .cp-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.cp-tr { cursor: pointer; }
.cp-tr:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: -2px; }
`;

const PAGE_SIZES = [7, 10, 25, 50]; // seven campaigns to a page

export function CampaignsPage({ journeys, filter, setFilter, onOpen, onNew, onChanged = () => {} }) {
  const shown = journeys.filter((j) => inListFilter(j, filter));
  const t = listTotals(shown); // the same campaigns the table pages through, so the tiles match its Sent and Replied columns
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  useEffect(() => { setPage(1); setPicked(new Set()); }, [filter, size]);
  const at = Math.min(page, Math.max(1, Math.ceil(shown.length / size)));
  const rows = shown.slice((at - 1) * size, at * size);
  const tickedHere = rows.filter((j) => picked.has(j.id)).length;
  const toggle = (id) => setPicked((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAll = () => setPicked((cur) => { const n = new Set(cur); if (tickedHere === rows.length) rows.forEach((j) => n.delete(j.id)); else rows.forEach((j) => n.add(j.id)); return n; });
  const chosen = journeys.filter((j) => picked.has(j.id));
  const noun = (k) => `${k} campaign${k === 1 ? "" : "s"}`;
  const bulk = async (fn, done) => {
    setBusy(true); setSaid("");
    const out = await Promise.allSettled(chosen.map(fn));
    const ok = out.filter((r) => r.status === "fulfilled").length;
    setSaid(ok === chosen.length ? done(ok) : `${done(ok)} ${noun(chosen.length - ok)} could not be changed.`);
    setPicked(new Set()); setBusy(false); onChanged();
  };
  const archiving = filter !== "archived";
  const doArchive = () => bulk((j) => api.journeyStatus(j.id, archiving ? "archived" : "unarchived"), (k) => (archiving ? `Archived ${noun(k)}. Find them under Archived.` : `Brought back ${noun(k)}.`));
  const doDelete = async () => {
    if (!(await askConfirm({ title: `Delete ${noun(chosen.length)}?`, body: `${chosen.map((j) => j.name).slice(0, 5).join(", ")}${chosen.length > 5 ? ` and ${chosen.length - 5} more` : ""}. This removes each email campaign, its tasks and everyone's place in it. Your saved companies and contacts are not deleted.`, confirm: `Delete ${noun(chosen.length)}`, danger: true }))) return;
    bulk((j) => api.journeyDelete(j.id), (k) => `Deleted ${noun(k)}.`);
  };
  const tiles = [
    ["Emails sent", t.sent.toLocaleString("en-GB"), ""],
    ["Replies", t.replied.toLocaleString("en-GB"), t.sent ? `${t.replyRate}%` : ""],
    ["Meetings booked", t.booked.toLocaleString("en-GB"), ""],
    ["Waiting for your approval", t.approval ? `${t.approval.toLocaleString("en-GB")} email${t.approval === 1 ? "" : "s"}` : "None", t.approval ? "amber" : ""],
  ];
  return (
    <div style={{ display: "grid", gap: 16, fontFamily: FONT_BODY }}>
      <style>{css}</style>
      <div style={{ display: "flex", gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
        <div style={{ flex: 1, minWidth: 220 }}>
          <h2 style={{ margin: 0, fontSize: 24, fontWeight: 700, color: C.ink }}>Campaigns</h2>
          <div style={{ fontSize: 13.5, color: C.slate, marginTop: 4 }}>Email sequences that stop by themselves when someone replies, books or opts out.</div>
        </div>
        <button type="button" className="ui-btn ui-btn--primary" onClick={onNew}><Plus size={14} /> New campaign</button>
      </div>
      <div className="cp-tiles">
        {tiles.map(([label, value, extra]) => (
          <div key={label} className="cp-tile">
            <span style={{ fontSize: 12.5, color: C.slate }}>{label}</span>
            <b style={extra === "amber" ? { color: C.amber } : undefined}>{value}{extra && extra !== "amber" ? <span style={{ fontSize: 13, fontWeight: 600, color: C.green, marginLeft: 8 }}>{extra}</span> : null}</b>
          </div>
        ))}
      </div>
      <div style={{ fontSize: 12.5, color: C.slate, marginTop: -6 }}>
        {shown.length ? `Totals for the ${shown.length.toLocaleString("en-GB")} ${shown.length === 1 ? "campaign" : "campaigns"} in this view${shown.length > size ? `, not only the ${rows.length} on this page` : ""}. Archived campaigns are counted only under Archived.` : "No campaigns in this view."}
      </div>
      <div role="group" aria-label="Show campaigns" className="cp-tabs">
        {LIST_FILTERS.filter(([k]) => k !== "archived" || journeys.some((j) => j.archived)).map(([k, w]) => (
          <button key={k} type="button" className="cp-tab" aria-pressed={filter === k} onClick={() => setFilter(k)}>{w}</button>
        ))}
      </div>
      <style>{TABLE_CSS}</style>
      {picked.size ? (
        <div role="toolbar" aria-label="Selected campaigns" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", padding: "6px 12px", background: C.cobaltSoft, border: `1px solid ${C.border}`, borderRadius: 10 }}>
          <span style={{ fontSize: 13, fontWeight: 600, color: C.cobaltDeep }}>{picked.size} selected</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy} onClick={doArchive}>{archiving ? "Archive" : "Unarchive"}</button>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ color: C.red }} disabled={busy} onClick={doDelete}>Delete</button>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ marginLeft: "auto" }} onClick={() => setPicked(new Set())}>Clear</button>
        </div>
      ) : null}
      {said ? <div role="status" style={{ fontSize: 13, color: C.textInk }}>{said}</div> : null}
      <div className="ui-card" style={{ overflow: "hidden" }}>
        <div className="ui-scroll" style={{ overflowX: "auto" }}>
          <table className="ui-table ls-tbl" style={{ minWidth: 900 }}>
            <thead>
              <tr>
                <th className="lb-c" style={{ width: 36 }}>
                  <input type="checkbox" aria-label="Tick every campaign shown" title="Tick every campaign shown" checked={!!rows.length && tickedHere === rows.length}
                    ref={(el) => { if (el) el.indeterminate = tickedHere > 0 && tickedHere < rows.length; }} disabled={!rows.length} onChange={toggleAll} />
                </th>
                <th style={{ textAlign: "left" }}>Campaign</th><th style={{ textAlign: "left" }}>Status</th><th style={{ textAlign: "left" }}>Progress</th>
                <th style={{ textAlign: "right" }}>Sent</th><th style={{ textAlign: "right" }}>Replied</th><th style={{ textAlign: "right" }}>Meetings</th><th style={{ textAlign: "left" }}>Next</th>
                <th style={{ textAlign: "right" }} aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => {
                const s = statusOf(j); const p = progressOf(j); const r = j.results || {};
                return (
                  <tr key={j.id} className="cp-tr" tabIndex={0} title={`Open ${j.name}`} data-picked={picked.has(j.id) || undefined} onClick={() => onOpen(j.id)}
                    onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onOpen(j.id); }}>
                    <td className="lb-c" onClick={(e) => e.stopPropagation()}><input type="checkbox" aria-label={`Tick ${j.name}`} checked={picked.has(j.id)} onChange={() => toggle(j.id)} /></td>
                    <td>
                      <strong style={{ display: "block", fontSize: 13.5, color: C.ink }}>{j.name}</strong>
                      <span style={{ fontSize: 12, color: C.slate }}>{Number(r.people) ? `${Number(r.people).toLocaleString("en-GB")} ${Number(r.people) === 1 ? "person" : "people"}` : "Nobody in it yet"}</span>
                    </td>
                    <td><Pill tone={s.tone}>{s.word}</Pill></td>
                    <td><span className="cp-bar" style={{ display: "block", width: 110 }}><span style={{ width: `${p.pct}%` }} /></span><span style={{ fontSize: 12, color: C.slate }}>{p.text}</span></td>
                    <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{Number(r.sent || 0).toLocaleString("en-GB")}</td>
                    <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{Number(r.replied || 0).toLocaleString("en-GB")}</td>
                    <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{Number((r.by_status || {}).booked || 0).toLocaleString("en-GB")}</td>
                    <td style={{ color: C.textInk }}>{lastColumn(j)}</td>
                    <td style={{ textAlign: "right" }} onClick={(e) => e.stopPropagation()}><button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onOpen(j.id)}>Open</button></td>
                  </tr>
                );
              })}
              {!shown.length ? <tr><td colSpan={9} style={{ color: C.slate, padding: 16 }}>{journeys.length ? "Nothing in this view." : "No campaigns yet. Press New campaign to start one."}</td></tr> : null}
            </tbody>
          </table>
        </div>
        {shown.length > PAGE_SIZES[0] ? <Pager page={at} size={size} total={shown.length} shown={rows.length} onPage={setPage} sizes={PAGE_SIZES} onSize={setSize} unit="Campaigns" /> : null}
      </div>
    </div>
  );
}
