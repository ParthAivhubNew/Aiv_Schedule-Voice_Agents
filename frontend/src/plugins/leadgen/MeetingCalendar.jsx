import React, { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { DayAgenda, OtherAppsMarks, useMonthAgenda } from "../../components/DayAgenda";
import { DAYS, card } from "../voice/calling/WorkingHoursTab";

const HEAD = DAYS.map((d) => d.slice(0, 3));
const iso = (y, m, d) => `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;

// A month of everything planned, the same marks the Voice and Social calendars use. A day opens what is on it.
export function MeetingCalendar({ selected, onSelect, openDays }) {
  const now = new Date();
  const [view, setView] = useState({ year: now.getFullYear(), month: now.getMonth() });
  const counts = useMonthAgenda(view.year, view.month);
  const today = iso(now.getFullYear(), now.getMonth(), now.getDate());

  const cells = useMemo(() => {
    const first = new Date(view.year, view.month, 1);
    const lead = (first.getDay() + 6) % 7;
    const total = new Date(view.year, view.month + 1, 0).getDate();
    return [...Array(lead).fill(null), ...Array.from({ length: total }, (_, i) => i + 1)];
  }, [view]);

  const step = (n) => setView(({ year, month }) => {
    const d = new Date(year, month + n, 1);
    return { year: d.getFullYear(), month: d.getMonth() };
  });
  const label = new Date(view.year, view.month, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  const btn = { height: 34, padding: "0 12px", borderRadius: 10, border: `1px solid ${C.border}`, background: C.surface, color: C.ink, cursor: "pointer", fontFamily: FONT_BODY, fontWeight: 600, fontSize: 13 };

  return (
    <div style={card}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        <button type="button" style={btn} onClick={() => step(-1)} aria-label="Previous month" title="Previous month"><ChevronLeft size={15} /></button>
        <button type="button" style={btn} onClick={() => step(1)} aria-label="Next month" title="Next month"><ChevronRight size={15} /></button>
        <button type="button" style={btn} onClick={() => { setView({ year: now.getFullYear(), month: now.getMonth() }); onSelect(today); }} title="Back to today">Today</button>
        <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 16, color: C.ink, marginLeft: "auto" }}>{label}</strong>
      </div>
      <div role="grid" aria-label={`Calendar for ${label}`} style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 4 }}>
        {HEAD.map((h) => <div key={h} role="columnheader" style={{ fontSize: 11.5, fontWeight: 700, color: C.slate, textAlign: "center", padding: "2px 0" }}>{h}</div>)}
        {cells.map((d, i) => {
          if (!d) return <div key={`e${i}`} />;
          const date = iso(view.year, view.month, d);
          const weekday = DAYS[(new Date(view.year, view.month, d).getDay() + 6) % 7];
          const closed = openDays && !openDays[weekday];
          const on = date === selected;
          return (
            <button key={date} type="button" role="gridcell" aria-selected={on} aria-label={`${date}${closed ? ", not a meeting day" : ""}`} onClick={() => onSelect(date)}
              title={closed ? `${weekday} is not a meeting day` : "Open this day"}
              style={{ minHeight: 62, display: "flex", flexDirection: "column", alignItems: "flex-start", padding: 6, borderRadius: 10, cursor: "pointer", fontFamily: FONT_BODY,
                border: `1px solid ${on ? C.ink : C.border}`, background: on ? C.ink : closed ? C.borderLight : C.surface, color: on ? C.onAccent : closed ? C.slate : C.ink }}>
              <span style={{ fontSize: 13, fontWeight: date === today ? 800 : 600, textDecoration: date === today ? "underline" : "none" }}>{d}</span>
              <OtherAppsMarks counts={counts[date]} own="" />
            </button>
          );
        })}
      </div>
      {selected ? (
        <div style={{ marginTop: 14, borderTop: `1px solid ${C.borderLight}`, paddingTop: 12 }}>
          <DayAgenda date={selected} focus="leads" heading={new Date(`${selected}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })} />
        </div>
      ) : null}
    </div>
  );
}
