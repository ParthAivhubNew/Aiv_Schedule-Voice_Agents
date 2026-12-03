import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronRight, Download, MapPin, Search, Sparkles } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { FilterCards } from "../FilterCards";
import { saveBlob } from "../importMatchLogic";
import { CHANNELS, PRIVACY_NOTE, STALE_LINE, clearPendingCall, dueLine, errorText, exportRange, recentLine, forParam, lastLine, NEW_DEFAULT, NEW_SIZES, clampNewSize, clampListSize, LIST_SIZES, readListSize, writeListSize, newHeading, newPaging, readNewSize, readPendingCall, readyLine, activityCards, readOnlyLine,
  savePendingCall, telHref, writeNewSize, showMoreText, territoryQuery, tileCards } from "./territoryLogic";
import { Pill, TerritoryPanel } from "./TerritoryPanel";
import { ActionButtons, OutcomeSheet, StatusChip, logLetter } from "./OutcomeSheet";

// My territory: one row per business in the advisor's postcode districts, four tiles that filter the list, and a side panel per business.
// Built for a phone in the field first: the rows stack, the panel fills the screen.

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
.tr-newhead { all: unset; box-sizing: border-box; cursor: pointer; display: flex; align-items: center; gap: 6px; width: 100%; font-size: 13.5px; font-weight: 700; color: var(--ui-ink, #111); border-radius: 8px; }
.tr-newhead:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 2px; }
.tr-newhead .tr-arrow { margin-left: auto; opacity: 0; transition: opacity .15s, transform .2s; color: var(--ui-muted, #5a6270); }
.tr-newhead:hover .tr-arrow, .tr-newhead:focus-visible .tr-arrow { opacity: 1; }
.tr-newhead[aria-expanded="true"] .tr-arrow { transform: rotate(90deg); }
@keyframes tr-shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }
.tr-skel { height: 64px; border-radius: var(--ui-r); border: 1px solid var(--ui-line); background: linear-gradient(90deg, var(--ui-sunken) 25%, var(--ui-surface) 50%, var(--ui-sunken) 75%); background-size: 200% 100%; animation: tr-shimmer 1.3s linear infinite; }
@media (prefers-reduced-motion: reduce) { .tr-skel { animation: none; } }
.tr-list { display: grid; gap: 8px; align-content: start; }
.tr-fit { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 12px; }
.tr-fit > * { flex-shrink: 0; }
.tr-fit > .tr-scroll { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding-right: 4px; }
@media (min-width: 900px) { .tr-card { grid-template-columns: minmax(0, 1fr) auto; align-items: center; padding: 0 14px 0 0; gap: 0 10px; } .tr-card > .tr-actions { padding: 0; flex-wrap: nowrap; } .tr-card.is-dnc > .tr-row { opacity: 0.55; } }
@media (max-width: 640px) { .tr-row { grid-template-columns: minmax(0, 1fr); } .tr-pills { justify-content: flex-start; } }
`;

// One business: the row opens the side panel; under it, the four buttons (plan 17, C2).
function Row({ row, onOpen, canEdit, onAction }) {
  const last = lastLine(row.last);
  return (
    <div className={row.dnc ? "tr-card is-dnc" : "tr-card"}>
      <button type="button" className={row.dnc ? "tr-row is-dnc" : "tr-row"} onClick={() => onOpen(row.id)} aria-label={`${row.name}. ${row.reason || "Every channel allowed"}`}>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontSize: 14.5, fontWeight: 700, color: C.textInk, overflowWrap: "anywhere" }}>{row.name}</span>
          <StatusChip status={row.status} />
        </span>
        <span style={{ display: "block", ...muted }}>
          {[row.type, row.postcode || row.district, row.area, row.fit != null ? `Fit ${Math.round(row.fit)}` : ""].filter(Boolean).join(" · ")}
        </span>
        {row.dnc ? <span style={{ display: "block", ...muted, color: C.textInk }}>Asked not to be contacted</span>
          : row.reason ? <span style={{ display: "block", ...muted, color: C.textInk }}>{row.reason}</span> : null}
        {last ? <span style={{ display: "block", ...muted }}>{last}</span> : null}
        {row.recent_other ? <span style={{ display: "block", ...muted, color: C.amber, fontWeight: 600 }}>{recentLine(row.recent_other)}</span> : null}
        {row.follow_up_due ? <span style={{ display: "block", ...muted, color: C.amber, fontWeight: 600 }}>{dueLine(row.follow_up_due)}</span> : null}
      </span>
      <span className="tr-pills">{CHANNELS.map((c) => <Pill key={c.id} channel={c.id} answer={row.channels?.[c.id]} />)}</span>
      </button>
      <ActionButtons row={row} canEdit={canEdit} onAction={(k) => onAction(k, row)} />
    </div>
  );
}

// "New in your areas" (plan 16, step 1.3): businesses registered, or with a new director, in the last 30 days, newest first, 5 to a page.
// The first page comes with the list; Previous and Next ask the server for the others. Each row opens the same side panel as the list.
function NewInArea({ info, forQ, onOpen }) {
  const [shown, setShown] = useState(info);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [size, setSize] = useState(readNewSize); // 5, 10, 25, 50 or their own number; kept for next time
  const [custom, setCustom] = useState(false);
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
    <section aria-label="New in your areas" style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: "8px 12px", background: C.surface, display: "grid", gap: 8, flex: "0 0 auto", ...(size > NEW_DEFAULT ? { maxHeight: "40vh", overflowY: "auto" } : null) }}>
      <button type="button" className="tr-newhead" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <Sparkles size={15} aria-hidden="true" style={{ color: C.cobalt }} /> <span>{newHeading(info)}</span>
        <ChevronRight className="tr-arrow" size={16} aria-hidden="true" />
      </button>
      {open ? (shown.rows || []).map((r) => (
        <button key={r.id} type="button" className="tr-row" onClick={() => onOpen(r.id)} aria-label={`${r.name}. ${r.why}`}>
          <span style={{ minWidth: 0 }}>
            <span style={{ display: "block", fontSize: 14, fontWeight: 700, color: C.textInk, overflowWrap: "anywhere" }}>{r.name}</span>
            <span style={{ display: "block", ...muted }}>{[r.type, r.postcode].filter(Boolean).join(" \u00b7 ")}</span>
          </span>
          <span style={{ ...muted, color: C.textInk, fontWeight: 600 }}>{r.why}</span>
        </button>
      )) : null}
      {open && (pg.total > NEW_DEFAULT || size !== NEW_DEFAULT) ? (
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy || !pg.prev} onClick={() => go(pg.page - 1)}>Previous</button>
          <span style={muted}>{pg.from.toLocaleString()} to {pg.to.toLocaleString()} of {pg.total.toLocaleString()}</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={busy || !pg.next} onClick={() => go(pg.page + 1)}>Next</button>
          <label style={{ ...muted, display: "inline-flex", alignItems: "center", gap: 6, marginLeft: "auto" }}>
            Show
            <select className="ui-input" style={{ height: 30, width: "auto" }} value={custom || !NEW_SIZES.includes(size) ? "custom" : String(size)}
              onChange={(e) => { if (e.target.value === "custom") setCustom(true); else { setCustom(false); pick(e.target.value); } }}>
              {NEW_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
              <option value="custom">Other…</option>
            </select>
            {custom || !NEW_SIZES.includes(size) ? (
              <input className="ui-input" type="number" min={1} max={50} aria-label="How many to show, up to 50" defaultValue={size} style={{ height: 30, width: 70 }}
                onChange={(e) => { const v = Number(e.target.value); if (v >= 1 && v <= 50) pick(v); }} />
            ) : null}
            a page
          </label>
          {failed ? <span role="alert" style={{ ...muted, color: C.dangerInk }}>Couldn't load that page. Try again.</span> : null}
        </div>
      ) : null}
    </section>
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

// viewFor ({id, name}): one advisor's list opened from Team activity by their regional manager (plan 17, D4): read only, no buttons, with the
// activity filters. The server refuses any write from there too.
export function TerritoryView({ isAdmin, canEdit = true, toast, viewFor = null }) {
  const [people, setPeople] = useState(null);
  const [forId, setForId] = useState("");
  const [tile, setTile] = useState("all");
  const [q, setQ] = useState("");
  const [typed, setTyped] = useState("");
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(readListSize); // businesses to a page; kept for next time
  const [customSize, setCustomSize] = useState(false);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [openId, setOpenId] = useState("");
  const [sheet, setSheet] = useState(null); // {target: {id, name}, kind, startedAt}
  const [pending, setPending] = useState(null); // a call started from here, waiting for its outcome
  const [fresh, setFresh] = useState(null); // the panel's business as the last save returned it
  const [acting, setActing] = useState(false);
  const asked = useRef(0);
  const picking = isAdmin && !viewFor; // an administrator chooses whose territory
  const who = viewFor ? viewFor.id : (isAdmin ? forId : "");
  const editable = canEdit && !viewFor;

  useEffect(() => {
    if (!picking) return;
    api.getTerritoryPeople().then((r) => {
      setPeople(r.people || []);
      if ((r.people || []).length === 1) setForId(r.people[0].id);
    }).catch((e) => setErr(errorText(e)));
  }, [picking]);

  useEffect(() => { const t = setTimeout(() => setQ(typed), 300); return () => clearTimeout(t); }, [typed]);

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
    } catch (_) { /* the panel already showed what happened */ }
  }, [picking, forId, who, tile, q, page, size]);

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

  const onAction = useCallback(async (kind, target, number = "") => {
    if (kind === "letter") {
      setActing(true);
      try {
        const r = await logLetter(target.id, forQ);
        if (r && r.id === openId) setFresh(r);
        toast?.("Letter logged.");
        refresh();
      } catch (e) { toast?.(errorText(e)); }
      setActing(false);
      return;
    }
    if (kind === "call") {
      if (number) { startCall(target, number); return; }
      setActing(true);
      try {
        const d = await api.getTerritoryBusiness(target.id, forQ); // the number is only handed over when a call is allowed now
        if (d.phone) startCall(target, d.phone); else toast?.(d.channels?.call?.reason || "No number to call.");
      } catch (e) { toast?.(errorText(e)); }
      setActing(false);
      return;
    }
    setSheet({ target: { id: target.id, name: target.name, kind: target.kind, channels: target.channels, dnc: target.dnc }, kind, forQ });
  }, [forQ, openId, refresh, startCall, toast]);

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
  const pickSize = (n) => { const v = clampListSize(n); setSize(v); writeListSize(v); }; // a new size starts again at page 1 (load does)

  return (
    <div className={viewFor ? undefined : "tr-fit"} style={viewFor ? { display: "grid", gap: 14, fontFamily: FONT_BODY } : { fontFamily: FONT_BODY }}>
      <style>{css}</style>
      {viewFor ? (
        <div role="note" style={{ ...muted, color: C.textInk, border: `1px solid ${C.border}`, borderRadius: 10, padding: "10px 12px", background: C.surface }}>
          {readOnlyLine(viewFor.name)}
        </div>
      ) : null}
      {picking ? (
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <label htmlFor="tr-person" style={{ ...muted, color: C.textInk, fontWeight: 600 }}>Whose territory</label>
          <select id="tr-person" className="ui-input" style={{ maxWidth: 360 }} value={forId} onChange={(e) => { setForId(e.target.value); setTile("all"); }}>
            <option value="">Choose an advisor</option>
            {(people || []).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.districts.join(", ")})</option>)}
          </select>
          {people && !people.length ? <span style={muted}>Nobody has a territory yet. Give advisors their postcode districts in Administration.</span> : null}
        </div>
      ) : null}

      {data ? (
        <div style={{ ...muted, display: "flex", gap: 6, alignItems: "center" }}>
          <MapPin size={14} aria-hidden="true" />
          <span>{person ? `${person.name}'s territory: ` : "Your territory: "}{data.districts.join(", ")}. Existing members are left out.</span>
        </div>
      ) : null}
      {!isAdmin && !viewFor && data ? <div style={{ display: "flex", gap: 8, alignItems: "flex-start", flexWrap: "wrap" }}><MyActivityExport toast={toast} /><PrivacyNote /></div> : null}

      {data?.counts && data.new_in_area && !q ? <NewInArea key={`${who}:${data.built_at || ""}`} info={data.new_in_area} forQ={forQ} onOpen={setOpenId} /> : null}

      {data?.counts ? <FilterCards cards={tileCards(data.counts)} active={tile} onPick={(id) => setTile(id)} /> : null}
      {viewFor && data?.counts ? (
        <div style={{ display: "grid", gap: 6 }}>
          <div style={{ ...muted, color: C.textInk, fontWeight: 600 }}>What has been done</div>
          <FilterCards cards={activityCards(data.counts)} active={tile} onPick={(id) => setTile(id)} />
        </div>
      ) : null}

      {data?.counts || q ? (
        <div className="ui-field" style={{ display: "flex", alignItems: "center", gap: 8, maxWidth: 420 }}>
          <Search size={15} aria-hidden="true" style={{ color: C.slate }} />
          <label htmlFor="tr-q" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Find a business by name or postcode</label>
          <input id="tr-q" className="ui-input" style={{ border: 0, boxShadow: "none", flex: 1 }} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Name or postcode" />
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

      {waiting ? (
        <div role="status" style={{ ...muted, color: C.textInk, border: `1px solid ${C.border}`, borderRadius: 10, padding: 14, background: C.surface }}>
          {readyLine(data.districts)}
        </div>
      ) : null}
      {data?.stale ? <div role="status" style={muted}>{STALE_LINE}</div> : null}
      {data?.notice ? <div role="status" style={{ ...muted, color: C.textInk }}>{data.notice}</div> : null}
      {err ? <div role="alert" style={{ ...muted, color: C.dangerInk }}>{err}</div> : null}
      {loading && !rows.length ? <div role="status" style={muted}>Working out who you can contact…</div> : null}
      {picking && !forId && !err ? <div style={muted}>Choose an advisor to see their territory, the businesses in it and who they may contact.</div> : null}

      {data?.counts && !rows.length && !loading ? <div style={muted}>{q ? "No business matches that." : "No business in this view."}</div> : null}
      <div className="tr-scroll" aria-busy={loading ? "true" : "false"}>
        <div className="tr-list">
          {loading && data?.counts && !data.building
            ? Array.from({ length: Math.min(size, 7) }, (_, i) => <div key={i} className="tr-skel" aria-hidden="true" style={{ animationDelay: `${i * 90}ms` }} />)
            : rows.map((r) => <Row key={r.id} row={r} onOpen={setOpenId} canEdit={editable && !acting} onAction={onAction} />)}
        </div>
      </div>
      {total > 0 ? (
        <div style={{ display: "flex", gap: 10, alignItems: "center", flex: "0 0 auto", flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={loading || page <= 1} onClick={() => load(page - 1)}>Previous</button>
          <span style={muted}>{from.toLocaleString("en-GB")} to {to.toLocaleString("en-GB")} of {total.toLocaleString("en-GB")} · page {page} of {pages.toLocaleString("en-GB")}</span>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" disabled={loading || page >= pages} onClick={() => load(page + 1)}>Next</button>
          <label style={{ ...muted, display: "inline-flex", alignItems: "center", gap: 6, marginLeft: "auto" }}>
            Show
            <select className="ui-input" style={{ height: 30, width: "auto" }} value={customSize || !LIST_SIZES.includes(size) ? "custom" : String(size)}
              onChange={(e) => { if (e.target.value === "custom") setCustomSize(true); else { setCustomSize(false); pickSize(e.target.value); } }}>
              {LIST_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
              <option value="custom">Other…</option>
            </select>
            {customSize || !LIST_SIZES.includes(size) ? (
              <input className="ui-input" type="number" min={1} max={50} aria-label="How many to show, up to 50" defaultValue={size} style={{ height: 30, width: 70 }}
                onChange={(e) => { const v = Number(e.target.value); if (v >= 1 && v <= 50) pickSize(v); }} />
            ) : null}
            a page
          </label>
        </div>
      ) : null}

      <TerritoryPanel businessId={openId} forId={who} canEdit={editable} onClose={() => setOpenId("")} onChanged={refresh} toast={toast}
        fresh={fresh} onAction={onAction}
        onEdit={(a, target) => setSheet({ target, kind: a.kind, editing: a, forQ })} />
      {sheet ? (
        <OutcomeSheet key={`${sheet.target.id}:${sheet.kind}:${sheet.startedAt || 0}:${sheet.editing?.id || ""}`} target={sheet.target} kind={sheet.kind}
          startedAt={sheet.startedAt} editing={sheet.editing}
          choices={data} forQ={sheet.forQ ?? forQ} onSaved={saved} onClose={() => setSheet(null)} />
      ) : null}
    </div>
  );
}
