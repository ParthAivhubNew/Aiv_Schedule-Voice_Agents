import { Pager } from "../../../components/Pager";
import { Loader } from "../../../app/Loader";
import { createPortal } from "react-dom";
import { useHeadSlot, useWideHead } from "../../../hub/headSlot";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronRight, Download, MapPin, RefreshCw, Search, Sparkles, X } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { EmptyState } from "../../../app/ui";
import { CSS as LISTS_CSS } from "../ListsAdmin";
import { NextLine, StatStrip } from "../StatStrip";
import { territoryNext } from "../pageNext";
import { saveBlob } from "../importMatchLogic";
import { CHANNELS, DNC_STATUS, PRIVACY_NOTE, STALE_LINE, clearPendingCall, dueLine, errorText, exportRange, recentLine, forParam, lastLine, NEW_DEFAULT, NEW_SIZES, VIEW_DEFAULT, VIEW_SIZES, LIST_DEFAULT, clampNewSize, clampListSize, LIST_SIZES, readListSize, writeListSize, newHeading, newPaging, readNewSize, readPendingCall, readyLine, activityCards, readOnlyLine,
  savePendingCall, TODAY_EMPTY, doneLine, reportLine, todayLine, telHref, writeNewSize, showMoreText, territoryQuery, tileCards, tileMissLine, tpsLine, tpsRow, tpsRunLine } from "./territoryLogic";
import { announceCreditsChanged } from "../CreditsChip";
import { CopyName } from "./CopyName";
import { Pill, TerritoryPanel } from "./TerritoryPanel";
import { ActionButtons, OutcomeSheet, StatusChip, logLetter } from "./OutcomeSheet";

// My territory: one row per business in the advisor's postcode districts, four tiles that filter the list, and a side panel per business.
// Built for a phone in the field first: the rows stack, the panel fills the screen.

// The sizes in the box, plus a size chosen earlier that is not one of them.
const withSize = (list, n) => (list.includes(n) ? list : [...list, n].sort((x, y) => x - y));

const muted = { fontFamily: FONT_BODY, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };

const css = `
.tr-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 14px; align-items: center; width: 100%; text-align: left; cursor: pointer;
  padding: 12px 14px; background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: var(--ui-r); font-family: ${FONT_BODY}; }
.tr-row:hover { border-color: var(--ui-line-strong); }
.tr-row:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.tr-row.is-dnc { opacity: 0.55; background: var(--ui-sunken); }
.tr-pills { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.tr-card { display: grid; gap: 8px; padding: 0 0 10px; background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: var(--ui-r); }
.tr-card > .tr-row { border: 0; }
.tr-card > .tr-actions { padding: 0 14px; }
.tr-card.is-dnc { background: var(--ui-sunken); }
.tr-newhead { all: unset; box-sizing: border-box; cursor: pointer; display: flex; align-items: center; gap: 6px; width: calc(100% + 24px); margin: -8px -12px; padding: 10px 12px; font-size: 13.5px; font-weight: 700; color: ${C.uiInk}; border-radius: 10px; transition: background .15s; }
.tr-newhead:hover { background: rgba(0,0,0,.04); }
.tr-newhead:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.tr-newhead .tr-arrow { margin-left: auto; opacity: .7; transition: opacity .15s, transform .2s; color: var(--ui-muted); }
.tr-newhead:hover .tr-arrow, .tr-newhead:focus-visible .tr-arrow { opacity: 1; }
.tr-newhead[aria-expanded="true"] .tr-arrow { transform: rotate(90deg); }
.tr-list { display: grid; gap: 8px; align-content: start; }
.tr-newname { display: flex; gap: 2px; align-items: center; min-width: 0; }
.tr-newlink { all: unset; cursor: pointer; font-size: 14px; font-weight: 700; color: var(--ui-ink); overflow-wrap: anywhere; border-radius: 4px; }
.tr-newlink:hover { text-decoration: underline; }
.tr-newlink:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.tr-copy { flex: none; min-width: 32px; min-height: 32px; padding: 0; justify-content: center; color: var(--ui-muted); }
.tr-copy:hover { color: var(--ui-ink); }
.tr-clear { all: unset; box-sizing: border-box; position: absolute; right: 4px; top: 4px; width: 28px; height: 28px; display: grid; place-items: center; border-radius: 6px; cursor: pointer; color: var(--ui-muted); }
.tr-clear:hover { background: rgba(0,0,0,.05); color: var(--ui-ink); }
.tr-clear:focus-visible { outline: 2px solid var(--ui-accent); }
.tr-tps { display: inline-flex; align-items: center; gap: 6px; margin-top: 4px; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; width: fit-content; }
.tr-tps-dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; flex: none; }
.tr-tps.is-ok { color: ${C.green}; background: ${C.greenSoft}; }
.tr-tps.is-due { color: ${C.amber}; background: ${C.amberSoft}; }
.tr-tps.is-never { color: ${C.red}; background: ${C.redSoft}; }
.tr-fit { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 12px; }
.tr-fit > * { flex-shrink: 0; }
.tr-fit > .tr-scroll { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding-right: 4px; }
@media (max-width: 760px), (max-height: 640px) { .tr-fit { overflow-y: auto; } .tr-fit > .tr-scroll { flex: none; overflow: visible; padding-right: 0; } }
@media (min-width: 900px) { .tr-card { grid-template-columns: minmax(0, 1fr) auto; align-items: center; padding: 0 14px 0 0; gap: 0 10px; } .tr-card > .tr-actions { padding: 0; flex-wrap: nowrap; } .tr-card.is-dnc > .tr-row { opacity: 0.55; } }
@media (max-width: 640px) { .tr-row { grid-template-columns: minmax(0, 1fr); } .tr-pills { justify-content: flex-start; } }
`;

