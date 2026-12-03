import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useHeadSlot, useRoomyHead } from "../../../hub/headSlot";
import { ArrowLeft, Download, Eye, Users } from "lucide-react";
import { C, FONT_BODY } from "../../../tokens";
import { Banner, EmptyState, Pill, StatTile } from "../../../app/ui";
import { Loader } from "../../../app/Loader";
import { saveBlob } from "../importMatchLogic";
import { Pager } from "../../../components/Pager";
import { teamApi } from "./teamApi";
import { TerritoryView } from "../territory/TerritoryView";
import { BADGE_TONES, COLUMNS, EMPTY_DATES, LOAD_ERROR, PERIODS, csvName, headline, lastActiveText, periodQuery } from "./teamLogic";

const text = { fontFamily: FONT_BODY };
const muted = { ...text, fontSize: 12.5, color: C.slate, lineHeight: 1.5 };
const th = { ...text, padding: "8px 10px", fontSize: 11.5, color: C.slate, fontWeight: 700, textAlign: "right", whiteSpace: "nowrap", position: "sticky", top: 0, background: C.surface };
const td = { ...text, padding: "10px", fontSize: 13.5, color: C.textInk, borderTop: `1px solid ${C.borderLight}`, textAlign: "right", fontVariantNumeric: "tabular-nums", verticalAlign: "top" };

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

const ADVISOR_PAGE_SIZES = [7, 10, 25, 50]; // seven advisors to a page, then the rest on the next

// The page's drawing, apart from the loading, so each state can be shown on its own.
export function TeamActivityBody({ data, error, loading, period, from, to, onPeriod, onFrom, onTo, onDownload, downloading = false, now, onOpen = null }) {
  const all = data?.rows || [];
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(ADVISOR_PAGE_SIZES[0]);
  useEffect(() => { setPage(1); }, [data, size]);
  const at = Math.min(page, Math.max(1, Math.ceil(all.length / size)));
  const rows = all.slice((at - 1) * size, at * size);
  // On a roomy screen the period buttons and the download sit in the top bar, in the place the page's description used to take.
  const slot = useHeadSlot();
  const roomy = useRoomyHead();
  const inBar = Boolean(slot && roomy);
  const csv = (h) => (data?.can_export && all.length ? (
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
          {all.length ? (
            <>
              <section aria-label="Team totals" style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))" }}>
                {COLUMNS.map((c) => <StatTile key={c.id} label={c.label} value={data.totals?.[c.id] ?? 0} tone={c.id === "flagged_calls" && data.totals?.[c.id] ? "alert" : undefined} />)}
              </section>
              <div style={{ border: `1px solid ${C.border}`, borderRadius: 12, background: C.surface, overflowX: "auto", maxWidth: "100%" }}>
                <table style={{ borderCollapse: "collapse", width: "100%", minWidth: 900 }}>
                  <caption style={{ ...muted, textAlign: "left", padding: "8px 10px" }}>One line per advisor, from the activity they logged {data.period?.words}.</caption>
                  <thead>
                    <tr>
                      <th scope="col" style={{ ...th, textAlign: "left" }}>Advisor</th>
                      <th scope="col" style={{ ...th, textAlign: "left" }}>Last active</th>
                      {COLUMNS.map((c) => <th key={c.id} scope="col" style={th} title={c.title || c.label}>{c.short}</th>)}
                      <th scope="col" style={th}>Badge</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.id}>
                        <th scope="row" style={{ ...td, textAlign: "left", fontWeight: 700 }}>
                          {onOpen && (r.districts || []).length ? (
                            <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ padding: 0, minHeight: 0, fontWeight: 700, color: C.cobalt, textAlign: "left" }}
                              title={`Open ${r.name}'s list, view only`} onClick={() => onOpen({ id: r.id, name: r.name })}>{r.name}</button>
                          ) : r.name}
                          <div style={{ ...muted, fontWeight: 400 }}>{(r.districts || []).join(", ") || "No territory"}</div>
                        </th>
                        <td style={{ ...td, textAlign: "left", whiteSpace: "nowrap" }}>{lastActiveText(r.last_active, now)}</td>
                        {COLUMNS.map((c) => <td key={c.id} style={{ ...td, color: c.id === "flagged_calls" && r[c.id] ? C.red : C.textInk }}>{r[c.id] ?? 0}</td>)}
                        <td style={td}><Badges codes={r.badges} words={data.badges} /></td>
                      </tr>
                    ))}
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
        <div><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ minHeight: 40 }} onClick={() => setAdvisor(null)}>
          <ArrowLeft size={15} aria-hidden="true" /> Back to Team activity
        </button></div>
        <TerritoryView key={advisor.id} isAdmin={false} canEdit={false} viewFor={advisor} toast={toast} />
      </div>
    );
  }
  return (
    <TeamActivityBody data={data} error={error} loading={loading} period={period} from={from} to={to} onPeriod={setPeriod} onFrom={setFrom} onTo={setTo}
      onDownload={download} downloading={downloading} onOpen={setAdvisor} />
  );
}
