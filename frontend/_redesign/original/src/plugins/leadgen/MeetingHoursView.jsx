import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarCheck, Clock } from "lucide-react";
import { Loader, Spinner } from "../../app/Loader";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { api } from "../../api/apiClient";
import { notice } from "../../utils/notice";
import { MeetingCalendar } from "./MeetingCalendar";
import { DAYS, card, meetingDaysFromSettings, SaveStatus, saveResult } from "../voice/calling/WorkingHoursTab";

const DURATIONS = [15, 30, 45, 60];
const PAGE = 5;
const muted = { fontSize: 12.5, color: C.slate };
const head = { fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 16 };
const time = { height: 34, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 8px", fontFamily: FONT_BODY, fontSize: 13, background: C.surface };

export function howBooked(m) {
  if (m.callId) return "AI call";
  if (m.sourcePostId) return "Social post link";
  if (/lead gen/i.test(m.mission || "")) return "Booked by you in Leads";
  if (m.channel === "calendar") return "Booking link in an email";
  return "Calendar";
}

function stamp(m) {
  const d = Date.parse(`${m.date}T${m.time || "00:00"}`);
  return Number.isNaN(d) ? 0 : d;
}

const clock = (t) => {
  const [h, m] = String(t || "0:0").split(":").map((x) => parseInt(x, 10) || 0);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};

function summarise(meet) {
  const open = DAYS.filter((d) => meet[d].open);
  if (!open.length) return { hours: "No meeting days set", days: "" };
  const first = meet[open[0]];
  const same = open.every((d) => meet[d].start === first.start && meet[d].end === first.end);
  const idx = open.map((d) => DAYS.indexOf(d));
  const run = idx.every((n, i) => i === 0 || n === idx[i - 1] + 1);
  const short = (d) => d.slice(0, 3);
  const days = run && open.length > 1 ? `${short(open[0])} – ${short(open[open.length - 1])}` : open.map(short).join(", ");
  return { hours: same ? `${clock(first.start)} – ${clock(first.end)}` : "Hours differ by day", days };
}

function Availability({ meet, setMeet, lunch, setLunch, duration, setDuration, canEdit, saving, onSave, zone, dirty, result }) {
  const set = (d, patch) => setMeet({ ...meet, [d]: { ...meet[d], ...patch } });
  return (
    <div style={card}>
      <div style={head}>Your Availability</div>
      <div style={{ ...muted, margin: "4px 0 14px" }}>
        When meetings can be booked{zone ? `, in the company time zone (${zone})` : ""}. The same hours apply in Leads, Voice and the booking link in your emails.
      </div>
      <div style={{ display: "grid", gap: 8 }}>
        {DAYS.map((d) => {
          const s = meet[d];
          const bad = s.open && s.end <= s.start;
          return (
            <div key={d} style={{ display: "grid", gridTemplateColumns: "130px minmax(0, 1fr)", alignItems: "center", gap: 10, opacity: canEdit ? 1 : 0.6 }}>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 600, cursor: canEdit ? "pointer" : "default" }}>
                <input type="checkbox" disabled={!canEdit} checked={s.open} onChange={(e) => set(d, { open: e.target.checked })} />
                {d}
              </label>
              {s.open ? (
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <input type="time" aria-label={`${d} from`} disabled={!canEdit} value={s.start} onChange={(e) => set(d, { start: e.target.value })} style={time} />
                  <span style={muted}>to</span>
                  <input type="time" aria-label={`${d} to`} disabled={!canEdit} value={s.end} onChange={(e) => set(d, { end: e.target.value })} style={time} />
                  {bad ? <span style={{ color: C.red, fontSize: 12 }}>End must be after start</span> : null}
                </div>
              ) : <span style={{ fontSize: 12.5, color: C.slateLight }}>Closed – No work this day</span>}
            </div>
          );
        })}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginTop: 14, opacity: canEdit ? 1 : 0.6 }}>
        <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 600, minWidth: 130 }}>
          <input type="checkbox" disabled={!canEdit} checked={lunch.on} onChange={(e) => setLunch({ ...lunch, on: e.target.checked })} />
          Lunch break
        </label>
        {lunch.on ? (
          <>
            <input type="time" aria-label="Lunch from" disabled={!canEdit} value={lunch.start} onChange={(e) => setLunch({ ...lunch, start: e.target.value })} style={time} />
            <span style={muted}>to</span>
            <input type="time" aria-label="Lunch to" disabled={!canEdit} value={lunch.end} onChange={(e) => setLunch({ ...lunch, end: e.target.value })} style={time} />
          </>
        ) : null}
      </div>
      <label style={{ display: "flex", gap: 10, alignItems: "center", marginTop: 14, fontSize: 13, fontWeight: 600 }}>
        <span style={{ minWidth: 130 }}>Meeting duration</span>
        <select className="ui-input" style={{ height: 34, width: "auto" }} disabled={!canEdit} value={duration} onChange={(e) => setDuration(Number(e.target.value))} aria-label="Meeting duration">
          {DURATIONS.map((s) => <option key={s} value={s}>{s} minutes</option>)}
        </select>
      </label>
      {canEdit ? (
        <div style={{ marginTop: 16 }}>
          <button type="button" onClick={onSave} disabled={saving} className="ui-btn ui-btn--primary" style={{ width: "100%" }}>
            {saving && <Spinner size={13} />} Save Availability
          </button>
          <div style={{ display: "flex", justifyContent: "center", marginTop: 10 }}>
            <SaveStatus saving={saving} dirty={dirty} result={result} />
          </div>
        </div>
      ) : null}
    </div>
  );
}