// What was logged on each business, as one menu beside the search box: picking one shows only those businesses.
export function LoggedFilter({ counts, active, onPick }) {
  const cards = activityCards(counts);
  if (!cards.length) return null;
  return (
    <select className="ui-input" aria-label="Filter by what was logged" value={cards.some((c) => c.id === active) ? active : ""} onChange={(e) => onPick(e.target.value || "all")} style={{ height: 36, width: "auto", maxWidth: "100%" }}>
      <option value="">Anything logged or not</option>
      {cards.map((c) => <option key={c.id} value={c.id} title={c.tip}>{c.label} ({c.count.toLocaleString("en-GB")})</option>)}
    </select>
  );
}

// One business: the row opens the side panel; under it, the four buttons (plan 17, C2).
function Row({ row, onOpen, canEdit, onAction, onRecheck, rechecking }) {
  const last = lastLine(row.last);
  const tps = row.dnc ? null : tpsRow(row.tps);
  const tpsDue = Boolean(tps && tps.tone !== "ok");
  const recheck = tpsDue && canEdit && onRecheck ? (
    <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 44 }} disabled={rechecking}
      onClick={(e) => { e.stopPropagation(); onRecheck(row); }} title="Check this number against TPS and CTPS now (uses credits)">
      <RefreshCw size={14} aria-hidden="true" /> {rechecking ? "Checking…" : "Recheck"}
    </button>
  ) : null;
  return (
    <div className={row.dnc ? "tr-card is-dnc" : "tr-card"}>
      <button type="button" className={row.dnc ? "tr-row is-dnc" : "tr-row"} onClick={() => onOpen(row.id)} aria-label={`${row.name}. ${row.reason || "Every channel allowed"}`}>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontSize: 14.5, fontWeight: 700, color: C.textInk, overflowWrap: "anywhere" }}>{row.name}</span>
          <StatusChip status={row.dnc ? DNC_STATUS : row.status} />
        </span>
        <span style={{ display: "block", ...muted }}>
          {[row.type, row.postcode || row.district, row.area, row.fit != null ? `Fit ${Math.round(row.fit)}` : ""].filter(Boolean).join(" · ")}
        </span>
        {row.dnc ? <span style={{ display: "block", ...muted, color: C.textInk }}>Asked not to be contacted</span>
          : row.reason ? <span style={{ display: "block", ...muted, color: C.textInk }}>{row.reason}</span> : null}
        {tps ? <span className={`tr-tps is-${tps.tone}`}><span className="tr-tps-dot" aria-hidden="true" />{tps.text}</span> : null}
        {row.tags?.length ? <span style={{ display: "block", ...muted, color: C.textInk, fontWeight: 600 }}>{row.tags.join(" · ")}</span> : null}
        {row.contacted ? <span style={{ display: "block", ...muted, color: C.textInk, fontWeight: 600 }}>{doneLine(row)}</span> : null}
        {last ? <span style={{ display: "block", ...muted }}>{last}</span> : null}
        {row.recent_other ? <span style={{ display: "block", ...muted, color: C.amber, fontWeight: 600 }}>{recentLine(row.recent_other)}</span> : null}
        {row.follow_up_due ? <span style={{ display: "block", ...muted, color: C.amber, fontWeight: 600 }}>{dueLine(row.follow_up_due)}</span> : null}
      </span>
      <span className="tr-pills">{CHANNELS.map((c) => <Pill key={c.id} channel={c.id} answer={row.channels?.[c.id]} />)}</span>
      </button>
      <ActionButtons row={row} canEdit={canEdit} onAction={(k) => onAction(k, row)} extra={recheck} />
    </div>
  );
}

