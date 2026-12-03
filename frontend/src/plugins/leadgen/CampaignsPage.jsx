import React from "react";
import { Plus } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { Pill } from "../../app/ui";
import { LIST_FILTERS, inListFilter, lastColumn, listTotals, progressOf, statusOf } from "./campaignListLogic";

// The Campaigns page: four totals, the filter tabs and one row per campaign. A row opens the campaign.

const css = `
.cp-tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.cp-tile { background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: 14px; padding: 14px 16px; display: grid; gap: 4px; }
.cp-tile b { font-size: 26px; font-weight: 700; color: ${C.ink}; line-height: 1.1; }
.cp-pill { height: 34px; padding: 0 12px; border-radius: 8px; border: 1px solid ${C.border}; background: ${C.surface}; color: ${C.ink}; font: 400 13px ${FONT_BODY}; cursor: pointer; white-space: nowrap; transition: background .15s; }
.cp-pill:hover { background: ${C.paperSoft}; }
.cp-pill:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.cp-pill[aria-pressed="true"] { background: ${C.paperSoft}; border-color: ${C.ink}; font-weight: 600; }
.cp-table { background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: 14px; overflow: hidden; }
.cp-row { display: grid; grid-template-columns: minmax(0, 2.4fr) 1.1fr 1.3fr .7fr .7fr .8fr 1.3fr; gap: 12px; align-items: center; padding: 12px 18px; border-top: 1px solid var(--ui-line); width: 100%; text-align: left; background: none; border-left: 0; border-right: 0; border-bottom: 0; font-family: ${FONT_BODY}; cursor: pointer; }
.cp-head { cursor: default; border-top: 0; font-size: 11.5px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: ${C.slate}; }
button.cp-row:hover { background: var(--ui-hover); }
.cp-bar { height: 6px; border-radius: 3px; background: ${C.paperSoft}; overflow: hidden; }
.cp-bar > span { display: block; height: 100%; background: var(--ui-accent); }
@media (max-width: 900px) { .cp-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); } .cp-row { grid-template-columns: minmax(0, 1fr) auto; } .cp-row > :nth-child(n+3) { display: none; } .cp-head { display: none; } }
`;

export function CampaignsPage({ journeys, filter, setFilter, onOpen, onNew }) {
  const t = listTotals(journeys);
  const shown = journeys.filter((j) => inListFilter(j, filter));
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
      <div role="group" aria-label="Show campaigns" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {LIST_FILTERS.filter(([k]) => k !== "archived" || journeys.some((j) => j.archived)).map(([k, w]) => (
          <button key={k} type="button" className="cp-pill" aria-pressed={filter === k} onClick={() => setFilter(k)}>{w}</button>
        ))}
      </div>
      <div className="cp-table">
        <div className="cp-row cp-head" aria-hidden="true"><span>Campaign</span><span>Status</span><span>Progress</span><span>Sent</span><span>Replied</span><span>Meetings</span><span>Next</span></div>
        {shown.map((j) => {
          const s = statusOf(j); const p = progressOf(j); const r = j.results || {};
          return (
            <button key={j.id} type="button" className="cp-row" onClick={() => onOpen(j.id)}>
              <span style={{ minWidth: 0 }}>
                <strong style={{ display: "block", fontSize: 14, color: C.ink, overflowWrap: "anywhere" }}>{j.name}</strong>
                <span style={{ fontSize: 12, color: C.slate }}>{Number(r.people) ? `${Number(r.people).toLocaleString("en-GB")} ${Number(r.people) === 1 ? "person" : "people"}` : "Nobody in it yet"}</span>
              </span>
              <span><Pill tone={s.tone}>{s.word}</Pill></span>
              <span><span className="cp-bar" style={{ display: "block", width: 120 }}><span style={{ width: `${p.pct}%` }} /></span><span style={{ fontSize: 12, color: C.slate }}>{p.text}</span></span>
              <span style={{ fontSize: 14 }}>{Number(r.sent || 0).toLocaleString("en-GB")}</span>
              <span style={{ fontSize: 14 }}>{Number(r.replied || 0).toLocaleString("en-GB")}</span>
              <span style={{ fontSize: 14 }}>{Number((r.by_status || {}).booked || 0).toLocaleString("en-GB")}</span>
              <span style={{ fontSize: 13, color: C.textInk }}>{lastColumn(j)}</span>
            </button>
          );
        })}
        {!shown.length ? <div style={{ padding: 18, fontSize: 13, color: C.slate, borderTop: "1px solid var(--ui-line)" }}>{journeys.length ? "Nothing in this view." : "No campaigns yet. Press New campaign to start one."}</div> : null}
      </div>
    </div>
  );
}
