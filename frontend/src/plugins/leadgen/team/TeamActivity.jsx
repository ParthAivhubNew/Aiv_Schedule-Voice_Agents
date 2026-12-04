import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useHeadSlot, useRoomyHead } from "../../../hub/headSlot";
import { ArrowLeft, Download, Eye, Search, Users } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { Banner, EmptyState, Pill, StatTile } from "../../../app/ui";
import { Loader } from "../../../app/Loader";
import { saveBlob } from "../importMatchLogic";
import { Pager } from "../../../components/Pager";
import { GridTools } from "../../../components/GridTools";
import { CSS as LISTS_CSS, SortHead } from "../ListsAdmin";
import { teamApi } from "./teamApi";
import { TerritoryView } from "../territory/TerritoryView";
import { readOnlyLine } from "../territory/territoryLogic";
import { BADGE_TONES, COLUMNS, EMPTY_DATES, LOAD_ERROR, PERIODS, csvName, headline, lastActiveText, periodQuery } from "./teamLogic";

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const th = { ...text, textAlign: "right", whiteSpace: "nowrap", position: "sticky", top: 0 }; // look comes from .ls-tbl, the same as the Lists table
const td = { ...text, textAlign: "right", fontVariantNumeric: "tabular-nums", verticalAlign: "middle" };

function PeriodButtons({ period, onPeriod, height = 44 }) {
  return (
    <div role="radiogroup" aria-label="Period" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
      {PERIODS.map((p) => (
        <button key={p.id} type="button" role="radio" aria-checked={period === p.id} onClick={() => onPeriod(p.id)}
          className={`ui-btn ${period === p.id ? "ui-btn--primary" : "ui-btn--secondary"}`} style={{ minHeight: height }}>{p.label}</button>
      ))}
    </div>
  );
}

function DateFields({ from, to, onFrom, onTo }) {
  return (
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
      <label style={{ ...muted, display: "grid", gap: 2 }}>From<input type="date" className="ui-input" value={from} max={to || undefined} onChange={(e) => onFrom(e.target.value)} style={{ minHeight: 44 }} /></label>
      <label style={{ ...muted, display: "grid", gap: 2 }}>To<input type="date" className="ui-input" value={to} min={from || undefined} onChange={(e) => onTo(e.target.value)} style={{ minHeight: 44 }} /></label>
    </div>
  );
}

function Badges({ codes, words }) {
  return (
    <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap", justifyContent: "flex-end", whiteSpace: "nowrap" }}>
      {(codes || []).map((b) => <Pill key={b} tone={BADGE_TONES[b] || "slate"} title={words?.[b]?.help}>{words?.[b]?.label || b}</Pill>)}
    </span>
  );
}

const sortValue = (r, key) => {
  if (key === "name") return (r.name || "").toLowerCase();
  if (key === "last_signed_in") return Date.parse(r.last_signed_in || "") || 0;
  if (key === "badge") return (r.badges || [])[0] || "";
  return Number(r[key]) || 0;
};
const firstDir = (k) => (k === "name" ? "asc" : "desc"); // names A to Z first, numbers and dates biggest first

const ADVISOR_PAGE_SIZES = [7, 10, 25, 50]; // seven advisors to a page, then the rest on the next