// "New in your areas" (plan 16, step 1.3): businesses registered, or with a new director, in the last 30 days, newest first, 5 to a page.
// The first page comes with the list; Previous and Next ask the server for the others. Each row opens the same side panel as the list.
function NewInArea({ info, forQ, onOpen, toast }) {
  const [shown, setShown] = useState(info);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [size, setSize] = useState(readNewSize); // 5, 10, 25, 50 or their own number; kept for next time
  const [open, setOpen] = useState(false); // collapsed to one line so the page does not need to scroll
  const pg = newPaging(shown);
  const go = async (page, n = size) => {
    setBusy(true); setFailed(false);
    try { setShown(await api.getTerritoryNew(page, forQ, n)); } catch (_) { setFailed(true); }
    setBusy(false);
  };
  const pick = (n) => { const v = clampNewSize(n); setSize(v); writeNewSize(v); go(1, v); };
  // The list arrives with its first page (NEW_DEFAULT rows); when a different size was chosen earlier, ask for it once.
  useEffect(() => { if (size !== ((info && info.size) || NEW_DEFAULT)) go(1, size); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section aria-label="New in your areas" style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: "8px 12px", background: C.surface, boxShadow: "none", display: "grid", gap: 8, flex: "0 0 auto", ...(size > NEW_DEFAULT ? { maxHeight: "40vh", overflowY: "auto" } : null) }}>
      <button type="button" className="tr-newhead" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <Sparkles size={15} aria-hidden="true" style={{ color: C.cobalt }} /> <span>{newHeading(info)}</span>
        <ChevronRight className="tr-arrow" size={16} aria-hidden="true" />
      </button>
      {open ? (shown.rows || []).map((r) => (
        <div key={r.id} className="tr-row" onClick={() => onOpen(r.id)}>
          <span style={{ minWidth: 0 }}>
            <span className="tr-newname">
              <button type="button" className="tr-newlink" onClick={(e) => { e.stopPropagation(); onOpen(r.id); }} aria-label={`${r.name}. ${r.why}`}>{r.name}</button>
              <CopyName name={r.name} toast={toast} />
            </span>
            <span style={{ display: "block", ...muted }}>{[r.type, r.postcode].filter(Boolean).join(" \u00b7 ")}</span>
          </span>
          <span style={{ ...muted, color: C.textInk, fontWeight: 600 }}>{r.why}</span>
        </div>
      )) : null}
      {open && (pg.total > NEW_DEFAULT || size !== NEW_DEFAULT) ? (
        <div>
          <Pager page={pg.page} size={size} total={pg.total} shown={(shown.rows || []).length} onPage={(n) => go(n)} busy={busy} sizes={withSize(NEW_SIZES, size)} onSize={pick} />
          {failed ? <span role="alert" style={{ ...muted, color: C.dangerInk, padding: "0 14px 8px", display: "block" }}>Couldn't load that page. Try again.</span> : null}
        </div>
      ) : null}
    </section>
  );
}