function WorkHours({ meet }) {
  const s = summarise(meet);
  return (
    <div style={{ ...card, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", textAlign: "center", gap: 8, minHeight: 200 }}>
      <Clock size={40} aria-hidden="true" color={C.info} />
      <div style={muted}>Your work hours</div>
      <div style={{ ...head, fontSize: 22 }}>{s.hours}</div>
      {s.days ? <div style={{ fontSize: 14, color: C.textInk }}>{s.days}</div> : null}
    </div>
  );
}

function Upcoming({ rows, error, isAdmin }) {
  const [all, setAll] = useState(false);
  const ahead = useMemo(() => {
    const now = Date.now();
    return (rows || [])
      .filter((m) => !["cancelled", "canceled"].includes(String(m.status).toLowerCase()) && stamp(m) >= now)
      .sort((a, b) => stamp(a) - stamp(b));
  }, [rows]);
  const shown = all ? ahead : ahead.slice(0, PAGE);
  return (
    <div style={card}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <CalendarCheck size={16} aria-hidden="true" />
        <div style={head}>Upcoming Meetings</div>
        {ahead.length > PAGE ? (
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ marginLeft: "auto" }} onClick={() => setAll((v) => !v)}>
            {all ? "Show less" : "View all →"}
          </button>
        ) : null}
      </div>
      <div style={{ ...muted, margin: "4px 0 10px" }}>{isAdmin ? "Every meeting in the company, with whose calendar it is in." : "Only the meetings in your own calendar."}</div>
      {error ? <div style={{ color: C.red, fontSize: 13 }}>{error}</div> : null}
      {!rows && !error ? <Loader compact label="Loading meetings" /> : null}
      {rows && !ahead.length ? <div style={muted}>No upcoming meetings. Book one from a company, or put your booking link in an email.</div> : null}
      <div style={{ display: "grid" }}>
        {shown.map((m) => (
          <div key={m.id} style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "baseline", padding: "9px 0", borderTop: `1px solid ${C.borderLight}` }}>
            <strong style={{ fontSize: 13, minWidth: 140, fontVariantNumeric: "tabular-nums" }}>{m.date} · {m.time}</strong>
            <span style={{ fontSize: 13, flex: "1 1 160px" }}>{m.prospect || m.attendee || "Meeting"}{m.attendeeEmail ? <span style={muted}> · {m.attendeeEmail}</span> : null}</span>
            {isAdmin ? <span style={{ ...muted, whiteSpace: "nowrap" }}>{m.ownerName || "Unassigned"}</span> : null}
            <span style={{ ...muted, whiteSpace: "nowrap" }}>{howBooked(m)}</span>
            {m.videoLink ? <a href={m.videoLink} target="_blank" rel="noreferrer" style={{ fontSize: 12.5, color: C.info }}>Join</a> : null}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function MeetingHoursView({ operator }) {
  const canEdit = Boolean(operator?.is_admin || operator?.permissions?.company === "full");
  const [meet, setMeet] = useState(null);
  const [lunch, setLunch] = useState({ on: true, start: "12:00", end: "13:00" });
  const [duration, setDuration] = useState(15);
  const [zone, setZone] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [base, setBase] = useState("");
  const [result, setResult] = useState(null);
  const key = meet ? JSON.stringify({ meet, lunch, duration: Number(duration) }) : "";
  const [tab, setTab] = useState("calendar");
  const [rows, setRows] = useState(null);
  const [rowsError, setRowsError] = useState("");
  const [day, setDay] = useState(() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; });

  const load = useCallback(async () => {
    setError("");
    try {
      const cal = await api.getCalcomSettings();
      const st = (cal && (cal.settings || cal)) || {};
      const days = meetingDaysFromSettings(st);
      setMeet(days);
      const ls = st.lunch_start || "12:00";
      const le = st.lunch_end || "13:00";
      const l = { on: ls !== le, start: ls, end: ls !== le ? le : "13:00" };
      setLunch(l);
      const dur = Number(st.default_duration) || 15;
      setDuration(dur);
      setBase(JSON.stringify({ meet: days, lunch: l, duration: dur }));
      api.getCompliance().then((r) => setZone(r?.timezone || "")).catch(() => {});
    } catch (err) {
      setError(err.message || "Couldn't load your availability.");
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    api.getMeetings().then((r) => setRows(Array.isArray(r) ? r : [])).catch((e) => setRowsError(e.message || "Couldn't load meetings."));
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      await api.saveCalcomSettings({
        working_days: DAYS.filter((d) => meet[d].open),
        working_hours_by_day: Object.fromEntries(DAYS.map((d) => [d, { start: meet[d].start, end: meet[d].end }])),
        lunch_start: lunch.on ? lunch.start : "12:00",
        lunch_end: lunch.on ? lunch.end : "12:00",
        default_duration: Number(duration),
      });
      setBase(key);
      setResult(saveResult(true, "Availability saved"));
      notice("Availability saved.");
    } catch (err) {
      const text = err.message || "Couldn't save your availability.";
      setResult(saveResult(false, text));
      notice(text);
    } finally {
      setSaving(false);
    }
  };

  if (!meet) return error ? <div style={{ fontFamily: FONT_BODY, fontSize: 13, color: C.red }}>{error}</div> : <Loader compact label="Loading availability" />;

  const live = (rows || []).filter((m) => !["cancelled", "canceled"].includes(String(m.status).toLowerCase()));
  const tabBtn = (id, label) => (
    <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={"ui-btn ui-btn--sm " + (tab === id ? "ui-btn--primary" : "ui-btn--ghost")}>{label}</button>
  );
  return (
    <div style={{ fontFamily: FONT_BODY, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16, width: "100%" }}>
      <div role="tablist" aria-label="Meeting Scheduler" style={{ display: "flex", gap: 8 }}>
        {tabBtn("calendar", "Calendar")}
        {tabBtn("availability", "Your Availability")}
      </div>
      {tab === "availability" ? (
        <>
          {!canEdit && <div style={muted}>You can view these hours. Only admins or people with Company profile: Full access can change them.</div>}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16, alignItems: "start", width: "100%" }}>
            <Availability meet={meet} setMeet={setMeet} lunch={lunch} setLunch={setLunch} duration={duration} setDuration={setDuration} canEdit={canEdit} saving={saving} onSave={save} zone={zone} dirty={key !== base} result={result} />
            <WorkHours meet={meet} />
          </div>
        </>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 2fr) minmax(280px, 1fr)", gap: 16, alignItems: "start" }}>
          <div style={{ minWidth: 0 }}>
            <MeetingCalendar selected={day} onSelect={setDay} openDays={Object.fromEntries(DAYS.map((d) => [d, meet[d].open]))} meetings={live} />
          </div>
          <Upcoming rows={rows} error={rowsError} isAdmin={Boolean(operator?.is_admin)} />
        </div>
      )}
    </div>
  );
}
