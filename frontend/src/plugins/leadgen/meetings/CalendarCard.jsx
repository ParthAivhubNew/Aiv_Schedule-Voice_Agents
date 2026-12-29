import React, { useEffect, useRef } from "react";
import { CalendarViews, keepView } from "../../../components/CalendarViews";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { C } from "../../../tokens";
import { VIEW_IDS, axisFor, clock, dayLabel, daysFor, endOf, freeTimes, initials, keyOf, mergeClose, mins, monthWeeks, packLanes, say, showTime, takenOn, weekdayName, weekStartOf, addDays } from "./meetingsLogic";
import { APPS, KIND_ICON, markOf, toneOf, useSize } from "./parts";

const SIDE = 188;

function title(zoom, days, day, now, weekStart) {
  if (zoom === 0) return say(day, { month: "long", year: "numeric" });
  if (zoom === 3) return ["Today", "Tomorrow", "Yesterday"].includes(dayLabel(day, now.date)) ? dayLabel(day, now.date) : say(day, { weekday: "long", day: "numeric", month: "long" });
  if (zoom === 2) return `${say(days[0], { day: "numeric", month: "short" })} – ${say(days[4], { day: "numeric", month: "short" })}`;
  return days[0] === weekStartOf(now.date, weekStart) ? "This week" : `Week of ${say(days[0], { day: "numeric", month: "long" })}`;
}

function MonthLines({ day, days, items, now, hours, weekStart, levelOn, format, height, fit, onInto }) {
  const weeks = monthWeeks(day.slice(0, 7), weekStart);
  const rh = fit ? Math.max(30, Math.min(64, Math.floor((height - 28) / weeks.length))) : 56;
  const left = (t) => Math.max(6, Math.min(94, ((mins(t) - 480) / 600) * 100));
  return (
    <>
      <div className="ma-week is-head" aria-hidden="true"><span />{Array.from({ length: 7 }, (_, i) => <span key={i}>{say(addDays(weeks[0], i), { weekday: "short" })}</span>)}</div>
      {weeks.map((w) => (
        <div key={w} className="ma-week" style={{ "--rh": `${rh}px` }}>
          <span>{say(w, { day: "numeric", month: "short" })}</span>
          {Array.from({ length: 7 }, (_, i) => {
            const d = addDays(w, i);
            if (!days.includes(d)) return <span key={d} />;
            const list = items.filter((x) => x.date === d);
            const level = levelOn(d);
            const names = list.slice(0, 6).map((x) => [x.time && showTime(x.time, format), x.title].filter(Boolean).join(" ")).join(", ");
            return (
              <button key={d} type="button" onClick={() => onInto(d)} title={names || "Zoom in on this day"} aria-label={`${say(d, { weekday: "long", day: "numeric", month: "long" })}, ${list.length} item${list.length === 1 ? "" : "s"}. Zoom in`}
                className={`ma-day${hours.days[weekdayName(d)]?.open ? "" : " is-off"}${d < now.date ? " is-past" : ""}${d === now.date ? " is-today" : ""}${d === day ? " is-on" : ""}${level ? " has-clash" : ""}`} style={level ? { "--q": toneOf(level) } : undefined}>
                <small>{Number(d.slice(8))}</small>
                <span>{list.filter((x) => x.time).map((x) => <i key={keyOf(x)} style={{ "--p": APPS[x.app].color, left: `${left(x.time)}%` }} />)}</span>
              </button>
            );
          })}
        </div>
      ))}
    </>
  );
}

