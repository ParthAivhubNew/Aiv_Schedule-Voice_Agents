import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarCheck } from "lucide-react";
import { Loader, Spinner } from "../../app/Loader";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { api } from "../../api/apiClient";
import { notice } from "../../utils/notice";
import { TimeAnswer } from "./TimeAnswer";
import { MeetingCalendar } from "./MeetingCalendar";
import { DAYS, WeekGrid, LunchRow, card, meetingDaysFromSettings } from "../voice/calling/WorkingHoursTab";

const STEPS = [15, 30, 45, 60];
const PAGE = 8;
const muted = { fontSize: 12.5, color: C.slate };
const head = { fontFamily: FONT_DISPLAY, fontWeight: 700, fontSize: 16 };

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

function CheckATime({ date, onDate }) {
  const [time, setTime] = useState("");
  const pick = { date, time };
  const setPick = (next) => {
    const v = typeof next === "function" ? next(pick) : next;
    onDate(v.date);
    setTime(v.time);
  };
  const [answer, setAnswer] = useState(null);
  const [day, setDay] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setAnswer(null);
    if (!pick.date || !pick.time) return undefined;
    let live = true;
    setBusy(true);
    api.checkMeetingTime(pick.date, pick.time)
      .then((r) => { if (live) setAnswer({ ...r, date: pick.date }); })
      .catch((e) => { if (live) setAnswer({ ok: false, reason: e.message || "Couldn't check that time.", nearest: [] }); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [pick.date, pick.time]);

  useEffect(() => {
    setDay(null);
    if (!pick.date) return undefined;
    let live = true;
    api.getMeetingDay(pick.date).then((r) => { if (live) setDay(r); }).catch(() => {});
    return () => { live = false; };
  }, [pick.date]);

  return (
    <div style={card}>
      <div style={head}>Check a time</div>
      <div style={{ ...muted, margin: "4px 0 12px" }}>Pick a date and time. You get a yes, or the exact reason for the no and the nearest free times.</div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
        <input className="ui-input" type="date" aria-label="Date to check" style={{ height: 34, width: "auto" }} value={pick.date} onChange={(e) => setPick((p) => ({ ...p, date: e.target.value }))} />
        <input className="ui-input" type="time" aria-label="Time to check" style={{ height: 34, width: "auto" }} value={pick.time} onChange={(e) => setPick((p) => ({ ...p, time: e.target.value }))} />
        {busy ? <Spinner size={14} /> : null}
      </div>
      <TimeAnswer answer={answer} onPick={(date, time) => setPick({ date, time })} />
      {day ? (
        <div style={{ marginTop: 14, borderTop: `1px solid ${C.borderLight}`, paddingTop: 12 }}>
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>The whole day</div>
          {!day.open ? (
            <div style={{ ...muted, color: C.textInk }}>{day.reason}{day.fix ? ` ${day.fix}` : ""}</div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))", gap: 6 }}>
              {day.slots.map((s) => (
                <div key={s.time} style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 12.5, color: s.available ? C.green : C.slate }}>
                  <strong style={{ fontVariantNumeric: "tabular-nums", color: s.available ? C.green : C.textInk }}>{s.time}</strong>
                  <span>{s.available ? "Free" : s.reason}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

function Meetings({ isAdmin }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState(PAGE);
  useEffect(() => {
    api.getMeetings().then((r) => setRows(Array.isArray(r) ? r : [])).catch((e) => setError(e.message || "Couldn't load meetings."));
  }, []);
  const sorted = useMemo(() => {
    const now = Date.now();
    const live = (rows || []).filter((m) => !["cancelled", "canceled"].includes(String(m.status).toLowerCase()));
    const ahead = live.filter((m) => stamp(m) >= now).sort((a, b) => stamp(a) - stamp(b));
    const past = live.filter((m) => stamp(m) < now).sort((a, b) => stamp(b) - stamp(a));
    return [...ahead, ...past];
  }, [rows]);

  return (
    <div style={card}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <CalendarCheck size={16} aria-hidden="true" />
        <div style={head}>{isAdmin ? "Everyone's meetings" : "Your meetings"}</div>
      </div>
      <div style={{ ...muted, margin: "4px 0 12px" }}>{isAdmin ? "Every meeting in the company, with whose calendar it is in. Each person sees only their own." : "Only the meetings in your own calendar. Colleagues' meetings stay private, and a time a colleague has taken is still free for you."} Booked by you in Leads, by the AI caller, or by someone using a booking link in an email.</div>
      {error ? <div style={{ color: C.red, fontSize: 13 }}>{error}</div> : null}
      {!rows && !error ? <Loader compact label="Loading meetings" /> : null}
      {rows && !sorted.length ? <div style={muted}>No meetings yet. Book one from a company, or put your booking link in an email.</div> : null}
      <div style={{ display: "grid", gap: 8 }}>
        {sorted.slice(0, shown).map((m) => (
          <div key={m.id} style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "baseline", padding: "8px 0", borderTop: `1px solid ${C.borderLight}` }}>
            <strong style={{ fontSize: 13, minWidth: 150, fontVariantNumeric: "tabular-nums" }}>{m.date} · {m.time}</strong>
            <span style={{ fontSize: 13, flex: "1 1 160px" }}>{m.prospect || m.attendee || "Meeting"}{m.attendeeEmail ? <span style={muted}> · {m.attendeeEmail}</span> : null}</span>
            {isAdmin ? <span style={{ ...muted, whiteSpace: "nowrap" }}>{m.ownerName || "Unassigned"}</span> : null}
            <span style={{ ...muted, whiteSpace: "nowrap" }}>{howBooked(m)}</span>
            <span style={{ ...muted, whiteSpace: "nowrap", textTransform: "capitalize" }}>{String(m.status || "upcoming").replace(/_/g, " ")}</span>
            {m.videoLink ? <a href={m.videoLink} target="_blank" rel="noreferrer" style={{ fontSize: 12.5, color: C.info }}>Join</a> : null}
          </div>
        ))}
      </div>
      {sorted.length > shown ? (
        <div style={{ marginTop: 10 }}>
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" onClick={() => setShown((n) => n + PAGE)}>Show {Math.min(PAGE, sorted.length - shown)} more</button>
        </div>
      ) : null}
    </div>
  );
}

export default function MeetingHoursView({ operator }) {
  const canEdit = Boolean(operator?.is_admin || operator?.permissions?.company === "full");
  const [meet, setMeet] = useState(null);
  const [lunch, setLunch] = useState({ on: true, start: "12:00", end: "13:00" });
  const [step, setStep] = useState(15);
  const [zone, setZone] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [day, setDay] = useState(() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; });

  const load = useCallback(async () => {
    setError("");
    try {
      const cal = await api.getCalcomSettings();
      const st = (cal && (cal.settings || cal)) || {};
      setMeet(meetingDaysFromSettings(st));
      const ls = st.lunch_start || "12:00";
      const le = st.lunch_end || "13:00";
      setLunch({ on: ls !== le, start: ls, end: ls !== le ? le : "13:00" });
      setStep(st.slot_step_minutes || 15);
      api.getCompliance().then((r) => setZone(r?.timezone || "")).catch(() => {});
    } catch (err) {
      setError(err.message || "Couldn't load your meeting hours.");
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const save = async () => {
    setSaving(true);
    try {
      await api.saveCalcomSettings({
        working_days: DAYS.filter((d) => meet[d].open),
        working_hours_by_day: Object.fromEntries(DAYS.map((d) => [d, { start: meet[d].start, end: meet[d].end }])),
        lunch_start: lunch.on ? lunch.start : "12:00",
        lunch_end: lunch.on ? lunch.end : "12:00",
        slot_step_minutes: Number(step),
      });
      notice("Meeting hours saved.");
    } catch (err) {
      notice(err.message || "Couldn't save the meeting hours.");
    } finally {
      setSaving(false);
    }
  };

  if (!meet) return error ? <div style={{ fontFamily: FONT_BODY, fontSize: 13, color: C.red }}>{error}</div> : <Loader compact label="Loading meeting hours" />;

  return (
    <div style={{ fontFamily: FONT_BODY, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16, maxWidth: 860 }}>
      {!canEdit && <div style={muted}>You can view these hours. Only admins or people with Company profile: Full access can change them.</div>}
      <div style={card}>
        <div style={head}>Meeting hours</div>
        <div style={{ ...muted, margin: "4px 0 14px" }}>
          When meetings can be booked{zone ? `, in the company time zone (${zone})` : ""}. The same hours apply in Leads, Voice and the booking link in your emails. A time outside them is refused, and you are told why.
        </div>
        <WeekGrid days={meet} disabled={!canEdit} onChange={(d, spec) => setMeet({ ...meet, [d]: spec })} />
        <LunchRow lunch={lunch} disabled={!canEdit} onChange={setLunch} />
        <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 12, fontSize: 13, fontWeight: 600 }}>
          Meetings start every
          <select className="ui-input" style={{ height: 34, width: "auto" }} disabled={!canEdit} value={step} onChange={(e) => setStep(e.target.value)} aria-label="Minutes between start times">
            {STEPS.map((s) => <option key={s} value={s}>{s} minutes</option>)}
          </select>
        </label>
        {canEdit && (
          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 16 }}>
            <button type="button" onClick={save} disabled={saving} className="ui-btn ui-btn--primary">
              {saving && <Spinner size={13} />} Save meeting hours
            </button>
          </div>
        )}
      </div>
      <MeetingCalendar selected={day} onSelect={setDay} openDays={Object.fromEntries(DAYS.map((d) => [d, meet[d].open]))} />
      <CheckATime date={day} onDate={setDay} />
      <Meetings isAdmin={Boolean(operator?.is_admin)} />
    </div>
  );
}
