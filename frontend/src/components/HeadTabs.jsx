import React from "react";
import { C, FONT_BODY } from "../tokens";

const CSS = `
.sd-views{display:inline-flex;gap:3px;padding:3px;margin-left:12px;border:1px solid var(--ui-accent);border-radius:11px;background:${C.surface};flex-shrink:0}
.sd-views.is-page{margin:0 0 12px;align-self:flex-start}
.sd-views button{all:unset;box-sizing:border-box;cursor:pointer;display:inline-flex;align-items:center;gap:7px;height:32px;padding:0 14px;border-radius:8px;font:600 13.5px ${FONT_BODY};color:${C.cobaltDeep};white-space:nowrap}
.sd-views button:hover{background:var(--ui-accent-soft)}
.sd-views button[aria-selected="true"]{background:var(--ui-accent);color:${C.onAccent}}
.sd-views button:focus-visible{outline:2px solid var(--ui-accent);outline-offset:3px}
@media (max-width:560px){.sd-views.is-page{display:flex;align-self:stretch}.sd-views.is-page button{flex:1;justify-content:center;padding:0 6px}}
`;

export function HeadTabs({ items, value, onChange, label, onPage = false }) {
  const move = (e) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!by) return;
    const next = (items.findIndex(([id]) => id === value) + by + items.length) % items.length;
    onChange(items[next][0]);
    e.currentTarget.children[next]?.focus();
  };
  return (
    <>
      <style>{CSS}</style>
      <div className={`sd-views${onPage ? " is-page" : ""}`} role="tablist" aria-label={label} onKeyDown={move}>
        {items.map(([id, name, Icon]) => <button key={id} type="button" role="tab" aria-selected={value === id} tabIndex={value === id ? 0 : -1} onClick={() => onChange(id)}><Icon size={15} aria-hidden="true" /> {name}</button>)}
      </div>
    </>
  );
}
