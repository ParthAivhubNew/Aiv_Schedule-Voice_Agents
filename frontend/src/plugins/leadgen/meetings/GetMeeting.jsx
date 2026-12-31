import React, { useEffect, useMemo, useState } from "react";
import { ArrowLeft, CalendarCheck, Link } from "lucide-react";
import { Loader, Spinner } from "../../../app/Loader";
import { C } from "../../../tokens";
import { api } from "../../../api/apiClient";
import { notice } from "../../../utils/notice";
import { addDays, dayLabel, fitting, isAhead, showTime, takenOn } from "./meetingsLogic";
import { CloseButton, Face, Pages, SidePanel } from "./parts";

const PER = 5;
const DAYS_SHOWN = 5;
const LOOK_AHEAD = 30;
const nameOf = (lead) => lead.contact_name || lead.name;
const hasEmail = (lead) => Boolean(lead.email) && !(lead.from_record || []).includes("email");

export function GetMeeting({ start, accounts, loading, items, busy, me, now, format, hours, rules, freeOn, onCopyLink, onBooked, onClose }) {
  const [lead, setLead] = useState(null);
  const [way, setWay] = useState("");
  const [find, setFind] = useState("");
  const [from, setFrom] = useState(0);
  const [day, setDay] = useState(start?.day || "");
  const [time, setTime] = useState(start?.time || "");
  const [answer, setAnswer] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [again, setAgain] = useState(0);

  const found = useMemo(() => {
    const q = find.trim().toLowerCase();
    return accounts.filter((a) => a.connection?.stage !== "do_not_contact" && (!q || `${a.name} ${a.contact_name || ""}`.toLowerCase().includes(q)));
  }, [accounts, find]);
  const days = useMemo(() => {
    const out = [];
    for (let i = 0; i < LOOK_AHEAD && out.length < DAYS_SHOWN; i += 1) { const d = addDays(now.date, i); if (freeOn(d).length) out.push(d); }
    return [...new Set([start?.day, ...out])].filter((d) => d && freeOn(d).length).sort();
  }, [now.date, freeOn, start?.day]);
  const picked = day || days[0] || "";
  const already = lead ? items.find((i) => i.kind === "meeting" && i.lead_id === lead.id && isAhead(i, now)) : null;

  useEffect(() => {
    if (way !== "book" || !picked) return undefined;
    let live = true;
    setAnswer(null);
    api.getMeetingDay(picked)
      .then((r) => { if (live) setAnswer({ day: picked, reason: r.reason || "", times: (r.slots || []).filter((s) => s.available).map((s) => s.time) }); })
      .catch((e) => { if (live) setAnswer({ day: picked, reason: e.message || "Couldn't load the free times.", times: [] }); });
    return () => { live = false; };
  }, [way, picked, again]);
  const times = answer?.day === picked ? fitting(answer.times, picked, { hours, length: rules.length, taken: takenOn(picked, { items, busy, person: me }) }) : [];
  const chosen = times.includes(time) ? time : "";

  const book = async () => {
    setSaving(true);
    setError("");
    try {
      await api.bookFromLead({ lead_id: lead.id, date: picked, time: chosen });
      notice(`Meeting booked with ${nameOf(lead)}.`);
      onBooked(picked);
    } catch (e) {
      setError(e.message || "Couldn't book that time. Pick another.");
      setAgain((n) => n + 1);
      setSaving(false);
    }
  };
  const back = () => { setError(""); if (way) setWay(""); else setLead(null); };
  const head = (text, canGoBack) => (
    <div className="ma-row">
      {canGoBack ? <button type="button" className="ma-icon" aria-label="Back" onClick={back}><ArrowLeft size={16} /></button> : null}
      <h2 className="ma-grow">{text}</h2><CloseButton onClose={onClose} />
    </div>
  );
  const who = lead ? (
    <>
      <div className="ma-row" style={{ marginTop: 12, gap: 12 }}><Face name={nameOf(lead)} /><div className="ma-grow"><div className="ma-strong ma-cut">{nameOf(lead)}</div><div className="ma-mute ma-cut">{lead.name}</div></div></div>
      {already ? <div className="ma-box is-warn"><b>Already has a meeting</b>{dayLabel(already.date, now.date)} at {showTime(already.time, format)}{already.owner ? ` with ${already.owner_id === me ? "you" : already.owner}` : ""}.</div> : null}
    </>
  ) : null;

  if (!lead) {
    return (
      <SidePanel label="Get a meeting" onClose={onClose}>
        {head("Who do you want to meet?")}
        {start?.time ? <p className="ma-mute" style={{ margin: "4px 0 0" }}>For {dayLabel(start.day, now.date)} at {showTime(start.time, format)}</p> : null}
        <input className="ma-find" type="search" placeholder="Search your saved companies" aria-label="Search your saved companies" value={find} onChange={(e) => { setFind(e.target.value); setFrom(0); }} />
        {loading && !accounts.length ? <Loader compact label="Loading your companies" /> : null}
        {found.slice(from, from + PER).map((a) => (
          <button key={a.id} type="button" className="ma-pick" onClick={() => setLead(a)}>
            <Face name={nameOf(a)} /><span className="ma-grow"><span className="ma-strong ma-cut">{nameOf(a)}</span><span className="ma-mute ma-cut">{a.contact_name ? a.name : a.industry || "No contact name yet"}</span></span>
          </button>
        ))}
        {!found.length && !loading ? <p className="ma-mute">{accounts.length ? "No saved company matches that." : "You haven't saved any companies yet. Save them from Find Leads first."}</p> : null}
        <div className="ma-row" style={{ marginTop: 6, justifyContent: "flex-end" }}><Pages from={from} size={PER} total={found.length} noun="companies" onPage={(n) => setFrom(from + n * PER)} /></div>
      </SidePanel>
    );
  }
  if (!way) {
    const mail = hasEmail(lead);
    return (
      <SidePanel label="Get a meeting" onClose={onClose}>
        {head("How do you want to do it?", true)}
        {who}
        <div style={{ marginTop: 12 }}>
          <button type="button" className="ma-pick" disabled={!mail} onClick={() => setWay("book")}>
            <span className="ma-av" style={{ "--p": C.cobalt }}><CalendarCheck size={18} /></span>
            <span className="ma-grow"><span className="ma-strong">Book it now</span><span className="ma-mute" style={{ display: "block" }}>{mail ? "For when they've already said yes. They get the invitation." : "Add their email address first, so the invitation has somewhere to go."}</span></span>
          </button>
          <button type="button" className="ma-pick" onClick={() => onCopyLink(lead)}>
            <span className="ma-av" style={{ "--p": C.cobalt }}><Link size={18} /></span>
            <span className="ma-grow"><span className="ma-strong">Copy their booking link</span><span className="ma-mute" style={{ display: "block" }}>Paste it into an email or message. They pick any free time.</span></span>
          </button>
          {mail ? null : <a className="ui-btn ui-btn--secondary ui-btn--sm ma-round" style={{ marginTop: 8 }} href={`#/leadgen/lead/${encodeURIComponent(lead.id)}`}>Open company to add an email</a>}
        </div>
      </SidePanel>
    );
  }
  return (
    <SidePanel label="Book it now" onClose={onClose}>
      {head("Book it now", true)}
      {who}
      {days.length ? (
        <>
          <div className="ma-label">Day</div>
          <div className="ma-chips">{days.map((d) => <button key={d} type="button" aria-pressed={d === picked} onClick={() => { setDay(d); setTime(""); }}>{dayLabel(d, now.date)}</button>)}</div>
          <div className="ma-label">Time</div>
          {answer?.day !== picked ? <Loader compact label="Loading free times" /> : times.length
            ? <div className="ma-chips">{times.map((t) => <button key={t} type="button" aria-pressed={t === chosen} onClick={() => setTime(t)}>{showTime(t, format)}</button>)}</div>
            : <p className="ma-mute" style={{ margin: "4px 0 0" }}>{answer.reason || "Nothing free that day. Pick another."}</p>}
          <div className="ma-say" style={{ marginTop: 16 }}>
            <p>{chosen ? `${dayLabel(picked, now.date)} at ${showTime(chosen, format)}, ${rules.length} minutes.` : "Pick a time first."}</p>
            <p className="ma-mute">It goes in your calendar and the invitation goes to {lead.email}.</p>
          </div>
          {error ? <p role="alert" style={{ color: C.red, fontSize: 13, margin: "0 0 10px" }}>{error}</p> : null}
          <button type="button" className="ui-btn ui-btn--primary ma-round ma-wide" disabled={!chosen || saving} onClick={book}>{saving ? <Spinner size={13} /> : null} Book and send invitation</button>
        </>
      ) : <p className="ma-mute" style={{ marginTop: 14 }}>You have no free times in the next {LOOK_AHEAD} days. Open more hours under Your availability.</p>}
    </SidePanel>
  );
}
