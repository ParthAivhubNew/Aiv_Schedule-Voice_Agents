import React from "react";
import { C, FONT_BODY } from "../../tokens";

// One calm row of numbers: the figure, its name, and a short note under it when there is one. An item with onClick is a button.
// min: the narrowest a cell may be, for a short row that should wrap evenly on a phone.
// items: { key, label, value, note, title, good, bad (red), on, onClick } (`on`: the item picked as a filter). onClick on the strip itself makes the whole row one button.
const CSS = `
.ss { display: grid; grid-template-columns: repeat(auto-fit, minmax(var(--ss-min, 104px), 1fr)); background: var(--ui-surface); border: 1px solid var(--ui-line); border-radius: 12px; overflow: hidden; font-family: ${FONT_BODY}; }
.ss-i { all: unset; box-sizing: border-box; background: var(--ui-surface); box-shadow: 1px 1px 0 ${C.borderLight}; padding: 12px 16px; min-width: 0; display: flex; flex-direction: column; justify-content: flex-start; }
.ss-i b { display: block; font-size: 18px; font-weight: 600; color: ${C.ink}; font-variant-numeric: tabular-nums; }
.ss-i span { display: block; font-size: 12.5px; color: ${C.slate}; }
button.ss-i, button.ss { cursor: pointer; }
button.ss-i:hover, button.ss:hover .ss-i { background: var(--ui-sunken); }
.ss-i[aria-pressed="true"] { background: var(--ui-accent-soft); }
button.ss-i:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: -2px; }
button.ss { width: 100%; box-sizing: border-box; padding: 0; text-align: left; }
button.ss:focus-visible { outline: 2px solid var(--ui-accent); outline-offset: 1px; }
`;

export function StatStrip({ items, label, onClick, note = "", min = 0 }) {
  const cells = items.map((x) => {
    const inside = <><b style={x.bad ? { color: C.red } : x.good && Number(x.value) ? { color: C.green } : undefined}>{x.value}</b><span>{x.label}</span>{x.note ? <span style={{ fontSize: 12 }}>{x.note}</span> : null}</>;
    return x.onClick && !onClick ? <button key={x.key} type="button" className="ss-i" title={x.title} aria-pressed={x.on} onClick={x.onClick}>{inside}</button> : <span key={x.key} className="ss-i" title={x.title}>{inside}</span>;
  });
  return (
    <div style={{ display: "grid", gap: 6, "--ss-min": min ? `${min}px` : undefined }}>
      <style>{CSS}</style>
      {onClick ? <button type="button" className="ss" aria-label={label} onClick={onClick}>{cells}</button> : <section className="ss" aria-label={label}>{cells}</section>}
      {note ? <div style={{ fontFamily: FONT_BODY, fontSize: 12, color: C.slate }}>{note}</div> : null}
    </div>
  );
}

// The green line that says what to do next, with one button that does it. children: anything after the words (more things to fix, say).
export function NextLine({ what, why = "", button = "", onGo, busy = false, children = null }) {
  return (
    <div role="status" style={{ display: "flex", alignItems: "center", gap: "8px 16px", flexWrap: "wrap", padding: "10px 14px", borderRadius: 10, background: C.cobaltSoft, fontFamily: FONT_BODY, fontSize: 13.5, lineHeight: 1.5, color: C.slate }}>
      <span style={{ flex: "1 1 240px", minWidth: 0, overflowWrap: "anywhere" }}><strong style={{ fontWeight: 600, color: C.ink }}>{what}</strong>{why ? ` ${why}` : ""}{children}</span>
      {button ? <button type="button" className="ui-btn ui-btn--primary ui-btn--sm" disabled={busy} onClick={onGo}>{button}</button> : null}
    </div>
  );
}
