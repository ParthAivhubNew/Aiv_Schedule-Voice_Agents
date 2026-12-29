import React, { useRef } from "react";
import { Spinner } from "../../../app/Loader";
import { C } from "../../../tokens";
import { DAYS } from "../../voice/calling/WorkingHoursTab";
import { clock, mins, showTime } from "./meetingsLogic";

const LENGTHS = [15, 30, 45, 60];
const STEP = 15;
const SHORTEST = 30;
const LAST = 1425;

function Switch({ on, label, disabled, onChange }) {
  return <button type="button" className="ma-switch" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)} />;
}

const lunchOk = (l) => !l.on || l.end > l.start;
export const hoursOk = (h) => lunchOk(h.lunch) && DAYS.every((d) => !h.days[d].open || h.days[d].end > h.days[d].start);

export function weekHours({ days, lunch }) {
  const total = DAYS.reduce((sum, d) => {
    const { open, start, end } = days[d];
    if (!open || end <= start) return sum;
    const off = lunch.on && lunchOk(lunch) ? Math.max(0, Math.min(mins(end), mins(lunch.end)) - Math.max(mins(start), mins(lunch.start))) : 0;
    return sum + mins(end) - mins(start) - off;
  }, 0);
  return Math.round(total / 6) / 10;
}

// Moves one end of a day in 15-minute steps, never past the other end.
export function moveEnd(day, which, minute) {
  const m = Math.round(minute / STEP) * STEP;
  const next = which === "start" ? Math.max(0, Math.min(m, mins(day.end) - SHORTEST)) : Math.min(LAST, Math.max(m, mins(day.start) + SHORTEST));
  return { ...day, [which]: clock(next) };
}

