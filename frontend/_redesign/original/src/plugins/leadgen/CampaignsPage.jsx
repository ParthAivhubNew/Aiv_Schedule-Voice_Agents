import React, { useEffect, useState } from "react";
import { Mail, Plus, Search } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { Pill } from "../../app/ui";
import { api } from "../../api/apiClient";
import { Pager } from "../../components/Pager";
import { askConfirm } from "./Dialogs";
import { CSS as TABLE_CSS } from "./ListsAdmin";
import { LIST_FILTERS, bulkTargets, filterCounts, funnel, inListFilter, lastColumn, listTotals, progressOf, searchList, sendingNow, statusOf } from "./campaignListLogic";

// The page's width as attributes for the CSS: data-mid at 860px or less, data-sm at 700px, data-xs at 520px. Measured on the element
// (the app's menu takes room), without CSS containment, which would trap the fixed menus and drawers inside it.
export function useBox() {
  const [el, setEl] = useState(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!el || typeof ResizeObserver !== "function") return undefined;
    const ro = new ResizeObserver((e) => setW(e[0].contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return [setEl, { "data-mid": w > 0 && w <= 860, "data-sm": w > 0 && w <= 700, "data-xs": w > 0 && w <= 520 }];
}

// The Email campaigns page: emails waiting for approval, the funnel and what is sending now, then the filter tabs, search and one row per campaign.

const css = `
.cp-top { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 12px; align-items: stretch; }
.cp-card { background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: 12px; padding: 16px 18px; display: grid; gap: 14px; align-content: start; }
.cp-funnel { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
.cp-funnel[data-n="3"] { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.cp-fbar { height: 10px; border-radius: 4px; background: ${C.paperSoft}; overflow: hidden; }
.cp-fbar > span { display: block; height: 100%; border-radius: 4px; background: var(--ui-accent); }
.cp-fbar[data-good="true"] > span { background: ${C.green}; }
.cp-tools { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 14px; border-bottom: 1px solid var(--ui-line); }
.cp-tabs { display: inline-flex; box-sizing: border-box; background: var(--ui-sunken); border-radius: 9px; padding: 3px; gap: 3px; max-width: 100%; overflow-x: auto; }
.cp-tab { border: none; cursor: pointer; border-radius: 7px; padding: 6px 12px; font: 600 13px ${FONT_BODY}; display: inline-flex; align-items: center; gap: 6px; background: transparent; color: var(--ui-muted); white-space: nowrap; }
.cp-tab[aria-pressed="true"] { background: ${C.surface}; color: var(--ui-ink); box-shadow: 0 1px 2px rgba(0,0,0,.1); }
.cp-tab:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 1px; }
.cp-tab small { font-size: 12px; font-weight: 600; color: var(--ui-muted); font-variant-numeric: tabular-nums; }
.cp-search { position: relative; display: flex; align-items: center; flex: 1 1 200px; max-width: 260px; }
.cp-search svg { position: absolute; left: 10px; color: ${C.slate}; pointer-events: none; }
.cp-search input { width: 100%; box-sizing: border-box; height: 36px; padding: 0 10px 0 32px; border: 1px solid var(--ui-line); border-radius: 8px; font: 13px ${FONT_BODY}; background: ${C.surface}; color: var(--ui-ink); }
.cp-search input:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 1px; }
.cp-bar { height: 6px; border-radius: 3px; background: ${C.paperSoft}; overflow: hidden; }
.cp-bar > span { display: block; height: 100%; background: var(--ui-accent); }
.cp-tr { cursor: pointer; }
.cp-tr:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: -2px; }
.cp-cards { display: none; }
.cp-mcard { all: unset; box-sizing: border-box; cursor: pointer; display: grid; gap: 8px; padding: 14px 16px; width: 100%; border-top: 1px solid var(--ui-line); }
.cp-mcard:first-child { border-top: 0; }
.cp-mcard:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: -2px; }
.cp-bulk { position: sticky; bottom: 8px; z-index: 5; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 10px 14px; border-radius: 12px; background: ${C.ink}; color: ${C.onAccent}; }
.cp-bulk button { border: 0; border-radius: 8px; padding: 7px 12px; font: 600 13px ${FONT_BODY}; cursor: pointer; background: rgba(255,255,255,.12); color: ${C.onAccent}; min-height: 34px; }
.cp-bulk button:hover:not(:disabled) { background: rgba(255,255,255,.2); }
.cp-bulk button:disabled { opacity: .45; cursor: default; }
.cp-bulk button:focus-visible { outline: 2px solid ${C.onAccent}; outline-offset: 1px; }
[data-mid="true"] .cp-top { grid-template-columns: minmax(0, 1fr); }
[data-sm="true"] .cp-funnel, [data-sm="true"] .cp-funnel[data-n="3"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
[data-sm="true"] .cp-table { display: none; }
[data-sm="true"] .cp-cards { display: block; }
[data-sm="true"] .cp-search { max-width: none; }
`;

const PAGE_SIZES = [7, 10, 25, 50]; // seven campaigns to a page
const num = (v) => Number(v || 0).toLocaleString("en-GB");

export function CampaignsPage({ journeys, filter, setFilter, onOpen, onNew, onChanged = () => {} }) {
  const [q, setQ] = useState("");
  const [boxRef, boxAttrs] = useBox();
  const inTab = journeys.filter((j) => inListFilter(j, filter));
  const shown = searchList(inTab, q);
  const t = listTotals(shown); // the same campaigns the table pages through, so the funnel matches its Sent and Replied columns
  const counts = filterCounts(journeys);
  const now = sendingNow(journeys);
  const opensTracked = !journeys.length || journeys.some((j) => (j.results || {}).opens_tracked !== false);
  const bars = funnel(t, opensTracked);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(PAGE_SIZES[0]);
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  useEffect(() => { setPage(1); setPicked(new Set()); }, [filter, size, q]);
  const at = Math.min(page, Math.max(1, Math.ceil(shown.length / size)));
  const rows = shown.slice((at - 1) * size, at * size);
  const tickedHere = rows.filter((j) => picked.has(j.id)).length;
  const toggle = (id) => setPicked((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAll = () => setPicked((cur) => { const n = new Set(cur); if (tickedHere === rows.length) rows.forEach((j) => n.delete(j.id)); else rows.forEach((j) => n.add(j.id)); return n; });
  const chosen = journeys.filter((j) => picked.has(j.id));
  const targets = bulkTargets(chosen);
  const noun = (k) => `${k} campaign${k === 1 ? "" : "s"}`;
  const bulk = async (list, fn, done) => {
    setBusy(true); setSaid("");
    const out = await Promise.allSettled(list.map(fn));
    const ok = out.filter((r) => r.status === "fulfilled").length;
    const failed = out.find((r) => r.status === "rejected");
    setSaid(ok === list.length ? done(ok) : `${done(ok)} ${noun(list.length - ok)} could not be changed${failed?.reason?.message ? `: ${failed.reason.message}` : "."}`);
    setPicked(new Set()); setBusy(false); onChanged();
  };
  const archiving = filter !== "archived";
  const doArchive = () => bulk(chosen, (j) => api.journeyStatus(j.id, archiving ? "archived" : "unarchived"), (k) => (archiving ? `Archived ${noun(k)}. Find them under Archived.` : `Brought back ${noun(k)}.`));
  const doPause = () => bulk(targets.pause, (j) => api.journeyStatus(j.id, "paused"), (k) => `Paused ${noun(k)}. Nobody loses their place.`);
  const doResume = () => bulk(targets.resume, (j) => api.journeyStatus(j.id, "running"), (k) => `Resumed ${noun(k)}.`);
  const doDelete = async () => {
    if (!(await askConfirm({ title: `Delete ${noun(chosen.length)}?`, body: `${chosen.map((j) => j.name).slice(0, 5).join(", ")}${chosen.length > 5 ? ` and ${chosen.length - 5} more` : ""}. This removes each email campaign, its tasks and everyone's place in it. Your saved companies and contacts are not deleted.`, confirm: `Delete ${noun(chosen.length)}`, danger: true }))) return;
    bulk(chosen, (j) => api.journeyDelete(j.id), (k) => `Deleted ${noun(k)}.`);
  };
  const people = (j) => { const k = Number((j.results || {}).people); return k ? `${num(k)} ${k === 1 ? "person" : "people"}` : "Nobody in it yet"; };

  return (
    <div ref={boxRef} {...boxAttrs} className="cp-root" style={{ display: "grid", gap: 16, fontFamily: FONT_BODY }}>
      <style>{css}</style>
      <style>{TABLE_CSS}</style>
      <div>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 700, color: C.ink }}>Email campaigns</h2>
        <div style={{ fontSize: 13.5, color: C.slate, marginTop: 4 }}>Sequences that stop by themselves when someone replies, books or opts out.</div>
      </div>

      {now.approval ? (
        <div role="status" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", justifyContent: "space-between", padding: "12px 16px", borderRadius: 12, background: C.warningBg, border: `1px solid ${C.pillWarnLine}` }}>
          <div style={{ minWidth: 0, flex: "1 1 260px" }}>
            <div style={{ fontSize: 14, fontWeight: 600, color: C.warningInk }}>{now.approval} {now.approval === 1 ? "email is" : "emails are"} waiting for your approval</div>
            <div style={{ fontSize: 13, color: C.textInk, marginTop: 2 }}>Read the wording before they go out in the next sending window.</div>
          </div>
          <button type="button" className="ui-btn ui-btn--secondary" onClick={() => onOpen(now.firstApproval)}>Review {now.approval === 1 ? "it" : `${now.approval} emails`}</button>
        </div>
      ) : null}

      <div className="cp-top">
        <section className="cp-card" aria-label="Outreach funnel">
          <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontSize: 12.5, fontWeight: 600, color: C.slate }}>Outreach so far{filter !== "all" || q ? ", in this view" : ""}</span>
            {t.sent ? <span style={{ fontSize: 12.5, color: C.slate, fontVariantNumeric: "tabular-nums" }}>{opensTracked ? `${t.openRate}% opened · ` : ""}{t.replyRate}% replied</span> : null}
          </div>
          <div className="cp-funnel" data-n={bars.length}>
            {bars.map((b) => (
              <div key={b.key} style={{ display: "grid", gap: 6, minWidth: 0 }}>
                <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 6 }}>
                  <span style={{ fontSize: 13, color: C.slate }}>{b.label}</span>
                  <span style={{ fontSize: 20, fontWeight: 700, color: b.good && b.value ? C.green : C.ink, fontVariantNumeric: "tabular-nums" }}>{num(b.value)}</span>
                </div>
                <div className="cp-fbar" data-good={Boolean(b.good)} aria-hidden="true"><span style={{ width: `${b.pct}%` }} /></div>
              </div>
            ))}
          </div>
          <div style={{ fontSize: 12, color: C.slate }}>{opensTracked ? "Each bar is a share of the emails sent. Opens are a minimum; some mail apps hide them." : "Each bar is a share of the emails sent. Opens are not counted: open tracking is off in Settings, Connections."}</div>
        </section>
        <section className="cp-card" aria-label="Sending now">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <span style={{ fontSize: 12.5, fontWeight: 600, color: C.slate }}>Sending now</span>
            {now.running ? <Pill tone="green" dot>{now.running} running</Pill> : <Pill>None running</Pill>}
          </div>
          <div style={{ fontSize: 15, fontWeight: 600, color: C.ink, fontVariantNumeric: "tabular-nums" }}>
            {now.running ? `${num(now.inProgress)} ${now.inProgress === 1 ? "person" : "people"} in progress` : "Nothing is going out"}
          </div>
          <div style={{ display: "grid", gap: 6, paddingTop: 10, borderTop: `1px solid ${C.borderLight}`, fontSize: 13 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
              <span style={{ color: C.slate }}>Waiting for approval</span>
              {now.approval ? <button type="button" onClick={() => onOpen(now.firstApproval)} style={{ all: "unset", cursor: "pointer", fontWeight: 600, color: C.cobalt }}>{now.approval} {now.approval === 1 ? "email" : "emails"}</button> : <span>None</span>}
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
              <span style={{ color: C.slate }}>Tasks for you</span><span style={{ fontVariantNumeric: "tabular-nums" }}>{now.tasks ? num(now.tasks) : "None"}</span>
            </div>
          </div>
        </section>
      </div>

      <section className="ui-card" style={{ overflow: "hidden", padding: 0 }}>
        <div className="cp-tools">
          <div role="group" aria-label="Show campaigns" className="cp-tabs">
            {LIST_FILTERS.filter(([k]) => k !== "archived" || counts.archived).map(([k, w]) => (
              <button key={k} type="button" className="cp-tab" aria-pressed={filter === k} onClick={() => setFilter(k)}>{w} <small>{counts[k]}</small></button>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", flex: "1 1 320px", justifyContent: "flex-end" }}>
            <label className="cp-search"><Search size={15} aria-hidden="true" /><input type="search" aria-label="Search campaigns" placeholder="Search campaigns" value={q} onChange={(e) => setQ(e.target.value)} /></label>
            <button type="button" className="ui-btn ui-btn--primary" onClick={onNew}><Plus size={14} /> New email campaign</button>
          </div>
        </div>
        {said ? <div role="status" style={{ fontSize: 13, color: C.textInk, padding: "10px 14px", borderBottom: `1px solid ${C.borderLight}` }}>{said}</div> : null}
        {shown.length ? (
          <>
            <div className="cp-table ui-scroll" style={{ overflowX: "auto" }}>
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
                          <span style={{ fontSize: 12, color: C.slate }}>{people(j)}{j.step_count ? ` · ${j.step_count} ${j.step_count === 1 ? "step" : "steps"}` : ""}</span>
                        </td>
                        <td><Pill tone={s.tone}>{s.word}</Pill></td>
                        <td><span className="cp-bar" style={{ display: "block", width: 110 }}><span style={{ width: `${p.pct}%` }} /></span><span style={{ fontSize: 12, color: C.slate }}>{p.text}</span></td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{num(r.sent)}</td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{num(r.replied)}</td>
                        <td style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{num((r.by_status || {}).booked)}</td>
                        <td style={{ color: C.textInk }}>{lastColumn(j)}</td>
                        <td style={{ textAlign: "right" }} onClick={(e) => e.stopPropagation()}><button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => onOpen(j.id)}>Open</button></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="cp-cards">
              {rows.map((j) => {
                const s = statusOf(j); const r = j.results || {};
                return (
                  <button key={j.id} type="button" className="cp-mcard" onClick={() => onOpen(j.id)}>
                    <span style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                      <span style={{ minWidth: 0 }}>
                        <strong style={{ display: "block", fontSize: 14, color: C.ink, overflowWrap: "anywhere" }}>{j.name}</strong>
                        <span style={{ fontSize: 12.5, color: C.slate }}>{people(j)} · {lastColumn(j)}</span>
                      </span>
                      <Pill tone={s.tone}>{s.word}</Pill>
                    </span>
                    <span style={{ fontSize: 12.5, color: C.textInk, fontVariantNumeric: "tabular-nums" }}>{num(r.sent)} sent · {num(r.replied)} replied · {num((r.by_status || {}).booked)} booked</span>
                  </button>
                );
              })}
            </div>
          </>
        ) : (
          <div style={{ padding: "40px 20px", display: "grid", justifyItems: "center", textAlign: "center", gap: 8 }}>
            <span aria-hidden="true" style={{ width: 40, height: 40, borderRadius: 20, background: C.paperSoft, color: C.slate, display: "grid", placeItems: "center" }}><Mail size={18} /></span>
            <strong style={{ fontSize: 15, color: C.ink }}>{q ? "No campaign matches that search" : journeys.length ? "Nothing in this view" : "No email campaigns yet"}</strong>
            <span style={{ fontSize: 13, color: C.slate }}>{q ? "Try fewer words, or another tab." : "Start an email sequence in a minute. Nothing is sent until you press Start."}</span>
            {q ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setQ("")}>Clear the search</button> : <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={onNew}><Plus size={14} /> New email campaign</button>}
          </div>
        )}
        {shown.length > PAGE_SIZES[0] ? <Pager page={at} size={size} total={shown.length} shown={rows.length} onPage={setPage} sizes={PAGE_SIZES} onSize={setSize} unit="Campaigns" /> : null}
      </section>

      {picked.size ? (
        <div role="toolbar" aria-label="Selected campaigns" className="cp-bulk">
          <span style={{ fontSize: 13, fontWeight: 600, marginRight: "auto", fontVariantNumeric: "tabular-nums" }}>{picked.size} selected</span>
          <button type="button" disabled={busy || !targets.pause.length} title={targets.pause.length ? `Pause ${noun(targets.pause.length)} that ${targets.pause.length === 1 ? "is" : "are"} running` : "None of the ticked campaigns is running"} onClick={doPause}>Pause{targets.pause.length && targets.pause.length !== picked.size ? ` ${targets.pause.length}` : ""}</button>
          <button type="button" disabled={busy || !targets.resume.length} title={targets.resume.length ? `Resume ${noun(targets.resume.length)} that ${targets.resume.length === 1 ? "is" : "are"} paused` : "None of the ticked campaigns is paused"} onClick={doResume}>Resume{targets.resume.length && targets.resume.length !== picked.size ? ` ${targets.resume.length}` : ""}</button>
          <button type="button" disabled={busy} onClick={doArchive}>{archiving ? "Archive" : "Unarchive"}</button>
          <button type="button" disabled={busy} onClick={doDelete} style={{ background: C.red }}>Delete</button>
          <button type="button" onClick={() => setPicked(new Set())} style={{ background: "transparent" }}>Clear</button>
        </div>
      ) : null}
    </div>
  );
}
