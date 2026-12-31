import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { CalendarPlus } from "lucide-react";
import "./meetings/meetings.css";
import { Loader } from "../../app/Loader";
import { api } from "../../api/apiClient";
import { useHeadSlot, useHeadSlotFits } from "../../hub/headSlot";
import { savedView } from "../../components/CalendarViews";
import { orgDateTime, useOrg } from "../../org/orgSettings";
import { timezoneShort } from "../../tokens";
import { askConfirm } from "../../utils/ask";
import { guardLeaving, leaveNow, stay } from "../../utils/leaveGuard";
import { notice } from "../../utils/notice";
import { DAYS, meetingDaysFromSettings } from "../voice/calling/WorkingHoursTab";
import { CalendarCard } from "./meetings/CalendarCard";
import { GetMeeting } from "./meetings/GetMeeting";
import { HoursTab } from "./meetings/HoursTab";
import { ItemPanel } from "./meetings/ItemPanel";
import { ShareMenu } from "./meetings/ShareMenu";
import { ComingUp, MonthCard, NeedsALook } from "./meetings/SideCards";
import { VIEW_IDS, addDays, findClashes, forPerson, freeTimes, isAhead, keyOf, shareText, takenOn } from "./meetings/meetingsLogic";
import { useSize } from "./meetings/parts";
import { useCalendar } from "./meetings/useCalendar";

const FIT_WIDTH = 860;
const FIT_HEIGHT = 440;
const BAR_WIDTH = 440;
const KEEP_FINE = 200;

const fineKey = (me) => `aivhub.meetings.fine.${me || "me"}`;
const readFine = (me) => { try { return JSON.parse(localStorage.getItem(fineKey(me)) || "{}") || {}; } catch (_) { return {}; } };

function hoursFrom(st) {
  const start = st.lunch_start || "12:00";
  const end = st.lunch_end || "13:00";
  return { days: meetingDaysFromSettings(st), lunch: { on: start !== end, start, end: start !== end ? end : "13:00" }, length: Number(st.meeting_length || st.default_duration) || 15 };
}

function useNow(zone) {
  const [now, setNow] = useState(() => orgDateTime(Date.now(), zone));
  useEffect(() => {
    const read = () => setNow((n) => { const next = orgDateTime(Date.now(), zone); return n.date === next.date && n.time === next.time ? n : next; });
    read();
    const timer = window.setInterval(read, 20000);
    return () => window.clearInterval(timer);
  }, [zone]);
  return now;
}

async function copy(text, done) {
  try { await navigator.clipboard.writeText(text); notice(done); } catch (_) { notice(text); }
}

