import React, { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, ChevronRight, ListFilter } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { newTimes, nextDay } from "./approvePick";
import { useEscapeLayer } from "./escapeLayers";
import { isPastSlot, todayIso } from "./SocialWorkspace";

export const FILTERS = [
  { key: "waiting", label: "Needs approval" },
  { key: "missed", label: "Missed approval" },
  { key: "rejected", label: "Rejected" },
];

export function PostFilter({ label, total, groups, value, onChange }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEscapeLayer(open, 1, () => setOpen(false));
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const items = [{ key: "", label: "All posts", count: total }, ...FILTERS.map((f) => ({ ...f, count: groups[f.key].length }))];
  const now = items.find((i) => i.key === value) || items[0];
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <style>{CSS}</style>
      <button type="button" className={"sd-btn" + (now.key ? " pf-on" : "")} aria-label={`${label}: ${now.label}, ${now.count}`} aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(!open)}>
        <ListFilter size={13} aria-hidden="true" /> {now.label} ({now.count}) <ChevronDown size={13} aria-hidden="true" />
      </button>
      {open ? (
        <div className="pf-pop" role="menu" aria-label={label}>
          {items.map((i) => (
            <button key={i.key} type="button" role="menuitemradio" aria-checked={i.key === now.key} className="pf-item" disabled={!!i.key && !i.count}
              onClick={() => { setOpen(false); onChange(i.key); }}>
              <span className="pf-tick">{i.key === now.key ? <Check size={13} aria-hidden="true" /> : null}</span>
              <span style={{ flex: 1 }}>{i.label}</span>
              <span className="pf-count">{i.count}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// What can be done with the posts a filter shows: the one in front, or all of them.
export function FilterBar({ filter, posts, front, isBlocked = () => false, disabled, onApprove, onFix }) {
  const [when, setWhen] = useState(() => ({ date: nextDay(todayIso()), time: "09:00" }));
  if (filter === "rejected") {
    return (
      <div className="pf-bar">
        <span className="pf-text">{front.reviewNote ? <><b>Approver's note:</b> {front.reviewNote}</> : "The approver rejected this post. Change it, then send it for approval again."}</span>
        <button type="button" className="sd-btn sd-btn--primary" onClick={() => onFix(front)}>Fix this post <ChevronRight size={13} aria-hidden="true" /></button>
      </div>
    );
  }
  const missed = filter === "missed";
  const ready = posts.filter((p) => !isBlocked(p));
  const left = posts.length - ready.length;
  const badTime = missed && (!when.date || !when.time || isPastSlot(when.date, when.time));
  const approve = (list) => onApprove(missed ? newTimes(list, when.date, when.time) : list.map((p) => ({ id: p.id })));
  const notes = [
    badTime ? "" : missed ? (ready.length > 1 ? "Approve all sends one a day, starting on this day." : "") : "Each goes out at its set time once approved.",
    left ? `${left} ${left === 1 ? "needs its" : "need their"} text fixed first.` : "",
  ].filter(Boolean).join(" ");
  return (
    <div className="pf-bar">
      {missed ? (
        <span style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <b>New time</b>
          <input type="date" className="sd-input" aria-label="New date" min={todayIso()} value={when.date} onChange={(e) => setWhen((w) => ({ ...w, date: e.target.value }))} />
          <input type="time" className="sd-input" aria-label="New time" value={when.time} onChange={(e) => setWhen((w) => ({ ...w, time: e.target.value }))} />
        </span>
      ) : null}
      <span className="pf-text">{badTime ? <span role="alert" style={{ color: C.red }}>Pick a time that has not passed. </span> : null}{notes}</span>
      {missed ? <button type="button" className={"sd-btn" + (ready.length > 1 ? "" : " sd-btn--primary")} disabled={disabled || badTime || isBlocked(front)} title={isBlocked(front) ? "Fix its text first" : undefined} onClick={() => approve([front])}><Check size={13} aria-hidden="true" /> Approve this post</button> : null}
      {ready.length > 1 ? <button type="button" className="sd-btn sd-btn--primary" disabled={disabled || badTime} onClick={() => approve(ready)}><Check size={13} aria-hidden="true" /> Approve all {ready.length}</button> : null}
    </div>
  );
}

const CSS = `
.pf-on{border-color:${C.teal};color:${C.teal};background:${C.tealSoft}}
.pf-pop{position:absolute;right:0;top:calc(100% + 6px);z-index:40;width:220px;box-sizing:border-box;padding:6px;background:${C.surface};border:1px solid ${C.border};border-radius:12px;box-shadow:0 16px 40px rgba(15,23,42,.2);cursor:default}
.pf-item{all:unset;box-sizing:border-box;width:100%;display:flex;align-items:center;gap:8px;padding:8px;border-radius:8px;font:600 12.5px ${FONT_BODY};color:${C.ink};cursor:pointer}
.pf-item:hover:not(:disabled),.pf-item:focus-visible{background:var(--ui-sunken)}
.pf-item:disabled{opacity:.5;cursor:default}
.pf-tick{width:14px;display:inline-flex;color:${C.teal}}
.pf-count{font-size:11.5px;color:${C.slate}}
.pf-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 10px;border-radius:10px;background:var(--ui-sunken);font-size:12px;color:${C.ink};cursor:default}
.pf-text{flex:1 1 160px;min-width:0;color:${C.slate};line-height:1.4}
`;
