import React, { useState } from "react";
import { CalendarDays, Clock, Link, Video } from "lucide-react";
import { api } from "../../../api/apiClient";
import { notice } from "../../../utils/notice";
import { clock, dayLabel, endOf, isAhead, keyOf, showTime } from "./meetingsLogic";
import { APPS, CloseButton, Face, KIND_ICON, Pages, SidePanel } from "./parts";

const HOW = { ai_call: "Booked by an AI call", social_post: "Booked through a link in a social post", by_hand: "Booked by hand in Leads", booking_link: "Booked through your booking link", calendar: "Booked in the calendar" };
const ABOUT = {
  callback: "Someone asked for this, or your team set it", scheduled_call: "The AI makes this call, so nobody needs to be free", campaign_emails: "Sent by itself in the campaign's sending hours",
  journey_task: "A step in an email campaign for you to do", post: "Goes out by itself once it is approved", emails_sent: "Already sent", replies: "Waiting for you in Mail",
};
const OPEN = { voice: "Open in Voice", leads: "Open in Leads", social: "Open in Social" };
const FIX = { approve: "Review the post", failed: "Open the post", missed: "Open it", same: "Open the campaign", late: "Open the tasks" };
const TIMES = ["double", "callmeet", "closed", "hours", "lunch"];
const PER = 8;

function ListPanel({ items, now, format, onOpen, onClose }) {
  const [from, setFrom] = useState(0);
  return (
    <SidePanel label="More on this day" onClose={onClose}>
      <div className="ma-row"><h2 className="ma-grow">{items.length} more on {dayLabel(items[0].date, now.date).toLowerCase() === "today" ? "today" : dayLabel(items[0].date, now.date)}</h2><CloseButton onClose={onClose} /></div>
      <div style={{ marginTop: 10 }}>
        {items.slice(from, from + PER).map((i) => {
          const Icon = KIND_ICON[i.kind];
          return (
            <button key={keyOf(i)} type="button" className="ma-pick" onClick={() => onOpen(i)}>
              <span className="ma-av" style={{ "--p": APPS[i.app].color }}><Icon size={16} /></span>
              <span className="ma-grow"><span className="ma-strong ma-cut">{i.title}</span><span className="ma-mute ma-cut">{[i.time && showTime(i.time, format), i.detail || i.status].filter(Boolean).join(" · ")}</span></span>
            </button>
          );
        })}
      </div>
      <div className="ma-row" style={{ justifyContent: "flex-end" }}><Pages from={from} size={PER} total={items.length} noun="items" onPage={(n) => setFrom(from + n * PER)} /></div>
    </SidePanel>
  );
}