function WeekItems({ list, width, from, to, format, levelOf, onOpen, onInto }) {
  const meetings = list.filter((i) => i.kind === "meeting" && i.time);
  let last = -20;
  return (
    <>
      {mergeClose(meetings, { width, from, to, gap: format === "12h" ? 96 : 78 }).map((g) => {
        const level = Math.max(...g.items.map(levelOf));
        const at = `${(g.left / width) * 100}%`;
        const [m] = g.items;
        if (g.items.length === 1) {
          return (
            <button key={keyOf(m)} type="button" className={`ma-meet${markOf(level)}`} style={{ left: at }} onClick={(e) => { e.stopPropagation(); onOpen(m); }} title={[m.title, m.detail, m.owner && `with ${m.owner}`].filter(Boolean).join(", ")} aria-label={`${showTime(m.time, format)} meeting with ${m.title}`}>
              <u>{initials(m.title)}</u>{showTime(m.time, format)}
            </button>
          );
        }
        return (
          <button key={keyOf(m)} type="button" className={`ma-meet${markOf(level)}`} style={{ left: at }} onClick={(e) => { e.stopPropagation(); onInto(m.date); }} aria-label={`${g.items.length} meetings from ${showTime(m.time, format)}. Zoom in`}
            title={g.items.map((x) => `${showTime(x.time, format)} ${x.title}${x.owner ? ` (${x.owner})` : ""}`).join(", ")}>
            <u>{g.items.length}</u>{g.items.length > 4 ? `${showTime(m.time, format)}–${showTime(clock(endOf(g.items[g.items.length - 1])), format)}` : `from ${showTime(m.time, format)}`}
          </button>
        );
      })}
      {list.filter((i) => i.kind !== "meeting" && i.time).map((i) => {
        const left = Math.min(width - 6, Math.max(((mins(i.time) - from) / (to - from)) * width, last + 14));
        last = left;
        const text = `${showTime(i.time, format)} ${i.title}${i.detail ? `, ${i.detail}` : ""}`;
        return <button key={keyOf(i)} type="button" className={`ma-dot${markOf(levelOf(i))}`} style={{ "--p": APPS[i.app].color, left: `${(left / width) * 100}%` }} title={text} aria-label={text} onClick={(e) => { e.stopPropagation(); onOpen(i); }} />;
      })}
    </>
  );
}

const labelOf = (format) => (i) => [i.time && showTime(i.time, format), i.title, i.owner].filter(Boolean).join(" ");

function Pill({ item, format, level, onOpen, style }) {
  const Icon = KIND_ICON[item.kind];
  return (
    <button type="button" className={`ma-item${item.kind === "meeting" ? " is-meeting" : ""}${markOf(level)}${item.done ? " is-done" : ""}`} style={{ "--p": APPS[item.app].color, ...style }} onClick={() => onOpen(item)}
      title={[labelOf(format)(item), item.detail].filter(Boolean).join(", ")}>
      <Icon size={13} aria-hidden="true" /><span>{item.time ? `${showTime(item.time, format)} ` : ""}{item.title}{item.owner ? <em> {item.owner}</em> : null}</span>
    </button>
  );
}

// The rows of labelled items under a day's line. Returns them with the height they need.
function lanes({ list, apps, width, from, to, format, room, single, fit, levelOf, onOpen, onInto, day }) {
  const label = labelOf(format);
  const timed = list.filter((i) => i.time);
  const loose = list.filter((i) => !i.time);
  const groups = (single ? apps.map((a) => [a, timed.filter((i) => i.app === a)]) : [["", timed]]).map(([app, items]) => ({ app, ...packLanes(items, { width, from, to, label }) }));
  const caps = groups.map((g) => Math.max(1, g.rows));
  const need = () => caps.reduce((n, c) => n + c, 0) + (loose.length ? 1 : 0);
  const space = (single ? room - groups.length * 5 : room / 5) - 34;
  const rowH = fit ? Math.max(20, Math.min(33, Math.floor(space / (single ? need() : 2)))) : 33;
  const budget = Math.max(caps.length + 1, fit ? Math.floor(space / rowH) : single ? 99 : 5);
  while (need() > budget && Math.max(...caps) > 1) caps[caps.indexOf(Math.max(...caps))] -= 1;
  const pillH = Math.min(28, rowH - 3);
  const small = { height: pillH, fontSize: pillH < 23 ? 11 : undefined };
  const out = [];
  let y = 30;
  groups.forEach((g, n) => {
    const cap = caps[n];
    const fold = g.rows > cap;
    const shown = fold ? Math.max(0, cap - 1) : g.rows;
    if (single) out.push(<span key={`l${g.app}`} className="ma-lane" style={{ "--p": APPS[g.app].color, top: y, height: pillH }}><i />{APPS[g.app].name}</span>);
    g.placed.filter((p) => p.row < shown).forEach((p) => out.push(
      <Pill key={keyOf(p.item)} item={p.item} format={format} level={levelOf(p.item)} onOpen={onOpen} style={{ ...small, left: `${(p.left / width) * 100}%`, width: `${(p.width / width) * 100}%`, top: y + p.row * rowH }} />));
    const hidden = g.placed.filter((p) => p.row >= shown);
    if (hidden.length) {
      out.push(
        <button key={`m${g.app}`} type="button" className="ma-item" style={{ "--p": C.slate, ...small, left: 0, top: y + shown * rowH }} onClick={() => (single ? onOpen(hidden[0].item, hidden.map((p) => p.item)) : onInto(day))}>
          {single ? `${hidden.length} more` : `${hidden.length} more, zoom in to see them`}
        </button>);
    }
    y += Math.max(1, fold ? cap : g.rows) * rowH + (single ? 5 : 0);
  });
  if (loose.length) {
    if (single) out.push(<span key="any" className="ma-lane" style={{ "--p": C.calOff, top: y, height: pillH }}><i />Any time</span>);
    const max = Math.max(1, Math.floor(width / 190));
    const show = loose.length > max ? loose.slice(0, max - 1) : loose;
    out.push(
      <div key="loose" className="ma-any" style={{ top: y }}>
        {show.map((i) => <Pill key={keyOf(i)} item={i} format={format} level={levelOf(i)} onOpen={onOpen} style={small} />)}
        {show.length < loose.length ? <button type="button" className="ma-item" style={{ "--p": C.slate, ...small, flex: "none" }} onClick={() => onOpen(loose[show.length], loose.slice(show.length))}>{loose.length - show.length} more</button> : null}
      </div>);
    y += rowH;
  }
  return { out, height: fit && !single ? Math.floor(room / 5) : Math.max(76, y + 6) };
}

