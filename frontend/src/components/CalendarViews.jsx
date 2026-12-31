import React, { useState } from "react";
import { C, FONT_BODY } from "../tokens";

const DOTS = { day: [[8, 10.6]], work: [[5, 10.6], [8, 10.6], [11, 10.6]], week: [[5, 9], [8, 9], [11, 9], [5, 12], [8, 12]], month: [[4.6, 8.4], [8, 8.4], [11.4, 8.4], [4.6, 10.8], [8, 10.8], [11.4, 10.8], [4.6, 13.1], [8, 13.1]] };
const VIEWS = [["day", "Day"], ["work", "Work week"], ["week", "Week"], ["month", "Month"]];

function ViewIcon({ kind }) {
  return (
    <svg width="18" height="18" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="2" y="2" width="12" height="12.7" rx="2.4" /><path d="M2 5.7h12" />
      {kind === "today" ? <path d="M11 10.2H5.2M7.4 8 5.2 10.2l2.2 2.2" stroke={C.cobalt} strokeWidth="1.5" /> : DOTS[kind].map(([x, y]) => <circle key={`${x}${y}`} cx={x} cy={y} r=".9" fill="currentColor" stroke="none" />)}
    </svg>
  );
}

const keyFor = (plugin) => `aivhub_calendar_view_${plugin}`;
export function savedView(plugin) {
  try { const v = localStorage.getItem(keyFor(plugin)); return VIEWS.some(([id]) => id === v) ? v : ""; } catch (_) { return ""; }
}
export function keepView(plugin, view) {
  try { localStorage.setItem(keyFor(plugin), view); } catch (_) { /* private mode */ }
}
export function useCalendarView(plugin) {
  const [view, setView] = useState(() => savedView(plugin) || "week");
  return [view, (v) => { setView(v); keepView(plugin, v); }];
}

const CSS = `
.cv{display:inline-flex;align-items:center;gap:2px;flex-shrink:0}
.cv button{all:unset;box-sizing:border-box;cursor:pointer;display:grid;justify-items:center;align-content:center;gap:2px;height:44px;min-width:52px;padding:0 8px;border-radius:8px;font:500 11.5px/14px ${FONT_BODY};color:${C.slate};white-space:nowrap}
.cv button:hover{background:${C.paperSoft}}.cv button[aria-pressed="true"]{background:${C.border};color:${C.ink};font-weight:600}
.cv button:focus-visible{outline:2px solid ${C.cobalt};outline-offset:1px}.cv>i{width:1px;height:26px;background:${C.border};margin:0 5px}
@media(max-width:820px){.cv{width:100%}.cv button{flex:1;min-width:0;padding:0 2px;font-size:11px}}`;

export function CalendarViews({ value, onChange, onToday }) {
  return (
    <div className="cv" role="group" aria-label="Calendar view">
      <style>{CSS}</style>
      <button type="button" title="Go to today" onClick={onToday}><ViewIcon kind="today" />Today</button><i />
      {VIEWS.map(([id, label]) => <button key={id} type="button" aria-pressed={value === id} onClick={() => onChange(id)}><ViewIcon kind={id} />{label}</button>)}
    </div>
  );
}

const at = (d) => { const x = new Date(`${d}T12:00:00Z`); return Number.isNaN(x.getTime()) ? new Date() : x; };
export const shift = (d, n) => { const x = at(d); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
export const sayDay = (d, o) => at(d).toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });

export function viewDays(view, day, weekStart) {
  if (view === "day") return [day];
  const w = at(day).getUTCDay();
  const start = shift(day, -(view === "week" && weekStart === "sunday" ? w : (w + 6) % 7));
  return Array.from({ length: view === "work" ? 5 : 7 }, (_, i) => shift(start, i));
}

export function viewStep(view, day, n) {
  if (view !== "month") return shift(day, n * (view === "day" ? 1 : 7));
  const x = at(`${day.slice(0, 7)}-01`); x.setUTCMonth(x.getUTCMonth() + n);
  return x.toISOString().slice(0, 10);
}

export function viewTitle(view, day, weekStart) {
  if (view === "month") return sayDay(day, { month: "long", year: "numeric" });
  if (view === "day") return sayDay(day, { weekday: "long", day: "numeric", month: "long" });
  const d = viewDays(view, day, weekStart);
  return `${sayDay(d[0], { day: "numeric", month: "short" })} – ${sayDay(d[d.length - 1], { day: "numeric", month: "short", year: "numeric" })}`;
}
