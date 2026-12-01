import React, { useCallback, useEffect, useRef, useState } from "react";
import { MapPin, Search, Sparkles } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { FilterCards } from "../FilterCards";
import { CHANNELS, STALE_LINE, errorText, lastLine, newHeading, newMoreText, newRows, readyLine, showMoreText, territoryQuery, tileCards } from "./territoryLogic";
import { Pill, TerritoryPanel } from "./TerritoryPanel";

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
@media (max-width: 640px) { .tr-row { grid-template-columns: minmax(0, 1fr); } .tr-pills { justify-content: flex-start; } }
`;

function Row({ row, onOpen }) {
  const last = lastLine(row.last);
  return (
    <button type="button" className={row.dnc ? "tr-row is-dnc" : "tr-row"} onClick={() => onOpen(row.id)} aria-label={`${row.name}. ${row.reason || "Every channel allowed"}`}>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: "block", fontSize: 14.5, fontWeight: 700, color: C.textInk, overflowWrap: "anywhere" }}>{row.name}</span>
        <span style={{ display: "block", ...muted }}>
          {[row.type, row.postcode || row.district, row.area, row.fit != null ? `Fit ${Math.round(row.fit)}` : ""].filter(Boolean).join(" · ")}
        </span>
        {row.dnc ? <span style={{ display: "block", ...muted, color: C.textInk }}>Asked not to be contacted</span>
          : row.reason ? <span style={{ display: "block", ...muted, color: C.textInk }}>{row.reason}</span> : null}
        {last ? <span style={{ display: "block", ...muted }}>{last}</span> : null}
      </span>
      <span className="tr-pills">{CHANNELS.map((c) => <Pill key={c.id} channel={c.id} answer={row.channels?.[c.id]} />)}</span>
    </button>
  );
}

// "New in your areas" (plan 16, step 1.3): businesses registered, or with a new director, in the last 30 days, newest first. A few show; the
// rest open with "Show all". Each opens the same side panel as the list.
function NewInArea({ info, onOpen }) {
  const [all, setAll] = useState(false);
  const rows = newRows(info, all);
  const more = newMoreText(info, all);
  return (
    <section aria-label="New in your areas" style={{ border: `1px solid ${C.border}`, borderRadius: 10, padding: 12, background: C.surface, display: "grid", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13.5, fontWeight: 700, color: C.textInk }}>
        <Sparkles size={15} aria-hidden="true" style={{ color: C.cobalt }} /> {newHeading(info)}
      </div>
      {rows.map((r) => (
        <button key={r.id} type="button" className="tr-row" onClick={() => onOpen(r.id)} aria-label={`${r.name}. ${r.why}`}>
          <span style={{ minWidth: 0 }}>
            <span style={{ display: "block", fontSize: 14, fontWeight: 700, color: C.textInk, overflowWrap: "anywhere" }}>{r.name}</span>
            <span style={{ display: "block", ...muted }}>{[r.type, r.postcode].filter(Boolean).join(" · ")}</span>
          </span>
          <span style={{ ...muted, color: C.textInk, fontWeight: 600 }}>{r.why}</span>
        </button>
      ))}
      {more ? (all ? <div style={muted}>{more}</div>
        : <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => setAll(true)}>{more}</button></div>) : null}
    </section>
  );
}

export function TerritoryView({ isAdmin, canEdit = true, toast }) {
  const [people, setPeople] = useState(null);
  const [forId, setForId] = useState("");
  const [tile, setTile] = useState("all");
  const [q, setQ] = useState("");
  const [typed, setTyped] = useState("");
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [openId, setOpenId] = useState("");
  const asked = useRef(0);

  useEffect(() => {
    if (!isAdmin) return;
    api.getTerritoryPeople().then((r) => {
      setPeople(r.people || []);
      if ((r.people || []).length === 1) setForId(r.people[0].id);
    }).catch((e) => setErr(errorText(e)));
  }, [isAdmin]);

  useEffect(() => { const t = setTimeout(() => setQ(typed), 300); return () => clearTimeout(t); }, [typed]);

  const load = useCallback(async (nextPage = 1, keep = false) => {
    if (isAdmin && !forId) { setData(null); setRows([]); return; }
    const mine = ++asked.current;
    setLoading(true); setErr("");
    try {
      const r = await api.getTerritory(territoryQuery({ tile, q, page: nextPage, forId: isAdmin ? forId : "" }));
      if (mine !== asked.current) return;
      // Only the first page carries "New in your areas"; a later page keeps the one already shown.
      setData((prev) => (keep && prev && r.new_in_area == null ? { ...r, new_in_area: prev.new_in_area } : r));
      setPage(nextPage);
      setRows((prev) => (keep ? [...prev, ...(r.rows || [])] : r.rows || []));
    } catch (e) {
      if (mine !== asked.current) return;
      setErr(errorText(e, "Couldn't load your territory. Try again."));
      if (!keep) { setData(null); setRows([]); }
    } finally {
      if (mine === asked.current) setLoading(false);
    }
  }, [isAdmin, forId, tile, q]);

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
    if (isAdmin && !forId) return;
    try {
      const r = await api.getTerritory(territoryQuery({ tile, q, page: 1, size: page > 1 ? Math.min(200, page * 50) : 0, forId: isAdmin ? forId : "" }));
      setData(r); setRows(r.rows || []);
    } catch (_) { /* the panel already showed what happened */ }
  }, [isAdmin, forId, tile, q, page]);

  const person = isAdmin && people ? people.find((p) => p.id === forId) : null;
  const more = data ? showMoreText(rows.length, data.total) : "";

  return (
    <div style={{ display: "grid", gap: 14, fontFamily: FONT_BODY }}>
      <style>{css}</style>
      {isAdmin ? (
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

      {data?.counts && data.new_in_area && !q ? <NewInArea key={`${forId}:${data.built_at || ""}`} info={data.new_in_area} onOpen={setOpenId} /> : null}

      {data?.counts ? <FilterCards cards={tileCards(data.counts)} active={tile} onPick={(id) => setTile(id)} /> : null}

      {data?.counts || q ? (
        <div className="ui-field" style={{ display: "flex", alignItems: "center", gap: 8, maxWidth: 420 }}>
          <Search size={15} aria-hidden="true" style={{ color: C.slate }} />
          <label htmlFor="tr-q" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Find a business by name or postcode</label>
          <input id="tr-q" className="ui-input" style={{ border: 0, boxShadow: "none", flex: 1 }} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Name or postcode" />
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
      {isAdmin && !forId && !err ? <div style={muted}>Choose an advisor to see their territory, the businesses in it and who they may contact.</div> : null}

      {data?.counts && !rows.length && !loading ? <div style={muted}>{q ? "No business matches that." : "No business in this view."}</div> : null}
      <div style={{ display: "grid", gap: 8 }}>
        {rows.map((r) => <Row key={r.id} row={r} onOpen={setOpenId} />)}
      </div>
      {more ? (
        <div><button type="button" className="ui-btn ui-btn--secondary" disabled={loading} onClick={() => load(page + 1, true)}>{loading ? "Loading…" : more}</button></div>
      ) : null}

      <TerritoryPanel businessId={openId} forId={isAdmin ? forId : ""} canEdit={canEdit} onClose={() => setOpenId("")} onChanged={refresh} toast={toast} />
    </div>
  );
}
