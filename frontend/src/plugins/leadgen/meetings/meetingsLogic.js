import { DAYS } from "../../voice/calling/WorkingHoursTab";
import { formatOrgTime } from "../../../org/orgSettings";

const pad = (n) => String(n).padStart(2, "0");
const at = (day) => new Date(`${day}T12:00:00Z`);

export const VIEW_IDS = ["month", "week", "work", "day"];
export const isoOf = (d) => d.toISOString().slice(0, 10);
export const addDays = (day, n) => { const d = at(day); d.setUTCDate(d.getUTCDate() + n); return isoOf(d); };
export const addMonths = (month, n) => { const d = at(`${month}-01`); d.setUTCMonth(d.getUTCMonth() + n); return isoOf(d).slice(0, 7); };
export const say = (day, options) => at(day).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });
export const weekdayName = (day) => DAYS[(at(day).getUTCDay() + 6) % 7];
export const mins = (t) => { const [h, m] = String(t || "0:0").split(":").map((x) => parseInt(x, 10) || 0); return h * 60 + m; };
export const clock = (m) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
export const showTime = (t, format) => formatOrgTime(t, format);
export const endOf = (item) => mins(item.time) + item.minutes;
export const keyOf = (item) => `${item.kind}:${item.id}:${item.date}`;
export const initials = (name) => String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0]).join("").toUpperCase() || "?";

export function weekStartOf(day, weekStart = "monday") {
  const d = at(day).getUTCDay();
  return addDays(day, -(weekStart === "sunday" ? d : (d + 6) % 7));
}

export function monthDays(month) {
  const [y, m] = month.split("-").map(Number);
  return Array.from({ length: new Date(Date.UTC(y, m, 0)).getUTCDate() }, (_, i) => `${month}-${pad(i + 1)}`);
}

export function monthWeeks(month, weekStart) {
  return [...new Set(monthDays(month).map((d) => weekStartOf(d, weekStart)))];
}

export function daysFor(zoom, day, weekStart) {
  if (zoom === 3) return [day];
  if (zoom === 2) return [0, 1, 2, 3, 4].map((n) => addDays(weekStartOf(day), n));
  if (zoom === 1) return Array.from({ length: 7 }, (_, n) => addDays(weekStartOf(day, weekStart), n));
  return monthDays(day.slice(0, 7));
}

export function dayLabel(day, today) {
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  if (day === addDays(today, -1)) return "Yesterday";
  return say(day, { weekday: "short", day: "numeric", month: "short" });
}

export const isAhead = (item, now) => item.date > now.date || (item.date === now.date && endOf(item) > mins(now.time));
export const forPerson = (items, person) => (person ? items.filter((i) => !i.owner_id || i.owner_id === person) : items);

const overlaps = (from, to, item) => from < endOf(item) && to > mins(item.time);
const lunchOf = (hours) => (hours.lunch.on && hours.lunch.end > hours.lunch.start ? [mins(hours.lunch.start), mins(hours.lunch.end)] : null);

// Everything that takes one person's time on a day: their meetings, and company meetings nobody owns.
export function takenOn(day, { items, busy = [], person }) {
  return [...items.filter((i) => i.kind === "meeting" && i.blocks !== false && i.date === day && (!person || !i.owner_id || i.owner_id === person)),
    ...busy.filter((b) => b.date === day)];
}

export function freeTimes(day, { hours, now, length, step, taken }) {
  const open = hours.days[weekdayName(day)];
  if (!open?.open || day < now.date) return [];
  const lunch = lunchOf(hours);
  const out = [];
  let next = 0;
  for (let t = mins(open.start); t + length <= mins(open.end); t += step) {
    const end = t + length;
    if (t < next || (day === now.date && t <= mins(now.time)) || (lunch && t < lunch[1] && end > lunch[0]) || taken.some((m) => overlaps(t, end, m))) continue;
    out.push(clock(t));
    next = end;
  }
  return out;
}

// The server's own free times, less any that would run into a meeting, lunch or closing time.
export function fitting(times, day, { hours, length, taken }) {
  const open = hours.days[weekdayName(day)];
  const lunch = lunchOf(hours);
  return times.filter((t) => {
    const end = mins(t) + length;
    return open?.open && end <= mins(open.end) && !(lunch && mins(t) < lunch[1] && end > lunch[0]) && !taken.some((m) => overlaps(mins(t), end, m));
  });
}

