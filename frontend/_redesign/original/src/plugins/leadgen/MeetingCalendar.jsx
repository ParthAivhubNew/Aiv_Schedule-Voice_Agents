import React, { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { DayAgenda, OtherAppsMarks, useMonthAgenda } from "../../components/DayAgenda";
import { DAYS, card } from "../voice/calling/WorkingHoursTab";

const HEAD = DAYS.map((d) => d.slice(0, 3));
const MODES = ["Month", "Week", "Day"];
const iso = (y, m, d) => `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
const isoOf = (dt) => iso(dt.getFullYear(), dt.getMonth(), dt.getDate());
const weekdayOf = (dt) => DAYS[(dt.getDay() + 6) % 7];
const parse = (s) => new Date(`${s}T12:00:00`);
const shift = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return isoOf(d); };
const GREEN = "#e6f6ec";
const GREEN_DOT = "#2f9e5b";

export function MeetingCalendar({ selected, onSelect, openDays, meetings = [] }) {
  const now = new Date();
  const today = isoOf(now);
  const [mode, setMode] = useState("Month");
  const focus = selected || today;
  const dt = parse(focus);
  const counts = useMonthAgenda(dt.getFullYear(), dt.getMonth());

  const byDate = useMemo(() => {
    const out = {};
    meetings.forEach((m) => { (out[m.date] = out[m.date] || []).push(m); });
    return out;
  }, [meetings]);

  const cells = useMemo(() => {
    const first = new Date(dt.getFullYear(), dt.getMonth(), 1);
    const lead = (first.getDay() + 6) % 7;
    const total = new Date(dt.getFullYear(), dt.getMonth() + 1, 0).getDate();
    return [...Array(lead).fill(null), ...Array.from({ length: total }, (_, i) => i + 1)];
  }, [dt.getFullYear(), dt.getMonth()]);

  const weekDays = useMemo(() => {
    const monday = shift(focus, -((dt.getDay() + 6) % 7));
    return Array.from({ length: 7 }, (_, i) => shift(monday, i));
  }, [focus]);

  const move = (n) => {
    if (mode === "Month") { const d = new Date(dt.getFullYear(), dt.getMonth() + n, 1); onSelect(isoOf(d)); }
    else onSelect(shift(focus, mode === "Week" ? 7 * n : n));
  };
  const label = mode === "Month"
    ? dt.toLocaleDateString("en-GB", { month: "long", year: "numeric" })
    : mode === "Week"
      ? `${parse(weekDays[0]).toLocaleDateString("en-GB", { day: "numeric", month: "short" })} – ${parse(weekDays[6]).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`
      : dt.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const btn = { height: 32, padding: "0 12px", borderRadius: 10, border: `1px solid ${C.border}`, background: C.surface, color: C.ink, cursor: "pointer", fontFamily: FONT_BODY, fontWeight: 600, fontSize: 13 };
  const closedOn = (date) => openDays && !openDays[weekdayOf(parse(date))];

  const tile = (date, label2, big) => {
    const closed = closedOn(date);
    const on = date === selected;
    const mine = byDate[date] || [];
    return (
      <button key={date} type="button" role="gridcell" aria-selected={on} aria-label={`${date}${closed ? ", unavailable" : ", available"}`} onClick={() => onSelect(date)}
        title={closed ? `${weekdayOf(parse(date))} is not a meeting day` : "Open this day"}
        style={{ minHeight: big ? 150 : 62, display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 3, padding: 6, borderRadius: 10, cursor: "pointer", fontFamily: FONT_BODY, textAlign: "left",
          border: `1px solid ${on ? C.ink : C.border}`, background: on ? C.ink : closed ? C.borderLight : GREEN, color: on ? C.onAccent : closed ? C.slate : C.ink }}>
        <span style={{ fontSize: 13, fontWeight: date === today ? 800 : 600, textDecoration: date === today ? "underline" : "none" }}>{label2}</span>
        {big ? mine.map((m) => (
          <span key={m.id} style={{ fontSize: 11.5, lineHeight: 1.3, color: on ? C.onAccent : C.ink }}><strong>{m.time}</strong> {m.prospect || m.attendee || "Meeting"}</span>
        )) : mine.length ? <span style={{ width: 6, height: 6, borderRadius: 3, background: on ? C.onAccent : GREEN_DOT }} /> : null}
        {!big && counts[date] ? <OtherAppsMarks counts={counts[date]} own="" /> : null}
      </button>
    );
  };

  return (
    <div style={card}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        <div role="tablist" aria-label="Calendar view" style={{ display: "inline-flex", border: `1px solid ${C.border}`, borderRadius: 10, overflow: "hidden" }}>
          {MODES.map((m) => (
            <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
              style={{ ...btn, border: "none", borderRadius: 0, background: mode === m ? C.ink : C.surface, color: mode === m ? C.onAccent : C.ink }}>{m}</button>
          ))}
        </div>
        <button type="button" style={btn} onClick={() => onSelect(today)} title="Back to today">Today</button>
        <button type="button" style={btn} onClick={() => move(-1)} aria-label="Previous" title="Previous"><ChevronLeft size={15} /></button>
        <button type="button" style={btn} onClick={() => move(1)} aria-label="Next" title="Next"><ChevronRight size={15} /></button>
        <strong style={{ fontFamily: FONT_DISPLAY, fontSize: 16, color: C.ink, marginLeft: "auto" }}>{label}</strong>
      </div>
      <div style={{ display: "flex", gap: 14, fontSize: 12, color: C.slate, marginBottom: 10 }}>
        <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: GREEN, border: `1px solid ${GREEN_DOT}`, marginRight: 5 }} />Available</span>
        <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: C.borderLight, border: `1px solid ${C.border}`, marginRight: 5 }} />Unavailable</span>
      </div>
      {mode === "Month" && (
        <div role="grid" aria-label={`Calendar for ${label}`} style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 4 }}>
          {HEAD.map((h) => <div key={h} role="columnheader" style={{ fontSize: 11.5, fontWeight: 700, color: C.slate, textAlign: "center", padding: "2px 0" }}>{h}</div>)}
          {cells.map((d, i) => (d ? tile(iso(dt.getFullYear(), dt.getMonth(), d), d) : <div key={`e${i}`} />))}
        </div>
      )}
      {mode === "Week" && (
        <div role="grid" aria-label={`Week ${label}`} style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 4 }}>
          {weekDays.map((d, i) => <div key={`h${d}`} role="columnheader" style={{ fontSize: 11.5, fontWeight: 700, color: C.slate, textAlign: "center" }}>{HEAD[i]}</div>)}
          {weekDays.map((d) => tile(d, parse(d).getDate(), true))}
        </div>
      )}
      {(mode === "Day" || selected) && (
        <div style={{ marginTop: 14, borderTop: `1px solid ${C.borderLight}`, paddingTop: 12 }}>
          <DayAgenda date={focus} focus="leads" heading={dt.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })} />
        </div>
      )}
    </div>
  );
}
