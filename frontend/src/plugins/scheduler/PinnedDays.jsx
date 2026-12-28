import React, { useState } from "react";
import { Pin, X } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { listDays } from "./pinDays";
import { dayLabel } from "./SocialWorkspace";

const SHOWN = 3;

export function PinStrip({ days, onUnpin, onClear }) {
  const [all, setAll] = useState(false);
  if (!days || !days.length) return null;
  const more = days.length - SHOWN;
  return (
    <div className="pd-strip" role="group" aria-label="Pinned days">
      <style>{CSS}</style>
      <Pin size={13} color={C.teal} aria-hidden="true" />
      <b>New posts go on:</b>
      {(all ? days : days.slice(0, SHOWN)).map((d) => (
        <button key={d} type="button" className="pd-day" aria-label={`Unpin ${dayLabel(d)}`} title="Unpin this day" onClick={() => onUnpin(d)}>{dayLabel(d)} <X size={11} aria-hidden="true" /></button>
      ))}
      {more > 0 ? <button type="button" className="pd-link" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Show fewer" : `+${more} more`}</button> : null}
      <button type="button" className="pd-link" style={{ marginLeft: "auto" }} onClick={onClear}>{days.length > 1 ? "Unpin all" : "Unpin"}</button>
    </div>
  );
}

export function PinNote({ days, off, onToggle }) {
  if (!days || !days.length) return null;
  const names = days.slice(0, SHOWN).map(dayLabel);
  if (days.length > SHOWN) names.push(`${days.length - SHOWN} more`);
  return (
    <div className="pd-note" role="status" data-off={off || undefined}>
      <style>{CSS}</style>
      <Pin size={12} color={off ? C.slate : C.teal} aria-hidden="true" />
      <span>{off ? "Your next message ignores your pinned days." : <>Using your pinned {days.length > 1 ? "days" : "day"}: <b>{listDays(names)}</b></>}</span>
      <button type="button" className="pd-link" onClick={onToggle}>{off ? "Use them" : days.length > 1 ? "Don't use them" : "Don't use it"}</button>
    </div>
  );
}

const CSS = `
.pd-strip{display:flex;align-items:center;gap:7px;flex-wrap:wrap;padding:8px 20px;border-bottom:1px solid ${C.border};background:${C.tealSoft};font:12px ${FONT_BODY};color:${C.ink};flex-shrink:0}
.pd-day{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border:1px solid ${C.teal};border-radius:99px;background:${C.surface};font-weight:600;color:${C.ink};cursor:pointer}
.pd-day:hover{color:${C.red};border-color:${C.red}}
.pd-link{all:unset;cursor:pointer;font-weight:600;color:${C.teal};white-space:nowrap}
.pd-link:hover{text-decoration:underline}
.pd-day:focus-visible,.pd-link:focus-visible{outline:2px solid ${C.teal};outline-offset:2px;border-radius:6px}
.pd-note{display:flex;align-items:center;gap:7px;margin:0 0 8px;padding:7px 10px;border-radius:9px;background:${C.tealSoft};font:12px/1.4 ${FONT_BODY};color:${C.ink}}
.pd-note[data-off]{background:var(--ui-sunken);color:${C.slate}}
.pd-note>span{flex:1;min-width:0}
`;