export function CalendarCard({ view, setView, now, hours, items, busy, rules, me, apps, hidden, onHide, people, person, onPerson, clashes, levelOf, levelOn, weekStart, format, onOpen, onSlot, fit, loading }) {
  const { zoom, day } = view;
  const [ref, size] = useSize();
  const card = useRef(null);
  const days = daysFor(zoom, day, weekStart);
  const shown = items.filter((i) => !hidden[i.app]);
  const [from, to] = axisFor(days, shown, hours, zoom);
  const width = Math.max(120, size.width - (size.width < 560 ? 74 : SIDE));
  const pc = (t) => ((t - from) / (to - from)) * 100;
  const total = items.filter((i) => i.kind === "meeting" && days.includes(i.date)).length;
  const go = (d) => setView({ day: d });
  const into = (d) => setView({ day: d, zoom: 3 });
  const setZoom = (z) => setView({ zoom: Math.max(0, Math.min(3, z)) });
  const step = (n) => {
    if (zoom) { go(addDays(day, n * [0, 7, 7, 1][zoom])); return; }
    const d = new Date(`${day.slice(0, 7)}-01T12:00:00Z`);
    d.setUTCMonth(d.getUTCMonth() + n);
    go(d.toISOString().slice(0, 10));
  };

  const zoomRef = useRef(null);
  zoomRef.current = (n) => setZoom(zoom + n);
  useEffect(() => {
    const el = card.current;
    if (!el) return undefined;
    let last = 0;
    const wheel = (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      if (Date.now() - last < 220 || !e.deltaY) return;
      last = Date.now();
      zoomRef.current(e.deltaY < 0 ? 1 : -1);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  const every = Math.max(1, Math.ceil(((format === "12h" ? 58 : 44) / width) * ((to - from) / 60)));
  const ticks = [];
  for (let t = from; t <= to; t += every * 60) ticks.push(t);
  const forWhom = person || me;
  const canBook = !person || person === me;

  const line = (d) => {
    const open = hours.days[weekdayName(d)];
    const list = shown.filter((i) => i.date === d);
    const taken = takenOn(d, { items, busy, person: forWhom });
    const free = freeTimes(d, { hours, now, length: rules.length, step: rules.step, taken });
    const big = zoom > 1;
    const { lunch } = hours;
    const L = big ? lanes({ list, apps: Object.keys(APPS).filter((a) => apps.includes(a) && !hidden[a]), width, from, to, format, room: size.height - 26, single: zoom === 3, fit, levelOf, onOpen, onInto: into, day: d }) : null;
    const rh = L ? L.height : fit ? Math.max(28, Math.min(58, Math.floor((size.height - 26) / 7))) : 52;
    const hoursMarks = [];
    if (big) for (let t = from; t <= to; t += 60) hoursMarks.push(t);
    return (
      <div key={d} className={`ma-line${big ? " is-big" : ""}${zoom === 3 ? " is-day" : ""}${open?.open ? "" : " is-off"}${d === day ? " is-on" : ""}${d === now.date ? " is-today" : ""}${d < now.date ? " is-past" : ""}`} style={{ "--rh": `${rh}px` }}>
        <button type="button" className="ma-name" aria-pressed={d === day} title={zoom === 3 ? undefined : "Zoom in on this day"} onClick={() => into(d)}>{say(d, { weekday: "short" })}<small>{Number(d.slice(8))}</small></button>
        <div className="ma-track">
          {open?.open ? <span className="ma-open" style={{ left: `${pc(mins(open.start))}%`, width: `${pc(mins(open.end)) - pc(mins(open.start))}%` }} /> : null}
          {open?.open && lunch.on && mins(lunch.start) < mins(open.end) && mins(lunch.end) > mins(open.start) ? <span className="ma-lunch" title="Lunch" style={{ left: `${pc(mins(lunch.start))}%`, width: `${pc(mins(lunch.end)) - pc(mins(lunch.start))}%` }} /> : null}
          {hoursMarks.map((t) => <span key={t} className="ma-tick" style={{ left: `${pc(t)}%` }} />)}
          {big ? list.filter((i) => i.time && (i.kind === "meeting" || i.kind === "callback")).map((i) => <span key={`b${keyOf(i)}`} className="ma-busy" style={{ "--p": APPS[i.app].color, left: `${pc(mins(i.time))}%`, width: `${(i.minutes / (to - from)) * 100}%` }} />) : null}
          {big ? clashes.filter((c) => c.date === d && c.from != null).map((c) => <span key={c.key} className="ma-band" style={{ left: `${pc(c.from)}%`, width: `${((c.to - c.from) / (to - from)) * 100}%` }} />) : null}
          {big && canBook ? free.map((t) => (
            <button key={t} type="button" className="ma-slot" style={{ left: `${pc(mins(t))}%`, width: `${(rules.length / (to - from)) * 100}%` }} title={`${showTime(t, format)} is free. Click to get a meeting`} aria-label={`${showTime(t, format)} is free. Get a meeting`} onClick={() => onSlot(d, t)}>{showTime(t, format)}</button>
          )) : null}
          {d === now.date && mins(now.time) >= from && mins(now.time) <= to ? <span className="ma-now" title="Now" style={{ left: `${pc(mins(now.time))}%` }} /> : null}
          {L ? L.out : <WeekItems list={list} width={width} from={from} to={to} format={format} levelOf={levelOf} onOpen={onOpen} onInto={into} />}
        </div>
        <span className={`ma-free${free.length ? "" : " is-none"}`} title={free.length ? `Free ${rules.length}-minute times in ${canBook ? "your" : "their"} calendar` : undefined}>{d < now.date ? "" : !open?.open ? "Closed" : free.length ? `${free.length} free` : "Full"}</span>
      </div>
    );
  };

  return (
    <section ref={card} className="ma-card is-stretch" aria-label="Calendar" aria-busy={loading || undefined}>
      <div className="ma-head">
        <h2>{title(zoom, days, day, now, weekStart)}</h2>
        <span className="ma-mute">{loading ? "Loading…" : `${total} meeting${total === 1 ? "" : "s"}`}</span>
        <button type="button" className="ma-icon" aria-label="Previous" title="Previous" onClick={() => step(-1)}><ChevronLeft size={16} /></button>
        <button type="button" className="ma-icon" aria-label="Next" title="Next" onClick={() => step(1)}><ChevronRight size={16} /></button>
        <span className="ma-grow" />
        {people.length > 1 ? (
          <select className="ma-who" aria-label="Whose calendar" value={person} onChange={(e) => onPerson(e.target.value)}>
            <option value="">Everyone</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.id === me ? `${p.name} (you)` : p.name}</option>)}
          </select>
        ) : null}
        <CalendarViews value={VIEW_IDS[zoom]} onChange={(v) => { setZoom(VIEW_IDS.indexOf(v)); keepView("leads", v); }} onToday={() => go(now.date)} />
      </div>
      <div className="ma-apps">
        {Object.keys(APPS).filter((a) => apps.includes(a)).map((a) => <button key={a} type="button" aria-pressed={!hidden[a]} style={{ "--p": APPS[a].color }} title={`Show or hide ${APPS[a].name}`} onClick={() => onHide(a)}><i />{APPS[a].name}</button>)}
      </div>
      <div ref={ref} className="ma-fill">
        {zoom === 0 ? <MonthLines day={day} days={days} items={shown} now={now} hours={hours} weekStart={weekStart} levelOn={levelOn} format={format} height={size.height} fit={fit} onInto={into} /> : (
          <>
            <div className="ma-axis" aria-hidden="true"><span /><div>{ticks.map((t) => <i key={t} style={{ left: `${pc(t)}%` }}>{format === "12h" ? showTime(clock(t % 1440), format).replace(":00", "") : clock(t)}</i>)}</div><span /></div>
            {days.map(line)}
          </>
        )}
      </div>
    </section>
  );
}