export function freeRanges(times, length) {
  const out = [];
  times.forEach((t) => {
    const last = out[out.length - 1];
    if (last && last[1] === mins(t)) last[1] += length;
    else out.push([mins(t), mins(t) + length]);
  });
  return out.map(([a, b]) => [clock(a), clock(b)]);
}

export function shareText(rows, length, format, zone) {
  const lines = rows.map(({ day, times }) => `${say(day, { weekday: "long", day: "numeric", month: "long" })}: ${freeRanges(times, length).map(([a, b]) => `${showTime(a, format)} to ${showTime(b, format)}`).join(", ")}`);
  return `Here are some times that suit me (${zone} time):\n${lines.join("\n")}`;
}

export function dayFill(day, hours, items) {
  const open = hours.days[weekdayName(day)];
  const total = open?.open ? mins(open.end) - mins(open.start) : 0;
  if (total <= 0) return 0;
  const used = items.filter((i) => i.kind === "meeting" && i.date === day).reduce((sum, i) => sum + i.minutes, 0);
  return used ? Math.min(1, Math.max(0.14, used / total)) : 0;
}

const RESULT_DAYS = 7;

// What needs a person's attention. level 2 is a real clash, level 1 is worth knowing.
export function findClashes({ items, hours, now, me = "", format, fine = {} }) {
  const out = [];
  const t = (v) => showTime(v, format);
  const who = (i) => (i.owner_id === me && me ? "You" : i.owner || "Someone");
  const has = (i) => (who(i) === "You" ? "You have" : `${who(i)} has`);
  const add = (kind, level, list, title, text, more = {}) => {
    const key = `${kind}|${list.map((i) => `${keyOf(i)}@${i.time}`).join("|")}`;
    if (!fine[key]) out.push({ key, kind, level, date: list[0].date, title, text, keys: list.map(keyOf), ...more });
  };
  const sorted = [...items].sort((a, b) => (a.date + (a.time || "99")).localeCompare(b.date + (b.time || "99")));
  const ahead = sorted.filter((i) => i.time && isAhead(i, now));
  const meetings = ahead.filter((i) => i.kind === "meeting" && i.blocks !== false);
  const callbacks = ahead.filter((i) => i.kind === "callback" && /call/i.test(i.detail));
  const cut = (a, b) => ({ from: Math.max(mins(a.time), mins(b.time)), to: Math.min(endOf(a), endOf(b)) });

  meetings.forEach((a, n) => {
    meetings.slice(n + 1).forEach((b) => {
      if (a.date !== b.date || !overlaps(mins(a.time), endOf(a), b)) return;
      const text = `${t(a.time)} ${a.title} and ${t(b.time)} ${b.title}.`;
      if (a.owner_id && a.owner_id === b.owner_id) add("double", 2, [a, b], `${who(a)} ${who(a) === "You" ? "are" : "is"} double booked`, text, cut(a, b));
      else if (!a.owner_id || !b.owner_id) add("double", 1, [a, b], "Two meetings at the same time", `${text} One is in nobody's calendar yet.`, cut(a, b));
    });
    callbacks.forEach((b) => {
      if (a.date === b.date && a.owner_id && a.owner_id === b.owner_id && overlaps(mins(a.time), endOf(a), b)) {
        add("callmeet", 2, [a, b], `${has(a)} a call back during a meeting`, `Meeting with ${a.title} at ${t(a.time)}, call back to ${b.title} at ${t(b.time)}.`, cut(a, b));
      }
    });
    const name = weekdayName(a.date);
    const open = hours.days[name];
    const lunch = lunchOf(hours);
    if (!open?.open) add("closed", 2, [a], "Meeting on a closed day", `${a.title} is booked at ${t(a.time)}, but ${name} is closed.`);
    else if (mins(a.time) < mins(open.start) || endOf(a) > mins(open.end)) add("hours", 2, [a], "Meeting outside your hours", `${a.title} is booked at ${t(a.time)}. ${name} is open ${t(open.start)} to ${t(open.end)}.`);
    else if (lunch && overlaps(lunch[0], lunch[1], a)) add("lunch", 1, [a], "Meeting in the lunch break", `${a.title} at ${t(a.time)}. Lunch is ${t(hours.lunch.start)} to ${t(hours.lunch.end)}.`);
  });

  const byOwnerDay = {};
  meetings.filter((m) => m.owner_id).forEach((m) => { (byOwnerDay[`${m.date}|${m.owner_id}`] ||= []).push(m); });
  Object.values(byOwnerDay).forEach((list) => {
    let run = [];
    let best = [];
    list.forEach((m) => {
      run = run.length && endOf(run[run.length - 1]) === mins(m.time) ? [...run, m] : [m];
      if (run.length > best.length) best = run;
    });
    if (best.length > 2) add("run", 1, best, `${has(best[0])} no break`, `${best.length} meetings in a row, ${t(best[0].time)} to ${t(clock(endOf(best[best.length - 1])))}.`);
  });

  sorted.forEach((i) => {
    if (i.kind === "callback" && i.late) {
      const call = /call/i.test(i.detail);
      add("missed", call ? 2 : 1, [i], call ? "Missed call back" : "Follow-up is late", `${i.title} was due at ${t(i.time)} and is still open.`);
    }
    if (i.kind === "post" && i.failed) add("failed", 2, [i], "A post failed to publish", i.title);
    if (i.kind === "post" && i.waiting && isAhead(i, now)) add("approve", 1, [i], "A post needs approval first", `${i.title} is due at ${t(i.time)}. It won't go out until someone approves it.`);
    if (i.kind === "meeting" && i.needs_result && i.date >= addDays(now.date, -RESULT_DAYS)) add("result", 1, [i], "How did the meeting go?", `${i.title}, ${t(i.time)}. No result recorded yet.`);
    if (i.kind === "campaign_emails" && isAhead(i, now)) {
      meetings.filter((m) => m.date === i.date && m.lead_id && i.lead_ids.includes(m.lead_id)).forEach((m) => {
        add("same", 1, [m, i], "Campaign email to someone you're meeting", `${m.detail || m.title} gets an email from ${i.detail} on the day of your ${t(m.time)} meeting.`);
      });
    }
  });
  const late = sorted.filter((i) => i.kind === "journey_task" && i.late);
  if (late.length) {
    const more = late.length > 3 ? `, and ${late.length - 3} more` : "";
    add("late", 1, late, `${late.length} overdue task${late.length === 1 ? "" : "s"}`, `${late.slice(0, 3).map((i) => i.title).join(", ")}${more}.`);
  }
  return out.sort((a, b) => b.level - a.level || a.date.localeCompare(b.date));
}

