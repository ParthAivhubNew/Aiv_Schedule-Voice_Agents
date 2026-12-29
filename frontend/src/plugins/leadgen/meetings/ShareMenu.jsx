import React, { useEffect, useRef, useState } from "react";
import { Copy, Link, Share2 } from "lucide-react";
import { freeRanges, say, showTime } from "./meetingsLogic";

export function ShareMenu({ rows, length, format, onCopyTimes, onCopyLink }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    window.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); window.removeEventListener("keydown", esc); };
  }, [open]);
  const pick = (fn) => { setOpen(false); fn(); };
  return (
    <span ref={box} style={{ position: "relative" }}>
      <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round" aria-expanded={open} onClick={() => setOpen((v) => !v)}><Share2 size={14} /> Share</button>
      {open ? (
        <div className="ma-share" role="dialog" aria-label="Share your free times">
          <h2>Share your free times</h2>
          {rows.length ? (
            <>
              <div className="ma-say">
                <p>Here are some times that suit me:</p>
                {rows.map(({ day, times }) => <p key={day}><b>{say(day, { weekday: "short", day: "numeric", month: "short" })}</b><br />{freeRanges(times, length).map(([a, b]) => `${showTime(a, format)}–${showTime(b, format)}`).join(", ")}</p>)}
              </div>
              <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round ma-wide" onClick={() => pick(onCopyTimes)}><Copy size={14} /> Copy these times</button>
            </>
          ) : <p className="ma-mute" style={{ margin: "6px 0 10px" }}>No free times. Open some hours first.</p>}
          <button type="button" className="ui-btn ui-btn--secondary ui-btn--sm ma-round ma-wide" style={{ marginTop: 8 }} onClick={() => pick(onCopyLink)}><Link size={14} /> Copy booking link</button>
        </div>
      ) : null}
    </span>
  );
}