export default function MeetingHoursView({ operator, store }) {
  const org = useOrg();
  const now = useNow(org.timezone);
  const format = org.timeFormat;
  const canCancel = Boolean(operator?.is_admin || (operator?.permissions?.calcom ?? "full") === "full");
  const canEdit = Boolean(operator?.is_admin || (canCancel && operator?.permissions?.company === "full"));
  const [tab, setTab] = useState("meetings");
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [view, setViewState] = useState(() => ({ zoom: savedView("leads") ? VIEW_IDS.indexOf(savedView("leads")) : window.innerWidth <= 820 ? 3 : 1, day: now.date }));
  const [month, setMonth] = useState(now.date.slice(0, 7));
  const [person, setPerson] = useState("");
  const [hidden, setHidden] = useState({});
  const [open, setOpen] = useState(null);
  const [getting, setGetting] = useState(null);
  const slot = useHeadSlot();
  const slotFits = useHeadSlotFits(BAR_WIDTH);
  const [root, size] = useSize();
  const fit = size.width >= FIT_WIDTH && size.height >= FIT_HEIGHT;

  const cal = useCalendar(now.date, [...new Set([month, view.day.slice(0, 7)])]);
  const me = cal.info?.me || String(operator?.id || "");
  const [fine, setFine] = useState(() => readFine(me));
  useEffect(() => { setFine(readFine(me)); }, [me]);

  const load = useCallback(() => {
    setError("");
    return api.getCalcomSettings().then((r) => { const h = hoursFrom(r?.settings || r || {}); setSaved(h); setDraft(h); }).catch((e) => setError(e.message || "Couldn't load your availability."));
  }, []);
  useEffect(() => { load(); }, [load]);

  const dirty = Boolean(saved) && JSON.stringify(saved) !== JSON.stringify(draft);
  useEffect(() => {
    if (!dirty) return undefined;
    return guardLeaving(async () => {
      const leave = await askConfirm({ title: "Leave without saving your hours?", body: "The changes you made to your hours will be lost.", confirm: "Leave", cancel: "Stay here", danger: true });
      if (leave) leaveNow(); else stay();
    });
  }, [dirty]);

  const setView = useCallback((patch) => {
    setViewState((v) => ({ ...v, ...patch }));
    if (patch.day) setMonth(patch.day.slice(0, 7));
  }, []);

  const rules = useMemo(() => ({ length: saved?.length || 15, step: cal.info?.step || 15 }), [saved?.length, cal.info?.step]);
  const items = useMemo(() => forPerson(cal.items, person), [cal.items, person]);
  const near = useMemo(() => forPerson(cal.nearItems, person), [cal.nearItems, person]);
  const clashes = useMemo(() => (saved ? findClashes({ items: near, hours: saved, now, me, format, fine }) : []), [near, saved, now, me, format, fine]);
  const levels = useMemo(() => {
    const item = {};
    const day = {};
    clashes.forEach((c) => { day[c.date] = Math.max(day[c.date] || 0, c.level); c.keys.forEach((k) => { item[k] = Math.max(item[k] || 0, c.level); }); });
    return { item, day };
  }, [clashes]);
  const people = useMemo(() => {
    if (!operator?.is_admin) return [];
    const found = new Map(cal.items.filter((i) => i.owner_id && i.owner).map((i) => [i.owner_id, i.owner]));
    return [...found].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
  }, [cal.items, operator?.is_admin]);
  const freeOn = useCallback((d) => (saved ? freeTimes(d, { hours: saved, now, ...rules, taken: takenOn(d, { items: cal.items, busy: cal.busy, person: me }) }) : []), [saved, now, rules, cal.items, cal.busy, me]);
  const shareRows = useMemo(() => {
    const out = [];
    for (let i = 0; i < 21 && out.length < 3; i += 1) { const day = addDays(now.date, i); const times = freeOn(day); if (times.length) out.push({ day, times }); }
    return out;
  }, [now.date, freeOn]);

  const save = async () => {
    setSaving(true);
    try {
      await api.saveCalcomSettings({
        working_days: DAYS.filter((d) => draft.days[d].open),
        working_hours_by_day: Object.fromEntries(DAYS.map((d) => [d, { start: draft.days[d].start, end: draft.days[d].end }])),
        lunch_start: draft.lunch.on ? draft.lunch.start : "12:00",
        lunch_end: draft.lunch.on ? draft.lunch.end : "12:00",
        meeting_length: draft.length,
      });
      setSaved(draft);
      cal.reload();
      notice("Hours saved.");
    } catch (e) {
      notice(e.message || "Couldn't save your hours.");
    } finally {
      setSaving(false);
    }
  };
  const copyLink = async (lead) => {
    try { await copy((await api.getBookingLink(lead?.id || "")).url, "Booking link copied. Paste it into an email or message."); } catch (e) { notice(e.message || "Couldn't get your booking link."); }
  };
  const copyTimes = async (item) => {
    if (item?.lead_id) {
      try { await copy((await api.getLeadSlots(item.lead_id)).text, "Free times copied. Paste them into your message."); return; } catch (_) { /* fall back to the times on screen */ }
    }
    if (!shareRows.length) { notice("You have no free times. Open some hours first."); return; }
    copy(shareText(shareRows, rules.length, format, timezoneShort(org.timezone)), "Free times copied. Paste them into your message.");
  };
  const markFine = (c) => {
    const next = Object.fromEntries([...Object.entries(fine), [c.key, 1]].slice(-KEEP_FINE));
    setFine(next);
    try { localStorage.setItem(fineKey(me), JSON.stringify(next)); } catch (_) { /* private mode */ }
    setOpen(null);
    notice("Marked as fine.");
  };
  const see = (c) => {
    setView({ day: c.date, zoom: 3 });
    setHidden({});
    const found = cal.items.find((i) => keyOf(i) === c.keys[0]);
    if (found) setOpen({ item: found });
  };
  const levelOf = (i) => levels.item[keyOf(i)] || 0;
  const levelOn = (d) => levels.day[d] || 0;

  const bar = (
    <div className={`ma-bar${slot && slotFits ? " is-head" : " is-page"}`}>
      <div className="ma-tabs" role="tablist" aria-label="Meetings & availability">
        {[["meetings", "Meetings"], ["hours", "Your availability"]].map(([id, label]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </div>
      <span className="ma-grow" />
      <ShareMenu rows={shareRows} length={rules.length} format={format} onCopyTimes={() => copyTimes(null)} onCopyLink={() => copyLink(null)} />
      <button type="button" className="ui-btn ui-btn--primary ui-btn--sm ma-round" disabled={!saved || !cal.info} onClick={() => setGetting({})}><CalendarPlus size={14} /> Get a meeting</button>
    </div>
  );

  const failed = error || (cal.error && !cal.info ? cal.error : "");
  const apps = cal.info ? ["meeting", ...cal.info.apps] : ["meeting"];
  return (
    <div ref={root} className={`ma-root${fit ? " is-fit" : ""}`}>
      {slot && slotFits ? createPortal(bar, slot) : bar}
      {cal.error && cal.info ? (
        <div role="alert" className="ma-box is-warn ma-row" style={{ margin: "0 0 12px", padding: "8px 14px", flex: "none" }}><span className="ma-grow">Some of your calendar couldn&apos;t load, so meetings may be missing. {cal.error}</span><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" onClick={cal.reload}>Try again</button></div>
      ) : null}
      {failed ? (
        <div className="ma-card" role="alert"><p style={{ margin: "0 0 10px" }}>{failed}</p><button type="button" className="ui-btn ui-btn--secondary ui-btn--sm" onClick={() => { if (error) load(); cal.reload(); }}>Try again</button></div>
      ) : !saved || !cal.info ? <Loader compact label="Loading your calendar" /> : tab === "hours" ? (
        <HoursTab draft={draft} setDraft={setDraft} dirty={dirty} canEdit={canEdit} saving={saving} onSave={save} onUndo={() => setDraft(saved)} zone={timezoneShort(org.timezone)} format={format} />
      ) : (
        <div className="ma-cols">
          <div className="ma-col">
            <MonthCard month={month} onMonth={setMonth} day={view.day} onDay={(day) => setView({ day })} now={now} hours={saved} meetings={items} levelOn={levelOn} weekStart={org.weekStart} tight={fit && size.height < 700} />
            <NeedsALook clashes={clashes} now={now} onSee={see} fit={fit} />
          </div>
          <div className="ma-col ma-main">
            <CalendarCard view={view} setView={setView} now={now} hours={saved} items={items} busy={cal.busy} rules={rules} me={me} apps={apps} hidden={hidden} onHide={(a) => setHidden((h) => ({ ...h, [a]: !h[a] }))} people={people} person={person} onPerson={setPerson}
              clashes={clashes} levelOf={levelOf} levelOn={levelOn} weekStart={org.weekStart} format={format} fit={fit} loading={cal.loading} onOpen={(item, list) => setOpen(list?.length > 1 ? { list } : { item })} onSlot={(day, time) => setGetting({ day, time })} />
            <ComingUp meetings={near.filter((i) => i.kind === "meeting" && isAhead(i, now))} now={now} format={format} levelOf={levelOf} width={fit ? size.width - 310 : size.width} onOpen={(item) => setOpen({ item })} onCopyLink={() => copyLink(null)} />
          </div>
        </div>
      )}
      {open ? <ItemPanel key={open.item ? keyOf(open.item) : "list"} open={open} clashes={clashes} allItems={cal.items} now={now} format={format} me={me} canCancel={canCancel} onOpen={(item) => setOpen({ item })} onClose={() => setOpen(null)} onFine={markFine} onCopyTimes={copyTimes} onChanged={cal.reload} /> : null}
      {getting ? (
        <GetMeeting start={getting.day ? getting : null} accounts={store?.accounts || []} loading={Boolean(store?.loading)} items={cal.items} busy={cal.busy} me={me} now={now} format={format} hours={saved} rules={rules} freeOn={freeOn} onCopyLink={copyLink}
          onBooked={(day) => { setGetting(null); setView({ day, zoom: 3 }); cal.reload(); }} onClose={() => setGetting(null)} />
      ) : null}
    </div>
  );
}
