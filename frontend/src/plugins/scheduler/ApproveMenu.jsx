import React, { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { C, FONT_BODY } from "../../tokens";
import { approvalGroups, newTimes, nextDay } from "./approvePick";
import { useEscapeLayer } from "./escapeLayers";
import { dayLabel, isPastSlot, todayIso } from "./SocialWorkspace";

const many = (n) => `${n} ${n === 1 ? "post" : "posts"}`;

export function ApproveMenu({ label, posts, showNetwork, nameOf, isBusy, isBlocked = () => false, disabled, onApprove }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState([]);
  const [when, setWhen] = useState({ date: "", time: "09:00" });
  const ref = useRef(null);
  useEscapeLayer(open, 1, () => setOpen(false));
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const { waiting, missed } = approvalGroups(posts, { isPast: (p) => isPastSlot(p.date, p.time), isBusy });
  if (!waiting.length && !missed.length) return null;
  const can = (list) => list.filter((p) => !isBlocked(p));
  const toggleOpen = () => {
    if (!open) {
      setPicked(can(waiting).map((p) => p.id));
      setWhen({ date: nextDay(todayIso()), time: "09:00" });
    }
    setOpen(!open);
  };
  const chosen = can([...waiting, ...missed]).filter((p) => picked.includes(p.id));
  const chosenMissed = chosen.filter((p) => missed.includes(p));
  const badTime = chosenMissed.length > 0 && (!when.date || !when.time || isPastSlot(when.date, when.time));
  const flip = (id) => setPicked((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  const go = () => {
    const times = newTimes(chosenMissed, when.date, when.time);
    setOpen(false);
    onApprove(chosen.map((p) => times.find((t) => t.id === p.id) || { id: p.id }));
  };

  const group = (title, note, list) => {
    if (!list.length) return null;
    const ids = can(list).map((p) => p.id);
    const all = ids.length > 0 && ids.every((id) => picked.includes(id));
    return (
      <fieldset className="am-group">
        <legend>{title} ({list.length})</legend>
        <div className="am-note">
          <span>{note}</span>
          {ids.length > 1 ? <button type="button" className="sd-link" onClick={() => setPicked((l) => (all ? l.filter((x) => !ids.includes(x)) : [...new Set([...l, ...ids])]))}>{all ? "Clear" : "Select all"}</button> : null}
        </div>
        {list.map((p) => (
          <label key={p.id} className="am-post">
            <input type="checkbox" checked={picked.includes(p.id) && !isBlocked(p)} disabled={isBlocked(p)} onChange={() => flip(p.id)} />
            <span>
              <b>{p.headline || "Post"}</b>
              <small>{showNetwork ? `${nameOf(p.channel)} · ` : ""}{dayLabel(p.date)} · {p.time || "09:00"}{isBlocked(p) ? " · Fix its text first" : ""}</small>
            </span>
          </label>
        ))}
      </fieldset>
    );
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <style>{CSS}</style>
      <button type="button" className={"sd-btn" + (waiting.length ? " sd-btn--primary" : "")} aria-expanded={open} aria-haspopup="dialog" disabled={disabled} onClick={toggleOpen}>
        <Check size={13} /> {label} · {[waiting.length ? `${waiting.length} waiting` : "", missed.length ? `${missed.length} missed` : ""].filter(Boolean).join(", ")} <ChevronDown size={13} />
      </button>
      {open ? (
        <div className="am-pop" role="dialog" aria-label={label}>
          <div className="am-list">
            {group("Needs approval", "Goes out at its set time once approved.", waiting)}
            {group("Missed approval", "Its time passed, so it did not go out.", missed)}
          </div>
          {chosenMissed.length ? (
            <div className="am-when">
              <span>New time for the missed {chosenMissed.length === 1 ? "post" : "posts"}</span>
              <div style={{ display: "flex", gap: 6 }}>
                <input type="date" className="sd-input" aria-label="New date" min={todayIso()} value={when.date} onChange={(e) => setWhen((w) => ({ ...w, date: e.target.value }))} />
                <input type="time" className="sd-input" aria-label="New time" value={when.time} onChange={(e) => setWhen((w) => ({ ...w, time: e.target.value }))} />
              </div>
              {badTime ? <small role="alert" style={{ color: C.red }}>Pick a time that has not passed.</small>
                : chosenMissed.length > 1 ? <small>One a day on each network, starting on this day.</small> : null}
            </div>
          ) : null}
          <button type="button" className="sd-btn sd-btn--primary" style={{ justifyContent: "center" }} disabled={!chosen.length || badTime} onClick={go}>
            <Check size={13} /> {chosen.length ? `Approve ${many(chosen.length)}` : "Select posts to approve"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

const CSS = `
.am-pop{position:absolute;right:0;top:calc(100% + 6px);z-index:40;width:min(340px,82vw);box-sizing:border-box;display:flex;flex-direction:column;gap:10px;padding:12px;background:${C.surface};border:1px solid ${C.border};border-radius:12px;box-shadow:0 16px 40px rgba(15,23,42,.2);font-family:${FONT_BODY};cursor:default}
.am-list{max-height:300px;overflow-y:auto;display:flex;flex-direction:column;gap:12px}
.am-group{border:0;margin:0;padding:0;min-width:0}
.am-group legend{padding:0;font-size:12.5px;font-weight:700;color:${C.ink}}
.am-note{display:flex;justify-content:space-between;gap:8px;font-size:11.5px;color:${C.slate};margin:2px 0 4px}
.am-post{display:flex;align-items:flex-start;gap:8px;padding:6px;border-radius:8px;cursor:pointer}
.am-post:hover{background:var(--ui-sunken)}
.am-post input{margin:2px 0 0;accent-color:${C.teal};flex:none}
.am-post span{min-width:0}
.am-post b{display:block;font-size:12.5px;font-weight:600;color:${C.ink};overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.am-post small,.am-when small{font-size:11.5px;color:${C.slate}}
.am-when{display:flex;flex-direction:column;gap:6px;padding-top:10px;border-top:1px solid ${C.border};font-size:12px;font-weight:600;color:${C.ink}}
.am-when small{font-weight:400}
`;