// The page's drawing, apart from the loading, so each state can be shown on its own.
export function TeamActivityBody({ data, error, loading, period, from, to, onPeriod, onFrom, onTo, onDownload, downloading = false, now, onOpen = null }) {
  const everyone = data?.rows || [];
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(ADVISOR_PAGE_SIZES[0]);
  const [find, setFind] = useState("");
  const [badge, setBadge] = useState("all");
  const [sort, setSort] = useState({ key: "", dir: "desc" }); // no sort chosen: the order the server sent
  useEffect(() => { setPage(1); }, [data, size, find, badge, sort]);
  const needle = find.trim().toLowerCase();
  const all = everyone
    .filter((r) => (badge === "all" ? true : (r.badges || []).includes(badge)))
    .filter((r) => !needle || `${r.name} ${(r.districts || []).join(" ")}`.toLowerCase().includes(needle))
    .map((r, i) => [r, i])
    .sort(([a, i], [b, j]) => {
      if (!sort.key) return i - j;
      const x = sortValue(a, sort.key); const y = sortValue(b, sort.key);
      return (x < y ? -1 : x > y ? 1 : 0) * (sort.dir === "asc" ? 1 : -1) || i - j;
    })
    .map(([r]) => r);
  const badgeCounts = (code) => (code === "all" ? everyone.length : everyone.filter((r) => (r.badges || []).includes(code)).length);
  const at = Math.min(page, Math.max(1, Math.ceil(all.length / size)));
  const rows = all.slice((at - 1) * size, at * size);
  // On a roomy screen the period buttons and the download sit in the top bar, in the place the page's description used to take.
  const slot = useHeadSlot();
  const roomy = useRoomyHead();
  const inBar = Boolean(slot && roomy);
  const csv = (h) => (data?.can_export && everyone.length ? (
    <button type="button" className="ui-btn ui-btn--secondary" style={{ minHeight: h }} disabled={downloading} onClick={onDownload}>
      <Download size={15} aria-hidden="true" /> {downloading ? "Downloading…" : "Download CSV"}
    </button>
  ) : null);
  return (
    <div style={{ display: "grid", gap: 14, minWidth: 0 }}>
      {data?.banner ? <Banner tone="info" icon={Eye}>{data.banner}</Banner> : null}
      {inBar ? createPortal(<div style={{ display: "flex", alignItems: "center", gap: 8, width: "100%", marginLeft: 14, minWidth: 0 }}><PeriodButtons period={period} onPeriod={onPeriod} height={40} /><span style={{ flex: 1 }} />{csv(40)}</div>, slot) : (
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between" }}>
          <PeriodButtons period={period} onPeriod={onPeriod} />
          {csv(44)}
        </div>
      )}
      {period === "custom" ? <DateFields from={from} to={to} onFrom={onFrom} onTo={onTo} /> : null}
      {period === "custom" && (!from || !to) ? <div style={muted}>{EMPTY_DATES}</div> : null}
      {error ? <div role="alert" style={{ ...text, fontSize: 13.5, color: C.red }}>{error}</div> : null}
      {loading ? (
        <div style={{ minHeight: "52vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
          <Loader label="Loading team activity" />
        </div>
      ) : null}
      {data && !loading ? (
        <>
          <div style={{ ...text, fontSize: 15, fontWeight: 700, color: C.textInk }}>{headline(data)}</div>
          {data.message ? <EmptyState icon={Users} title="No advisors to show" body={data.message} /> : null}
          {everyone.length ? (
            <>
              <section aria-label="Team totals" style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))" }}>
                {COLUMNS.map((c) => <StatTile key={c.id} label={c.label} value={data.totals?.[c.id] ?? 0} tone={c.id === "flagged_calls" && data.totals?.[c.id] ? "alert" : undefined} />)}
              </section>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <style>{LISTS_CSS}</style>
                {Object.keys(data.badges || {}).length ? (
                  <div role="group" aria-label="Show advisors" className="lad-seg">
                    {[["all", "All"], ...Object.entries(data.badges || {}).map(([k, w]) => [k, w.label])].map(([k, name]) => (
                      <button key={k} type="button" aria-pressed={badge === k} data-on={badge === k} onClick={() => setBadge(k)}>{name} {badgeCounts(k)}</button>
                    ))}
                  </div>
                ) : null}
                <label style={{ position: "relative", flex: "1 1 200px", maxWidth: 320 }}>
                  <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}>Search advisors</span>
                  <Search size={14} aria-hidden="true" style={{ position: "absolute", left: 10, top: 11, color: C.slate }} />
                  <input className="ui-input" value={find} placeholder="Search advisors or postcodes" onChange={(e) => setFind(e.target.value)} style={{ height: 36, paddingLeft: 30, width: "100%" }} />
                </label>
                <span id="team-grid-slot" style={{ marginLeft: "auto", display: "inline-flex", gap: 8, alignItems: "center" }} />
              </div>
              <GridTools id="team-activity" into="team-grid-slot" />
              <div style={{ border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface, overflowX: "auto", maxWidth: "100%" }}>
                <table className="ui-table ls-tbl" style={{ borderCollapse: "collapse", width: "100%", minWidth: 900 }}>
                  <caption style={{ ...muted, textAlign: "left", padding: "8px 10px" }}>One line per advisor, from the activity they logged {data.period?.words}.</caption>
                  <thead>
                    <tr>
                      <SortHead label="Advisor" k="name" sort={sort} onSort={setSort} dirFor={firstDir} style={{ ...th, textAlign: "left" }} />
                      <SortHead label="Last signed in" k="last_signed_in" sort={sort} onSort={setSort} dirFor={firstDir} style={{ ...th, textAlign: "left" }} />
                      {COLUMNS.map((c) => <SortHead key={c.id} label={c.short} k={c.id} sort={sort} onSort={setSort} right dirFor={firstDir} title={c.title || c.label} style={th} />)}
                      <SortHead label="Badge" k="badge" sort={sort} onSort={setSort} right dirFor={firstDir} style={th} />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.id}>
                        <th scope="row" style={{ ...td, textAlign: "left", fontWeight: 700, textTransform: "none", letterSpacing: 0, fontSize: 13, color: C.textInk, background: "transparent", borderBottom: `1px solid ${C.borderLight}`, padding: "6px 12px" }}>
                          {onOpen && (r.districts || []).length ? (
                            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ padding: 0, minHeight: 0, fontWeight: 700, color: C.cobalt, textAlign: "left" }}
                              title={`Open ${r.name}'s list, view only`} onClick={() => onOpen({ id: r.id, name: r.name })}>{r.name}</button>
                          ) : r.name}
                          <div style={{ ...muted, fontWeight: 400, maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={(r.districts || []).join(", ") || undefined}>{(r.districts || []).join(", ") || "No territory"}</div>
                        </th>
                        <td style={{ ...td, textAlign: "left", whiteSpace: "nowrap" }}>{lastActiveText(r.last_signed_in, now)}</td>
                        {COLUMNS.map((c) => <td key={c.id} style={{ ...td, color: c.id === "flagged_calls" && r[c.id] ? C.red : C.textInk }}>{r[c.id] ?? 0}</td>)}
                        <td style={td}><Badges codes={r.badges} words={data.badges} /></td>
                      </tr>
                    ))}
                    {!rows.length ? <tr><td colSpan={COLUMNS.length + 3} style={{ ...td, textAlign: "center", color: C.slate }}>Nobody matches. Clear the search or pick All.</td></tr> : null}
                  </tbody>
                </table>
                {all.length > ADVISOR_PAGE_SIZES[0] ? <Pager page={at} size={size} total={all.length} shown={rows.length} onPage={setPage} sizes={ADVISOR_PAGE_SIZES} onSize={setSize} unit="Advisors" /> : null}
              </div>
            </>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

export function TeamActivity({ toast }) {
  const [period, setPeriod] = useState("this_week");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [advisor, setAdvisor] = useState(null); // plan 17, D4: one advisor's list, opened from their row, view only
  const query = periodQuery(period, from, to);
  const key = JSON.stringify(query);

  const load = useCallback(async () => {
    const q = JSON.parse(key);
    if (!q) { setLoading(false); return; }
    setLoading(true); setError("");
    try { setData(await teamApi.activity(q)); } catch (e) { setError(e.message || LOAD_ERROR); } finally { setLoading(false); }
  }, [key]);
  useEffect(() => { load(); }, [load]);

  const download = async () => {
    if (!query) return;
    setDownloading(true);
    try { saveBlob(await teamApi.activityCsv(query), csvName(data)); toast?.("Team activity downloaded."); } catch (e) { toast?.(e.message || "Couldn't download the file."); } finally { setDownloading(false); }
  };

  if (advisor) {
    return (
      <div style={{ display: "grid", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 40, flex: "0 0 auto" }} onClick={() => setAdvisor(null)}>
            <ArrowLeft size={15} aria-hidden="true" /> Back to Team activity
          </button>
          <div role="note" style={{ ...muted, color: C.textInk, flex: "1 1 320px", minWidth: 0 }}>{readOnlyLine(advisor.name)}</div>
        </div>
        <TerritoryView key={advisor.id} isAdmin={false} canEdit={false} viewFor={advisor} toast={toast} />
      </div>
    );
  }
  return (
    <TeamActivityBody data={data} error={error} loading={loading} period={period} from={from} to={to} onPeriod={setPeriod} onFrom={setFrom} onTo={setTo}
      onDownload={download} downloading={downloading} onOpen={setAdvisor} />
  );
}