export function ItemPanel({ open, clashes, allItems, now, format, me, canCancel, onOpen, onClose, onFine, onCopyTimes, onChanged }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState("");
  if (open.list) return <ListPanel items={open.list} now={now} format={format} onOpen={onOpen} onClose={onClose} />;
  const { item } = open;
  const meeting = item.kind === "meeting";
  const Icon = KIND_ICON[item.kind];
  const ahead = isAhead(item, now);
  const mine = clashes.filter((c) => c.keys.includes(keyOf(item)));
  const run = async (name, call, done) => {
    setBusy(name);
    try {
      const res = await call();
      if (res?.success === false) throw new Error(res.error || "That didn't work. Try again.");
      notice(done);
      onClose();
      onChanged();
    } catch (e) {
      notice(e.message || "That didn't work. Try again.");
      setBusy("");
    }
  };
  const result = (status, outcome, done) => run("result", () => api.logOutcome(item.id, { status, outcome }), done);
  const when = `${dayLabel(item.date, now.date)}${item.time ? `, ${showTime(item.time, format)}${meeting ? ` to ${showTime(clock(endOf(item)), format)}` : ""}` : ""}`;
  const fixItem = (c) => (c.kind === "same" ? allItems.find((i) => keyOf(i) === c.keys[1]) : item);
  return (
    <SidePanel label={item.title} onClose={onClose}>
      <CloseButton onClose={onClose} style={{ float: "right" }} />
      <div style={{ textAlign: "center", paddingTop: 20 }}>
        <div style={{ display: "grid", placeItems: "center", marginBottom: 10 }}>
          {meeting ? <Face name={item.title} solid size={64} /> : <span className="ma-av is-solid" style={{ "--p": APPS[item.app].color, width: 64, height: 64 }}><Icon size={26} /></span>}
        </div>
        <h2>{item.title}</h2>
        <div className="ma-mute">{item.detail}</div>
      </div>
      {mine.map((c) => {
        const target = fixItem(c);
        return (
          <div key={c.key} className={`ma-box${c.level === 1 ? " is-warn" : ""}`}>
            <b>{c.title}</b>{c.text}
            <div className="ma-row">
              {TIMES.includes(c.kind) ? <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" onClick={() => onCopyTimes(meeting ? item : null)}>Copy other times to send</button> : null}
              {FIX[c.kind] && target?.href ? <a className="ui-btn ui-btn--secondary ui-btn--sm ma-round" href={target.href}>{FIX[c.kind]}</a> : null}
              {c.kind === "result" ? (
                <>
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" disabled={Boolean(busy)} onClick={() => result("completed", "Attended", "Marked as done.")}>They came</button>
                  <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" disabled={Boolean(busy)} onClick={() => result("no_show", "Client no-show", "Marked as a no-show.")}>They didn&apos;t come</button>
                </>
              ) : null}
              <button type="button" className="ui-btn ui-btn--ghost ui-btn--sm ma-round" onClick={() => onFine(c)}>It&apos;s fine</button>
            </div>
          </div>
        );
      })}
      <div style={{ margin: "14px 0" }}>
        <div className="ma-fact"><Clock size={18} aria-hidden="true" /><div><div className="ma-strong">{when}</div><div className="ma-mute">{meeting ? [`${item.minutes} minutes`, item.platform || item.where].filter(Boolean).join(", ") : item.status}</div></div></div>
        {meeting || item.owner ? <div className="ma-fact"><CalendarDays size={18} aria-hidden="true" /><span>{item.owner ? <>In <b>{item.owner_id === me ? "your" : `${item.owner}'s`}</b> calendar</> : "In nobody's calendar yet"}</span></div> : null}
        <div className="ma-fact"><Link size={18} aria-hidden="true" /><span>{meeting ? HOW[item.how] : ABOUT[item.kind]}</span></div>
      </div>
      {item.summary ? <div className="ma-say" style={{ marginBottom: 16 }}><p className="ma-mute">What was said on the call</p><p>{item.summary}</p></div> : null}
      {!meeting ? (
        <>
          <a className="ui-btn ui-btn--primary ma-round ma-wide" href={item.href}>{OPEN[item.app]}</a>
          {item.lead_id && !item.href.includes("/lead/") ? <a className="ui-btn ui-btn--secondary ma-round ma-wide" style={{ marginTop: 8 }} href={`#/leadgen/lead/${encodeURIComponent(item.lead_id)}`}>Open company</a> : null}
        </>
      ) : asking ? (
        <>
          <p className="ma-strong" style={{ textAlign: "center", margin: "0 0 4px" }}>Cancel this meeting?</p>
          <p className="ma-mute" style={{ textAlign: "center", margin: "0 0 10px" }}>They may not get an email about it, so let them know yourself.</p>
          <div className="ma-row">
            <button type="button" className="ui-btn ui-btn--secondary ma-round ma-grow" onClick={() => setAsking(false)}>Keep it</button>
            <button type="button" className="ui-btn ui-btn--danger ma-round ma-grow" disabled={Boolean(busy)} onClick={() => run("cancel", () => api.cancelCalcomBooking(item.id), "Meeting cancelled.")}>Yes, cancel</button>
          </div>
        </>
      ) : (
        <>
          {ahead && item.join ? <a className="ui-btn ui-btn--primary ma-round ma-wide" href={item.join} target="_blank" rel="noreferrer"><Video size={15} /> Join call</a> : null}
          <div className="ma-row" style={{ marginTop: 8 }}>
            {item.lead_id ? <a className="ui-btn ui-btn--secondary ma-round ma-grow" href={`#/leadgen/lead/${encodeURIComponent(item.lead_id)}`}>Open company</a> : null}
            {ahead && canCancel ? <button type="button" className="ui-btn ui-btn--secondary ma-round ma-grow" onClick={() => setAsking(true)}>Cancel meeting</button> : null}
          </div>
        </>
      )}
    </SidePanel>
  );
}
