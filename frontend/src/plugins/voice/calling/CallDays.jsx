import React from "react";
import { PhoneCall, Phone, Video, MapPin } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../../../tokens";
import { formatOrgTime } from "../../../org/orgSettings";
import { OtherAppsMarks } from "../../../components/DayAgenda";
import { sayDay } from "../../../components/CalendarViews";

const ICON = { phone: Phone, video: Video, in_person: MapPin };
const cut = { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0 };

export function CallDays({ days, byDay, slotsByDay, today, selected, slots, agenda, org, timeOf, isCancelled, onPick, onOpenDay, onOpen, onSchedule }) {
  return (
    <div className="cdays" style={{ display: "grid", gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))`, gap: 6 }}>
      <style>{"@media(max-width:820px){.cdays{grid-template-columns:minmax(0,1fr)!important}.cdays>div{min-height:0!important}}"}</style>
      {days.map((d) => {
        const all = [...(byDay[d] || []).map((e) => ({ t: timeOf(e), e })), ...(slotsByDay[d] || []).map((c) => ({ t: c.time, c }))].sort((a, b) => String(a.t).localeCompare(String(b.t)));
        const sel = d === selected;
        const free = Math.max(0, slots.length - new Set((byDay[d] || []).map(timeOf)).size);
        return (
          <div key={d} role="button" tabIndex={0} onClick={() => onPick(d)} onDoubleClick={() => onOpenDay(d)} onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onPick(d); }}
            style={{ minHeight: 330, minWidth: 0, boxSizing: "border-box", background: sel ? C.cobaltSoft : C.surface, border: `1.5px solid ${sel ? C.cobalt : C.border}`, borderRadius: 10, padding: 7, display: "flex", flexDirection: "column", gap: 5, cursor: "pointer", fontFamily: FONT_BODY }}>
            <div style={{ display: "flex", alignItems: "center", gap: 5, height: 24, fontSize: 12, fontWeight: 600, color: C.slate }}>
              {sayDay(d, { weekday: "short" })}
              <span style={{ fontFamily: FONT_DISPLAY, fontSize: 13, fontWeight: 700, minWidth: 22, height: 22, lineHeight: "22px", borderRadius: 99, textAlign: "center", background: d === today ? C.cobalt : "transparent", color: d === today ? C.onAccent : C.ink }}>{Number(d.slice(8))}</span>
            </div>
            {all.slice(0, 5).map(({ t, e, c }, i) => {
              const Icon = c ? PhoneCall : ICON[e.kind] || Phone;
              const off = e && isCancelled(e);
              return (
                <button key={(e || c).id + t + i} type="button" title={`${t} ${e ? e.prospect : c.name}`} onClick={(x) => { x.stopPropagation(); if (e) onOpen(e); else onSchedule(); }}
                  style={{ display: "grid", gap: 2, textAlign: "left", width: "100%", boxSizing: "border-box", padding: "5px 7px", borderRadius: 7, border: "none", borderLeft: `3px ${c ? "dashed" : "solid"} ${off ? C.redSolid : c ? C.cobalt : C.teal}`, background: off ? C.dangerBg : c ? C.surface : C.tealSoft, cursor: "pointer", fontFamily: FONT_BODY, minWidth: 0 }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11.5, fontWeight: 600, color: C.slate, fontVariantNumeric: "tabular-nums" }}><Icon size={12} aria-hidden="true" />{formatOrgTime(t, org.timeFormat)}</span>
                  <span style={{ fontSize: 12, fontWeight: 600, color: off ? C.dangerInk : C.ink, textDecoration: off ? "line-through" : "none", ...cut }}>{e ? e.prospect : c.name}</span>
                </button>
              );
            })}
            {all.length > 5 ? <span style={{ fontSize: 11.5, fontWeight: 600, color: C.cobalt }}>+{all.length - 5} more</span> : null}
            <div style={{ marginTop: "auto", display: "flex", alignItems: "center", flexWrap: "wrap", gap: 6 }}><span style={{ fontSize: 11.5, color: C.slate, fontVariantNumeric: "tabular-nums" }}>{d < today ? "" : `${free} free`}</span>
            <OtherAppsMarks counts={agenda[d]} own="voice" /></div>
          </div>
        );
      })}
    </div>
  );
}
