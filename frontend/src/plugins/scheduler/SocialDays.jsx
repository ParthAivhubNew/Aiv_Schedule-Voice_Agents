import React from "react";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { formatOrgTime } from "../../org/orgSettings";
import { OtherAppsMarks } from "../../components/DayAgenda";
import { sayDay } from "../../components/CalendarViews";

const Mark = ({ net }) => <span role="img" aria-label={net.label} title={net.label} style={{ width: 18, height: 18, borderRadius: 5, background: net.color, color: C.onAccent, fontSize: 10, fontWeight: 700, display: "grid", placeItems: "center", flexShrink: 0 }}>{net.mark}</span>;
const cut = { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 };

export function SocialDays({ view, days, postsByDay, today, pinned, agenda, org, statusColor, statusLabel, selectedId, networkOf, picture, onDay, onOpenDay, onPost, onPlan, onDayView, onUnpin }) {
  const [at, setAt] = React.useState(0);
  React.useEffect(() => setAt(0), [days[0], view]);
  const listOf = (d) => (postsByDay[d] || []).slice().sort((a, b) => String(a.time).localeCompare(String(b.time)));
  const status = (p) => <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11.5, fontWeight: 600, color: statusColor(p.status), ...cut }}><i style={{ width: 6, height: 6, borderRadius: 99, background: "currentColor", flexShrink: 0 }} />{p.status === "draft" ? "Needs approval" : statusLabel(p.status)}</span>;

  if (view === "day") {
    const list = listOf(days[0]);
    const SIZE = 3;
    const shown = list.slice(at, at + SIZE);
    return (
      <div style={{ display: "grid", gap: 10 }}>
        {shown.length ? (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 230px), 1fr))", gap: 12 }}>
            {shown.map((p) => (
              <button key={p.id} type="button" className="sd-card" onClick={() => onPost(p)} style={{ display: "flex", flexDirection: "column", textAlign: "left", padding: 0, border: `1px solid ${C.border}`, borderRadius: 12, overflow: "hidden", background: C.surface, cursor: "pointer", fontFamily: FONT_BODY, minWidth: 0, maxWidth: 420 }}>
                {p.imageUrl ? picture(p, { display: "block", width: "100%", aspectRatio: "4 / 3", objectFit: "cover" }) : <span style={{ display: "grid", placeItems: "center", width: "100%", aspectRatio: "4 / 3", background: C.paperSoft, color: C.slate, fontSize: 12.5 }}>No picture</span>}
                <span style={{ display: "grid", gap: 5, padding: "10px 12px 12px" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 12.5, fontWeight: 600, color: C.slate }}><Mark net={networkOf(p.channel)} />{formatOrgTime(p.time, org.timeFormat)}<span style={{ marginLeft: "auto" }}>{status(p)}</span></span>
                  <span style={{ fontSize: 14, fontWeight: 600, color: C.ink, ...cut }}>{p.enriching ? "Writing…" : p.headline}</span>
                  <span style={{ fontSize: 12.5, lineHeight: 1.45, color: C.slate, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{p.caption}</span>
                </span>
              </button>
            ))}
          </div>
        ) : (
          <div style={{ border: `1px dashed ${C.border}`, borderRadius: 12, background: C.surface, padding: 34, textAlign: "center", fontSize: 13, color: C.slate }}>
            No posts on this day.<br /><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" style={{ marginTop: 12 }} onClick={() => onPlan(days[0])}><Plus size={13} /> Plan a post</button>
          </div>
        )}
        {list.length > SIZE ? (
          <nav aria-label="Posts of this day" style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 10, fontSize: 12.5, color: C.slate, fontVariantNumeric: "tabular-nums" }}>
            <button type="button" className="ui-icon-btn ui-icon-btn--sm" aria-label="Earlier posts" disabled={!at} onClick={() => setAt(at - SIZE)}><ChevronLeft size={15} /></button>
            {at + 1}–{Math.min(at + SIZE, list.length)} of {list.length}
            <button type="button" className="ui-icon-btn ui-icon-btn--sm" aria-label="Later posts" disabled={at + SIZE >= list.length} onClick={() => setAt(at + SIZE)}><ChevronRight size={15} /></button>
          </nav>
        ) : null}
      </div>
    );
  }

  const wide = view === "work";
  const cap = 4;
  return (
    <div className="sdays" style={{ display: "grid", gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))`, gap: 6 }}>
      <style>{"@media(max-width:820px){.sdays{grid-template-columns:minmax(0,1fr)!important}.sdays>div{min-height:0!important}}"}</style>
      {days.map((d) => {
        const list = listOf(d);
        const pin = pinned.includes(d);
        const isToday = d === today;
        return (
          <div key={d} role="button" tabIndex={0} aria-label={`${sayDay(d, { weekday: "long", day: "numeric", month: "long" })}, ${list.length} posts`} onClick={(e) => onDay(d, e)} onDoubleClick={(e) => onOpenDay(d, e)} onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onDayView(d); }}
            style={{ minHeight: 372, minWidth: 0, boxSizing: "border-box", background: pin ? C.tealSoft : C.surface, border: `1px solid ${pin || isToday ? C.teal : C.border}`, borderRadius: 10, padding: 6, display: "flex", flexDirection: "column", gap: 5, cursor: "pointer", userSelect: "none" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 5, height: 24, padding: "0 2px", fontSize: 12, fontWeight: 600, color: C.slate }}>
              {sayDay(d, { weekday: "short" })}
              <span style={{ fontFamily: FONT_DISPLAY, fontSize: 13, fontWeight: 700, minWidth: 22, height: 22, lineHeight: "22px", borderRadius: 99, textAlign: "center", background: isToday ? C.teal : "transparent", color: isToday ? C.onAccent : C.ink }}>{Number(d.slice(8))}</span>
              {pin ? <button type="button" onClick={(e) => onUnpin(d, e)} title="Click to unpin" style={{ marginLeft: "auto", fontSize: 9, fontWeight: 700, color: C.teal, border: "none", background: "transparent", cursor: "pointer", padding: 0 }}>PINNED ×</button> : null}
            </div>
            {list.slice(0, cap).map((p) => (
              <button key={p.id} type="button" className="cal-post" title={`${p.headline} · Click to open`} onClick={(e) => { e.stopPropagation(); onPost(p); }} onDoubleClick={(e) => e.stopPropagation()}
                style={{ display: "flex", alignItems: "center", width: "100%", boxSizing: "border-box", textAlign: "left", border: "none", borderRadius: 8, overflow: "hidden", padding: 0, background: pin ? C.surface : selectedId === p.id ? C.tealSoft : C.paperSoft, cursor: "pointer", fontFamily: FONT_BODY, minWidth: 0, flexShrink: 0 }}>
                {wide && p.imageUrl ? picture(p, { width: 52, height: 52, borderRadius: 6, marginLeft: 7, objectFit: "cover", flexShrink: 0 }) : null}
                <span style={{ display: "grid", gap: 3, padding: "6px 7px", minWidth: 0, flex: 1 }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5, fontWeight: 600, color: C.slate, fontVariantNumeric: "tabular-nums" }}><Mark net={networkOf(p.channel)} />{formatOrgTime(p.time, org.timeFormat)}</span>
                  <span style={{ fontSize: 12, fontWeight: 600, color: C.ink, ...cut }}>{p.enriching ? "Writing…" : p.headline}</span>
                  {status(p)}
                </span>
              </button>
            ))}
            {!list.length ? <span style={{ fontSize: 12, color: C.slateLight, padding: "4px 3px" }}>No posts</span> : null}
            {list.length > cap ? <button type="button" onClick={(e) => { e.stopPropagation(); onDayView(d); }} style={{ border: "none", background: "transparent", color: C.teal, fontWeight: 700, fontSize: 11.5, cursor: "pointer", padding: "2px 3px", textAlign: "left", fontFamily: FONT_BODY }}>+{list.length - cap} more</button> : null}
            <OtherAppsMarks counts={agenda[d]} own="social" />
          </div>
        );
      })}
    </div>
  );
}
