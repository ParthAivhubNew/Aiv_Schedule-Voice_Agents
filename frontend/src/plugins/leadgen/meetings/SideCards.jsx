import React, { useState } from "react";
import { CalendarHeart, ChevronLeft, ChevronRight, Link } from "lucide-react";
import { C } from "../../../tokens";
import { addMonths, dayFill, dayLabel, keyOf, monthDays, say, showTime, weekdayName, weekStartOf } from "./meetingsLogic";
import { Face, Pages, markOf, toneOf, useSize } from "./parts";

const ROUND = 2 * Math.PI * 16;
const LOOK_HEIGHT = 73;

export function MonthCard({ month, onMonth, day, onDay, now, hours, meetings, levelOn, weekStart, tight }) {
  const days = monthDays(month);
  const lead = Math.round((Date.parse(days[0]) - Date.parse(weekStartOf(days[0], weekStart))) / 86400000);
  const first = weekStartOf(days[0], weekStart);
  const heads = Array.from({ length: 7 }, (_, i) => say(new Date(Date.parse(first) + i * 86400000).toISOString().slice(0, 10), { weekday: "narrow" }));
  return (
    <section className="ma-card" aria-label="Month">
      <div className="ma-row">
        <h2 className="ma-grow">{say(days[0], { month: "long", year: "numeric" })}</h2>
        <button type="button" className="ma-icon" aria-label="Previous month" onClick={() => onMonth(addMonths(month, -1))}><ChevronLeft size={16} /></button>
        <button type="button" className="ma-icon" aria-label="Next month" onClick={() => onMonth(addMonths(month, 1))}><ChevronRight size={16} /></button>
      </div>
      <div className="ma-month" style={{ "--ds": tight ? "30px" : "36px" }} title="The green ring fills as a day gets booked. A red or amber dot needs a look.">
        {heads.map((h, i) => <span key={i} aria-hidden="true">{h}</span>)}
        {Array.from({ length: lead }, (_, i) => <i key={`e${i}`} />)}
        {days.map((d) => {
          const open = hours.days[weekdayName(d)]?.open;
          const count = meetings.filter((m) => m.date === d).length;
          const fill = dayFill(d, hours, meetings);
          const level = levelOn(d);
          const text = count ? `${count} meeting${count === 1 ? "" : "s"}` : open ? "No meetings" : "Closed";
          return (
            <button key={d} type="button" aria-pressed={d === day} aria-label={`${say(d, { weekday: "long", day: "numeric", month: "long" })}, ${text}${level ? ", needs a look" : ""}`} title={text} onClick={() => onDay(d)}
              className={`ma-d${open ? "" : " is-off"}${d < now.date ? " is-past" : ""}${d === now.date ? " is-today" : ""}${d === day ? " is-on" : ""}${level ? " has-clash" : ""}`} style={level ? { "--q": toneOf(level) } : undefined}>
              {open ? (
                <svg viewBox="0 0 36 36" fill="none" strokeWidth="2.5" aria-hidden="true">
                  <circle cx="18" cy="18" r="16" stroke={C.calRingRest} />
                  {fill ? <circle cx="18" cy="18" r="16" stroke={C.calRing} strokeLinecap="round" strokeDasharray={`${fill * ROUND} ${ROUND}`} /> : null}
                </svg>
              ) : null}
              <b>{Number(d.slice(8))}</b>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export function NeedsALook({ clashes, now, onSee, fit }) {
  const [ref, size] = useSize();
  const [page, setPage] = useState(0);
  const per = fit ? Math.max(1, Math.floor(size.height / LOOK_HEIGHT)) : 3;
  const at = Math.min(page, Math.max(0, Math.ceil(clashes.length / per) - 1));
  return (
    <section className="ma-card is-stretch" aria-label="Needs a look">
      <div className="ma-row" style={{ flex: "none", minHeight: 30 }}>
        <h2 className="ma-grow">Needs a look {clashes.length ? <span className="ma-mute" style={{ fontWeight: 400 }}>{clashes.length}</span> : null}</h2>
        <Pages from={at * per} size={per} total={clashes.length} noun="warnings" count={false} onPage={(n) => setPage(at + n)} />
      </div>
      <div ref={ref} className="ma-fill">
        {clashes.length ? clashes.slice(at * per, at * per + per).map((c) => (
          <button key={c.key} type="button" className="ma-look" onClick={() => onSee(c)} title={c.text}>
            <i style={{ "--p": toneOf(c.level) }} />
            <span className="ma-grow"><span className="ma-strong ma-cut">{c.title}</span><span className="ma-mute ma-two">{dayLabel(c.date, now.date)} · {c.text}</span></span>
          </button>
        )) : <p className="ma-mute" style={{ margin: "6px 0 0" }}>Nothing clashes. You&apos;re all set.</p>}
      </div>
    </section>
  );
}

export function ComingUp({ meetings, now, format, onOpen, levelOf, onCopyLink, width }) {
  const [page, setPage] = useState(0);
  const per = width < 620 ? 2 : width < 900 ? 4 : 5;
  const at = Math.min(page, Math.max(0, Math.ceil(meetings.length / per) - 1));
  return (
    <section className="ma-card" aria-label="Coming up" style={{ flex: "none" }}>
      <div className="ma-row" style={{ minHeight: 30 }}>
        <h2 className="ma-grow">Coming up {meetings.length ? <span className="ma-mute" style={{ fontWeight: 400 }}>{meetings.length}</span> : null}</h2>
        <Pages from={at * per} size={per} total={meetings.length} noun="meetings" onPage={(n) => setPage(at + n)} />
      </div>
      {meetings.length ? (
        <div className="ma-next" style={{ "--n": per }}>
          {meetings.slice(at * per, at * per + per).map((m) => (
            <button key={keyOf(m)} type="button" onClick={() => onOpen(m)} title={[m.title, m.detail, m.owner ? `with ${m.owner}` : ""].filter(Boolean).join(", ")}>
              <Face name={m.title} solid mark={markOf(levelOf(m))} />
              <span style={{ minWidth: 0 }}>
                <span className="ma-mute ma-cut" style={{ fontWeight: 600 }}>{dayLabel(m.date, now.date)}<em>{showTime(m.time, format)}</em></span>
                <span className="ma-strong ma-cut">{m.title}</span>
              </span>
            </button>
          ))}
        </div>
      ) : (
        <div className="ma-row" style={{ gap: 14, flexWrap: "wrap", paddingTop: 4 }}>
          <CalendarHeart size={22} color={C.calRing} aria-hidden="true" />
          <div className="ma-grow"><div className="ma-strong">No meetings yet</div><div className="ma-mute">Put your booking link in your emails and people pick a time themselves.</div></div>
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" onClick={onCopyLink}><Link size={14} /> Copy booking link</button>
        </div>
      )}
    </section>
  );
}