export function HoursTab({ draft, setDraft, dirty, canEdit, saving, onSave, onUndo, zone, format }) {
  const drag = useRef(null);
  const { days, lunch, length } = draft;
  const open = DAYS.filter((d) => days[d].open);
  const from = Math.max(0, Math.min(360, ...open.map((d) => Math.floor(mins(days[d].start) / 60) * 60 - 60)));
  const to = Math.min(1440, Math.max(1200, ...open.map((d) => Math.ceil(mins(days[d].end) / 60) * 60 + 60)));
  const pc = (t) => ((mins(t) - from) / (to - from)) * 100;
  const setDay = (d, next) => setDraft({ ...draft, days: { ...days, [d]: next } });
  const setLunch = (patch) => setDraft({ ...draft, lunch: { ...lunch, ...patch } });
  const showLunch = lunch.on && lunchOk(lunch);

  const grab = (e, d, which) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    e.currentTarget.focus();
    drag.current = { d, which, box: e.currentTarget.parentElement.getBoundingClientRect(), from, to };
  };
  const move = (e) => {
    const g = drag.current;
    if (g) setDay(g.d, moveEnd(days[g.d], g.which, Math.max(g.from, Math.min(g.to, g.from + ((e.clientX - g.box.left) / g.box.width) * (g.to - g.from)))));
  };
  const key = (e, d, which) => {
    const by = { ArrowLeft: -STEP, ArrowDown: -STEP, ArrowRight: STEP, ArrowUp: STEP }[e.key];
    if (!by) return;
    e.preventDefault();
    setDay(d, moveEnd(days[d], which, mins(days[d][which]) + by));
  };
  const copyToAll = (d) => setDraft({ ...draft, days: Object.fromEntries(DAYS.map((x) => [x, days[x].open ? { ...days[x], start: days[d].start, end: days[d].end } : days[x]])) });

  return (
    <div className="ma-cols is-hours">
      <section className="ma-card is-stretch" aria-label="When can people meet you?">
        <div className="ma-row" style={{ flexWrap: "wrap", flex: "none" }}>
          <div className="ma-grow" style={{ minWidth: 220 }}>
            <h2>When can people meet you?</h2>
            <p className="ma-mute" style={{ margin: 0 }}>{canEdit ? "Drag the round handles to set your hours." : "Only admins, or people with Company profile: Full access, can change these."} Used by Leads, Voice and your booking link, in {zone} time.</p>
          </div>
          {dirty ? (
            <>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" disabled={saving} onClick={onUndo}>Discard</button>
              <button type="button" className="ui-btn ui-btn--primary ui-btn--sm ma-round" disabled={saving || !hoursOk(draft)} onClick={onSave}>{saving ? <Spinner size={13} /> : null} Save hours</button>
            </>
          ) : <span className="ma-strong">{weekHours(draft)} hours a week</span>}
        </div>
        <div className="ma-fill" style={{ marginTop: 8 }}>
          {DAYS.map((d) => {
            const s = days[d];
            return (
              <div key={d} className="ma-hours">
                <span className="ma-row ma-strong"><Switch on={s.open} label={d} disabled={!canEdit} onChange={(v) => setDay(d, { ...s, open: v })} /><span style={s.open ? undefined : { color: C.slate, fontWeight: 500 }}>{d}</span></span>
                <div className="ma-track">
                  {s.open ? (
                    <>
                      <span className="ma-open" style={{ left: `${pc(s.start)}%`, width: `${Math.max(0, pc(s.end) - pc(s.start))}%` }} />
                      {showLunch && s.end > lunch.start && s.start < lunch.end ? <span className="ma-lunch" title="Lunch" style={{ left: `${pc(lunch.start)}%`, width: `${pc(lunch.end) - pc(lunch.start)}%` }} /> : null}
                      {["start", "end"].map((w) => (
                        <button key={w} type="button" className="ma-handle" role="slider" aria-label={`${d} ${w}`} aria-valuemin={0} aria-valuemax={LAST} aria-valuenow={mins(s[w])} aria-valuetext={showTime(s[w], format)} disabled={!canEdit}
                          style={{ left: `${pc(s[w])}%` }} onPointerDown={(e) => grab(e, d, w)} onPointerMove={move} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} onKeyDown={(e) => key(e, d, w)}><span>{showTime(s[w], format)}</span></button>
                      ))}
                    </>
                  ) : null}
                </div>
                {s.open ? (canEdit ? <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm ma-round" title={`Give every open day ${d}'s hours`} onClick={() => copyToAll(d)}>Copy to all</button> : <span />) : <span className="ma-mute" style={{ textAlign: "center" }}>Closed</span>}
              </div>
            );
          })}
        </div>
      </section>
      <div className="ma-col">
        <section className="ma-card" aria-label="Meeting length">
          <h2>Meeting length</h2>
          <div className="ma-long">{LENGTHS.map((n) => <button key={n} type="button" aria-pressed={n === length} disabled={!canEdit} onClick={() => setDraft({ ...draft, length: n })}>{n}<small>min</small></button>)}</div>
        </section>
        <section className="ma-card" aria-label="Lunch break">
          <div className="ma-row"><h2 className="ma-grow">Lunch break</h2><Switch on={lunch.on} label="Lunch break" disabled={!canEdit} onChange={(v) => setLunch({ on: v })} /></div>
          {lunch.on ? (
            <div className="ma-row" style={{ marginTop: 10 }}>
              <input className="ma-time" type="time" aria-label="Lunch from" disabled={!canEdit} value={lunch.start} onChange={(e) => e.target.value && setLunch({ start: e.target.value })} />
              <span className="ma-mute">to</span>
              <input className="ma-time" type="time" aria-label="Lunch to" disabled={!canEdit} value={lunch.end} onChange={(e) => e.target.value && setLunch({ end: e.target.value })} />
            </div>
          ) : null}
          {lunchOk(lunch) ? null : <p style={{ color: C.red, fontSize: 12, margin: "6px 0 0" }}>End must be after start.</p>}
        </section>
      </div>
    </div>
  );
}
