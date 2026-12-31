import React, { useCallback, useEffect, useState } from "react";
import { Copy } from "lucide-react";
import { Loader, Spinner } from "../../app/Loader";
import { C, FONT_BODY, FONT_DISPLAY } from "../../tokens";
import { api } from "../../api/apiClient";
import { notice } from "../../utils/notice";
import { DayAgenda } from "../../components/DayAgenda";
import { MeetingCalendar } from "./MeetingCalendar";
import { NextLine } from "./StatStrip";
import { meetingsAhead, meetingsNext } from "./pageNext";
import { copyText } from "./territory/territoryLogic";
import { CSS as LISTS_CSS } from "./ListsAdmin";
import { DAYS, card, meetingDaysFromSettings, SaveStatus, saveResult } from "../voice/calling/WorkingHoursTab";

const DURATIONS = [15, 30, 45, 60];
const PAGE = 5;
const muted = { fontSize: 12.5, color: C.slate };
const head = { fontFamily: FONT_DISPLAY, fontWeight: 600, fontSize: 15, color: C.ink, margin: 0 };
const time = { height: 34, borderRadius: 8, border: `1px solid ${C.border}`, padding: "0 8px", fontFamily: FONT_BODY, fontSize: 13, background: C.surface };

export function howBooked(m) {
  if (m.callId) return "AI call";
  if (m.sourcePostId) return "Social post link";
  if (/lead gen/i.test(m.mission || "")) return "Booked by you in Leads";
  if (m.channel === "calendar") return "Booking link in an email";
  return "Calendar";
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
  const hours = summarise(meet);
  const set = (d, patch) => setMeet({ ...meet, [d]: { ...meet[d], ...patch } });
  return (
    <div style={{ ...card, maxWidth: 640 }}>
      <h2 style={head}>When people can book you</h2>
      <div style={{ ...muted, margin: "4px 0 14px" }}>
        Now: {hours.days ? `${hours.days}, ${hours.hours.charAt(0).toLowerCase()}${hours.hours.slice(1)}` : "no meeting days set"}{zone ? `, in the company time zone (${zone})` : ""}. The same hours apply in Leads, Voice and the booking link in your emails.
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
              ) : <span style={{ fontSize: 12.5, color: C.slateLight }}>Closed</span>}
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
        <div style={{ marginTop: 16, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <button type="button" onClick={onSave} disabled={saving} className="ui-btn ui-btn--primary">
            {saving && <Spinner size={13} />} Save times
          </button>
          <SaveStatus saving={saving} dirty={dirty} result={result} />
        </div>
      ) : null}
    </div>
  );
}

function Upcoming({ rows, ahead, error, isAdmin }) {
  const [all, setAll] = useState(false);
  const shown = all ? ahead : ahead.slice(0, PAGE);
  return (
    <div style={card}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <h2 style={head}>Coming up</h2>
        {ahead.length > PAGE ? (
          <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm" style={{ marginLeft: "auto" }} onClick={() => setAll((v) => !v)}>
            {all ? "Show less" : `See all ${ahead.length}`}
          </button>
        ) : null}
      </div>
      <div style={{ ...muted, margin: "4px 0 10px" }}>{isAdmin ? "Every meeting in the company, with whose calendar it is in." : "Only the meetings in your own calendar."}</div>
      {error ? <div style={{ color: C.red, fontSize: 13 }}>{error}</div> : null}
      {!rows && !error ? <Loader compact label="Loading meetings" /> : null}
      {rows && !ahead.length ? <div style={muted}>Nothing is booked yet.</div> : null}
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

export default function MeetingHoursView({ operator, onBook }) {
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
  const ahead = meetingsAhead(rows);
  const next = tab === "calendar" && rows ? meetingsNext({ openDays: DAYS.filter((d) => meet[d].open).length, ahead: ahead.length, canEdit }) : null;
  const copyLink = async () => {
    try { notice((await copyText((await api.getBookingLink()).url)) ? "Booking link copied. Paste it into an email." : "Couldn't copy the booking link."); } catch (e) { notice(e.message || "Couldn't get your booking link."); }
  };
  const tabBtn = (id, label) => (
    <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} data-on={tab === id}>{label}</button>
  );
  return (
    <div style={{ fontFamily: FONT_BODY, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16, width: "100%" }}>
      <style>{LISTS_CSS}</style>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <div role="tablist" aria-label="Meetings" className="lad-seg">
          {tabBtn("calendar", "Calendar")}
          {tabBtn("availability", "Your availability")}
        </div>
        <span style={{ flex: 1 }} />
        <button type="button" className="ui-btn ui-btn--ghost" onClick={copyLink}><Copy size={14} aria-hidden="true" /> Copy booking link</button>
        {onBook ? <button type="button" className={next ? "ui-btn ui-btn--secondary" : "ui-btn ui-btn--primary"} title="Pick a saved company, then book a time under its Activity" onClick={onBook}>Book a meeting</button> : null}
      </div>
      {next ? <NextLine what={next.what} why={next.why} button={next.button} onGo={next.go === "times" ? () => setTab("availability") : copyLink} /> : null}
      {tab === "availability" ? (
        <>
          {!canEdit && <div style={muted}>You can view these hours. Only admins or people with Company profile: Full access can change them.</div>}
            <Availability meet={meet} setMeet={setMeet} lunch={lunch} setLunch={setLunch} duration={duration} setDuration={setDuration} canEdit={canEdit} saving={saving} onSave={save} zone={zone} dirty={key !== base} result={result} />
        </>
      ) : (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "flex-start" }}>
          <div style={{ flex: "3 1 min(480px, 100%)", minWidth: 0 }}>
            <MeetingCalendar selected={day} onSelect={setDay} openDays={Object.fromEntries(DAYS.map((d) => [d, meet[d].open]))} meetings={live} />
          </div>
          <div style={{ flex: "1 1 min(280px, 100%)", minWidth: 0, display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 16 }}>
            <div style={card}>
              <DayAgenda date={day} focus="leads" heading={new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })} />
            </div>
            <Upcoming rows={rows} ahead={ahead} error={rowsError} isAdmin={Boolean(operator?.is_admin)} />
          </div>
        </div>
      )}
    </div>
  );
}