export function axisFor(days, items, hours, zoom) {
  let from = 480;
  let to = 1080;
  if (zoom === 0) return [from, to];
  days.forEach((d) => {
    const open = hours.days[weekdayName(d)];
    if (open?.open) { from = Math.min(from, Math.floor(mins(open.start) / 120) * 120); to = Math.max(to, Math.ceil(mins(open.end) / 120) * 120); }
    items.forEach((i) => {
      if (i.date !== d || !i.time) return;
      from = Math.min(from, Math.floor(mins(i.time) / 120) * 120);
      to = Math.max(to, Math.ceil((endOf(i) + 30) / 120) * 120);
    });
  });
  return [from, Math.min(to, 1440)];
}

// Packs labelled items into rows so no two labels cover each other. Sizes are in pixels.
export function packLanes(items, { width, from, to, label }) {
  const ends = [];
  const placed = items.map((item) => {
    const w = Math.min(width * 0.6, Math.max((item.minutes / (to - from)) * width, 46 + label(item).length * 6.9));
    const left = Math.max(0, Math.min(((mins(item.time) - from) / (to - from)) * width, width - w));
    let row = ends.findIndex((e) => left >= e + 6);
    if (row < 0) row = ends.length;
    ends[row] = left + w;
    return { item, row, left, width: w };
  });
  return { rows: ends.length, placed };
}

export function mergeClose(meetings, { width, from, to, gap = 78 }) {
  const out = [];
  meetings.forEach((m) => {
    const left = ((mins(m.time) - from) / (to - from)) * width;
    const last = out[out.length - 1];
    if (last && left - last.end < 4) { last.items.push(m); last.end = Math.max(last.end, left + gap); }
    else out.push({ left, end: left + gap, items: [m] });
  });
  return out;
}