// "Recheck all": the price first, then batches of numbers until none is left, with a way to stop between batches.
function TpsRecheckAll({ counts, forQ, canEdit, toast, onDone }) {
  const [stage, setStage] = useState("idle");
  const [est, setEst] = useState(null);
  const [done, setDone] = useState(0);
  const [spent, setSpent] = useState(0);
  const stop = useRef(false);
  const line = tpsLine(counts);
  if (!line) return null;
  const ask = async () => {
    setStage("pricing");
    try { setEst(await api.territoryTpsAllEstimate(forQ)); setStage("confirm"); } catch (e) { toast?.(errorText(e)); setStage("idle"); }
  };
  const go = async () => {
    stop.current = false; setStage("running"); setDone(0); setSpent(0);
    let after = "", n = 0, cost = 0, note = "";
    try {
      for (;;) {
        const r = await api.territoryTpsAll(after, forQ);
        n += r.checked; cost += Number(r.credits_charged || 0); note = r.note || note;
        setDone(n); setSpent(cost);
        if (!r.left || !r.next || stop.current || r.note) break;
        after = r.next;
      }
      toast?.(`${n.toLocaleString("en-GB")} numbers rechecked${cost ? ` for ${cost} credits` : ""}.${note ? ` ${note}` : ""}${stop.current ? " Stopped." : ""}`);
    } catch (e) { toast?.(`${errorText(e)}${n ? ` ${n.toLocaleString("en-GB")} were rechecked before that.` : ""}`); }
    announceCreditsChanged();
    setStage("idle"); setEst(null);
    onDone();
  };
  return (
    <div role="note" style={{ ...muted, color: C.textInk, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
      <span style={{ flex: "1 1 320px" }}>{line}</span>
      {canEdit && stage === "idle" ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={ask}><RefreshCw size={14} aria-hidden="true" /> Recheck all</button> : null}
      {stage === "pricing" ? <span>Working out the price…</span> : null}
      {stage === "confirm" && est ? (
        <span style={{ display: "inline-flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span>{est.ready ? `Check ${Number(est.to_check).toLocaleString("en-GB")} numbers for up to ${Number(est.credits || 0).toLocaleString("en-GB")} credits (you have ${Number(est.balance || 0).toLocaleString("en-GB")}). Numbers checked lately by anyone are free.` : "TPS and CTPS checking is not switched on yet. Ask your administrator."}</span>
          {est.ready && est.to_check ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" onClick={go}>Start</button> : null}
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => { setStage("idle"); setEst(null); }}>Cancel</button>
        </span>
      ) : null}
      {stage === "running" ? (
        <span role="status" style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
          <span>{tpsRunLine(done, Number(est?.to_check || 0))}{spent ? ` ${spent} credits so far.` : ""}</span>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => { stop.current = true; }}>Stop</button>
        </span>
      ) : null}
    </div>
  );
}

// Plan 17, C9: an advisor downloads their own logged activity for a period (when their export switch is on; the server checks).
function MyActivityExport({ toast }) {
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try { saveBlob(await api.downloadTerritoryActivity(exportRange(from, to)), "my-activity.csv"); toast?.("Your activity is downloaded."); setOpen(false); }
    catch (e) { toast?.(errorText(e, "Couldn't download your activity.")); }
    setBusy(false);
  };
  if (!open) {
    return <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} onClick={() => setOpen(true)}><Download size={14} aria-hidden="true" /> My activity (CSV)</button>;
  }
  return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
      <label style={muted}>From <input className="ui-input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} style={{ height: 36, width: "auto" }} /></label>
      <label style={muted}>to <input className="ui-input" type="date" value={to} onChange={(e) => setTo(e.target.value)} style={{ height: 36, width: "auto" }} /></label>
      <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 44 }} disabled={busy} onClick={go}>{busy ? "Downloading…" : "Download"}</button>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} onClick={() => setOpen(false)}>Cancel</button>
      {!from && !to ? <span style={muted}>Leave both empty for the last 90 days.</span> : null}
    </span>
  );
}

// Plan 17, C10: a short note for advisors on what's recorded and who sees it. The words live in PRIVACY_NOTE only.
export function PrivacyNote() {
  const [open, setOpen] = useState(false);
  return (
    <span style={{ display: "grid", gap: 6 }}>
      <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44, justifySelf: "start" }} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {PRIVACY_NOTE.link}
      </button>
      {open ? (
        <div role="note" style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: 12, background: C.surface }}>
          <div style={{ ...muted, color: C.textInk, fontWeight: 700, marginBottom: 4 }}>{PRIVACY_NOTE.title}</div>
          <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 4 }}>
            {PRIVACY_NOTE.lines.map((l) => <li key={l} style={{ ...muted, color: C.textInk }}>{l}</li>)}
          </ul>
        </div>
      ) : null}
    </span>
  );
}

// State that survives leaving the tab and coming back (until the browser tab is closed): whose territory, which card, what was typed.
function useSessionState(key, initial) {
  const [value, setValue] = useState(() => { try { return sessionStorage.getItem(key) ?? initial; } catch (_) { return initial; } });
  const set = useCallback((v) => { setValue(v); try { sessionStorage.setItem(key, v); } catch (_) { /* private mode: it just will not be kept */ } }, [key]);
  return [value, set];
}

// The advisor an administrator chose last, kept on this browser for each user (a new tab or a new sign-in still opens on them). The session
// copy wins while it exists; the person must still be in the list, or the page falls back to "Choose an advisor".
const lastAdvisorKey = (userKey) => (userKey ? `territory.last_advisor.${userKey}` : "");
export function readLastAdvisor(userKey) {
  try { return (lastAdvisorKey(userKey) && localStorage.getItem(lastAdvisorKey(userKey))) || ""; } catch (_) { return ""; }
}
export function writeLastAdvisor(userKey, id) {
  try { if (lastAdvisorKey(userKey)) { if (id) localStorage.setItem(lastAdvisorKey(userKey), id); else localStorage.removeItem(lastAdvisorKey(userKey)); } } catch (_) { /* not kept */ }
}

// viewFor ({id, name}): one advisor's list opened from Team activity by their regional manager (plan 17, D4): read only, no buttons, with the
// activity filters. The server refuses any write from there too.
export function TerritoryView({ isAdmin, canEdit = true, toast, viewFor = null, userKey = "", onGiveArea = null }) {
  const [people, setPeople] = useState(null);
  const keep = `territory.${viewFor ? viewFor.id : "own"}`;
  const [forId, setForIdState] = useSessionState(`${keep}.person`, isAdmin && !viewFor ? readLastAdvisor(userKey) : "");
  const setForId = useCallback((id) => { setForIdState(id); if (isAdmin && !viewFor && id) writeLastAdvisor(userKey, id); }, [setForIdState, isAdmin, viewFor, userKey]);
  const [tile, setTile] = useSessionState(`${keep}.tile`, "all");
  const [typed, setTyped] = useSessionState(`${keep}.q`, "");
  const [q, setQ] = useState(typed);
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(() => readListSize(!!viewFor)); // businesses to a page; kept for next time
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [openId, setOpenId] = useState("");
  const [sheet, setSheet] = useState(null); // {target: {id, name}, kind, startedAt}
  const [pending, setPending] = useState(null); // a call started from here, waiting for its outcome
  const [fresh, setFresh] = useState(null); // the panel's business as the last save returned it
  const [acting, setActing] = useState(false);
  const [view, setView] = useSessionState(`${keep}.view`, "today"); // "today" (ten to contact first) or "all"
  const [today, setToday] = useState(null);
  const [report, setReport] = useState(null);
  const asked = useRef(0);
  const picking = isAdmin && !viewFor; // an administrator chooses whose territory
  const who = viewFor ? viewFor.id : (isAdmin ? forId : "");
  const viewingOther = Boolean(viewFor) || (isAdmin && Boolean(forId)); // only the advisor who owns a territory logs, changes or deletes in it
  const editable = canEdit && !viewingOther;
  // The advisor picker sits in the top bar beside the page name on a wide screen; narrower ones keep it on the page.
  const barSlotEl = useHeadSlot();
  const wideBar = useWideHead();
  const barSlot = barSlotEl && wideBar ? barSlotEl : null;

  useEffect(() => {
    if (!picking) return;
    api.getTerritoryPeople().then((r) => {
      setPeople(r.people || []);
      if ((r.people || []).length === 1) setForId(r.people[0].id);
      else if (forId && !(r.people || []).some((p) => p.id === forId)) setForId(""); // the remembered person is no longer in the list
    }).catch((e) => setErr(errorText(e)));
  }, [picking]); // eslint-disable-line react-hooks/exhaustive-deps -- runs once per mode; the remembered person is checked against the list it returns

  useEffect(() => { const t = setTimeout(() => setQ(typed), 300); return () => clearTimeout(t); }, [typed]);
  const clearSearch = () => { setTyped(""); setQ(""); };

  const load = useCallback(async (nextPage = 1) => {
    if (picking && !forId) { setData(null); setRows([]); return; }
    const mine = ++asked.current;
    setLoading(true); setErr("");
    try {
      const r = await api.getTerritory(territoryQuery({ tile, q, page: nextPage, size, forId: who }));
      if (mine !== asked.current) return;
      // Only the first page carries "New in your areas"; a later page keeps the one already shown.
      setData((prev) => (nextPage > 1 && prev && r.new_in_area == null ? { ...r, new_in_area: prev.new_in_area } : r));
      setPage(nextPage);
      setRows(r.rows || []);
    } catch (e) {
      if (mine !== asked.current) return;
      setErr(errorText(e, "Couldn't load your territory. Try again."));
      if (nextPage === 1) { setData(null); setRows([]); }
    } finally {
      if (mine === asked.current) setLoading(false);
    }
  }, [picking, forId, who, tile, q, size]);

  useEffect(() => { load(1); }, [load]);

  const loadToday = useCallback(async () => {
    if (picking && !forId) { setToday(null); return; }
    try { setToday(await api.getTerritoryToday(forParam(who))); } catch (e) { setErr(errorText(e, "Couldn't load today's list. Try again.")); }
  }, [picking, forId, who]);
  useEffect(() => { if (view === "today") loadToday(); }, [view, loadToday]);
  useEffect(() => {
    if (!isAdmin || viewFor) return;
    api.getTerritoryTodayReport(7).then(setReport).catch(() => setReport(null));
  }, [isAdmin, viewFor]);

  // The first open of a territory is worked out in the background (about half a minute): ask again until it is ready. A day-old territory
  // is shown at once while it is refreshed, and checked again a little later.
  const building = Boolean(data && data.building);
  const waiting = building && !data.counts;
  useEffect(() => {
    if (!building) return undefined;
    const t = setTimeout(() => load(1), waiting ? 4000 : 20000);
    return () => clearTimeout(t);
  }, [building, waiting, data, load]);

  // After an action in the panel, refresh what is on screen (the same pages), so the pills and tile counts follow at once.
  const refresh = useCallback(async () => {
    if (picking && !forId) return;
    try {
      const r = await api.getTerritory(territoryQuery({ tile, q, page, size, forId: who }));
      setData((prev) => (r.new_in_area == null && prev ? { ...r, new_in_area: prev.new_in_area } : r)); setRows(r.rows || []);
      if (view === "today") loadToday();
    } catch (_) { /* the panel already showed what happened */ }
  }, [picking, forId, who, tile, q, page, size, view, loadToday]);

  // Plan 17, C2: back from the dialler (the tab shows again, or the window gets focus) within two hours, the outcome sheet opens with the
  // time the call started. A banner keeps the way back for a desktop with no dialler.
  useEffect(() => {
    const store = typeof sessionStorage !== "undefined" ? sessionStorage : null;
    if (!store) return undefined;
    setPending(readPendingCall(store));
    const back = () => {
      if (document.visibilityState === "hidden") return;
      const p = readPendingCall(store);
      if (!p || Date.now() - Number(p.started_at) < 2000) { setPending(p); return; }
      clearPendingCall(store);
      setPending(null);
      setSheet({ target: { id: p.business_id, name: p.name }, kind: "call", startedAt: Number(p.started_at), forQ: p.forQ || "" });
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => { document.removeEventListener("visibilitychange", back); window.removeEventListener("focus", back); };
  }, []);

  const forQ = forParam(who);

  const startCall = useCallback((target, number) => {
    if (!number) return;
    const entry = { business_id: target.id, name: target.name, started_at: Date.now(), forQ };
    try { savePendingCall(sessionStorage, entry); } catch (_) { /* no session storage: the banner below still offers the sheet */ }
    setPending(entry);
    window.location.href = telHref(number);
  }, [forQ]);

  const tapping = useRef(false); // a second tap while the first is still being saved does nothing (state alone is too slow for a double tap)
  const onAction = useCallback(async (kind, target, number = "") => {
    if ((kind === "letter" || kind === "call") && tapping.current) return;
    if (kind === "letter") {
      tapping.current = true;
      setActing(true);
      try {
        const r = await logLetter(target.id, forQ);
        if (r && r.id === openId) setFresh(r);
        toast?.("Letter logged.");
        refresh();
      } catch (e) { toast?.(errorText(e)); refresh(); }
      tapping.current = false;
      setActing(false);
      return;
    }
    if (kind === "call") {
      if (number) { startCall(target, number); return; }
      tapping.current = true;
      setActing(true);
      try {
        const d = await api.getTerritoryBusiness(target.id, forQ); // the number is only handed over when a call is allowed now
        if (d.phone) startCall(target, d.phone); else toast?.(d.channels?.call?.reason || "No number to call.");
      } catch (e) { toast?.(errorText(e)); }
      tapping.current = false;
      setActing(false);
      return;
    }
    setSheet({ target: { id: target.id, name: target.name, kind: target.kind, channels: target.channels, dnc: target.dnc }, kind, forQ });
  }, [forQ, openId, refresh, startCall, toast]);

  const [rechecking, setRechecking] = useState("");
  const recheckOne = useCallback(async (row) => {
    setRechecking(row.id);
    try {
      const r = await api.territoryCheckTps(row.id, { google: false }, forQ);
      const call = r.business?.channels?.call;
      toast?.(r.note || (call?.state === "yes" ? `${row.name}: checked, you can call now.` : `${row.name}: checked. ${call?.reason || ""}`.trim()));
      announceCreditsChanged();
      refresh();
    } catch (e) { toast?.(errorText(e)); }
    setRechecking("");
  }, [forQ, refresh, toast]);

  const saved = (r) => {
    setSheet(null);
    if (r && r.id === openId) setFresh(r);
    toast?.(r?.message || "Logged.");
    refresh();
  };

  const person = viewFor || (isAdmin && people ? people.find((p) => p.id === forId) : null);
  const total = data ? Number(data.total || 0) : 0;
  const pages = Math.max(1, Math.ceil(total / size));
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(total, page * size);
  const pickSize = (n) => { const v = clampListSize(n, viewFor ? VIEW_DEFAULT : LIST_DEFAULT); setSize(v); writeListSize(v, !!viewFor); }; // a new size starts again at page 1 (load does)

  const next = editable ? territoryNext(today) : null;
  const picker = (
    <select id="tr-person" aria-label="Whose territory" className="ui-input" style={{ width: 240, maxWidth: "100%", height: 36, marginLeft: barSlot ? 14 : 0 }} value={forId} onChange={(e) => { setForId(e.target.value); setTile("all"); }}>
      <option value="">Choose an advisor</option>
      {(people || []).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.districts.length} {p.districts.length === 1 ? "district" : "districts"}</option>)}
    </select>
  );
  return (
    <div className={viewFor ? undefined : "tr-fit"} style={viewFor ? { display: "grid", gap: 14, fontFamily: FONT_BODY } : { fontFamily: FONT_BODY }}>
      <style>{css}</style>
      {picking ? (barSlot ? createPortal(picker, barSlot) : picker) : null}
      {picking && people && !people.length ? (
        <EmptyState icon={MapPin} title="Give each advisor an area" body="Choose the postcode districts each person looks after. Their companies, calls and visits then show here.">
          {onGiveArea ? <button type="button" className="ui-btn ui-btn--primary" onClick={onGiveArea}>Set up areas</button> : <span style={muted}>You set these in Administration.</span>}
        </EmptyState>
      ) : null}

      {picking && !forId && people && people.length ? (
        <EmptyState icon={MapPin} title="Whose territory do you want to see?" body="Pick an advisor to see their businesses, and who to contact first.">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
            {people.slice(0, 8).map((p) => <button key={p.id} type="button" className="ui-btn ui-btn--secondary" onClick={() => { setForId(p.id); setTile("all"); }}>{p.name}</button>)}
          </div>
          {people.length > 8 ? <span style={muted}>The others are in the advisor menu at the top.</span> : null}
        </EmptyState>
      ) : null}

      {data ? (
        <div style={{ ...muted, display: "flex", gap: 6, alignItems: "center" }}>
          <MapPin size={14} aria-hidden="true" />
          <span>{person ? `${person.name}'s territory: ` : "Your territory: "}{data.districts.join(", ")}. Existing members are left out.</span>
        </div>
      ) : null}
      {isAdmin && !viewFor && forId && data ? <div role="note" style={{ ...muted, color: C.textInk }}>{readOnlyLine(person?.name)}</div> : null}
      {!isAdmin && !viewFor && data ? <div style={{ display: "flex", gap: 8, alignItems: "flex-start", flexWrap: "wrap" }}><MyActivityExport toast={toast} /><PrivacyNote /></div> : null}

      {data?.counts && data.new_in_area && !q ? <NewInArea key={`${who}:${data.built_at || ""}`} info={data.new_in_area} forQ={forQ} onOpen={setOpenId} toast={toast} /> : null}

      {data?.counts ? (
        <div role="tablist" aria-label="My territory" className="lad-seg" style={{ alignSelf: "flex-start", justifySelf: "start", minHeight: 40 }}>
          <style>{LISTS_CSS}</style>
          {[["today", "Today"], ["all", "All businesses"]].map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} data-on={view === id} onClick={() => setView(id)}>{label}</button>
          ))}
        </div>
      ) : null}
      {data?.counts && view === "today" ? (
        <div className={viewFor ? undefined : "tr-scroll"} style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8, alignContent: "start" }}>
          {next ? <NextLine what={next.what} why={todayLine(today)} button={next.button} onGo={() => setOpenId(next.id)} /> : <div role="status" style={{ ...muted, color: C.textInk, fontWeight: 600 }}>{todayLine(today)}</div>}
          {report && reportLine(report) ? <div style={muted}>{reportLine(report)}</div> : null}
          {today && !today.rows?.length ? <div style={muted}>{TODAY_EMPTY}</div> : null}
          <div className="tr-list">
            {(today?.rows || []).map((r) => <Row key={r.id} row={r} onOpen={setOpenId} canEdit={editable && !acting} onAction={onAction} />)}
          </div>
        </div>
      ) : null}
      {view === "all" && data?.counts ? <StatStrip label="Show businesses" min={130} items={tileCards(data.counts).map((c) => ({ key: c.id, label: c.label, title: c.tip, value: c.count.toLocaleString("en-GB"), note: c.sub, bad: c.id === "flagged" && c.count > 0, on: tile === c.id, onClick: () => setTile(tile === c.id ? "all" : c.id) }))} /> : null}
      {view === "all" && !q && data?.counts ? <TpsRecheckAll counts={data.counts} forQ={forQ} canEdit={editable} toast={toast} onDone={refresh} /> : null}

      {view === "all" && (data?.counts || q) ? (
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <label style={{ position: "relative", display: "block", width: "100%", maxWidth: 320 }}>
          <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Find a business by name or postcode</span>
          <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: 11, color: C.slate }} />
          <input id="tr-q" className="ui-input" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape" && typed) { e.preventDefault(); clearSearch(); } }}
            placeholder="Search by name or postcode" style={{ height: 36, paddingLeft: 30, paddingRight: typed ? 34 : 12, width: "100%" }} />
          {typed ? <button type="button" className="tr-clear" aria-label="Clear search" title="Clear search" onClick={(e) => { e.preventDefault(); clearSearch(); document.getElementById("tr-q")?.focus(); }}><X size={15} aria-hidden="true" /></button> : null}
        </label>
        {data?.counts ? <LoggedFilter counts={data.counts} active={tile} onPick={setTile} /> : null}
        {typed || tile !== "all" ? (
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 36 }} onClick={() => { clearSearch(); setTile("all"); }}
            title="Clear the search and the picked card or filter, and show every business">
            <X size={14} aria-hidden="true" /> Clear filters
          </button>
        ) : null}
        </div>
      ) : null}

      {pending && !sheet ? (
        <div role="status" style={{ ...muted, color: C.textInk, border: `1px solid ${C.border}`, borderRadius: 10, padding: 10, background: C.surface, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ flex: 1, minWidth: 180 }}>Call to {pending.name}: log what happened.</span>
          <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" style={{ minHeight: 44 }}
            onClick={() => { clearPendingCall(sessionStorage); setPending(null); setSheet({ target: { id: pending.business_id, name: pending.name }, kind: "call", startedAt: Number(pending.started_at), forQ: pending.forQ || "" }); }}>
            Log the call
          </button>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ minHeight: 44 }} onClick={() => { clearPendingCall(sessionStorage); setPending(null); }}>Not now</button>
        </div>
      ) : null}

      {data?.stale ? <div role="status" style={muted}>{STALE_LINE}</div> : null}
      {data?.notice ? <div role="status" style={{ ...muted, color: C.textInk }}>{data.notice}</div> : null}
      {err ? <div role="alert" style={{ ...muted, color: C.dangerInk }}>{err}</div> : null}

      {data?.counts && !rows.length && !loading ? (q && tileMissLine(tile, data.counts) ? (
        <div role="status" style={{ ...muted, color: C.textInk, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <span>{tileMissLine(tile, data.counts)}</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setTile("all")}>Show in All businesses</button>
        </div>
      ) : <div style={muted}>{q ? "No business matches that." : "No business in this view."}</div>) : null}
      <div className="tr-scroll" hidden={view !== "all" && Boolean(data?.counts)} aria-busy={loading ? "true" : "false"}>
        {waiting || (loading && !(picking && !forId)) ? (
          // The app's one loading look, centred in the space the list will fill (when a person is picked, a filter changes, or the territory is being built).
          <div style={{ minHeight: "52vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
            <Loader label={waiting ? "Getting the territory ready" : "Working out who you can contact"} detail={waiting ? readyLine(data.districts) : undefined} />
          </div>
        ) : (
        <div className="tr-list">
          {rows.map((r) => <Row key={r.id} row={r} onOpen={setOpenId} canEdit={editable && !acting} onAction={onAction} onRecheck={recheckOne} rechecking={rechecking === r.id} />)}
        </div>
        )}
      </div>
      {total > 0 && (view === "all" || !data?.counts) ? (
        <div style={{ flex: "0 0 auto" }}>
          <Pager page={page} size={size} total={total} shown={rows.length} onPage={load} busy={loading} sizes={withSize(viewFor ? VIEW_SIZES : LIST_SIZES, size)} onSize={pickSize} />
        </div>
      ) : null}

      <TerritoryPanel businessId={openId} forId={who} canEdit={editable} onClose={() => setOpenId("")} onChanged={refresh} toast={toast}
        fresh={fresh} onAction={onAction} acting={acting}
        onEdit={editable ? (a, target) => setSheet({ target, kind: a.kind, editing: a, forQ }) : undefined} />
      {sheet ? (
        <OutcomeSheet key={`${sheet.target.id}:${sheet.kind}:${sheet.startedAt || 0}:${sheet.editing?.id || ""}`} target={sheet.target} kind={sheet.kind}
          startedAt={sheet.startedAt} editing={sheet.editing}
          choices={data} forQ={sheet.forQ ?? forQ} onSaved={saved} onClose={() => setSheet(null)} />
      ) : null}
    </div>
  );
}
